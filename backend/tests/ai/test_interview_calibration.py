"""
Unit & Integration Tests for Phase 7: Calibration, Replay & Longitudinal Analytics
==================================================================================
Validates:
  1. `init_calibration_tables()` migration & idempotency (`interview_human_reviews` schema).
  2. `record_human_review()` against stored AI evaluations (`interview_evaluations`).
  3. `get_calibration_dashboard()` exact MAE, within-0.5 rate, Pearson r, band agreement,
     question_type & version drift breakdowns, and <20 sample / MAE>0.5 alerts.
  4. `get_candidate_skill_analytics(username)` account-scoped timeline, recurring weak vs.
     strong skill dimensions with trajectory delta, personalized 7-day priorities, and
     replay summary.
  5. `get_aggregate_outcome_benchmark()` privacy-safe opt-out exclusion & >=20 cohort
     threshold with `INSUFFICIENT_SAMPLE_DISCLAIMER`.
  6. `build_attempt_comparison(session_id, username)` turn & dimension-level replay deltas.
"""
from __future__ import annotations

import json
import math
import uuid
import pytest

from app.db.database import create_user, get_connection
from app.db import interview_db
from app.services.applications import SAMPLE_SIZE_THRESHOLD
from app.ai.interview import calibration as cal
from app.ai.interview.calibration import INSUFFICIENT_SAMPLE_DISCLAIMER


def _new_user(prefix: str = "cal_user") -> str:
    uname = f"{prefix}_{uuid.uuid4().hex[:8]}"
    create_user(username=uname, password_hash="hash_pw", email=f"{uname}@example.com")
    return uname


