"""
End-to-End API Integration Tests for HireMe AI Interview Module (Phases 1-3)
============================================================================
Exercises FastAPI TestClient against `main.app` with isolated SQLite DB & two
authenticated users (`alice` and `bob`) registered via `/api/v1/auth/register`:
  1. Full session lifecycle (create, status, answer-key isolation, start, SSE events,
     answers, clarification, monotonic hints, <=2 follow-up enforcement, pause/resume)
  2. DSA code runner integration (/code-runs without locking, /submissions with
     hidden tests & deterministic score capping on failure)
  3. Report & Replay (/end, /report coaching bands, zero "% chance of getting hired",
     LeetCode links, 7-day plan, evidence quotes, /turns/{turn_id}/replay non-mutating)
  4. Cross-tenant security / ownership enforcement (bob blocked from alice's session)
  5. Cascading deletion (DELETE /{id} removes from /history & all child tables)
"""
from __future__ import annotations

import json
import uuid
import pytest
from fastapi.testclient import TestClient

from app.db import interview_db
from app import main
from app.db.interview_store import interview_store
from app.models.interview import InterviewState


# ── Helpers & Fixtures ────────────────────────────────────────────────────────

EVALUATOR_SECRET_KEYS = {
    "expected_answer_elements",
    "expected_answer_elements_json",
    "common_errors",
    "common_errors_json",
    "hidden_tests",
    "hidden_tests_json",
    "solution_outline",
    "solution_code",
    "reference_solution",
    "score_weights",
    "score_weights_json",
}


