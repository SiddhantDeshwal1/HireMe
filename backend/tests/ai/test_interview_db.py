"""
Unit tests for AI Interview Module Database Layer & Pydantic v2 Models.
========================================================================
Validates:
  1. Initialization of all 14 tables and indexes.
  2. CRUD lifecycle across sessions, plans, questions, evidence, turns, segments,
     code runs, evaluations, reports, model calls, consents, and catalog problems.
  3. Security & account isolation: strictly prevents cross-user access.
  4. Cascading session deletion and scoped deletion ('audio', 'transcript', 'all').
  5. Zero answer-key leakage (evaluator-only elements stripped when unauthorized).
  6. Strict Pydantic v2 validation (extra="forbid").
"""
from __future__ import annotations

import os
import tempfile
import uuid
import pytest
from pydantic import ValidationError

from app.db.database import create_user, get_connection
from app.db import interview_db
from app.models.interview import (
    CodeRunRequest,
    CodeRunResponse,
    ConsentUpdateRequest,
    CreateInterviewRequest,
    InterviewEvaluationResponse,
    InterviewHistoryItem,
    InterviewReportResponse,
    InterviewSessionResponse,
    InterviewTurnResponse,
    ReplayTurnRequest,
    SubmitAnswerRequest,
)


@pytest.fixture
def test_users():
    """Ensure two test user accounts exist for multi-tenant isolation testing."""
    u1 = f"user_intv_a_{uuid.uuid4().hex[:6]}"
    u2 = f"user_intv_b_{uuid.uuid4().hex[:6]}"
    create_user(username=u1, password_hash="hash1", email=f"{u1}@example.com")
    create_user(username=u2, password_hash="hash2", email=f"{u2}@example.com")
    return u1, u2


def test_table_initialization():
    """Verify that all 14 required interview tables exist in SQLite."""
    interview_db.init_interview_tables()
    conn = get_connection()
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE 'interview_%' OR name LIKE 'question_%')"
    ).fetchall()
    table_names = set(r[0] for r in rows)

    expected_tables = {
        "interview_sessions",
        "interview_plans",
        "interview_questions",
        "interview_source_evidence",
        "interview_turns",
        "interview_answer_segments",
        "interview_code_runs",
        "interview_evaluations",
        "interview_reports",
        "interview_model_calls",
        "interview_consents",
        "interview_audio_assets",
        "question_catalog",
        "question_source_links",
    }
    assert expected_tables.issubset(table_names), f"Missing tables: {expected_tables - table_names}"


def test_pydantic_strict_extra_forbid():
    """Verify strict ConfigDict(extra='forbid') on request and response schemas."""
    # Valid CreateInterviewRequest
    req = CreateInterviewRequest(
        interview_mode="dsa",
        duration_minutes=30,
        difficulty="realistic",
        input_mode="text",
        programming_language="python",
        persona="neutral",
    )
    assert req.interview_mode == "dsa"

    # Reject unexpected extra field
    with pytest.raises(ValidationError):
        CreateInterviewRequest(
            interview_mode="dsa",
            unauthorized_extra_field="malicious_payload",
        )

    # Reject extra in ConsentUpdateRequest
    with pytest.raises(ValidationError):
        ConsentUpdateRequest(
            mic_consent=True,
            extra_field="disallowed",
        )

    # Reject extra in SubmitAnswerRequest
    with pytest.raises(ValidationError):
        SubmitAnswerRequest(
            question_id="q_1",
            transcript_or_text="My answer",
            extra_field="disallowed",
        )

    # Reject extra in CodeRunRequest
    with pytest.raises(ValidationError):
        CodeRunRequest(
            problem_id="p_1",
            language="python",
            source_code="def solve(): pass",
            extra_field="disallowed",
        )


