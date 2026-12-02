"""
HireMe AI Interview Phase 7: Calibration, Replay & Longitudinal Analytics
=========================================================================
Provides:
  1. Database migration (`init_calibration_tables`) for `interview_human_reviews`
     and `interview_analytics_preferences`.
  2. Human-AI calibration tracking (`record_human_review`, `get_calibration_dashboard`)
     computing MAE, within-0.5 agreement rate, Pearson correlation, readiness-band
     agreement, breakdowns by question_type / rubric_version / prompt_version /
     evaluator_version for drift detection, and sample-size / MAE alerts.
  3. Account-scoped longitudinal candidate analytics (`get_candidate_skill_analytics`)
     including session timeline, recurring weak vs. strong skill dimensions with
     trajectory deltas, personalized 7-day priority competencies, and replay summary.
  4. Privacy-safe consented aggregate outcome benchmark (`get_aggregate_outcome_benchmark`)
     enforcing `SAMPLE_SIZE_THRESHOLD = 20` per cohort with `INSUFFICIENT_SAMPLE_DISCLAIMER`
     and strict exclusion of opted-out accounts and revoked consents.
  5. Enhanced turn-level replay comparison (`build_attempt_comparison`).
"""
from __future__ import annotations

import json
import logging
import math
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

try:
    from database import get_connection
    import interview_db
    from interview_evaluator import get_readiness_band
    from interview_report import QuestionReplayManager
    from applications import SAMPLE_SIZE_THRESHOLD
except ImportError:
    from backend.database import get_connection
    from backend import interview_db
    from backend.interview_evaluator import get_readiness_band
    from backend.interview_report import QuestionReplayManager
    from backend.applications import SAMPLE_SIZE_THRESHOLD

log = logging.getLogger(__name__)

MAE_ALERT_THRESHOLD = 0.5
COMPLETED_SESSION_STATES = ("completed", "report_ready")
INSUFFICIENT_SAMPLE_DISCLAIMER = (
    f"Sample size is insufficient (fewer than {SAMPLE_SIZE_THRESHOLD} interview sessions/reviews "
    "in one or more compared groups); differences do not establish causation."
)