def _assert_no_answer_keys(obj, path: str = "root") -> None:
    """Recursively assert evaluator-only answer keys never appear in client payloads."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k not in EVALUATOR_SECRET_KEYS, f"Answer-key field '{k}' leaked at {path}.{k}"
            if k == "is_hidden":
                assert v is not True, f"Hidden test case leaked at {path}"
            _assert_no_answer_keys(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_answer_keys(item, f"{path}[{idx}]")


def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_user(client: TestClient, prefix: str) -> dict[str, str]:
    username = f"{prefix}_{uuid.uuid4().hex[:8]}"
    password = f"pw-{uuid.uuid4().hex[:10]}"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": password,
            "email": f"{username}@example.com",
            "name": prefix.capitalize(),
        },
    )
    assert reg.status_code == 201, reg.text
    reg_body = reg.json()
    assert reg_body["accessToken"]

    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert login.status_code == 200, login.text
    return {
        "username": username,
        "password": password,
        "token": login.json()["accessToken"],
    }


@pytest.fixture(autouse=True)
def _disable_external_nvidia(monkeypatch):
    """Ensure API integration tests run deterministically without external NVIDIA calls."""
    monkeypatch.delenv("NVIDIA_LLM_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    interview_db.init_interview_tables()


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


@pytest.fixture
def users(client: TestClient):
    alice = _register_user(client, "alice")
    bob = _register_user(client, "bob")
    return {"alice": alice, "bob": bob}


# ── 1. Full Session Lifecycle, SSE, Hints, Clarify, Follow-up Cap, Pause/Resume

class TestInterviewSessionLifecycle:

    def test_unauthenticated_requests_rejected(self, client: TestClient):
        assert client.get("/api/v1/interviews").status_code == 401
        assert client.post("/api/v1/interviews", json={"interview_mode": "full_mock"}).status_code == 401

    def test_full_lifecycle_clarify_hint_followup_cap_sse_pause_resume(self, client: TestClient, users):
        alice = users["alice"]
        headers = _auth_headers(alice["token"])

        # 1. Create session
        create_resp = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={
                "interview_mode": "full_mock",
                "duration_minutes": 30,
                "difficulty": "realistic",
                "input_mode": "text",
                "persona": "neutral",
                "role_title": "Senior Backend Engineer",
                "company_name": "Stripe",
            },
        )
        assert create_resp.status_code == 201, create_resp.text
        created = create_resp.json()
        session_id = created["session_id"]
        assert session_id.startswith("intv_")
        assert created["state"] == InterviewState.READY.value
        _assert_no_answer_keys(created)

        # 2. Verify status endpoint & answer key isolation
        status_resp = client.get(f"/api/v1/interviews/{session_id}/status", headers=headers)
        assert status_resp.status_code == 200
        status_body = status_resp.json()
        assert status_body["session_id"] == session_id
        assert status_body["state"] == InterviewState.READY.value
        assert status_body["plan"] is not None
        _assert_no_answer_keys(status_body)

        # 3. Start session
        start_resp = client.post(f"/api/v1/interviews/{session_id}/start", headers=headers)
        assert start_resp.status_code == 200, start_resp.text
        started = start_resp.json()
        assert started["state"] == InterviewState.INTRODUCTION.value
        assert started["current_turn"] is not None
        assert started["active_question"] is not None
        _assert_no_answer_keys(started)

        # 4. SSE event stream (non-follow snapshot + buffered history)
        sse_resp = client.get(
            f"/api/v1/interviews/{session_id}/events",
            headers=headers,
        )
        assert sse_resp.status_code == 200
        assert "text/event-stream" in sse_resp.headers["content-type"]
        sse_text = sse_resp.text
        assert "event: prep.ready" in sse_text
        assert "event: turn.updated" in sse_text
        # Also verify query-param token auth for browser EventSource
        sse_tok_resp = client.get(
            f"/api/v1/interviews/{session_id}/events?token={alice['token']}"
        )
        assert sse_tok_resp.status_code == 200
        assert "data:" in sse_tok_resp.text

        # 5. Clarification request on active question
        q_id = started["active_question"]["id"]
        clar_resp = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            headers=headers,
            json={
                "question_id": q_id,
                "transcript_or_text": "Should I focus on recent backend projects or my full career?",
                "is_clarification": True,
            },
        )
        assert clar_resp.status_code == 200, clar_resp.text
        clar_body = clar_resp.json()
        assert clar_body["action"] == "clarify"
        assert len(clar_body["clarification"]) > 0
        _assert_no_answer_keys(clar_body)

        # 6. Hint request (monotonic level progression)
        hint1_resp = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            headers=headers,
            json={
                "question_id": q_id,
                "transcript_or_text": "Could I get a hint please?",
                "request_hint": True,
            },
        )
        assert hint1_resp.status_code == 200, hint1_resp.text
        hint1_body = hint1_resp.json()
        assert hint1_body["hint_level"] == 1
        assert len(hint1_body["hint_text"]) > 0

        hint2_resp = client.post(f"/api/v1/interviews/{session_id}/hint", headers=headers)
        assert hint2_resp.status_code == 200
        assert hint2_resp.json()["hint_level"] == 2

        # 7. Low-confidence ASR transcript check (<0.55 requests repeat without advancing)
        low_conf_resp = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            headers=headers,
            json={
                "question_id": q_id,
                "transcript_or_text": "...garbled microphone audio...",
                "transcription_confidence": 0.35,
            },
        )
        assert low_conf_resp.status_code == 200
        low_conf_body = low_conf_resp.json()
        assert low_conf_body["low_confidence_repeat_requested"] is True
        assert low_conf_body["active_question"]["id"] == q_id

        # 8. Pause & Resume lifecycle
        pause_resp = client.post(f"/api/v1/interviews/{session_id}/pause", headers=headers)
        assert pause_resp.status_code == 200
        assert pause_resp.json()["state"] == InterviewState.PAUSED.value

        # Submitting answer while paused must be rejected (409)
        paused_ans = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            headers=headers,
            json={"question_id": q_id, "transcript_or_text": "Answer while paused"},
        )
        assert paused_ans.status_code == 409

        resume_resp = client.post(f"/api/v1/interviews/{session_id}/resume", headers=headers)
        assert resume_resp.status_code == 200
        assert resume_resp.json()["state"] == InterviewState.INTRODUCTION.value

        # 9. Follow-up limit enforcement (<= 2 follow-ups per question)
        # First short answer -> follow_up 1
        a1 = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            headers=headers,
            json={"question_id": q_id, "transcript_or_text": "I build backend APIs."},
        )
        assert a1.status_code == 200, a1.text
        a1_body = a1.json()
        assert a1_body["action"] == "ask_follow_up"
        assert a1_body["follow_up_count"] == 1
        assert a1_body["active_question"]["id"] == q_id
        _assert_no_answer_keys(a1_body)

        # Second short answer -> follow_up 2
        a2 = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            headers=headers,
            json={"question_id": q_id, "transcript_or_text": "Mostly Python services."},
        )
        assert a2.status_code == 200, a2.text
        a2_body = a2.json()
        assert a2_body["action"] == "ask_follow_up"
        assert a2_body["follow_up_count"] == 2
        assert a2_body["active_question"]["id"] == q_id

        # Third short answer -> capped at <= 2 follow-ups, MUST advance to next question/section
        a3 = client.post(
            f"/api/v1/interviews/{session_id}/answers",
            headers=headers,
            json={"question_id": q_id, "transcript_or_text": "Yes, FastAPI and Redis."},
        )
        assert a3.status_code == 200, a3.text
        a3_body = a3.json()
        assert a3_body["action"] in ("ask_question", "advance", "end")
        assert a3_body["follow_up_count"] == 0
        assert a3_body["active_question"]["id"] != q_id
        _assert_no_answer_keys(a3_body)

    def test_server_overrides_excess_llm_follow_up_proposal(self, client: TestClient, users, monkeypatch):
        """Even if interviewer LLM proposes a 3rd follow-up, server strictly overrides to advance."""
        from app.api.v1 import interview as interview_api
        from app.models.interview import ModelActionProposal, ModelActionType

        alice = users["alice"]
        headers = _auth_headers(alice["token"])

        sess = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={"interview_mode": "behavioral", "duration_minutes": 30},
        ).json()
        sid = sess["session_id"]
        started = client.post(f"/api/v1/interviews/{sid}/start", headers=headers).json()
        q_id = started["active_question"]["id"]

        async def _always_propose_followup(**kwargs):
            return ModelActionProposal(
                action=ModelActionType.ASK_FOLLOW_UP,
                content="Tell me even more detail about that.",
                question_id=q_id,
                target_section=kwargs["live"].state,
            )

        monkeypatch.setattr(interview_api, "_propose_interviewer_action", _always_propose_followup)

        r1 = client.post(f"/api/v1/interviews/{sid}/answers", headers=headers, json={"question_id": q_id, "transcript_or_text": "First attempt answer."}).json()
        assert r1["action"] == "ask_follow_up"
        assert r1["follow_up_count"] == 1

        r2 = client.post(f"/api/v1/interviews/{sid}/answers", headers=headers, json={"question_id": q_id, "transcript_or_text": "Second attempt answer."}).json()
        assert r2["action"] == "ask_follow_up"
        assert r2["follow_up_count"] == 2

        # 3rd proposal of ASK_FOLLOW_UP MUST be overridden by orchestrator
        r3 = client.post(f"/api/v1/interviews/{sid}/answers", headers=headers, json={"question_id": q_id, "transcript_or_text": "Third attempt answer."}).json()
        assert r3["action"] != "ask_follow_up"
        assert r3["follow_up_count"] == 0
        assert r3["active_question"]["id"] != q_id


# ── 2. DSA Code Runner Integration & Deterministic Override ───────────────────

class TestDSACodeRunnerAndSubmission:

    def _start_dsa_in_coding_section(self, client: TestClient, headers: dict[str, str], difficulty: str = "easy") -> dict:
        created = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={
                "interview_mode": "dsa",
                "duration_minutes": 30,
                "difficulty": difficulty,
                "programming_language": "python",
            },
        )
        assert created.status_code == 201, created.text
        sid = created.json()["session_id"]

        started = client.post(f"/api/v1/interviews/{sid}/start", headers=headers).json()
        assert started["state"] == InterviewState.INTRODUCTION.value
        intro_qid = started["active_question"]["id"]

        # Submit >= 25 words intro so orchestrator advances immediately into coding_or_case
        intro_ans = client.post(
            f"/api/v1/interviews/{sid}/answers",
            headers=headers,
            json={
                "question_id": intro_qid,
                "transcript_or_text": (
                    "Hello, I am a senior backend engineer with six years of experience building "
                    "distributed Python and Go microservices, optimizing PostgreSQL queries, and "
                    "designing fault-tolerant APIs for high-throughput financial systems."
                ),
            },
        )
        assert intro_ans.status_code == 200, intro_ans.text
        body = intro_ans.json()
        assert body["state"] == InterviewState.CODING_OR_CASE.value
        return body

    def test_code_run_visible_does_not_lock_and_failing_hidden_tests_cap_score(self, client: TestClient, users):
        alice = users["alice"]
        headers = _auth_headers(alice["token"])
        coding_sess = self._start_dsa_in_coding_section(client, headers, difficulty="easy")
        sid = coding_sess["session_id"]
        problem_id = "dsa_pair_sum_lookup"

        # 1. Code run (visible/custom tests only, NOT locked)
        # Hardcoded solution that passes visible examples ([2, 7, 11, 15], 9 -> [0, 1]
        # and [3, 2, 4], 6 -> [1, 2]), but fails hidden tests (e.g., [-3, 4, 3, 90], 0 -> [0, 2]).
        hardcoded_buggy_code = (
            "def pair_sum_lookup(nums: list[int], target: int) -> list[int]:\n"
            "    if nums == [2, 7, 11, 15] and target == 9:\n"
            "        return [0, 1]\n"
            "    if nums == [3, 2, 4] and target == 6:\n"
            "        return [1, 2]\n"
            "    return [-1, -1]\n"
        )
        run_resp = client.post(
            f"/api/v1/interviews/{sid}/code-runs",
            headers=headers,
            json={
                "problem_id": problem_id,
                "language": "python",
                "source_code": hardcoded_buggy_code,
            },
        )
        assert run_resp.status_code == 200, run_resp.text
        run_body = run_resp.json()
        assert run_body["sandbox_backend"] != "inline_fallback"
        assert run_body["is_submission"] is False
        assert run_body["compile_ok"] is True
        assert run_body["visible_passed"] == run_body["visible_total"] > 0
        assert run_body["hidden_total"] == 0
        _assert_no_answer_keys(run_body)

        # Verify session is STILL in coding_or_case (not locked / not advanced)
        status_after_run = client.get(f"/api/v1/interviews/{sid}/status", headers=headers).json()
        assert status_after_run["state"] == InterviewState.CODING_OR_CASE.value

        # 2. Submit solution that passes visible tests but fails hidden tests, paired with plausible explanation
        sub_resp = client.post(
            f"/api/v1/interviews/{sid}/submissions",
            headers=headers,
            json={
                "problem_id": problem_id,
                "language": "python",
                "source_code": hardcoded_buggy_code,
                "stated_time_complexity": "O(N)",
                "stated_space_complexity": "O(N)",
                "approach_explanation": (
                    "I clarify input bounds, use a hash map for O(N) time complexity and "
                    "O(N) space complexity, and handle edge cases."
                ),
            },
        )
        assert sub_resp.status_code == 200, sub_resp.text
        sub_body = sub_resp.json()
        assert sub_body["is_submission"] is True
        assert sub_body["visible_passed"] == sub_body["visible_total"] > 0
        assert sub_body["hidden_total"] >= 3
        assert sub_body["hidden_passed"] < sub_body["hidden_total"]
        assert sub_body["passed"] is False
        assert sub_body["evaluation"] is not None
        assert sub_body["evaluation"]["deterministic_override_applied"] is True
        # Score must be strictly capped below Interview-capable (< 2.5) due to failing hidden tests
        assert sub_body["evaluation"]["weighted_score"] < 2.5
        assert sub_body["evaluation"]["readiness_band"] in ("Needs foundations", "Developing")
        _assert_no_answer_keys(sub_body)

        # 3. End interview & verify report reflects capped score
        end_resp = client.post(f"/api/v1/interviews/{sid}/end", headers=headers)
        assert end_resp.status_code == 200, end_resp.text
        report_resp = client.get(f"/api/v1/interviews/{sid}/report", headers=headers)
        assert report_resp.status_code == 200, report_resp.text
        report = report_resp.json()
        assert report["overall_score"] < 2.5
        assert report["readiness_band"] in ("Needs foundations", "Developing")

    def test_code_run_and_submission_passing_solution(self, client: TestClient, users):
        alice = users["alice"]
        headers = _auth_headers(alice["token"])
        coding_sess = self._start_dsa_in_coding_section(client, headers, difficulty="easy")
        sid = coding_sess["session_id"]
        problem_id = "dsa_pair_sum_lookup"

        optimal_code = (
            "def pair_sum_lookup(nums: list[int], target: int) -> list[int]:\n"
            "    seen = {}\n"
            "    for i, val in enumerate(nums):\n"
            "        comp = target - val\n"
            "        if comp in seen:\n"
            "            return [seen[comp], i]\n"
            "        seen[val] = i\n"
            "    return []\n"
        )
        run_resp = client.post(
            f"/api/v1/interviews/{sid}/code-runs",
            headers=headers,
            json={
                "problem_id": problem_id,
                "language": "python",
                "source_code": optimal_code,
            },
        )
        assert run_resp.status_code == 200, run_resp.text
        run_body = run_resp.json()
        assert run_body["sandbox_backend"] != "inline_fallback"
        assert run_body["compile_ok"] is True
        assert run_body["passed"] is True
        assert run_body["hidden_total"] == 0

        sub_resp = client.post(
            f"/api/v1/interviews/{sid}/submissions",
            headers=headers,
            json={
                "problem_id": problem_id,
                "language": "python",
                "source_code": optimal_code,
                "stated_time_complexity": "O(N)",
                "stated_space_complexity": "O(N)",
                "approach_explanation": (
                    "Clarifying constraints first: negative numbers and duplicates are possible. "
                    "Using a single-pass hash map achieves O(N) time complexity and O(N) space complexity."
                ),
            },
        )
        assert sub_resp.status_code == 200, sub_resp.text
        sub_body = sub_resp.json()
        assert sub_body["hidden_total"] >= 3
        assert sub_body["hidden_passed"] == sub_body["hidden_total"]
        assert sub_body["passed"] is True
        assert sub_body["evaluation"]["weighted_score"] >= 2.5
        _assert_no_answer_keys(sub_body)


# ── 3. Report & Non-Mutating Turn Replay ──────────────────────────────────────

class TestInterviewReportAndReplay:

    def test_end_report_and_replay_preserves_original_attempt(self, client: TestClient, users):
        alice = users["alice"]
        headers = _auth_headers(alice["token"])

        created = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={
                "interview_mode": "behavioral",
                "duration_minutes": 30,
                "role_title": "Staff Backend Engineer",
                "company_name": "Google",
            },
        ).json()
        sid = created["session_id"]
        started = client.post(f"/api/v1/interviews/{sid}/start", headers=headers).json()
        turn_1_id = started["current_turn"]["turn_id"]
        q1_id = started["active_question"]["id"]

        weak_answer = (
            "At my previous job we had a database slowdown and I helped the team look into "
            "the queries and eventually we fixed it so things got better over the quarter."
        )
        ans_resp = client.post(
            f"/api/v1/interviews/{sid}/answers",
            headers=headers,
            json={"question_id": q1_id, "transcript_or_text": weak_answer},
        )
        assert ans_resp.status_code == 200

        # End session & fetch report
        end_resp = client.post(f"/api/v1/interviews/{sid}/end", headers=headers)
        assert end_resp.status_code == 200, end_resp.text
        end_body = end_resp.json()
        assert end_body["state"] == InterviewState.REPORT_READY.value

        rep_resp = client.get(f"/api/v1/interviews/{sid}/report", headers=headers)
        assert rep_resp.status_code == 200, rep_resp.text
        report = rep_resp.json()

        # Verify coaching band & strict anti-hiring-percentage guardrail
        assert report["readiness_band"] in (
            "Needs foundations",
            "Developing",
            "Interview-capable",
            "Strong for expected level",
        )
        report_blob = json.dumps(report).lower()
        assert "% chance of getting hired" not in report_blob
        assert "chance of getting hired" not in report_blob
        assert "probability of hire" not in report_blob

        # Verify 7-day plan, LeetCode links (post-interview), evidence quotes, and disclaimer
        assert len(report["seven_day_plan"]) == 7
        assert len(report["leetcode_practice_links"]) > 0
        assert all(
            link.get("surfaced_post_interview_only", True) is True
            for link in report["leetcode_practice_links"]
        )
        assert len(report["question_feedback"]) >= 1
        assert len(report["strongest_evidence"]) >= 1 or len(report["question_feedback"][0].get("evidence_quotes", [])) >= 1
        assert len(report["limitations"]) >= 1

        # Snapshot original turn before replay
        orig_turn_before = interview_db.get_turn(turn_1_id, sid, alice["username"])
        assert orig_turn_before is not None
        orig_transcript_before = orig_turn_before["candidate_transcript"]

        # Replay turn 1 with a much stronger STAR answer
        strong_replay = (
            "At my previous company, our payment service hit 2s P99 latency during holiday traffic. "
            "My responsibility was leading the database performance remediation. "
            "I designed and implemented a Redis read-through cache, refactored N+1 SQL queries, "
            "and built automated load tests. I took end-to-end ownership of the rollout. "
            "As a result, we reduced P99 latency by 55% and handled $10M in peak daily volume. "
            "Looking back, setting SLO alerts earlier would have caught regressions sooner."
        )
        replay_resp = client.post(
            f"/api/v1/interviews/{sid}/turns/{turn_1_id}/replay",
            headers=headers,
            json={"transcript_or_text": strong_replay},
        )
        assert replay_resp.status_code == 200, replay_resp.text
        replay_body = replay_resp.json()
        assert replay_body["turn_id"] == turn_1_id
        assert replay_body["score_delta"] > 0.0
        assert replay_body["score"] > replay_body["previous_score"]

        # Verify original attempt turn transcript was NOT mutated
        orig_turn_after = interview_db.get_turn(turn_1_id, sid, alice["username"])
        assert orig_turn_after is not None
        assert orig_turn_after["candidate_transcript"] == orig_transcript_before


# ── 4. Cross-Tenant Security / Ownership & 5. Cascading Deletion ──────────────

class TestOwnershipAndDeletion:

    def test_bob_cannot_access_or_mutate_alice_session(self, client: TestClient, users):
        alice = users["alice"]
        bob = users["bob"]
        alice_h = _auth_headers(alice["token"])
        bob_h = _auth_headers(bob["token"])

        created = client.post(
            "/api/v1/interviews",
            headers=alice_h,
            json={"interview_mode": "dsa", "duration_minutes": 30},
        ).json()
        sid = created["session_id"]
        started = client.post(f"/api/v1/interviews/{sid}/start", headers=alice_h).json()
        turn_id = started["current_turn"]["turn_id"]
        q_id = started["active_question"]["id"]

        # Bob's history must not contain Alice's session
        bob_hist = client.get("/api/v1/interviews/history", headers=bob_h)
        assert bob_hist.status_code == 200
        assert all(item["session_id"] != sid for item in bob_hist.json()["sessions"])

        # Every operation by Bob against Alice's session must fail with 403 or 404
        forbidden_calls = [
            ("GET", f"/api/v1/interviews/{sid}", None),
            ("GET", f"/api/v1/interviews/{sid}/status", None),
            ("GET", f"/api/v1/interviews/{sid}/events", None),
            ("POST", f"/api/v1/interviews/{sid}/start", None),
            ("POST", f"/api/v1/interviews/{sid}/answers", {"question_id": q_id, "transcript_or_text": "hijack"}),
            ("POST", f"/api/v1/interviews/{sid}/clarify", {"question": "hijack"}),
            ("POST", f"/api/v1/interviews/{sid}/hint", None),
            ("POST", f"/api/v1/interviews/{sid}/pause", None),
            ("POST", f"/api/v1/interviews/{sid}/resume", None),
            ("POST", f"/api/v1/interviews/{sid}/code-runs", {"problem_id": "dsa_pair_sum_lookup", "language": "python", "source_code": "pass"}),
            ("POST", f"/api/v1/interviews/{sid}/submissions", {"problem_id": "dsa_pair_sum_lookup", "language": "python", "source_code": "pass"}),
            ("POST", f"/api/v1/interviews/{sid}/end", None),
            ("GET", f"/api/v1/interviews/{sid}/report", None),
            ("POST", f"/api/v1/interviews/{sid}/turns/{turn_id}/replay", {"transcript_or_text": "hijack"}),
            ("DELETE", f"/api/v1/interviews/{sid}", None),
        ]
        for method, path, payload in forbidden_calls:
            resp = client.request(method, path, headers=bob_h, json=payload)
            assert resp.status_code in (403, 404), f"Expected 403/404 for Bob on {method} {path}, got {resp.status_code}"

        # Alice's session must still be intact
        alice_check = client.get(f"/api/v1/interviews/{sid}/status", headers=alice_h)
        assert alice_check.status_code == 200
        assert alice_check.json()["state"] == InterviewState.INTRODUCTION.value

    def test_delete_session_cascades_and_removes_from_history(self, client: TestClient, users):
        alice = users["alice"]
        headers = _auth_headers(alice["token"])

        created = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={"interview_mode": "technical_screening", "duration_minutes": 30},
        ).json()
        sid = created["session_id"]
        started = client.post(f"/api/v1/interviews/{sid}/start", headers=headers).json()
        q_id = started["active_question"]["id"]

        client.post(
            f"/api/v1/interviews/{sid}/answers",
            headers=headers,
            json={"question_id": q_id, "transcript_or_text": "I design microservices with idempotent APIs and PostgreSQL transactions."},
        )
        client.post(f"/api/v1/interviews/{sid}/end", headers=headers)

        # Confirm present in /history
        hist_before = client.get("/api/v1/interviews/history", headers=headers).json()
        assert any(item["session_id"] == sid for item in hist_before["sessions"])

        # Delete session
        del_resp = client.delete(f"/api/v1/interviews/{sid}", headers=headers)
        assert del_resp.status_code == 200, del_resp.text
        assert del_resp.json()["success"] is True

        # Removed from /history, live store, and SQLite
        hist_after = client.get("/api/v1/interviews/history", headers=headers).json()
        assert all(item["session_id"] != sid for item in hist_after["sessions"])
        assert client.get(f"/api/v1/interviews/{sid}/status", headers=headers).status_code == 404
        assert interview_store.get_session(sid) is None
        assert interview_db.get_session(sid, alice["username"]) is None
        assert interview_db.list_turns(sid, alice["username"]) == []
        assert interview_db.get_report(sid, alice["username"]) is None

    def test_hint_blocks_prestart_and_paused_and_persists_across_hydration(self, client: TestClient, users):
        alice = users["alice"]
        headers = _auth_headers(alice["token"])

        created = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={"interview_mode": "dsa", "duration_minutes": 30, "difficulty": "realistic"},
        )
        assert created.status_code == 201, created.text
        sid = created.json()["session_id"]

        # 1. Pre-start state (READY) must reject /hint with 409
        pre_hint = client.post(f"/api/v1/interviews/{sid}/hint", headers=headers)
        assert pre_hint.status_code == 409

        # 2. Start session -> live turn exists; ensure /hint persists even if DB turn row was missing
        started = client.post(f"/api/v1/interviews/{sid}/start", headers=headers).json()
        turn_id = started["current_turn"]["turn_id"]
        q_id = started["active_question"]["id"]
        expected_hints = list(started["active_question"]["hints"])
        assert len(expected_hints) >= 2

        # Delete turn row directly to verify _ensure_turn_in_db runs before get_turn/update_turn
        from app.db import database as _db_mod
        conn = _db_mod.get_connection()
        with conn:
            conn.execute("DELETE FROM interview_turns WHERE id = ? AND session_id = ?", (turn_id, sid))
        assert interview_db.get_turn(turn_id, sid, alice["username"]) is None

        hint1 = client.post(f"/api/v1/interviews/{sid}/hint", headers=headers)
        assert hint1.status_code == 200, hint1.text
        h1_body = hint1.json()
        assert h1_body["hint_level"] == 1
        assert h1_body["hint_text"] == expected_hints[0]
        assert h1_body["turn"]["hints_given"] == [expected_hints[0]]

        db_turn_1 = interview_db.get_turn(turn_id, sid, alice["username"])
        assert db_turn_1 is not None
        assert db_turn_1["hints_given"] == [expected_hints[0]]

        # 3. Pause session -> /hint must be blocked (409)
        assert client.post(f"/api/v1/interviews/{sid}/pause", headers=headers).status_code == 200
        paused_hint = client.post(f"/api/v1/interviews/{sid}/hint", headers=headers)
        assert paused_hint.status_code == 409

        # Resume session
        assert client.post(f"/api/v1/interviews/{sid}/resume", headers=headers).status_code == 200

        # 4. Evict live store session to force SQLite hydration (verifying hints_json hydration!)
        interview_store.delete_session(sid)
        hint2 = client.post(f"/api/v1/interviews/{sid}/hint", headers=headers)
        assert hint2.status_code == 200, hint2.text
        h2_body = hint2.json()
        assert h2_body["hint_level"] == 2
        assert h2_body["hint_text"] == expected_hints[1]
        assert h2_body["hint_text"] != "Think about the problem's inputs, expected outputs, and any natural invariants."
        assert h2_body["turn"]["hints_given"] == [expected_hints[0], expected_hints[1]]
        assert h2_body["session"]["active_question"]["id"] == q_id

    def test_dsa_catalog_non_static_selection_exclude_ids_and_study_links(self, client: TestClient, users):
        alice = users["alice"]
        headers = _auth_headers(alice["token"])

        # 1. Create two consecutive DSA sessions with identical role & difficulty
        resp1 = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={
                "interview_mode": "dsa",
                "duration_minutes": 30,
                "difficulty": "realistic",
                "role_title": "Backend Engineer",
                "company_name": "Stripe",
            },
        )
        assert resp1.status_code == 201, resp1.text
        s1 = resp1.json()
        _assert_no_answer_keys(s1)

        s1_coding_q = next(
            sec["questions"][0]
            for sec in s1["plan"]["sections"]
            if sec["name"] == InterviewState.CODING_OR_CASE.value
        )
        cat_id_1 = s1_coding_q["catalog_problem_id"]
        assert cat_id_1 is not None

        resp2 = client.post(
            "/api/v1/interviews",
            headers=headers,
            json={
                "interview_mode": "dsa",
                "duration_minutes": 30,
                "difficulty": "realistic",
                "role_title": "Backend Engineer",
                "company_name": "Stripe",
            },
        )
        assert resp2.status_code == 201, resp2.text
        s2 = resp2.json()
        _assert_no_answer_keys(s2)

        s2_coding_q = next(
            sec["questions"][0]
            for sec in s2["plan"]["sections"]
            if sec["name"] == InterviewState.CODING_OR_CASE.value
        )
        cat_id_2 = s2_coding_q["catalog_problem_id"]
        assert cat_id_2 is not None
        assert cat_id_2 != cat_id_1

        # 2. Seed source_evidence LeetCode study links on session 1 and verify preservation across plan/session/report
        sid1 = s1["session_id"]
        interview_db.save_source_evidence(
            sid1,
            alice["username"],
            [
                {
                    "id": "evi_lc_stripe_1",
                    "source_id": "src_lc_stripe_1",
                    "provider": "leetcode_discovery",
                    "source_type": "leetcode_problem_link",
                    "url": "https://leetcode.com/problems/lru-cache/",
                    "title": "LeetCode 146. LRU Cache",
                    "company": "Stripe",
                    "role": "Backend Engineer",
                    "interview_stage": "coding",
                    "short_excerpt": "Frequently reported Stripe backend coding pattern.",
                    "confidence_score": 0.85,
                    "confidence_label": "High",
                    "usage_permission": "discovery_only",
                }
            ],
        )

        # Session & plan responses preserve company_leetcode_links
        status_s1 = client.get(f"/api/v1/interviews/{sid1}", headers=headers)
        assert status_s1.status_code == 200
        status_body = status_s1.json()
        _assert_no_answer_keys(status_body)
        assert any(
            lnk.get("url") == "https://leetcode.com/problems/lru-cache/"
            for lnk in status_body.get("company_leetcode_links", [])
        )
        assert any(
            lnk.get("url") == "https://leetcode.com/problems/lru-cache/"
            for lnk in status_body["plan"].get("company_leetcode_links", [])
        )

        # End session and verify report preserves company_leetcode_links + leetcode_practice_links
        assert client.post(f"/api/v1/interviews/{sid1}/end", headers=headers).status_code == 200
        rep_resp = client.get(f"/api/v1/interviews/{sid1}/report", headers=headers)
        assert rep_resp.status_code == 200, rep_resp.text
        rep_body = rep_resp.json()
        assert any(
            lnk.get("url") == "https://leetcode.com/problems/lru-cache/"
            for lnk in rep_body.get("company_leetcode_links", [])
        )
        assert any(
            lnk.get("url") == "https://leetcode.com/problems/lru-cache/"
            for lnk in rep_body.get("leetcode_practice_links", [])
        )