def test_session_crud_and_state_transitions(test_users):
    """Verify session creation, state updates, listing, and fetching."""
    user_a, _ = test_users

    # 1. Create session
    req = CreateInterviewRequest(
        interview_mode="full_mock",
        duration_minutes=45,
        difficulty="realistic",
        input_mode="voice",
        voice_enabled=True,
        persona="supportive",
    )
    session = interview_db.create_session(user_a, req)
    assert session is not None
    session_id = session["id"]
    assert session["username"] == user_a
    assert session["state"] == "created"
    assert session["voice_enabled"] is True
    assert session["duration_minutes"] == 45

    # Also verify default consent was created
    consent = interview_db.get_consent(session_id, user_a)
    assert consent is not None
    assert consent["mic_consent"] is True

    # 2. Get session
    fetched = interview_db.get_session(session_id, user_a)
    assert fetched is not None
    assert fetched["id"] == session_id

    # 3. Update session state
    updated = interview_db.update_session_state(
        session_id=session_id,
        username=user_a,
        state="role_technical",
        prior_state="behavioral",
        current_section="role_technical",
        current_turn_index=2,
        degraded_flags=["model_degraded"],
        token_budget_used=1500,
    )
    assert updated is not None
    assert updated["state"] == "role_technical"
    assert updated["prior_state"] == "behavioral"
    assert updated["current_section"] == "role_technical"
    assert updated["current_turn_index"] == 2
    assert "model_degraded" in updated["degraded_flags"]
    assert updated["token_budget_used"] == 1500

    # 4. List user sessions
    sessions = interview_db.list_user_sessions(user_a)
    assert any(s["id"] == session_id for s in sessions)


def test_plan_and_question_cards(test_users):
    """Verify interview plan and question cards CRUD with evaluator-only key stripping."""
    user_a, _ = test_users
    session = interview_db.create_session(user_a, CreateInterviewRequest(interview_mode="technical_screening"))
    session_id = session["id"]

    # 1. Save Plan
    plan_data = {
        "competency_matrix": [{"name": "System Architecture", "weight": 1.5, "description": "Microservices"}],
        "section_allocations": [{"section_name": "role_technical", "time_allocated_minutes": 25}],
        "plan_version": "v1.0.0",
        "prompt_version": "v1.0.0",
        "model_id": "meta/llama-3.3-70b-instruct",
    }
    plan = interview_db.save_plan(session_id, user_a, plan_data)
    assert plan is not None
    assert plan["session_id"] == session_id
    assert len(plan["competency_matrix"]) == 1
    assert plan["competency_matrix"][0]["name"] == "System Architecture"

    # 2. Save Questions
    q_data = [
        {
            "id": f"q_tech_{uuid.uuid4().hex[:6]}",
            "section_name": "role_technical",
            "order_index": 0,
            "question_type": "role_technical",
            "competencies": ["System Architecture"],
            "difficulty": "realistic",
            "prompt_text": "Explain how you handle distributed locks in Redis.",
            "allowed_clarifications": ["Assume Redis cluster with Redlock"],
            "expected_answer_elements": ["Redlock algorithm", "Clock drift risks", "Fencing tokens"],
            "common_errors": ["Ignoring clock jumps", "Single redis failure node assumption"],
            "follow_up_rules": ["If Redlock mentioned, ask about fencing tokens."],
            "maximum_follow_ups": 2,
            "time_limit_seconds": 300,
            "score_weights": {"correctness": 0.5, "tradeoffs": 0.5},
            "source_confidence": "High",
        }
    ]
    saved_qs = interview_db.save_questions(session_id, user_a, q_data)
    assert len(saved_qs) == 1

    # 3. Verify zero answer-key leakage when include_evaluator_only=False
    public_qs = interview_db.get_questions(session_id, user_a, include_evaluator_only=False)
    assert len(public_qs) == 1
    assert public_qs[0]["expected_answer_elements"] == []
    assert public_qs[0]["common_errors"] == []

    active_public_q = interview_db.get_active_question(session_id, user_a, order_index=0, include_evaluator_only=False)
    assert active_public_q is not None
    assert active_public_q["expected_answer_elements"] == []
    assert active_public_q["common_errors"] == []

    # 4. Verify evaluator view includes answer elements
    evaluator_qs = interview_db.get_questions(session_id, user_a, include_evaluator_only=True)
    assert len(evaluator_qs[0]["expected_answer_elements"]) == 3
    assert "Fencing tokens" in evaluator_qs[0]["expected_answer_elements"]