def _create_job(job_id: str, title: str, company: str) -> None:
    db = get_connection()
    with db:
        db.execute(
            """
            INSERT OR REPLACE INTO jobs (
                id, title, company_name, company_domain, posted_at,
                updated_at, apply_url, created_at, expires_at, dedup_key
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                title,
                company,
                f"{company.lower().replace(' ', '')}.com",
                "2026-01-01T00:00:00Z",
                "2026-01-01T00:00:00Z",
                "https://example.com/apply",
                "2026-01-01T00:00:00Z",
                "2026-12-31T00:00:00Z",
                f"dedup_{job_id}",
            ),
        )


def _seed_session_turn_eval(
    username: str,
    *,
    session_id: str | None = None,
    job_id: str | None = None,
    interview_mode: str = "dsa",
    state: str = "completed",
    question_type: str = "dsa",
    turn_id: str | None = None,
    question_id: str | None = None,
    rubric_scores: list[dict] | None = None,
    weighted_score: float = 2.5,
    rubric_version: str = "v1.0.0",
    prompt_version: str = "v1.0.0",
    evaluator_version: str = "v1.0.0",
    created_at: str = "2026-02-01T10:00:00Z",
    eval_created_at: str | None = None,
    save_report: bool = False,
    report_score: float | None = None,
) -> tuple[str, str, str]:
    sid = session_id or f"sess_{uuid.uuid4().hex[:10]}"
    qid = question_id or f"q_{uuid.uuid4().hex[:8]}"
    tid = turn_id or f"turn_{uuid.uuid4().hex[:8]}"

    existing = interview_db.get_session(sid, username)
    if existing is None:
        interview_db.create_session(
            username,
            {
                "id": sid,
                "job_id": job_id,
                "interview_mode": interview_mode,
                "duration_minutes": 30,
                "difficulty": "realistic",
                "input_mode": "text",
            },
        )
        db = get_connection()
        with db:
            db.execute(
                "UPDATE interview_sessions SET state = ?, created_at = ? WHERE id = ? AND username = ?",
                (state, created_at, sid, username),
            )

        interview_db.save_questions(
            sid,
            username,
            [
                {
                    "id": qid,
                    "section_name": question_type,
                    "order_index": 0,
                    "question_type": question_type,
                    "prompt_text": f"Sample {question_type} prompt",
                }
            ],
        )

    if interview_db.get_turn(tid, sid, username) is None:
        interview_db.record_turn(
            sid,
            username,
            {
                "id": tid,
                "question_id": qid,
                "turn_index": 0,
                "section_name": question_type,
                "spoken_text": f"Sample {question_type} prompt",
                "question_type": question_type,
                "candidate_transcript": "Candidate answer",
                "evaluation_status": "evaluated",
            },
        )

    default_rubric = rubric_scores or [
        {"dimension": "algorithmic_correctness", "score": weighted_score, "weight": 0.5},
        {"dimension": "complexity_analysis", "score": weighted_score, "weight": 0.5},
    ]
    interview_db.save_evaluation(
        sid,
        username,
        {
            "turn_id": tid,
            "question_id": qid,
            "rubric_scores": default_rubric,
            "weighted_score": weighted_score,
            "rubric_version": rubric_version,
            "prompt_version": prompt_version,
            "evaluator_version": evaluator_version,
            "created_at": eval_created_at or created_at,
        },
    )

    if save_report:
        r_score = report_score if report_score is not None else weighted_score
        from app.ai.interview.evaluator import get_readiness_band

        interview_db.save_report(
            sid,
            username,
            {
                "overall_score": r_score,
                "readiness_band": get_readiness_band(r_score),
                "rubric_version": rubric_version,
                "prompt_version": prompt_version,
                "evaluator_version": evaluator_version,
            },
        )

    return sid, tid, qid


# ── 1. Migration & Table Schema ───────────────────────────────────────────────

def test_init_calibration_tables_schema_and_idempotency():
    cal.init_calibration_tables()
    cal.init_calibration_tables()  # Safe to call repeatedly

    db = get_connection()
    cols = {
        r["name"]
        for r in db.execute("PRAGMA table_info(interview_human_reviews)").fetchall()
    }
    expected_cols = {
        "id",
        "session_id",
        "turn_id",
        "question_id",
        "reviewer_username",
        "rubric_version",
        "prompt_version",
        "evaluator_version",
        "human_dimension_scores_json",
        "human_weighted_score",
        "ai_weighted_score",
        "abs_delta",
        "agreement_within_half",
        "notes",
        "reviewed_at",
    }
    assert expected_cols.issubset(cols)


# ── 2. Human Review Recording & Exact Calibration Math ────────────────────────

def test_record_human_review_and_validation():
    cand = _new_user("cand")
    reviewer = _new_user("reviewer")

    sid, tid, qid = _seed_session_turn_eval(
        cand,
        question_type="dsa",
        rubric_scores=[
            {"dimension": "algorithmic_correctness", "score": 3.0, "weight": 0.6},
            {"dimension": "complexity_analysis", "score": 1.0, "weight": 0.4},
        ],
        weighted_score=2.2,
        rubric_version="v1.1.0",
        prompt_version="p2.0.0",
        evaluator_version="e1.2.0",
    )

    # Human score derived via stored dimension weights: 0.6 * 3.0 + 0.4 * 2.0 = 2.6
    review = cal.record_human_review(
        session_id=sid,
        turn_id=tid,
        reviewer_username=reviewer,
        human_dimension_scores={
            "algorithmic_correctness": 3.0,
            "complexity_analysis": 2.0,
        },
        notes="Missed space complexity proof.",
    )
    assert review["question_id"] == qid
    assert review["rubric_version"] == "v1.1.0"
    assert review["prompt_version"] == "p2.0.0"
    assert review["evaluator_version"] == "e1.2.0"
    assert review["human_weighted_score"] == pytest.approx(2.6, abs=1e-4)
    assert review["ai_weighted_score"] == pytest.approx(2.2, abs=1e-4)
    assert review["abs_delta"] == pytest.approx(0.4, abs=1e-4)
    assert review["agreement_within_half"] is True

    # Score out of bounds raises ValueError
    with pytest.raises(ValueError):
        cal.record_human_review(
            session_id=sid,
            turn_id=tid,
            reviewer_username=reviewer,
            human_weighted_score=4.5,
        )

    # Non-existent AI evaluation raises ValueError
    with pytest.raises(ValueError):
        cal.record_human_review(
            session_id="missing_sess",
            turn_id="missing_turn",
            reviewer_username=reviewer,
            human_weighted_score=2.0,
        )


def test_calibration_dashboard_exact_math_and_version_drift():
    db = get_connection()
    with db:
        db.execute("DELETE FROM interview_human_reviews")

    cand = _new_user("cal_math_cand")
    rev = _new_user("cal_math_rev")

    # 4 base cases with known exact numbers:
    # Pair 1: ai=1.0, human=1.0 -> delta=0.0, within_0.5=True, band match ("Needs foundations")
    # Pair 2: ai=2.0, human=2.5 -> delta=0.5, within_0.5=True, band mismatch ("Developing" vs "Interview-capable")
    # Pair 3: ai=3.0, human=2.2 -> delta=0.8, within_0.5=False, band mismatch ("Interview-capable" vs "Developing")
    # Pair 4: ai=4.0, human=3.8 -> delta=0.2, within_0.5=True, band match ("Strong for expected level")
    cases = [
        ("dsa", "v1.0.0", "p1", "e1", 1.0, 1.0),
        ("dsa", "v1.0.0", "p1", "e1", 2.0, 2.5),
        ("behavioral", "v2.0.0", "p2", "e2", 3.0, 2.2),
        ("behavioral", "v2.0.0", "p2", "e2", 4.0, 3.8),
    ]
    for idx, (qtype, rver, pver, ever, ai_s, hum_s) in enumerate(cases):
        sid, tid, _ = _seed_session_turn_eval(
            cand,
            session_id=f"sess_cal_{idx}_{uuid.uuid4().hex[:6]}",
            question_type=qtype,
            weighted_score=ai_s,
            rubric_version=rver,
            prompt_version=pver,
            evaluator_version=ever,
        )
        cal.record_human_review(
            session_id=sid,
            turn_id=tid,
            reviewer_username=rev,
            human_weighted_score=hum_s,
        )

    # Below 20 reviews: all aggregate metrics and subgroup MAE/drift alerts must be suppressed
    dash_small = cal.get_calibration_dashboard()
    assert dash_small["review_count"] == 4
    assert dash_small["sample_size_sufficient"] is False
    assert dash_small["calibration_status"] == "insufficient_sample"
    assert dash_small["mean_absolute_error"] is None
    assert dash_small["exact_within_0_5_rate"] is None
    assert dash_small["within_half_point_rate"] is None
    assert dash_small["pearson_correlation"] is None
    assert dash_small["band_agreement_rate"] is None
    assert dash_small["disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER
    assert "fewer than 20 interview sessions/reviews" in dash_small["disclaimer"]
    assert {a["code"] for a in dash_small["alerts"]} == {"insufficient_calibration_sample"}
    for breakdown in (
        dash_small["by_question_type"],
        dash_small["by_rubric_version"],
        dash_small["by_prompt_version"],
        dash_small["by_evaluator_version"],
        dash_small["by_version_pair"],
    ):
        for stats in breakdown.values():
            assert stats["sample_size_sufficient"] is False
            assert stats["calibration_status"] == "insufficient_sample"
            assert stats["mean_absolute_error"] is None
            assert stats["exact_within_0_5_rate"] is None
            assert stats["within_half_point_rate"] is None
            assert stats["pearson_correlation"] is None
            assert stats["band_agreement_rate"] is None

    # Repeat the 4 cases 4 more times -> 20 total reviews (10 dsa, 10 behavioral).
    # Overall metrics match the exact math, while <20 subgroups remain suppressed.
    for rep in range(4):
        for idx, (qtype, rver, pver, ever, ai_s, hum_s) in enumerate(cases):
            sid, tid, _ = _seed_session_turn_eval(
                cand,
                session_id=f"sess_cal_r{rep}_{idx}_{uuid.uuid4().hex[:6]}",
                question_type=qtype,
                weighted_score=ai_s,
                rubric_version=rver,
                prompt_version=pver,
                evaluator_version=ever,
            )
            cal.record_human_review(
                session_id=sid,
                turn_id=tid,
                reviewer_username=rev,
                human_weighted_score=hum_s,
            )

    dash = cal.get_calibration_dashboard()
    assert dash["review_count"] == 20
    assert dash["sample_size_sufficient"] is True
    assert dash["calibration_status"] == "calibrated"
    assert dash["disclaimer"] is None
    # MAE = (0.0 + 0.5 + 0.8 + 0.2) / 4 = 1.5 / 4 = 0.375
    assert dash["mean_absolute_error"] == pytest.approx(0.375, abs=1e-4)
    # Within 0.5: 3 out of 4 = 0.75 (0.5 exact counts as within 0.5)
    assert dash["exact_within_0_5_rate"] == pytest.approx(0.75, abs=1e-4)
    assert dash["within_half_point_rate"] == pytest.approx(0.75, abs=1e-4)
    # Band agreement: 2 out of 4 = 0.5
    assert dash["band_agreement_rate"] == pytest.approx(0.5, abs=1e-4)

    # Exact Pearson r between xs=[1.0, 2.5, 2.2, 3.8], ys=[1.0, 2.0, 3.0, 4.0]
    xs = [1.0, 2.5, 2.2, 3.8]
    ys = [1.0, 2.0, 3.0, 4.0]
    mx, my = sum(xs) / 4, sum(ys) / 4
    expected_r = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(
        sum((x - mx) ** 2 for x in xs) * sum((y - my) ** 2 for y in ys)
    )
    assert dash["pearson_correlation"] == pytest.approx(expected_r, abs=1e-4)

    # Subgroups with 10 reviews (< 20) remain suppressed
    assert dash["by_question_type"]["dsa"]["review_count"] == 10
    assert dash["by_question_type"]["dsa"]["mean_absolute_error"] is None
    assert dash["by_question_type"]["behavioral"]["review_count"] == 10
    assert dash["by_question_type"]["behavioral"]["mean_absolute_error"] is None

    # Add 10 more dsa reviews (5 pairs of (1.0, 1.0) and (2.0, 2.5)) -> dsa hits 20!
    for rep in range(5):
        for ai_s, hum_s in ((1.0, 1.0), (2.0, 2.5)):
            sid, tid, _ = _seed_session_turn_eval(
                cand,
                session_id=f"sess_dsa_extra_{rep}_{uuid.uuid4().hex[:6]}",
                question_type="dsa",
                weighted_score=ai_s,
                rubric_version="v1.0.0",
                prompt_version="p1",
                evaluator_version="e1",
            )
            cal.record_human_review(
                session_id=sid,
                turn_id=tid,
                reviewer_username=rev,
                human_weighted_score=hum_s,
            )

    dash_30 = cal.get_calibration_dashboard()
    assert dash_30["by_question_type"]["dsa"]["review_count"] == 20
    assert dash_30["by_question_type"]["dsa"]["sample_size_sufficient"] is True
    assert dash_30["by_question_type"]["dsa"]["mean_absolute_error"] == pytest.approx(0.25, abs=1e-4)
    assert dash_30["by_question_type"]["behavioral"]["review_count"] == 10
    assert dash_30["by_question_type"]["behavioral"]["sample_size_sufficient"] is False
    assert dash_30["by_question_type"]["behavioral"]["mean_absolute_error"] is None
    assert dash_30["by_rubric_version"]["v1.0.0"]["mean_absolute_error"] == pytest.approx(0.25, abs=1e-4)
    assert dash_30["by_rubric_version"]["v2.0.0"]["mean_absolute_error"] is None
    assert dash_30["by_evaluator_version"]["e1"]["mean_absolute_error"] == pytest.approx(0.25, abs=1e-4)
    assert dash_30["by_evaluator_version"]["e2"]["mean_absolute_error"] is None
    assert "v2.0.0|p2|e2" in dash_30["by_version_pair"]
    assert dash_30["by_version_pair"]["v2.0.0|p2|e2"]["mean_absolute_error"] is None

    # Filtered dashboard check
    dsa_only = cal.get_calibration_dashboard(question_type="dsa")
    assert dsa_only["review_count"] == 20
    assert dsa_only["sample_size_sufficient"] is True
    assert dsa_only["mean_absolute_error"] == pytest.approx(0.25, abs=1e-4)

    beh_only = cal.get_calibration_dashboard(question_type="behavioral")
    assert beh_only["review_count"] == 10
    assert beh_only["sample_size_sufficient"] is False
    assert beh_only["mean_absolute_error"] is None


def test_calibration_alerts_on_mae_above_half_and_clears_when_calibrated():
    db = get_connection()
    with db:
        db.execute("DELETE FROM interview_human_reviews")

    cand = _new_user("drift_cand")
    rev = _new_user("drift_rev")

    # Before reaching 20 total reviews, even large errors (delta = 1.5) must suppress MAE & drift alerts
    for k in range(3):
        sid, tid, _ = _seed_session_turn_eval(
            cand,
            session_id=f"sess_below20_drift_{k}_{uuid.uuid4().hex[:6]}",
            question_type="dsa",
            weighted_score=3.5,
            rubric_version="v1.0.0",
            prompt_version="p_below20",
            evaluator_version="e_below20",
        )
        cal.record_human_review(
            session_id=sid,
            turn_id=tid,
            reviewer_username=rev,
            human_weighted_score=2.0,
        )
    below_20_dash = cal.get_calibration_dashboard()
    assert below_20_dash["review_count"] == 3
    assert below_20_dash["sample_size_sufficient"] is False
    assert below_20_dash["calibration_status"] == "insufficient_sample"
    assert below_20_dash["mean_absolute_error"] is None
    assert below_20_dash["disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER
    assert {a["code"] for a in below_20_dash["alerts"]} == {"insufficient_calibration_sample"}

    with db:
        db.execute("DELETE FROM interview_human_reviews")

    # Seed 20 calibrated reviews with small delta (0.2) -> no alerts
    for i in range(SAMPLE_SIZE_THRESHOLD):
        ai_s = 1.5 + (i % 4) * 0.6
        hum_s = ai_s + 0.2
        sid, tid, _ = _seed_session_turn_eval(
            cand,
            session_id=f"sess_ok_{i}_{uuid.uuid4().hex[:6]}",
            question_type="system_design",
            weighted_score=ai_s,
            rubric_version="v1.0.0",
            prompt_version="p1.0.0",
            evaluator_version="e1.0.0",
        )
        cal.record_human_review(
            session_id=sid,
            turn_id=tid,
            reviewer_username=rev,
            human_weighted_score=hum_s,
        )

    healthy_dash = cal.get_calibration_dashboard()
    assert healthy_dash["review_count"] == 20
    assert healthy_dash["sample_size_sufficient"] is True
    assert healthy_dash["disclaimer"] is None
    assert healthy_dash["mean_absolute_error"] == pytest.approx(0.2, abs=1e-4)
    assert healthy_dash["alerts"] == []

    # Introduce a small (<20) subgroup with large error (delta = 1.5): subgroup MAE & alert must stay suppressed
    for k in range(3):
        sid, tid, _ = _seed_session_turn_eval(
            cand,
            session_id=f"sess_small_drift_{k}_{uuid.uuid4().hex[:6]}",
            question_type="technical_qa",
            weighted_score=3.5,
            rubric_version="v1.0.0",
            prompt_version="p_small_bad",
            evaluator_version="e_small_drifted",
        )
        cal.record_human_review(
            session_id=sid,
            turn_id=tid,
            reviewer_username=rev,
            human_weighted_score=2.0,
        )

    small_subgroup_dash = cal.get_calibration_dashboard()
    assert small_subgroup_dash["by_question_type"]["technical_qa"]["mean_absolute_error"] is None
    assert small_subgroup_dash["by_evaluator_version"]["e_small_drifted"]["mean_absolute_error"] is None
    assert not any(
        a.get("question_type") == "technical_qa" or a.get("version_key") == "v1.0.0|p_small_bad|e_small_drifted"
        for a in small_subgroup_dash["alerts"]
    )

    # Now introduce a drifted evaluator version with large error (delta = 1.5)
    for j in range(25):
        sid, tid, _ = _seed_session_turn_eval(
            cand,
            session_id=f"sess_drift_{j}_{uuid.uuid4().hex[:6]}",
            question_type="behavioral",
            weighted_score=3.5,
            rubric_version="v1.0.0",
            prompt_version="p_bad",
            evaluator_version="e_drifted",
        )
        cal.record_human_review(
            session_id=sid,
            turn_id=tid,
            reviewer_username=rev,
            human_weighted_score=2.0,
        )

    drifted_dash = cal.get_calibration_dashboard()
    assert drifted_dash["sample_size_sufficient"] is True
    assert drifted_dash["mean_absolute_error"] > 0.5
    alert_codes = {a["code"] for a in drifted_dash["alerts"]}
    assert "mae_threshold_exceeded" in alert_codes
    assert "version_drift_mae_exceeded" in alert_codes
    assert drifted_dash["by_evaluator_version"]["e_drifted"]["mean_absolute_error"] == pytest.approx(1.5, abs=1e-4)


# ── 3. Longitudinal Candidate Analytics ───────────────────────────────────────

def test_candidate_skill_analytics_trajectory_and_isolation():
    alice = _new_user("alice")
    bob = _new_user("bob")

    job_1 = f"job_{uuid.uuid4().hex[:8]}"
    job_2 = f"job_{uuid.uuid4().hex[:8]}"
    _create_job(job_1, "Backend Engineer", "Acme Cloud")
    _create_job(job_2, "Senior Backend Engineer", "Stripe")

    # Session 1 (earlier): weak complexity_analysis (1.0), weak edge_cases_and_testing (1.5), strong communication (3.5)
    s1, t1, _ = _seed_session_turn_eval(
        alice,
        job_id=job_1,
        interview_mode="dsa",
        state="completed",
        question_type="dsa",
        rubric_scores=[
            {"dimension": "complexity_analysis", "score": 1.0, "weight": 0.4},
            {"dimension": "edge_cases_and_testing", "score": 1.5, "weight": 0.3},
            {"dimension": "communication", "score": 3.5, "weight": 0.3},
        ],
        weighted_score=1.9,
        created_at="2026-01-10T10:00:00Z",
        save_report=True,
        report_score=1.9,
    )

    # Session 2 (later): complexity_analysis improves (1.0 -> 2.0, still weak <2.5),
    # edge_cases_and_testing improves (1.5 -> 3.2, now strong),
    # communication improves (3.5 -> 4.0),
    # plus a not_scorable dimension that must NOT pollute weak skills!
    s2, t2, _ = _seed_session_turn_eval(
        alice,
        job_id=job_2,
        interview_mode="full_mock",
        state="report_ready",
        question_type="dsa",
        rubric_scores=[
            {"dimension": "complexity_analysis", "score": 2.0, "weight": 0.4},
            {"dimension": "edge_cases_and_testing", "score": 3.2, "weight": 0.3},
            {"dimension": "communication", "score": 4.0, "weight": 0.3},
            {"dimension": "requirement_clarification", "score": 0.0, "weight": 0.05, "not_scorable": True},
        ],
        weighted_score=2.96,
        created_at="2026-01-20T10:00:00Z",
        save_report=True,
        report_score=2.96,
    )

    # Replay t1 in s1 so replay summary reflects improvement (1.9 -> 3.1, delta=+1.2)
    interview_db.save_evaluation(
        s1,
        alice,
        {
            "turn_id": t1,
            "question_id": "q_replay",
            "rubric_scores": [
                {"dimension": "complexity_analysis", "score": 2.2, "weight": 0.4},
                {"dimension": "edge_cases_and_testing", "score": 3.0, "weight": 0.3},
                {"dimension": "communication", "score": 4.0, "weight": 0.3},
            ],
            "weighted_score": 3.1,
            "created_at": "2026-01-11T10:00:00Z",
        },
    )

    # Incomplete session for Alice must be excluded from completed timeline
    _seed_session_turn_eval(
        alice,
        job_id=job_2,
        state="created",
        weighted_score=0.5,
        created_at="2026-01-25T10:00:00Z",
    )

    # Bob's completed session must NOT leak into Alice's analytics
    _seed_session_turn_eval(
        bob,
        job_id=job_2,
        state="completed",
        rubric_scores=[{"dimension": "scalability", "score": 0.5, "weight": 1.0}],
        weighted_score=0.5,
        created_at="2026-01-22T10:00:00Z",
        save_report=True,
    )

    analytics = cal.get_candidate_skill_analytics(alice)

    assert analytics["username"] == alice
    assert analytics["completed_sessions_count"] == 2
    assert len(analytics["session_timeline"]) == 2
    assert analytics["session_timeline"][0]["session_id"] == s1
    assert analytics["session_timeline"][0]["job_title"] == "Backend Engineer"
    assert analytics["session_timeline"][0]["company_name"] == "Acme Cloud"
    assert analytics["session_timeline"][0]["overall_score"] == pytest.approx(1.9, abs=1e-4)
    assert analytics["session_timeline"][1]["session_id"] == s2
    assert analytics["session_timeline"][1]["job_title"] == "Senior Backend Engineer"
    assert analytics["session_timeline"][1]["company_name"] == "Stripe"
    assert analytics["session_timeline"][1]["readiness_band"] == "Interview-capable"
    assert analytics["overall_trajectory_delta"] == pytest.approx(1.06, abs=1e-4)

    # Skill trajectories
    trajs = {d["dimension"]: d for d in analytics["dimension_trajectories"]}
    assert "scalability" not in trajs  # Bob's dimension isolated
    assert "requirement_clarification" not in trajs  # not_scorable excluded

    assert trajs["complexity_analysis"]["first_score"] == pytest.approx(1.0, abs=1e-4)
    assert trajs["complexity_analysis"]["latest_score"] == pytest.approx(2.0, abs=1e-4)
    assert trajs["complexity_analysis"]["trajectory_delta"] == pytest.approx(1.0, abs=1e-4)
    assert trajs["complexity_analysis"]["trend"] == "improving"

    weak_keys = {d["dimension"] for d in analytics["weak_dimensions"]}
    strong_keys = {d["dimension"] for d in analytics["strong_dimensions"]}
    assert "complexity_analysis" in weak_keys
    assert "communication" in strong_keys
    assert "edge_cases_and_testing" in strong_keys

    # Personalized 7-day plan prioritizes weak competency
    assert analytics["priority_competencies"][0]["dimension"] == "complexity_analysis"
    assert len(analytics["seven_day_priority_plan"]) == 7

    # Replay summary
    rep_sum = analytics["replay_summary"]
    assert rep_sum["replayed_turns_count"] == 1
    assert rep_sum["improved_turns_count"] == 1
    assert rep_sum["average_improvement_delta"] == pytest.approx(1.2, abs=1e-4)


# ── 4. Consented Aggregate Benchmark & >=20 Sample Threshold ──────────────────

def test_aggregate_outcome_benchmark_opt_out_and_sample_threshold():
    db = get_connection()
    with db:
        db.execute("DELETE FROM interview_sessions")
        db.execute("DELETE FROM interview_consents")
        db.execute("DELETE FROM interview_analytics_preferences")

    cohort_user = _new_user("cohort_u")
    opted_out_user = _new_user("optout_u")
    unconsented_user = _new_user("noconsent_u")

    # Seed 19 explicitly consented completed DSA sessions (< 20 threshold)
    for i in range(19):
        sid, _, _ = _seed_session_turn_eval(
            cohort_user,
            session_id=f"sess_bench_{i}_{uuid.uuid4().hex[:6]}",
            interview_mode="dsa",
            state="completed",
            weighted_score=2.8,
            save_report=True,
            report_score=2.8,
        )
        interview_db.save_consent(
            sid,
            cohort_user,
            {"mic_consent": False, "recording_consent": False},
        )

    # Seed 1 completed DSA session WITHOUT any consent record -> must be excluded!
    noconsent_sid, _, _ = _seed_session_turn_eval(
        unconsented_user,
        session_id=f"sess_noconsent_{uuid.uuid4().hex[:6]}",
        interview_mode="dsa",
        state="completed",
        weighted_score=3.9,
        save_report=True,
        report_score=3.9,
    )
    # create_session() initializes a default consent row; remove it to verify active consent requirement.
    with db:
        db.execute("DELETE FROM interview_consents WHERE session_id = ?", (noconsent_sid,))

    # Seed 1 opted-out user session (even with consent record, opt-out must exclude!)
    cal.set_analytics_opt_out(opted_out_user, True)
    opt_sid, _, _ = _seed_session_turn_eval(
        opted_out_user,
        session_id=f"sess_optout_{uuid.uuid4().hex[:6]}",
        interview_mode="dsa",
        state="completed",
        weighted_score=4.0,
        save_report=True,
        report_score=4.0,
    )
    interview_db.save_consent(
        opt_sid,
        opted_out_user,
        {"mic_consent": False, "recording_consent": False},
    )

    bench_19 = cal.get_aggregate_outcome_benchmark(interview_mode="dsa")
    assert bench_19["total_consented_sessions"] is None
    assert bench_19["sample_size_bucket"] == "<20"
    assert bench_19["excluded_opt_out_users_count"] == 1
    assert bench_19["sample_size_sufficient"] is False
    assert bench_19["comparative_claims_allowed"] is False
    assert bench_19["disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER
    assert "fewer than 20 interview sessions/reviews" in bench_19["disclaimer"]

    dsa_small = bench_19["cohorts"]["dsa"]
    assert dsa_small["sample_size"] is None
    assert dsa_small["count"] is None
    assert dsa_small["sample_size_bucket"] == "<20"
    assert dsa_small["sample_size_sufficient"] is False
    assert dsa_small["comparative_claims_allowed"] is False
    assert dsa_small["disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER
    assert dsa_small["mean_overall_score"] is None
    assert dsa_small["median_overall_score"] is None
    assert dsa_small["p25_score"] is None
    assert dsa_small["p75_score"] is None
    assert dsa_small["readiness_band_distribution"] == {}
    assert dsa_small["comparative_summary"] is None

    # Privacy check: usernames, exact small count (19), and suppressed mean (2.8) must not appear
    serialized = json.dumps(bench_19)
    assert cohort_user not in serialized
    assert opted_out_user not in serialized
    assert unconsented_user not in serialized
    assert ": 19" not in serialized
    assert "2.8" not in serialized

    # Add 20th consented session -> threshold met!
    sid_20, _, _ = _seed_session_turn_eval(
        cohort_user,
        session_id=f"sess_bench_20_{uuid.uuid4().hex[:6]}",
        interview_mode="dsa",
        state="report_ready",
        weighted_score=3.2,
        save_report=True,
        report_score=3.2,
    )
    interview_db.save_consent(
        sid_20,
        cohort_user,
        {"mic_consent": False, "recording_consent": False},
    )

    bench_20 = cal.get_aggregate_outcome_benchmark(interview_mode="dsa")
    assert bench_20["total_consented_sessions"] == 20
    assert bench_20["sample_size_bucket"] == ">=20"
    assert bench_20["sample_size_sufficient"] is True
    assert bench_20["comparative_claims_allowed"] is True
    assert bench_20["disclaimer"] is None
    assert bench_20["cohorts"]["dsa"]["sample_size"] == 20
    assert bench_20["cohorts"]["dsa"]["count"] == 20
    assert bench_20["cohorts"]["dsa"]["sample_size_sufficient"] is True
    assert bench_20["cohorts"]["dsa"]["disclaimer"] is None
    assert sum(bench_20["cohorts"]["dsa"]["readiness_band_distribution"].values()) == 20
    assert bench_20["cohorts"]["dsa"]["mean_overall_score"] == pytest.approx(
        (19 * 2.8 + 3.2) / 20.0, abs=1e-4
    )
    assert bench_20["cohorts"]["dsa"]["median_overall_score"] == pytest.approx(2.8, abs=1e-4)
    assert bench_20["cohorts"]["dsa"]["p25_score"] == pytest.approx(2.8, abs=1e-4)
    assert bench_20["cohorts"]["dsa"]["p75_score"] == pytest.approx(2.8, abs=1e-4)
    assert bench_20["cohorts"]["dsa"]["comparative_summary"] is not None

    # Mixed cohorts: add 3 behavioral consented sessions -> behavioral < 20 is suppressed AND
    # total_consented_sessions is suppressed to prevent subtraction inference
    for b_idx in range(3):
        b_sid, _, _ = _seed_session_turn_eval(
            cohort_user,
            session_id=f"sess_beh_small_{b_idx}_{uuid.uuid4().hex[:6]}",
            interview_mode="behavioral",
            state="completed",
            weighted_score=3.5,
            save_report=True,
            report_score=3.5,
        )
        interview_db.save_consent(
            b_sid,
            cohort_user,
            {"mic_consent": False, "recording_consent": False},
        )
    bench_mixed = cal.get_aggregate_outcome_benchmark()
    assert bench_mixed["total_consented_sessions"] is None
    assert bench_mixed["sample_size_sufficient"] is False
    assert bench_mixed["cohorts"]["dsa"]["sample_size"] == 20
    assert bench_mixed["cohorts"]["behavioral"]["sample_size"] is None
    assert bench_mixed["cohorts"]["behavioral"]["count"] is None
    assert bench_mixed["cohorts"]["behavioral"]["mean_overall_score"] is None
    assert bench_mixed["cohorts"]["behavioral"]["readiness_band_distribution"] == {}

    # If cohort_user opts out, count drops to 0 and opted_out_user remains excluded
    cal.set_analytics_opt_out(cohort_user, True)
    bench_after_optout = cal.get_aggregate_outcome_benchmark(interview_mode="dsa")
    assert bench_after_optout["total_consented_sessions"] is None
    assert bench_after_optout["sample_size_sufficient"] is False
    assert bench_after_optout["disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER
    assert bench_after_optout["cohorts"] == {}


# ── 5. Enhanced Replay Comparison ─────────────────────────────────────────────

def test_build_attempt_comparison_dimension_deltas_and_isolation():
    alice = _new_user("replay_alice")
    bob = _new_user("replay_bob")

    sid, t1, q1 = _seed_session_turn_eval(
        alice,
        question_type="behavioral",
        rubric_scores=[
            {"dimension": "specific_actions", "score": 1.0, "weight": 0.4},
            {"dimension": "measurable_result", "score": 1.0, "weight": 0.4},
            {"dimension": "reflection", "score": 2.0, "weight": 0.2},
        ],
        weighted_score=1.2,
        created_at="2026-02-01T10:00:00Z",
    )

    # Turn 2 has NO replay (only 1 attempt) -> should not appear in comparison list
    t2 = "turn_single"
    interview_db.record_turn(
        sid,
        alice,
        {
            "id": t2,
            "question_id": "q_single",
            "turn_index": 1,
            "section_name": "dsa",
            "spoken_text": "Reverse a linked list",
            "question_type": "dsa",
        },
    )
    interview_db.save_evaluation(
        sid,
        alice,
        {
            "turn_id": t2,
            "question_id": "q_single",
            "rubric_scores": [{"dimension": "code_correctness", "score": 3.0, "weight": 1.0}],
            "weighted_score": 3.0,
            "created_at": "2026-02-01T10:05:00Z",
        },
    )

    # Replay attempt for t1: specific_actions 1.0->3.0, measurable_result 1.0->4.0, reflection 2.0->2.0
    interview_db.save_evaluation(
        sid,
        alice,
        {
            "turn_id": t1,
            "question_id": q1,
            "rubric_scores": [
                {"dimension": "specific_actions", "score": 3.0, "weight": 0.4},
                {"dimension": "measurable_result", "score": 4.0, "weight": 0.4},
                {"dimension": "reflection", "score": 2.0, "weight": 0.2},
            ],
            "weighted_score": 3.2,
            "created_at": "2026-02-01T10:15:00Z",
        },
    )

    comp = cal.build_attempt_comparison(sid, alice)
    assert comp["session_id"] == sid
    assert comp["replayed_turns_count"] == 1
    assert comp["average_delta"] == pytest.approx(2.0, abs=1e-4)

    turn_comp = comp["turns"][0]
    assert turn_comp["turn_id"] == t1
    assert turn_comp["question_id"] == q1
    assert turn_comp["original_score"] == pytest.approx(1.2, abs=1e-4)
    assert turn_comp["replay_score"] == pytest.approx(3.2, abs=1e-4)
    assert turn_comp["delta"] == pytest.approx(2.0, abs=1e-4)
    assert set(turn_comp["improved_dimensions"]) == {"specific_actions", "measurable_result"}
    assert turn_comp["unchanged_dimensions"] == ["reflection"]
    assert turn_comp["dimension_deltas"]["measurable_result"]["delta"] == pytest.approx(3.0, abs=1e-4)
    assert turn_comp["dimension_deltas"]["specific_actions"]["delta"] == pytest.approx(2.0, abs=1e-4)

    # Bob cannot inspect Alice's session replay comparison
    bob_comp = cal.build_attempt_comparison(sid, bob)
    assert bob_comp["replayed_turns_count"] == 0
    assert bob_comp["turns"] == []


def test_calibration_and_analytics_edge_cases():
    db = get_connection()
    with db:
        db.execute("DELETE FROM interview_human_reviews")

    # 1. Empty calibration dashboard
    empty_dash = cal.get_calibration_dashboard()
    assert empty_dash["review_count"] == 0
    assert empty_dash["mean_absolute_error"] is None
    assert empty_dash["exact_within_0_5_rate"] is None
    assert empty_dash["within_half_point_rate"] is None
    assert empty_dash["pearson_correlation"] is None
    assert empty_dash["band_agreement_rate"] is None
    assert empty_dash["sample_size_sufficient"] is False
    assert empty_dash["calibration_status"] == "insufficient_sample"
    assert empty_dash["disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER
    assert any(a["code"] == "insufficient_calibration_sample" for a in empty_dash["alerts"])

    # 2. Constant series Pearson r -> None (no ZeroDivisionError) at >= 20 threshold
    u = _new_user("edge_cand")
    rev = _new_user("edge_rev")
    for idx in range(SAMPLE_SIZE_THRESHOLD):
        sid, tid, _ = _seed_session_turn_eval(
            u,
            session_id=f"sess_const_{idx}_{uuid.uuid4().hex[:6]}",
            weighted_score=3.0,
        )
        cal.record_human_review(
            session_id=sid,
            turn_id=tid,
            reviewer_username=rev,
            human_weighted_score=3.0,
        )
    const_dash = cal.get_calibration_dashboard()
    assert const_dash["review_count"] == SAMPLE_SIZE_THRESHOLD
    assert const_dash["sample_size_sufficient"] is True
    assert const_dash["mean_absolute_error"] == 0.0
    assert const_dash["pearson_correlation"] is None

    # 3. Candidate with 0 completed sessions
    fresh_user = _new_user("fresh_cand")
    fresh_analytics = cal.get_candidate_skill_analytics(fresh_user)
    assert fresh_analytics["completed_sessions_count"] == 0
    assert fresh_analytics["session_timeline"] == []
    assert fresh_analytics["weak_dimensions"] == []
    assert fresh_analytics["strong_dimensions"] == []
    assert fresh_analytics["replay_summary"]["replayed_turns_count"] == 0
    assert len(fresh_analytics["seven_day_priority_plan"]) == 7

    # 4. Revoked consent excluded from aggregate benchmark
    revoked_user = _new_user("revoked_u")
    revoked_sid, _, _ = _seed_session_turn_eval(
        revoked_user,
        interview_mode="system_design",
        state="completed",
        weighted_score=3.8,
        save_report=True,
        report_score=3.8,
    )
    interview_db.save_consent(
        revoked_sid,
        revoked_user,
        {
            "mic_consent": False,
            "recording_consent": False,
            "revoked_at": "2026-02-02T00:00:00Z",
        },
    )
    bench_revoked = cal.get_aggregate_outcome_benchmark(interview_mode="system_design")
    assert "system_design" not in bench_revoked["cohorts"]