_PRIORITY_ADVICE_MAP: Dict[str, str] = {
    "requirement_clarification": "Confirm constraints, input bounds, and edge cases before proposing a design or solution.",
    "approach_and_reasoning": "Contrast brute-force and optimal approaches with explicit data-structure trade-offs.",
    "algorithmic_correctness": "Validate core invariants and trace step-by-step on non-trivial examples.",
    "code_correctness": "Write defensive boundary checks and dry-run edge cases before submitting.",
    "complexity_analysis": "State both Big-O time and auxiliary space complexity with justification.",
    "edge_cases_and_testing": "Explicitly test empty, single-element, duplicate, and extreme boundary inputs.",
    "communication": "Narrate reasoning structure upfront and pause to verify interviewer alignment.",
    "situation_context": "Set concise scope, stakes, and timeline in 1-2 sentences.",
    "candidate_responsibility": "Distinguish your personal ownership clearly from broader team responsibilities.",
    "specific_actions": "Use active first-person verbs detailing concrete engineering decisions you drove.",
    "ownership": "Highlight proactive risk mitigation, follow-through, and accountability.",
    "measurable_result": "Quantify technical and business outcomes with concrete metrics (latency, cost, reliability).",
    "reflection": "Articulate specific lessons learned and what you would change with hindsight.",
    "relevance_to_competency": "Anchor behavioral stories directly to the target role's core competencies.",
    "conceptual_accuracy": "Verify foundational definitions and protocol semantics before diving into details.",
    "mechanistic_depth": "Explain underlying runtime, memory, concurrency, or storage mechanics.",
    "practical_example": "Ground abstract concepts with concrete production incidents or implementations.",
    "failure_modes": "Identify bottlenecks, race conditions, and partial-failure recovery strategies.",
    "trade_offs": "Compare at least two viable alternatives across latency, consistency, and complexity.",
    "terminology": "Use precise industry-standard systems and algorithmic terminology.",
    "capacity_assumptions": "Estimate QPS, payload size, and multi-year storage footprint explicitly.",
    "api_and_data_model": "Specify clean endpoint contracts, pagination/idempotency, and schema keys.",
    "component_design": "Decompose client, gateway, services, caches, queues, and data stores cleanly.",
    "scalability": "Detail sharding keys, read replicas, caching tiers, and horizontal scaling paths.",
    "reliability": "Design failover, retries with backoff, circuit breakers, and dead-letter handling.",
    "consistency": "Clarify strong vs. eventual consistency boundaries and conflict resolution.",
    "security_privacy": "Address authentication, authorization, encryption, and PII minimization.",
    "observability": "Define SLIs/SLOs, structured logs, metrics, and distributed tracing.",
    "cost": "Evaluate storage tiering, compute utilization, and egress cost trade-offs.",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _loads_json(val: Any, default: Any) -> Any:
    if val is None:
        return default
    if not isinstance(val, str):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default


def _table_exists(db: sqlite3.Connection, table_name: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _ensure_all_tables(conn: Optional[sqlite3.Connection] = None) -> sqlite3.Connection:
    db = conn or get_connection()
    interview_db.init_interview_tables(db)
    init_calibration_tables(db)
    return db


def _extract_dimension_scores(rubric_scores_raw: Any) -> Dict[str, float]:
    """
    Parse rubric_scores from either list[dict] (interview_api format) or dict[str, dict|float].
    Excludes any dimension marked `not_scorable` or with `score is None`.
    """
    parsed = _loads_json(rubric_scores_raw, [])
    scores: Dict[str, float] = {}

    if isinstance(parsed, list):
        for item in parsed:
            if not isinstance(item, dict):
                continue
            if item.get("not_scorable") or item.get("status") == "not_scorable":
                continue
            dim = item.get("dimension")
            val = item.get("score")
            if dim and isinstance(val, (int, float)) and not isinstance(val, bool):
                scores[str(dim)] = float(val)
    elif isinstance(parsed, dict):
        for dim, val in parsed.items():
            if isinstance(val, dict):
                if val.get("not_scorable") or val.get("status") == "not_scorable":
                    continue
                sc = val.get("score")
                if isinstance(sc, (int, float)) and not isinstance(sc, bool):
                    scores[str(dim)] = float(sc)
            elif isinstance(val, (int, float)) and not isinstance(val, bool):
                scores[str(dim)] = float(val)

    return scores


def _extract_dimension_weights(rubric_scores_raw: Any) -> Dict[str, float]:
    """Extract per-dimension weights from stored rubric_scores JSON."""
    parsed = _loads_json(rubric_scores_raw, [])
    weights: Dict[str, float] = {}

    if isinstance(parsed, list):
        for item in parsed:
            if not isinstance(item, dict):
                continue
            dim = item.get("dimension")
            w = item.get("weight")
            if dim and isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0:
                weights[str(dim)] = float(w)
    elif isinstance(parsed, dict):
        for dim, val in parsed.items():
            if isinstance(val, dict):
                w = val.get("weight")
                if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0:
                    weights[str(dim)] = float(w)

    return weights


def _validate_score_range(score: float, label: str = "score") -> float:
    val = float(score)
    if val < 0.0 or val > 4.0:
        raise ValueError(f"{label} must be between 0.0 and 4.0, got {val}")
    return val


# ── 1. Database Migration ─────────────────────────────────────────────────────

def init_calibration_tables(conn: Optional[sqlite3.Connection] = None) -> None:
    """Safely initialize Phase 7 human review calibration & analytics preference tables."""
    db = conn or get_connection()
    with db:
        db.execute("PRAGMA journal_mode=WAL;")
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_human_reviews (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                question_id TEXT NOT NULL,
                reviewer_username TEXT NOT NULL,
                rubric_version TEXT NOT NULL DEFAULT 'v1.0.0',
                prompt_version TEXT NOT NULL DEFAULT 'v1.0.0',
                evaluator_version TEXT NOT NULL DEFAULT 'v1.0.0',
                human_dimension_scores_json TEXT NOT NULL DEFAULT '{}',
                human_weighted_score REAL NOT NULL DEFAULT 0.0,
                ai_weighted_score REAL NOT NULL DEFAULT 0.0,
                abs_delta REAL NOT NULL DEFAULT 0.0,
                agreement_within_half INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                reviewed_at TEXT NOT NULL
            );
        """)
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_human_reviews_session_turn "
            "ON interview_human_reviews(session_id, turn_id);"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_human_reviews_versions "
            "ON interview_human_reviews(rubric_version, prompt_version, evaluator_version);"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_human_reviews_reviewer "
            "ON interview_human_reviews(reviewer_username, reviewed_at DESC);"
        )

        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_analytics_preferences (
                username TEXT PRIMARY KEY,
                analytics_opt_out INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
        """)


def set_analytics_opt_out(
    username: str,
    opt_out: bool = True,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Set whether a user opts out of anonymized aggregate benchmarking."""
    init_calibration_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    with db:
        db.execute(
            """
            INSERT INTO interview_analytics_preferences (username, analytics_opt_out, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(username) DO UPDATE SET
                analytics_opt_out = excluded.analytics_opt_out,
                updated_at = excluded.updated_at
            """,
            (username, int(bool(opt_out)), now),
        )
    return {
        "username": username,
        "analytics_opt_out": bool(opt_out),
        "updated_at": now,
    }


def get_analytics_opt_out(
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """Return True if the user has explicitly opted out of aggregate benchmarking."""
    init_calibration_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT analytics_opt_out FROM interview_analytics_preferences WHERE username = ?",
        (username,),
    ).fetchone()
    return bool(row["analytics_opt_out"]) if row else False


# ── 2. Human-AI Calibration Metrics ───────────────────────────────────────────

def _format_human_review(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["human_dimension_scores"] = _loads_json(d.pop("human_dimension_scores_json", "{}"), {})
    d["agreement_within_half"] = bool(d.get("agreement_within_half", 0))
    d["human_band"] = get_readiness_band(float(d.get("human_weighted_score", 0.0)))
    d["ai_band"] = get_readiness_band(float(d.get("ai_weighted_score", 0.0)))
    return d


def record_human_review(
    session_id: str,
    turn_id: str,
    reviewer_username: str,
    human_dimension_scores: Optional[Dict[str, float]] = None,
    human_weighted_score: Optional[float] = None,
    question_id: Optional[str] = None,
    notes: str = "",
    rubric_version: Optional[str] = None,
    prompt_version: Optional[str] = None,
    evaluator_version: Optional[str] = None,
    review_id: Optional[str] = None,
    reviewed_at: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Record an independent human reviewer's 0-4 rubric evaluation against a stored AI
    evaluation in `interview_evaluations` and compute calibration deltas.
    """
    db = _ensure_all_tables(conn)

    # Locate the stored AI evaluation for this session & turn
    ai_row = db.execute(
        """
        SELECT * FROM interview_evaluations
        WHERE session_id = ? AND turn_id = ?
        ORDER BY created_at DESC, rowid DESC
        LIMIT 1
        """,
        (session_id, turn_id),
    ).fetchone()

    if ai_row is None and question_id:
        ai_row = db.execute(
            """
            SELECT * FROM interview_evaluations
            WHERE session_id = ? AND question_id = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1
            """,
            (session_id, question_id),
        ).fetchone()

    if ai_row is None:
        raise ValueError(
            f"No stored AI evaluation found for session_id={session_id!r}, turn_id={turn_id!r}"
        )

    ai_eval = dict(ai_row)
    resolved_question_id = question_id or ai_eval.get("question_id") or ""
    resolved_rubric_ver = rubric_version or ai_eval.get("rubric_version") or "v1.0.0"
    resolved_prompt_ver = prompt_version or ai_eval.get("prompt_version") or "v1.0.0"
    resolved_eval_ver = evaluator_version or ai_eval.get("evaluator_version") or "v1.0.0"
    ai_weighted = round(float(ai_eval.get("weighted_score", 0.0)), 4)

    clean_dim_scores: Dict[str, float] = {}
    if human_dimension_scores:
        for dim_key, dim_val in human_dimension_scores.items():
            clean_dim_scores[str(dim_key)] = _validate_score_range(
                dim_val, label=f"human_dimension_scores[{dim_key}]"
            )

    if human_weighted_score is not None:
        resolved_human_weighted = round(
            _validate_score_range(human_weighted_score, label="human_weighted_score"),
            4,
        )
    elif clean_dim_scores:
        weights = _extract_dimension_weights(ai_eval.get("rubric_scores_json"))
        matched_weight_sum = sum(weights[k] for k in clean_dim_scores if k in weights)
        if matched_weight_sum > 0.0:
            weighted_sum = sum(
                clean_dim_scores[k] * weights[k]
                for k in clean_dim_scores
                if k in weights
            )
            resolved_human_weighted = round(weighted_sum / matched_weight_sum, 4)
        else:
            resolved_human_weighted = round(
                sum(clean_dim_scores.values()) / len(clean_dim_scores), 4
            )
    else:
        raise ValueError(
            "Either human_weighted_score or non-empty human_dimension_scores must be provided"
        )

    abs_delta = round(abs(resolved_human_weighted - ai_weighted), 4)
    agreement_within_half = 1 if abs_delta <= (0.5 + 1e-9) else 0
    rev_id = review_id or f"hrev_{uuid.uuid4().hex[:10]}"
    rev_time = reviewed_at or _utc_now_iso()

    with db:
        db.execute(
            """
            INSERT OR REPLACE INTO interview_human_reviews (
                id, session_id, turn_id, question_id, reviewer_username,
                rubric_version, prompt_version, evaluator_version,
                human_dimension_scores_json, human_weighted_score,
                ai_weighted_score, abs_delta, agreement_within_half,
                notes, reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                rev_id,
                session_id,
                turn_id,
                resolved_question_id,
                reviewer_username,
                resolved_rubric_ver,
                resolved_prompt_ver,
                resolved_eval_ver,
                json.dumps(clean_dim_scores),
                resolved_human_weighted,
                ai_weighted,
                abs_delta,
                agreement_within_half,
                notes or "",
                rev_time,
            ),
        )

    saved = db.execute(
        "SELECT * FROM interview_human_reviews WHERE id = ?",
        (rev_id,),
    ).fetchone()
    return _format_human_review(saved)  # type: ignore[arg-type]


def _compute_pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    n = len(xs)
    if n < 2 or len(ys) != n:
        return None
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    den_x = sum((x - mean_x) ** 2 for x in xs)
    den_y = sum((y - mean_y) ** 2 for y in ys)
    denom = math.sqrt(den_x * den_y)
    if denom <= 1e-12:
        return None
    r = max(-1.0, min(1.0, num / denom))
    return round(r, 4)


def _compute_calibration_metrics(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    count = len(rows)
    if count < SAMPLE_SIZE_THRESHOLD:
        return {
            "review_count": count,
            "mean_absolute_error": None,
            "exact_within_0_5_rate": None,
            "within_half_point_rate": None,
            "pearson_correlation": None,
            "band_agreement_rate": None,
            "sample_size_sufficient": False,
            "calibration_status": "insufficient_sample",
            "disclaimer": INSUFFICIENT_SAMPLE_DISCLAIMER,
        }

    human_scores = [float(r["human_weighted_score"]) for r in rows]
    ai_scores = [float(r["ai_weighted_score"]) for r in rows]
    abs_deltas = [abs(h - a) for h, a in zip(human_scores, ai_scores)]

    mae = round(sum(abs_deltas) / count, 4)
    within_half = sum(1 for d in abs_deltas if d <= (0.5 + 1e-9))
    within_half_rate = round(within_half / count, 4)
    pearson = _compute_pearson(human_scores, ai_scores)

    band_matches = sum(
        1
        for h, a in zip(human_scores, ai_scores)
        if get_readiness_band(h) == get_readiness_band(a)
    )
    band_rate = round(band_matches / count, 4)
    cal_status = "drift_alert" if mae > MAE_ALERT_THRESHOLD else "calibrated"

    return {
        "review_count": count,
        "mean_absolute_error": mae,
        "exact_within_0_5_rate": within_half_rate,
        "within_half_point_rate": within_half_rate,
        "pearson_correlation": pearson,
        "band_agreement_rate": band_rate,
        "sample_size_sufficient": True,
        "calibration_status": cal_status,
        "disclaimer": None,
    }


def _group_calibration_breakdown(
    rows: List[Dict[str, Any]], key_fn: Any
) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        key = str(key_fn(row) or "unknown")
        grouped.setdefault(key, []).append(row)
    return {
        k: _compute_calibration_metrics(v)
        for k, v in sorted(grouped.items())
    }


def get_calibration_dashboard(
    question_type: Optional[str] = None,
    rubric_version: Optional[str] = None,
    prompt_version: Optional[str] = None,
    evaluator_version: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Compute Human-AI calibration metrics across stored human reviews, with
    breakdowns by question_type, rubric_version, prompt_version, and evaluator_version
    for prompt/model drift inspection plus sample-size and MAE alerts.
    """
    db = _ensure_all_tables(conn)

    clauses: List[str] = []
    params: List[Any] = []

    if question_type:
        clauses.append("COALESCE(NULLIF(t.question_type, ''), NULLIF(q.question_type, ''), 'unknown') = ?")
        params.append(question_type)
    if rubric_version:
        clauses.append("hr.rubric_version = ?")
        params.append(rubric_version)
    if prompt_version:
        clauses.append("hr.prompt_version = ?")
        params.append(prompt_version)
    if evaluator_version:
        clauses.append("hr.evaluator_version = ?")
        params.append(evaluator_version)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT
            hr.*,
            COALESCE(NULLIF(t.question_type, ''), NULLIF(q.question_type, ''), 'unknown') AS question_type
        FROM interview_human_reviews hr
        LEFT JOIN interview_turns t
            ON hr.turn_id = t.id AND hr.session_id = t.session_id
        LEFT JOIN interview_questions q
            ON hr.question_id = q.id AND hr.session_id = q.session_id
        {where_sql}
        ORDER BY hr.reviewed_at ASC, hr.rowid ASC
    """
    raw_rows = [dict(r) for r in db.execute(query, params).fetchall()]

    overall = _compute_calibration_metrics(raw_rows)
    by_question_type = _group_calibration_breakdown(
        raw_rows, lambda r: r.get("question_type", "unknown")
    )
    by_rubric_version = _group_calibration_breakdown(
        raw_rows, lambda r: r.get("rubric_version", "v1.0.0")
    )
    by_prompt_version = _group_calibration_breakdown(
        raw_rows, lambda r: r.get("prompt_version", "v1.0.0")
    )
    by_evaluator_version = _group_calibration_breakdown(
        raw_rows, lambda r: r.get("evaluator_version", "v1.0.0")
    )
    by_version_pair = _group_calibration_breakdown(
        raw_rows,
        lambda r: (
            f"{r.get('rubric_version', 'v1.0.0')}|"
            f"{r.get('prompt_version', 'v1.0.0')}|"
            f"{r.get('evaluator_version', 'v1.0.0')}"
        ),
    )

    alerts: List[Dict[str, Any]] = []
    if not overall["sample_size_sufficient"]:
        alerts.append({
            "code": "insufficient_calibration_sample",
            "severity": "warning",
            "message": (
                f"Calibration sample count ({overall['review_count']}) is below the "
                f"minimum threshold of {SAMPLE_SIZE_THRESHOLD} reviews."
            ),
        })

    if (
        overall["sample_size_sufficient"]
        and overall["mean_absolute_error"] is not None
        and overall["mean_absolute_error"] > MAE_ALERT_THRESHOLD
    ):
        alerts.append({
            "code": "mae_threshold_exceeded",
            "severity": "critical",
            "message": (
                f"Overall calibration MAE ({overall['mean_absolute_error']:.3f}) "
                f"exceeds {MAE_ALERT_THRESHOLD:.1f} threshold."
            ),
        })

    for qtype, stats in by_question_type.items():
        if (
            stats["sample_size_sufficient"]
            and stats["mean_absolute_error"] is not None
            and stats["mean_absolute_error"] > MAE_ALERT_THRESHOLD
        ):
            alerts.append({
                "code": "question_type_mae_exceeded",
                "severity": "warning",
                "question_type": qtype,
                "message": (
                    f"Question type '{qtype}' MAE ({stats['mean_absolute_error']:.3f}) "
                    f"exceeds {MAE_ALERT_THRESHOLD:.1f}."
                ),
            })

    for ver_key, stats in by_version_pair.items():
        if (
            stats["sample_size_sufficient"]
            and stats["mean_absolute_error"] is not None
            and stats["mean_absolute_error"] > MAE_ALERT_THRESHOLD
        ):
            alerts.append({
                "code": "version_drift_mae_exceeded",
                "severity": "warning",
                "version_key": ver_key,
                "message": (
                    f"Version combination '{ver_key}' MAE ({stats['mean_absolute_error']:.3f}) "
                    f"exceeds {MAE_ALERT_THRESHOLD:.1f}; inspect prompt/model drift."
                ),
            })

    return {
        **overall,
        "sample_size_threshold": SAMPLE_SIZE_THRESHOLD,
        "mae_alert_threshold": MAE_ALERT_THRESHOLD,
        "by_question_type": by_question_type,
        "by_rubric_version": by_rubric_version,
        "by_prompt_version": by_prompt_version,
        "by_evaluator_version": by_evaluator_version,
        "by_version_pair": by_version_pair,
        "alerts": alerts,
    }


# ── 3. Longitudinal Candidate Analytics & Consented Benchmark ─────────────────

def _latest_turn_scores_for_session(
    db: sqlite3.Connection, session_id: str, username: str
) -> List[float]:
    rows = db.execute(
        """
        SELECT turn_id, question_id, weighted_score
        FROM interview_evaluations
        WHERE session_id = ? AND username = ?
        ORDER BY created_at ASC, rowid ASC
        """,
        (session_id, username),
    ).fetchall()
    latest_by_unit: Dict[str, float] = {}
    for idx, r in enumerate(rows):
        unit_key = r["turn_id"] or r["question_id"] or f"row_{idx}"
        latest_by_unit[unit_key] = float(r["weighted_score"])
    return list(latest_by_unit.values())


def _build_personalized_priority_plan(
    weak_dimensions: List[Dict[str, Any]],
    all_dimensions: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """
    Build priority competencies and a personalized 7-day focus plan grounded in
    the candidate's recurring longitudinal weaknesses.
    """
    ordered_candidates = list(weak_dimensions)
    if len(ordered_candidates) < 3:
        seen = {d["dimension"] for d in ordered_candidates}
        for d in sorted(all_dimensions, key=lambda item: item["average_score"]):
            if d["dimension"] not in seen:
                ordered_candidates.append(d)
                seen.add(d["dimension"])

    priority_competencies: List[Dict[str, Any]] = []
    for item in ordered_candidates[:5]:
        dim_key = item["dimension"]
        priority_level = "High" if item["latest_score"] < 2.0 else "Medium"
        priority_competencies.append({
            "dimension": dim_key,
            "dimension_name": item["dimension_name"],
            "average_score": item["average_score"],
            "latest_score": item["latest_score"],
            "trajectory_delta": item["trajectory_delta"],
            "priority": priority_level,
            "recommended_focus": _PRIORITY_ADVICE_MAP.get(
                dim_key,
                "Practice structured answers targeting this rubric dimension with timed self-review.",
            ),
        })

    if not priority_competencies:
        defaults = [
            ("complexity_analysis", "Complexity Analysis"),
            ("edge_cases_and_testing", "Edge Cases And Testing"),
            ("measurable_result", "Measurable Result"),
        ]
        for dim_key, dim_name in defaults:
            priority_competencies.append({
                "dimension": dim_key,
                "dimension_name": dim_name,
                "average_score": None,
                "latest_score": None,
                "trajectory_delta": 0.0,
                "priority": "Medium",
                "recommended_focus": _PRIORITY_ADVICE_MAP[dim_key],
            })

    seven_day_plan: List[Dict[str, Any]] = []
    for day in range(1, 8):
        if day == 7:
            seven_day_plan.append({
                "day": 7,
                "competency": "replay_calibration",
                "theme": "Replay Weakest Turns & Verify Delta",
                "objective": "Re-attempt your lowest-scoring questions and measure dimension score gains.",
                "drill": "Replay 2 prior weak turns under timed conditions and compare dimension deltas.",
            })
        else:
            comp = priority_competencies[(day - 1) % len(priority_competencies)]
            seven_day_plan.append({
                "day": day,
                "competency": comp["dimension"],
                "theme": f"Targeted Practice: {comp['dimension_name']}",
                "objective": comp["recommended_focus"],
                "drill": (
                    f"Complete 2 focused drills emphasizing {comp['dimension_name']} "
                    "and audit responses against 0-4 rubric anchors."
                ),
            })

    return priority_competencies, seven_day_plan


def _collect_user_replay_summary(
    db: sqlite3.Connection, username: str
) -> Dict[str, Any]:
    rows = db.execute(
        """
        SELECT id, session_id, turn_id, question_id, weighted_score, created_at
        FROM interview_evaluations
        WHERE username = ?
        ORDER BY created_at ASC, rowid ASC
        """,
        (username,),
    ).fetchall()

    grouped: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in rows:
        d = dict(r)
        unit_key = d["turn_id"] or d["question_id"] or d["id"]
        grouped.setdefault((d["session_id"], unit_key), []).append(d)

    replayed_turns: List[Dict[str, Any]] = []
    deltas: List[float] = []
    total_replay_attempts = 0
    improved_count = 0

    for (sess_id, unit_key), attempts in grouped.items():
        if len(attempts) < 2:
            continue
        orig = float(attempts[0]["weighted_score"])
        latest = float(attempts[-1]["weighted_score"])
        delta = round(latest - orig, 4)
        deltas.append(delta)
        total_replay_attempts += len(attempts) - 1
        if delta > 0:
            improved_count += 1
        replayed_turns.append({
            "session_id": sess_id,
            "turn_id": attempts[0]["turn_id"],
            "question_id": attempts[0]["question_id"],
            "attempts_count": len(attempts),
            "original_score": round(orig, 4),
            "replay_score": round(latest, 4),
            "delta": delta,
        })

    avg_delta = round(sum(deltas) / len(deltas), 4) if deltas else 0.0
    return {
        "replayed_turns_count": len(replayed_turns),
        "total_replay_attempts": total_replay_attempts,
        "improved_turns_count": improved_count,
        "average_improvement_delta": avg_delta,
        "replayed_turns": replayed_turns,
    }


def get_candidate_skill_analytics(
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Account-scoped longitudinal analytics across all completed interview sessions
    and evaluations for `username`.
    """
    db = _ensure_all_tables(conn)
    has_jobs_table = _table_exists(db, "jobs")

    if has_jobs_table:
        session_query = """
            SELECT
                s.id AS session_id,
                s.interview_mode,
                s.difficulty,
                s.created_at,
                s.ended_at,
                j.title AS job_title,
                j.company_name AS company_name,
                r.overall_score AS report_overall_score,
                r.readiness_band AS report_readiness_band
            FROM interview_sessions s
            LEFT JOIN jobs j ON s.job_id = j.id
            LEFT JOIN interview_reports r ON s.id = r.session_id AND r.username = s.username
            WHERE s.username = ?
              AND s.state IN ('completed', 'report_ready')
            ORDER BY s.created_at ASC, s.rowid ASC
        """
    else:
        session_query = """
            SELECT
                s.id AS session_id,
                s.interview_mode,
                s.difficulty,
                s.created_at,
                s.ended_at,
                NULL AS job_title,
                NULL AS company_name,
                r.overall_score AS report_overall_score,
                r.readiness_band AS report_readiness_band
            FROM interview_sessions s
            LEFT JOIN interview_reports r ON s.id = r.session_id AND r.username = s.username
            WHERE s.username = ?
              AND s.state IN ('completed', 'report_ready')
            ORDER BY s.created_at ASC, s.rowid ASC
        """

    session_rows = db.execute(session_query, (username,)).fetchall()
    session_timeline: List[Dict[str, Any]] = []
    completed_session_ids: List[str] = []

    for row in session_rows:
        sid = row["session_id"]
        completed_session_ids.append(sid)
        overall_score = row["report_overall_score"]
        if overall_score is None:
            turn_scores = _latest_turn_scores_for_session(db, sid, username)
            overall_score = round(sum(turn_scores) / len(turn_scores), 4) if turn_scores else 0.0
        else:
            overall_score = round(float(overall_score), 4)

        readiness_band = row["report_readiness_band"] or get_readiness_band(overall_score)
        session_timeline.append({
            "session_id": sid,
            "job_title": row["job_title"] or "General Engineering Role",
            "company_name": row["company_name"] or "",
            "interview_mode": row["interview_mode"],
            "overall_score": overall_score,
            "readiness_band": readiness_band,
            "created_at": row["created_at"],
        })

    # Collect chronological dimension observations across completed sessions
    dim_observations: Dict[str, List[Tuple[str, float]]] = {}
    if completed_session_ids:
        placeholders = ",".join("?" for _ in completed_session_ids)
        eval_rows = db.execute(
            f"""
            SELECT e.session_id, e.rubric_scores_json, e.created_at
            FROM interview_evaluations e
            JOIN interview_sessions s ON e.session_id = s.id AND e.username = s.username
            WHERE e.username = ?
              AND e.session_id IN ({placeholders})
            ORDER BY s.created_at ASC, e.created_at ASC, e.rowid ASC
            """,
            [username, *completed_session_ids],
        ).fetchall()

        for erow in eval_rows:
            dim_scores = _extract_dimension_scores(erow["rubric_scores_json"])
            for dim_key, score_val in dim_scores.items():
                dim_observations.setdefault(dim_key, []).append((erow["session_id"], score_val))

    dimension_trajectories: List[Dict[str, Any]] = []
    weak_dimensions: List[Dict[str, Any]] = []
    strong_dimensions: List[Dict[str, Any]] = []

    for dim_key, obs in sorted(dim_observations.items()):
        scores = [sc for _, sc in obs]
        distinct_sessions = len({sid for sid, _ in obs})
        first_score = round(scores[0], 4)
        latest_score = round(scores[-1], 4)
        avg_score = round(sum(scores) / len(scores), 4)
        delta = round(latest_score - first_score, 4)

        if delta > 0.1:
            trend = "improving"
        elif delta < -0.1:
            trend = "declining"
        else:
            trend = "stable"

        entry = {
            "dimension": dim_key,
            "dimension_name": dim_key.replace("_", " ").title(),
            "attempts_count": len(scores),
            "sessions_count": distinct_sessions,
            "first_score": first_score,
            "latest_score": latest_score,
            "average_score": avg_score,
            "trajectory_delta": delta,
            "trend": trend,
        }
        dimension_trajectories.append(entry)

        if latest_score < 2.5 or (avg_score < 2.5 and latest_score < 3.0):
            weak_dimensions.append(entry)
        elif latest_score >= 3.0 or (avg_score >= 3.0 and latest_score >= 2.5):
            strong_dimensions.append(entry)

    weak_dimensions.sort(key=lambda d: (d["latest_score"], d["average_score"]))
    strong_dimensions.sort(key=lambda d: (-d["latest_score"], -d["average_score"]))

    priority_competencies, seven_day_plan = _build_personalized_priority_plan(
        weak_dimensions, dimension_trajectories
    )
    replay_summary = _collect_user_replay_summary(db, username)

    overall_trajectory_delta = 0.0
    if len(session_timeline) >= 2:
        overall_trajectory_delta = round(
            session_timeline[-1]["overall_score"] - session_timeline[0]["overall_score"],
            4,
        )

    return {
        "username": username,
        "completed_sessions_count": len(session_timeline),
        "overall_trajectory_delta": overall_trajectory_delta,
        "session_timeline": session_timeline,
        "weak_dimensions": weak_dimensions,
        "strong_dimensions": strong_dimensions,
        "dimension_trajectories": dimension_trajectories,
        "priority_competencies": priority_competencies,
        "seven_day_priority_plan": seven_day_plan,
        "replay_summary": replay_summary,
    }


def _percentile(sorted_vals: List[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return round(sorted_vals[0], 4)
    idx = (len(sorted_vals) - 1) * pct
    lo = int(math.floor(idx))
    hi = int(math.ceil(idx))
    if lo == hi:
        return round(sorted_vals[lo], 4)
    frac = idx - lo
    return round(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac, 4)


def get_aggregate_outcome_benchmark(
    interview_mode: Optional[str] = None,
    cohort_by: str = "interview_mode",
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    Privacy-safe consented aggregate benchmark across non-opted-out accounts.
    Strictly enforces `SAMPLE_SIZE_THRESHOLD = 20` per cohort before allowing
    comparative claims, returning `INSUFFICIENT_SAMPLE_DISCLAIMER` whenever `< 20`.
    Never returns usernames, session IDs, or PII.
    """
    db = _ensure_all_tables(conn)

    opt_out_row = db.execute(
        "SELECT COUNT(*) AS cnt FROM interview_analytics_preferences WHERE analytics_opt_out = 1"
    ).fetchone()
    excluded_opt_out_users = int(opt_out_row["cnt"]) if opt_out_row else 0

    clauses = [
        "s.state IN ('completed', 'report_ready')",
        "COALESCE(pref.analytics_opt_out, 0) = 0",
        "c.id IS NOT NULL",
        "c.revoked_at IS NULL",
    ]
    params: List[Any] = []
    if interview_mode:
        clauses.append("s.interview_mode = ?")
        params.append(interview_mode)

    rows = db.execute(
        f"""
        SELECT
            s.id AS session_id,
            s.username AS username,
            s.interview_mode AS interview_mode,
            s.difficulty AS difficulty,
            r.overall_score AS report_overall_score,
            r.readiness_band AS report_readiness_band
        FROM interview_sessions s
        LEFT JOIN interview_analytics_preferences pref
            ON s.username = pref.username
        LEFT JOIN interview_consents c
            ON s.id = c.session_id AND s.username = c.username
        LEFT JOIN interview_reports r
            ON s.id = r.session_id AND s.username = r.username
        WHERE {' AND '.join(clauses)}
        """,
        params,
    ).fetchall()

    cohort_field = cohort_by if cohort_by in ("interview_mode", "difficulty") else "interview_mode"
    cohort_buckets: Dict[str, List[Tuple[float, str]]] = {}

    for row in rows:
        score = row["report_overall_score"]
        if score is None:
            turn_scores = _latest_turn_scores_for_session(
                db, row["session_id"], row["username"]
            )
            if not turn_scores:
                continue
            score_val = round(sum(turn_scores) / len(turn_scores), 4)
        else:
            score_val = round(float(score), 4)

        band = row["report_readiness_band"] or get_readiness_band(score_val)
        cohort_key = str(row[cohort_field] or "unknown")
        cohort_buckets.setdefault(cohort_key, []).append((score_val, band))

    cohorts: Dict[str, Dict[str, Any]] = {}
    raw_total_consented = 0
    for cohort_key, items in sorted(cohort_buckets.items()):
        sample_size = len(items)
        raw_total_consented += sample_size
        is_sufficient = sample_size >= SAMPLE_SIZE_THRESHOLD
        scores = sorted(sc for sc, _ in items)

        if is_sufficient:
            band_counts: Dict[str, int] = {}
            for _, band in items:
                band_counts[band] = band_counts.get(band, 0) + 1

            cohort_entry: Dict[str, Any] = {
                "cohort": cohort_key,
                "sample_size": sample_size,
                "count": sample_size,
                "sample_size_bucket": f">={SAMPLE_SIZE_THRESHOLD}",
                "sample_size_threshold": SAMPLE_SIZE_THRESHOLD,
                "sample_size_sufficient": True,
                "comparative_claims_allowed": True,
                "disclaimer": None,
                "readiness_band_distribution": band_counts,
                "mean_overall_score": round(sum(scores) / sample_size, 4),
                "median_overall_score": _percentile(scores, 0.50),
                "p25_score": _percentile(scores, 0.25),
                "p75_score": _percentile(scores, 0.75),
                "comparative_summary": (
                    f"Cohort '{cohort_key}' meets the >= {SAMPLE_SIZE_THRESHOLD} sample "
                    f"threshold (n={sample_size}) with mean score {sum(scores) / sample_size:.2f}/4.0."
                ),
            }
        else:
            cohort_entry = {
                "cohort": cohort_key,
                "sample_size": None,
                "count": None,
                "sample_size_bucket": f"<{SAMPLE_SIZE_THRESHOLD}",
                "sample_size_threshold": SAMPLE_SIZE_THRESHOLD,
                "sample_size_sufficient": False,
                "comparative_claims_allowed": False,
                "disclaimer": INSUFFICIENT_SAMPLE_DISCLAIMER,
                "readiness_band_distribution": {},
                "mean_overall_score": None,
                "median_overall_score": None,
                "p25_score": None,
                "p75_score": None,
                "comparative_summary": None,
            }

        cohorts[cohort_key] = cohort_entry

    all_sufficient = (
        bool(cohorts)
        and raw_total_consented >= SAMPLE_SIZE_THRESHOLD
        and all(c["sample_size_sufficient"] for c in cohorts.values())
    )

    return {
        "cohort_by": cohort_field,
        "total_consented_sessions": raw_total_consented if all_sufficient else None,
        "sample_size_bucket": f">={SAMPLE_SIZE_THRESHOLD}" if raw_total_consented >= SAMPLE_SIZE_THRESHOLD else f"<{SAMPLE_SIZE_THRESHOLD}",
        "excluded_opt_out_users_count": excluded_opt_out_users,
        "sample_size_threshold": SAMPLE_SIZE_THRESHOLD,
        "sample_size_sufficient": all_sufficient,
        "has_insufficient_sample": not all_sufficient,
        "comparative_claims_allowed": all_sufficient,
        "disclaimer": None if all_sufficient else INSUFFICIENT_SAMPLE_DISCLAIMER,
        "cohorts": cohorts,
    }


# ── 4. Enhanced Replay Comparison ─────────────────────────────────────────────

def build_attempt_comparison(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """
    List all turns in `session_id` (strictly scoped to `username`) that have
    original + replay evaluation attempts, returning clean dimension-level deltas
    (`original_score`, `replay_score`, `delta`, `improved_dimensions`).
    """
    db = _ensure_all_tables(conn)

    session_row = db.execute(
        "SELECT id FROM interview_sessions WHERE id = ? AND username = ?",
        (session_id, username),
    ).fetchone()
    if session_row is None:
        return {
            "session_id": session_id,
            "username": username,
            "replayed_turns_count": 0,
            "average_delta": 0.0,
            "turns": [],
        }

    eval_rows = db.execute(
        """
        SELECT
            e.*,
            COALESCE(NULLIF(t.question_type, ''), NULLIF(q.question_type, ''), 'unknown') AS question_type
        FROM interview_evaluations e
        LEFT JOIN interview_turns t
            ON e.turn_id = t.id AND e.session_id = t.session_id AND e.username = t.username
        LEFT JOIN interview_questions q
            ON e.question_id = q.id AND e.session_id = q.session_id AND e.username = q.username
        WHERE e.session_id = ? AND e.username = ?
        ORDER BY e.created_at ASC, e.rowid ASC
        """,
        (session_id, username),
    ).fetchall()

    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in eval_rows:
        d = dict(row)
        unit_key = d["turn_id"] or d["question_id"] or d["id"]
        grouped.setdefault(unit_key, []).append(d)

    turns_comparison: List[Dict[str, Any]] = []
    deltas: List[float] = []

    for unit_key, attempts in grouped.items():
        if len(attempts) < 2:
            continue

        orig_eval = attempts[0]
        replay_eval = attempts[-1]

        orig_score = round(float(orig_eval.get("weighted_score", 0.0)), 4)
        replay_score = round(float(replay_eval.get("weighted_score", 0.0)), 4)
        overall_delta = round(replay_score - orig_score, 4)
        deltas.append(overall_delta)

        orig_dims = _extract_dimension_scores(orig_eval.get("rubric_scores_json"))
        replay_dims = _extract_dimension_scores(replay_eval.get("rubric_scores_json"))

        dimension_deltas: Dict[str, Dict[str, Any]] = {}
        improved_dimensions: List[str] = []
        regressed_dimensions: List[str] = []
        unchanged_dimensions: List[str] = []

        for dim_key in sorted(set(orig_dims.keys()) | set(replay_dims.keys())):
            s1 = orig_dims.get(dim_key)
            s2 = replay_dims.get(dim_key)
            dim_delta: Optional[float] = None
            status = "unpaired"
            if s1 is not None and s2 is not None:
                dim_delta = round(s2 - s1, 4)
                if dim_delta > 0:
                    status = "improved"
                    improved_dimensions.append(dim_key)
                elif dim_delta < 0:
                    status = "regressed"
                    regressed_dimensions.append(dim_key)
                else:
                    status = "unchanged"
                    unchanged_dimensions.append(dim_key)

            dimension_deltas[dim_key] = {
                "dimension": dim_key,
                "dimension_name": dim_key.replace("_", " ").title(),
                "original_score": s1,
                "replay_score": s2,
                "delta": dim_delta,
                "status": status,
            }

        orig_band = get_readiness_band(orig_score)
        replay_band = get_readiness_band(replay_score)

        turns_comparison.append({
            "turn_id": orig_eval.get("turn_id") or unit_key,
            "question_id": orig_eval.get("question_id") or "",
            "question_type": orig_eval.get("question_type") or "unknown",
            "attempts_count": len(attempts),
            "original_score": orig_score,
            "replay_score": replay_score,
            "delta": overall_delta,
            "original_band": orig_band,
            "replay_band": replay_band,
            "improved_dimensions": improved_dimensions,
            "regressed_dimensions": regressed_dimensions,
            "unchanged_dimensions": unchanged_dimensions,
            "dimension_deltas": dimension_deltas,
            "comparison_summary": (
                f"Original attempt scored {orig_score:.2f} ({orig_band}); "
                f"replay attempt scored {replay_score:.2f} ({replay_band})."
            ),
        })

    avg_delta = round(sum(deltas) / len(deltas), 4) if deltas else 0.0
    return {
        "session_id": session_id,
        "username": username,
        "replayed_turns_count": len(turns_comparison),
        "average_delta": avg_delta,
        "turns": turns_comparison,
    }


__all__ = [
    "SAMPLE_SIZE_THRESHOLD",
    "INSUFFICIENT_SAMPLE_DISCLAIMER",
    "MAE_ALERT_THRESHOLD",
    "QuestionReplayManager",
    "init_calibration_tables",
    "set_analytics_opt_out",
    "get_analytics_opt_out",
    "record_human_review",
    "get_calibration_dashboard",
    "get_candidate_skill_analytics",
    "get_aggregate_outcome_benchmark",
    "build_attempt_comparison",
]