def test_turns_and_segments_crud(test_users):
    """Verify turn recording, updating, listing, and answer segment recording."""
    user_a, _ = test_users
    session = interview_db.create_session(user_a, CreateInterviewRequest(interview_mode="behavioral"))
    session_id = session["id"]

    # 1. Record turn
    turn_data = {
        "question_id": "q_behav_1",
        "turn_index": 0,
        "section_name": "behavioral",
        "spoken_text": "Tell me about a time you resolved a technical disagreement.",
        "displayed_text": "Tell me about a time you resolved a technical disagreement.",
        "question_type": "behavioral",
        "time_limit_seconds": 180,
    }
    turn = interview_db.record_turn(session_id, user_a, turn_data)
    assert turn is not None
    turn_id = turn["id"]

    # 2. Record answer segment
    interview_db.record_answer_segment(
        session_id=session_id,
        turn_id=turn_id,
        username=user_a,
        segment_data={
            "segment_index": 0,
            "speaker": "candidate",
            "raw_text": "In my previous company, my team debated between REST and gRPC.",
            "confidence": 0.95,
            "start_ms": 0,
            "end_ms": 3200,
            "is_final": True,
        },
    )
    segments = interview_db.list_answer_segments(turn_id, session_id, user_a)
    assert len(segments) == 1
    assert segments[0]["confidence"] == 0.95

    # 3. Update turn with final transcript
    updated_turn = interview_db.update_turn(
        turn_id=turn_id,
        session_id=session_id,
        username=user_a,
        update_data={
            "candidate_transcript": "In my previous company, my team debated between REST and gRPC.",
            "transcript_confidence": 0.95,
            "evaluation_status": "evaluated",
            "hints_given": ["Focus on the resolution process."],
        },
    )
    assert updated_turn is not None
    assert updated_turn["evaluation_status"] == "evaluated"
    assert updated_turn["candidate_transcript"] is not None
    assert len(updated_turn["hints_given"]) == 1

    # 4. List turns and validate InterviewTurnResponse
    all_turns = interview_db.list_turns(session_id, user_a)
    assert len(all_turns) == 1
    assert all_turns[0]["id"] == turn_id

    turn_resp = InterviewTurnResponse.model_validate(updated_turn)
    assert turn_resp.id == turn_id
    assert turn_resp.evaluation_status == "evaluated"


def test_code_runs_evaluations_reports_telemetry(test_users):
    """Verify code runs, rubric evaluations, coaching reports, and model call logging."""
    user_a, _ = test_users
    session = interview_db.create_session(user_a, CreateInterviewRequest(interview_mode="dsa"))
    session_id = session["id"]

    # 1. Code run
    run = interview_db.save_code_run(
        session_id=session_id,
        username=user_a,
        code_run_data={
            "problem_id": "two_sum",
            "language": "python",
            "source_code": "def two_sum(nums, target): return []",
            "is_submission": False,
            "compile_ok": True,
            "visible_passed": 2,
            "visible_total": 2,
            "hidden_passed": 0,
            "hidden_total": 0,
            "runtime_ms": 42,
            "memory_kb": 12800,
            "stated_time_complexity": "O(N)",
            "stated_space_complexity": "O(N)",
        },
    )
    assert run["problem_id"] == "two_sum"
    runs = interview_db.get_code_runs(session_id, user_a)
    assert len(runs) == 1
    assert runs[0]["visible_passed"] == 2

    # 2. Evaluation
    eval_item = interview_db.save_evaluation(
        session_id=session_id,
        username=user_a,
        eval_data={
            "turn_id": "turn_dsa_1",
            "question_id": "q_dsa_1",
            "rubric_scores": [
                {"dimension": "algorithmic_correctness", "score": 3.5, "weight": 0.3},
                {"dimension": "code_quality", "score": 3.0, "weight": 0.2},
            ],
            "weighted_score": 3.3,
            "strengths": ["Clean dictionary lookup approach"],
            "gaps": ["Did not discuss negative integer edge cases"],
            "evaluation_confidence": "high",
        },
    )
    assert eval_item["weighted_score"] == 3.3
    evals = interview_db.get_evaluations(session_id, user_a)
    assert len(evals) == 1

    # 3. Report
    report = interview_db.save_report(
        session_id=session_id,
        username=user_a,
        report_data={
            "readiness_band": "Interview-capable",
            "overall_score": 3.3,
            "section_scores": {"dsa": 3.3},
            "strongest_evidence": ["Implemented optimal linear time hashmap solution"],
            "biggest_gaps": ["Verify edge cases aloud before coding"],
            "seven_day_plan": [{"day": 1, "focus": "Two pointers review"}],
            "leetcode_practice_links": [{"title": "Two Sum", "url": "https://leetcode.com/problems/two-sum"}],
        },
    )
    assert report["readiness_band"] == "Interview-capable"
    fetched_rep = interview_db.get_report(session_id, user_a)
    assert fetched_rep is not None
    assert fetched_rep["overall_score"] == 3.3

    # 4. Model call telemetry
    log_entry = interview_db.log_model_call(
        session_id=session_id,
        username=user_a,
        call_data={
            "task_name": "evaluate_candidate_answer",
            "idempotency_key": "idemp_test_123",
            "model_id": "meta/llama-3.3-70b-instruct",
            "prompt_version": "v1.0.0",
            "prompt_tokens": 1200,
            "completion_tokens": 350,
            "latency_ms": 840,
            "status": "success",
        },
    )
    assert log_entry["task_name"] == "evaluate_candidate_answer"
    assert log_entry["prompt_tokens"] == 1200

    # 5. Validate response models with Pydantic v2
    sess = interview_db.get_session(session_id, user_a)
    sess_resp = InterviewSessionResponse.model_validate(sess)
    assert sess_resp.id == session_id

    code_resp = CodeRunResponse.model_validate(run)
    assert code_resp.problem_id == "two_sum"

    eval_resp = InterviewEvaluationResponse.model_validate(eval_item)
    assert eval_resp.weighted_score == 3.3

    rep_resp = InterviewReportResponse.model_validate(report)
    assert rep_resp.readiness_band == "Interview-capable"

    history_items = interview_db.list_user_sessions(user_a)
    hist_resp = InterviewHistoryItem.model_validate(history_items[0])
    assert hist_resp.id == session_id


def test_question_catalog_and_source_links():
    """Verify curated question catalog upsert, get, filter, and practice link linkage."""
    prob_id = f"prob_{uuid.uuid4().hex[:8]}"

    # Upsert problem
    prob = interview_db.upsert_catalog_problem({
        "problem_id": prob_id,
        "owned_prompt": "Find the maximum subarray sum in an array of integers.",
        "title": "Maximum Subarray Sum",
        "topic": "Dynamic Programming",
        "subtopics": ["Kadane's Algorithm", "Arrays"],
        "difficulty": "medium",
        "expected_time_minutes": 25,
        "constraints": ["1 <= nums.length <= 10^5", "-10^4 <= nums[i] <= 10^4"],
        "examples": [{"input": "[-2,1,-3,4,-1,2,1,-5,4]", "output": "6"}],
        "complexity_targets": {"time": "O(N)", "space": "O(1)"},
        "hidden_tests": [{"input": "[1]", "output": "1"}],
        "starter_code": {"python": "def max_sub_array(nums: list[int]) -> int:\n    pass"},
        "is_verified": True,
    })
    assert prob["problem_id"] == prob_id
    assert prob["topic"] == "Dynamic Programming"

    # Add canonical LeetCode link
    link = interview_db.upsert_question_source_link({
        "problem_id": prob_id,
        "destination_name": "LeetCode",
        "canonical_url": "https://leetcode.com/problems/maximum-subarray/",
        "difficulty": "Medium",
        "attribution_label": "LeetCode 53. Maximum Subarray",
        "curator_approved": True,
    })
    assert link["canonical_url"] == "https://leetcode.com/problems/maximum-subarray/"

    # Get problem with attached links
    fetched = interview_db.get_catalog_problem(prob_id, include_hidden_tests=True)
    assert fetched is not None
    assert len(fetched["source_links"]) == 1
    assert fetched["source_links"][0]["destination_name"] == "LeetCode"
    assert len(fetched["hidden_tests"]) == 1

    # Filter problems
    dp_probs = interview_db.list_catalog_problems(topic="Dynamic Programming")
    assert any(p["problem_id"] == prob_id for p in dp_probs)


def test_multi_user_account_isolation(test_users):
    """Verify that User A cannot read, update, or delete User B's interview resources."""
    user_a, user_b = test_users

    # User B creates session and plan
    sess_b = interview_db.create_session(user_b, CreateInterviewRequest(interview_mode="full_mock"))
    session_id_b = sess_b["id"]

    plan_b = interview_db.save_plan(session_id_b, user_b, {"plan_version": "v1.0.0"})
    turn_b = interview_db.record_turn(session_id_b, user_b, {"spoken_text": "User B Turn"})
    turn_id_b = turn_b["id"]

    # 1. User A tries to GET User B's session -> None
    assert interview_db.get_session(session_id_b, user_a) is None

    # 2. User A tries to UPDATE User B's session -> None
    assert interview_db.update_session_state(session_id_b, user_a, state="completed") is None
    # Verify B's state was not touched
    b_session_intact = interview_db.get_session(session_id_b, user_b)
    assert b_session_intact["state"] == "created"

    # 3. User A tries to GET User B's plan -> None
    assert interview_db.get_plan(session_id_b, user_a) is None

    # 4. User A tries to GET or UPDATE User B's turn -> None
    assert interview_db.get_turn(turn_id_b, session_id_b, user_a) is None
    assert interview_db.update_turn(turn_id_b, session_id_b, user_a, {"candidate_transcript": "hacked"}) is None

    # 5. User A tries to DELETE User B's session -> False
    assert interview_db.delete_session(session_id_b, user_a) is False
    assert interview_db.get_session(session_id_b, user_b) is not None

    # 6. User A listing sessions does not show User B's session
    sessions_a = interview_db.list_user_sessions(user_a)
    assert not any(s["id"] == session_id_b for s in sessions_a)


def test_scoped_deletion_audio_and_transcripts(test_users):
    """Verify scoped deletion: audio scope and transcript scope."""
    user_a, _ = test_users
    sess = interview_db.create_session(user_a, CreateInterviewRequest(interview_mode="behavioral"))
    session_id = sess["id"]

    turn = interview_db.record_turn(
        session_id,
        user_a,
        {
            "spoken_text": "Explain a challenge.",
            "candidate_transcript": "Sensitive private candidate words here.",
            "transcription_flagged_by_user": True,
        },
    )
    turn_id = turn["id"]

    # Create dummy encrypted audio file on disk
    with tempfile.NamedTemporaryFile(delete=False, suffix=".enc") as tmp:
        tmp.write(b"mock_encrypted_audio_bytes")
        temp_audio_path = tmp.name

    interview_db.save_audio_asset(
        session_id=session_id,
        username=user_a,
        asset_data={
            "turn_id": turn_id,
            "encrypted_blob_path": temp_audio_path,
            "mime_type": "audio/webm",
            "duration_ms": 4000,
        },
    )

    # 1. Delete scope="audio"
    assert os.path.exists(temp_audio_path)
    del_audio_res = interview_db.delete_session(session_id, user_a, scope="audio")
    assert del_audio_res is True
    assert not os.path.exists(temp_audio_path)
    assert len(interview_db.get_audio_assets(session_id, user_a)) == 0
    # Session and turn still exist
    assert interview_db.get_session(session_id, user_a) is not None
    assert interview_db.get_turn(turn_id, session_id, user_a)["candidate_transcript"] is not None

    # 2. Delete scope="transcript"
    del_tx_res = interview_db.delete_session(session_id, user_a, scope="transcript")
    assert del_tx_res is True
    turn_after_tx_del = interview_db.get_turn(turn_id, session_id, user_a)
    assert turn_after_tx_del["candidate_transcript"] is None
    assert turn_after_tx_del["transcription_flagged_by_user"] is False
    # Session still exists
    assert interview_db.get_session(session_id, user_a) is not None


def test_cascading_full_session_deletion(test_users):
    """Verify that deleting a session cascades to all child tables and cleans files."""
    user_a, _ = test_users
    sess = interview_db.create_session(user_a, CreateInterviewRequest(interview_mode="full_mock"))
    session_id = sess["id"]

    # Add children across tables
    interview_db.save_plan(session_id, user_a, {"plan_version": "v1.0.0"})
    interview_db.save_questions(session_id, user_a, [{"order_index": 0, "prompt_text": "Sample Q"}])
    turn = interview_db.record_turn(session_id, user_a, {"spoken_text": "Turn spoken"})
    turn_id = turn["id"]
    interview_db.record_answer_segment(session_id, turn_id, user_a, {"segment_index": 0, "raw_text": "Seg"})
    interview_db.save_code_run(session_id, user_a, {"problem_id": "p_1", "source_code": "x = 1"})
    interview_db.save_evaluation(session_id, user_a, {"turn_id": turn_id, "question_id": "q_1", "weighted_score": 3.0})
    interview_db.save_report(session_id, user_a, {"readiness_band": "Interview-capable"})
    interview_db.log_model_call(session_id, user_a, {"task_name": "test", "idempotency_key": "id_1"})

    with tempfile.NamedTemporaryFile(delete=False, suffix=".enc") as tmp:
        tmp.write(b"blob")
        audio_path = tmp.name

    interview_db.save_audio_asset(session_id, user_a, {"encrypted_blob_path": audio_path})

    # Full deletion
    assert os.path.exists(audio_path)
    deleted = interview_db.delete_session(session_id, user_a, scope="all")
    assert deleted is True

    # Audio file cleaned up
    assert not os.path.exists(audio_path)

    # All tables verified empty for this session
    assert interview_db.get_session(session_id, user_a) is None
    assert interview_db.get_plan(session_id, user_a) is None
    assert len(interview_db.get_questions(session_id, user_a)) == 0
    assert len(interview_db.list_turns(session_id, user_a)) == 0
    assert len(interview_db.get_code_runs(session_id, user_a)) == 0
    assert len(interview_db.get_evaluations(session_id, user_a)) == 0
    assert interview_db.get_report(session_id, user_a) is None
    assert len(interview_db.get_audio_assets(session_id, user_a)) == 0
    assert interview_db.get_consent(session_id, user_a) is None


def test_hints_json_persistence_migration_and_attempted_catalog_ids(test_users):
    """Verify hints_json round-trip, legacy table ALTER TABLE migration, and attempted catalog IDs."""
    import sqlite3

    user_a, _ = test_users
    sess = interview_db.create_session(user_a, CreateInterviewRequest(interview_mode="dsa"))
    sid = sess["id"]

    q_id = f"q_hint_{uuid.uuid4().hex[:6]}"
    expected_hints = [
        "Use a hash map for O(1) complement lookup.",
        "Store value -> index as you iterate once.",
        "Watch out for duplicate values like [3, 3] summing to 6.",
    ]
    interview_db.save_questions(
        sid,
        user_a,
        [
            {
                "id": q_id,
                "section_name": "coding_or_case",
                "order_index": 0,
                "prompt_text": "Find two indices adding to target.",
                "catalog_problem_id": "dsa_pair_sum_lookup",
                "hints": expected_hints,
            }
        ],
    )

    fetched_list = interview_db.get_questions(sid, user_a, include_evaluator_only=False)
    assert len(fetched_list) == 1
    assert fetched_list[0]["hints"] == expected_hints

    fetched_single = interview_db.get_question(q_id, sid, user_a, include_evaluator_only=False)
    assert fetched_single is not None
    assert fetched_single["hints"] == expected_hints

    attempted = interview_db.get_user_attempted_catalog_ids(user_a)
    assert "dsa_pair_sum_lookup" in attempted

    # Verify legacy SQLite table without hints_json upgrades seamlessly via init_interview_tables
    legacy_conn = sqlite3.connect(":memory:")
    legacy_conn.row_factory = sqlite3.Row
    legacy_conn.execute(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            username TEXT UNIQUE NOT NULL
        );
        """
    )
    legacy_conn.execute("INSERT INTO users (id, username) VALUES ('u1', 'legacy_user')")
    legacy_conn.execute(
        """
        CREATE TABLE interview_sessions (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
            interview_mode TEXT NOT NULL,
            duration_minutes INTEGER NOT NULL,
            difficulty TEXT NOT NULL,
            input_mode TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'created',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    legacy_conn.execute(
        """
        CREATE TABLE interview_questions (
            id TEXT PRIMARY KEY,
            session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
            username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
            plan_id TEXT,
            section_name TEXT NOT NULL,
            order_index INTEGER NOT NULL,
            question_type TEXT NOT NULL,
            competencies_json TEXT NOT NULL DEFAULT '[]',
            difficulty TEXT NOT NULL,
            prompt_text TEXT NOT NULL,
            allowed_clarifications_json TEXT NOT NULL DEFAULT '[]',
            expected_answer_elements_json TEXT NOT NULL DEFAULT '[]',
            common_errors_json TEXT NOT NULL DEFAULT '[]',
            follow_up_rules_json TEXT NOT NULL DEFAULT '[]',
            maximum_follow_ups INTEGER NOT NULL DEFAULT 2,
            time_limit_seconds INTEGER NOT NULL DEFAULT 300,
            score_weights_json TEXT NOT NULL DEFAULT '{}',
            weights_locked_at TEXT,
            source_ids_json TEXT NOT NULL DEFAULT '[]',
            source_confidence TEXT NOT NULL DEFAULT 'Generated',
            catalog_problem_id TEXT,
            answer_key_visibility TEXT NOT NULL DEFAULT 'hidden'
        );
        """
    )
    interview_db.init_interview_tables(legacy_conn)
    cols = {r["name"] for r in legacy_conn.execute("PRAGMA table_info(interview_questions)").fetchall()}
    assert "hints_json" in cols
    legacy_conn.close()
