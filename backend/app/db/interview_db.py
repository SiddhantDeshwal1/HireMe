"""
HireMe AI Interview Database Layer
===================================
Provides persistent SQLite WAL-mode storage and strictly account-scoped CRUD queries
for all 14 interview domain tables:
  1.  interview_sessions
  2.  interview_plans
  3.  interview_questions
  4.  interview_source_evidence
  5.  interview_turns
  6.  interview_answer_segments
  7.  interview_code_runs
  8.  interview_evaluations
  9.  interview_reports
  10. interview_model_calls
  11. interview_consents
  12. interview_audio_assets
  13. question_catalog
  14. question_source_links
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Union

from app.db.database import get_connection

log = logging.getLogger(__name__)


# ── Serialization & Helper Utilities ──────────────────────────────────────────

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _dumps(val: Any) -> str:
    if isinstance(val, str):
        return val
    return json.dumps(val if val is not None else {})


def _dumps_list(val: Any) -> str:
    if isinstance(val, str):
        return val
    return json.dumps(val if val is not None else [])


def _loads(val: Any, default: Any = None) -> Any:
    if val is None:
        return default if default is not None else {}
    if not isinstance(val, str):
        return val
    try:
        return json.loads(val)
    except Exception:
        return default if default is not None else {}


def _row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return dict(row)


# ── Schema Initialization (14 Tables + Indexes) ──────────────────────────────

def init_interview_tables(conn: Optional[sqlite3.Connection] = None) -> None:
    """Initialize all 14 interview module tables with foreign keys and indexes."""
    db = conn or get_connection()
    with db:
        db.execute("PRAGMA journal_mode=WAL;")
        db.execute("PRAGMA foreign_keys=ON;")

        # 1. Sessions table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_sessions (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                job_id TEXT,
                resume_version_id TEXT,
                application_id TEXT,
                interview_mode TEXT NOT NULL,
                duration_minutes INTEGER NOT NULL,
                difficulty TEXT NOT NULL,
                input_mode TEXT NOT NULL,
                voice_enabled INTEGER NOT NULL DEFAULT 0,
                programming_language TEXT NOT NULL DEFAULT 'python',
                persona TEXT NOT NULL DEFAULT 'neutral',
                language TEXT NOT NULL DEFAULT 'en',
                accessibility_json TEXT NOT NULL DEFAULT '{}',
                state TEXT NOT NULL DEFAULT 'created',
                prior_state TEXT,
                degraded_flags_json TEXT NOT NULL DEFAULT '[]',
                current_section TEXT,
                current_turn_index INTEGER NOT NULL DEFAULT 0,
                token_budget_used INTEGER NOT NULL DEFAULT 0,
                started_at TEXT,
                ended_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_sessions_user ON interview_sessions(username, created_at DESC);")
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_sessions_state ON interview_sessions(state);")

        # 2. Plans table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_plans (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                competency_matrix_json TEXT NOT NULL DEFAULT '[]',
                section_allocations_json TEXT NOT NULL DEFAULT '[]',
                plan_version TEXT NOT NULL DEFAULT 'v1.0.0',
                prompt_version TEXT NOT NULL DEFAULT 'v1.0.0',
                model_id TEXT NOT NULL DEFAULT '',
                finalized_at TEXT,
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_plans_session ON interview_plans(session_id, username);")

        # 3. Questions table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_questions (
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
                answer_key_visibility TEXT NOT NULL DEFAULT 'hidden',
                hints_json TEXT NOT NULL DEFAULT '[]'
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_questions_session ON interview_questions(session_id, order_index);")
        q_cols = {
            row["name"] if isinstance(row, sqlite3.Row) else row[1]
            for row in db.execute("PRAGMA table_info(interview_questions)").fetchall()
        }
        if "hints_json" not in q_cols:
            db.execute("ALTER TABLE interview_questions ADD COLUMN hints_json TEXT NOT NULL DEFAULT '[]'")

        # 4. Source Evidence table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_source_evidence (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                source_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                source_type TEXT NOT NULL,
                url TEXT,
                title TEXT,
                author_or_community TEXT,
                published_at TEXT,
                claimed_interview_at TEXT,
                date_kind TEXT NOT NULL DEFAULT 'unknown',
                company TEXT,
                role TEXT,
                location TEXT,
                interview_stage TEXT,
                short_excerpt TEXT,
                content_hash TEXT,
                confidence_score REAL NOT NULL DEFAULT 0.5,
                confidence_label TEXT NOT NULL DEFAULT 'Generated',
                retrieved_at TEXT NOT NULL,
                retention_expiry TEXT,
                usage_permission TEXT NOT NULL DEFAULT 'discovery_only',
                removal_status TEXT NOT NULL DEFAULT 'active'
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_evidence_session ON interview_source_evidence(session_id, username);")
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_evidence_hash ON interview_source_evidence(content_hash);")

        # 5. Turns table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_turns (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                question_id TEXT NOT NULL,
                turn_index INTEGER NOT NULL,
                section_name TEXT NOT NULL,
                spoken_text TEXT NOT NULL,
                displayed_text TEXT NOT NULL,
                question_type TEXT NOT NULL,
                time_limit_seconds INTEGER NOT NULL DEFAULT 300,
                candidate_transcript TEXT,
                transcript_confidence REAL NOT NULL DEFAULT 1.0,
                transcription_flagged_by_user INTEGER NOT NULL DEFAULT 0,
                candidate_code TEXT,
                candidate_diagram_text TEXT,
                clarification_requests_json TEXT NOT NULL DEFAULT '[]',
                hints_given_json TEXT NOT NULL DEFAULT '[]',
                follow_up_questions_json TEXT NOT NULL DEFAULT '[]',
                evaluation_status TEXT NOT NULL DEFAULT 'pending',
                source_references_json TEXT NOT NULL DEFAULT '[]',
                started_at TEXT NOT NULL,
                submitted_at TEXT
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_turns_session ON interview_turns(session_id, turn_index);")

        # 6. Answer Segments table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_answer_segments (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                turn_id TEXT NOT NULL REFERENCES interview_turns(id) ON DELETE CASCADE,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                segment_index INTEGER NOT NULL,
                speaker TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                confidence REAL NOT NULL DEFAULT 1.0,
                start_ms INTEGER NOT NULL DEFAULT 0,
                end_ms INTEGER NOT NULL DEFAULT 0,
                is_final INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_segments_turn ON interview_answer_segments(turn_id, segment_index);")

        # 7. Code Runs table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_code_runs (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                turn_id TEXT,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                problem_id TEXT NOT NULL,
                language TEXT NOT NULL,
                source_code TEXT NOT NULL,
                is_submission INTEGER NOT NULL DEFAULT 0,
                compile_ok INTEGER NOT NULL DEFAULT 1,
                compile_output TEXT NOT NULL DEFAULT '',
                visible_passed INTEGER NOT NULL DEFAULT 0,
                visible_total INTEGER NOT NULL DEFAULT 0,
                hidden_passed INTEGER NOT NULL DEFAULT 0,
                hidden_total INTEGER NOT NULL DEFAULT 0,
                runtime_ms INTEGER NOT NULL DEFAULT 0,
                memory_kb INTEGER NOT NULL DEFAULT 0,
                stated_time_complexity TEXT,
                stated_space_complexity TEXT,
                approach_explanation TEXT,
                error_summary TEXT,
                sandbox_backend TEXT NOT NULL DEFAULT 'auto',
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_code_runs_session ON interview_code_runs(session_id, created_at DESC);")

        # 8. Evaluations table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_evaluations (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                turn_id TEXT NOT NULL,
                question_id TEXT NOT NULL,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                rubric_scores_json TEXT NOT NULL DEFAULT '[]',
                weighted_score REAL NOT NULL DEFAULT 0.0,
                strengths_json TEXT NOT NULL DEFAULT '[]',
                gaps_json TEXT NOT NULL DEFAULT '[]',
                contradictions_json TEXT NOT NULL DEFAULT '[]',
                recommended_follow_up TEXT,
                evaluation_confidence TEXT NOT NULL DEFAULT 'high',
                second_pass_triggered INTEGER NOT NULL DEFAULT 0,
                second_pass_reason TEXT,
                not_scorable_dimensions_json TEXT NOT NULL DEFAULT '[]',
                prompt_version TEXT NOT NULL DEFAULT 'v1.0.0',
                rubric_version TEXT NOT NULL DEFAULT 'v1.0.0',
                evaluator_version TEXT NOT NULL DEFAULT 'v1.0.0',
                model_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_evaluations_session ON interview_evaluations(session_id, question_id);")

        # 9. Reports table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_reports (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                readiness_band TEXT NOT NULL,
                overall_score REAL,
                section_scores_json TEXT NOT NULL DEFAULT '{}',
                strongest_evidence_json TEXT NOT NULL DEFAULT '[]',
                biggest_gaps_json TEXT NOT NULL DEFAULT '[]',
                question_feedback_json TEXT NOT NULL DEFAULT '[]',
                seven_day_plan_json TEXT NOT NULL DEFAULT '[]',
                resume_profile_suggestions_json TEXT NOT NULL DEFAULT '[]',
                leetcode_practice_links_json TEXT NOT NULL DEFAULT '[]',
                source_summary_json TEXT NOT NULL DEFAULT '[]',
                limitations_json TEXT NOT NULL DEFAULT '[]',
                report_version TEXT NOT NULL DEFAULT 'v1.0.0',
                prompt_version TEXT NOT NULL DEFAULT 'v1.0.0',
                rubric_version TEXT NOT NULL DEFAULT 'v1.0.0',
                evaluator_version TEXT NOT NULL DEFAULT 'v1.0.0',
                generated_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_reports_session ON interview_reports(session_id, username);")

        # 10. Model Calls table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_model_calls (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                task_name TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                model_id TEXT NOT NULL,
                prompt_version TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                latency_ms INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'success',
                repair_attempted INTEGER NOT NULL DEFAULT 0,
                error_code TEXT,
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_model_calls_session ON interview_model_calls(session_id, idempotency_key);")

        # 11. Consents table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_consents (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                mic_consent INTEGER NOT NULL DEFAULT 0,
                recording_consent INTEGER NOT NULL DEFAULT 0,
                audio_retention_policy TEXT NOT NULL DEFAULT 'none',
                transcript_retention_policy TEXT NOT NULL DEFAULT 'session',
                consented_at TEXT NOT NULL,
                revoked_at TEXT
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_consents_session ON interview_consents(session_id, username);")

        # 12. Audio Assets table
        db.execute("""
            CREATE TABLE IF NOT EXISTS interview_audio_assets (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL REFERENCES interview_sessions(id) ON DELETE CASCADE,
                turn_id TEXT,
                username TEXT NOT NULL REFERENCES users(username) ON DELETE CASCADE,
                encrypted_blob_path TEXT NOT NULL,
                mime_type TEXT NOT NULL DEFAULT 'audio/webm',
                duration_ms INTEGER NOT NULL DEFAULT 0,
                encryption_key_id TEXT NOT NULL DEFAULT 'primary',
                retention_expiry TEXT,
                deleted_at TEXT,
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_interview_audio_session ON interview_audio_assets(session_id, username);")

        # 13. Question Catalog table
        db.execute("""
            CREATE TABLE IF NOT EXISTS question_catalog (
                problem_id TEXT PRIMARY KEY,
                owned_prompt TEXT NOT NULL,
                title TEXT NOT NULL,
                topic TEXT NOT NULL,
                subtopics_json TEXT NOT NULL DEFAULT '[]',
                difficulty TEXT NOT NULL,
                expected_time_minutes INTEGER NOT NULL DEFAULT 20,
                constraints_json TEXT NOT NULL DEFAULT '[]',
                examples_json TEXT NOT NULL DEFAULT '[]',
                solution_outline TEXT NOT NULL DEFAULT '',
                complexity_targets_json TEXT NOT NULL DEFAULT '{}',
                edge_cases_json TEXT NOT NULL DEFAULT '[]',
                hidden_tests_json TEXT NOT NULL DEFAULT '[]',
                starter_code_json TEXT NOT NULL DEFAULT '{}',
                embedding_json TEXT DEFAULT '[]',
                company_pattern_tags_json TEXT NOT NULL DEFAULT '[]',
                role_tags_json TEXT NOT NULL DEFAULT '[]',
                is_verified INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_question_catalog_topic ON question_catalog(topic, difficulty);")

        # 14. Question Source Links table
        db.execute("""
            CREATE TABLE IF NOT EXISTS question_source_links (
                id TEXT PRIMARY KEY,
                problem_id TEXT NOT NULL REFERENCES question_catalog(problem_id) ON DELETE CASCADE,
                destination_name TEXT NOT NULL DEFAULT 'LeetCode',
                canonical_url TEXT NOT NULL,
                difficulty TEXT NOT NULL,
                attribution_label TEXT NOT NULL,
                curator_approved INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_question_source_links_problem ON question_source_links(problem_id);")


# ── Formatters (Parsing SQLite Rows to Clean Dicts) ───────────────────────────

def _format_session(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = dict(row)
    d["voice_enabled"] = bool(d.get("voice_enabled", 0))
    d["accessibility"] = _loads(d.pop("accessibility_json", None), {})
    d["degraded_flags"] = _loads(d.pop("degraded_flags_json", None), [])
    return d


def _format_question(row: Optional[sqlite3.Row], include_evaluator_only: bool = False) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = dict(row)
    d["competencies"] = _loads(d.pop("competencies_json", None), [])
    d["allowed_clarifications"] = _loads(d.pop("allowed_clarifications_json", None), [])
    d["follow_up_rules"] = _loads(d.pop("follow_up_rules_json", None), [])
    d["score_weights"] = _loads(d.pop("score_weights_json", None), {})
    d["source_ids"] = _loads(d.pop("source_ids_json", None), [])
    d["hints"] = _loads(d.pop("hints_json", None), [])

    expected = _loads(d.pop("expected_answer_elements_json", None), [])
    common = _loads(d.pop("common_errors_json", None), [])
    if include_evaluator_only:
        d["expected_answer_elements"] = expected
        d["common_errors"] = common
    else:
        d["expected_answer_elements"] = []
        d["common_errors"] = []
    return d


def _format_turn(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = dict(row)
    d["transcription_flagged_by_user"] = bool(d.get("transcription_flagged_by_user", 0))
    d["clarification_requests"] = _loads(d.pop("clarification_requests_json", None), [])
    d["hints_given"] = _loads(d.pop("hints_given_json", None), [])
    d["follow_up_questions"] = _loads(d.pop("follow_up_questions_json", None), [])
    d["source_references"] = _loads(d.pop("source_references_json", None), [])
    return d


def _format_evaluation(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = dict(row)
    d["rubric_scores"] = _loads(d.pop("rubric_scores_json", None), [])
    d["strengths"] = _loads(d.pop("strengths_json", None), [])
    d["gaps"] = _loads(d.pop("gaps_json", None), [])
    d["contradictions"] = _loads(d.pop("contradictions_json", None), [])
    d["second_pass_triggered"] = bool(d.get("second_pass_triggered", 0))
    d["not_scorable_dimensions"] = _loads(d.pop("not_scorable_dimensions_json", None), [])
    return d


def _format_report(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = dict(row)
    d["section_scores"] = _loads(d.pop("section_scores_json", None), {})
    d["strongest_evidence"] = _loads(d.pop("strongest_evidence_json", None), [])
    d["biggest_gaps"] = _loads(d.pop("biggest_gaps_json", None), [])
    d["question_feedback"] = _loads(d.pop("question_feedback_json", None), [])
    d["seven_day_plan"] = _loads(d.pop("seven_day_plan_json", None), [])
    d["resume_profile_suggestions"] = _loads(d.pop("resume_profile_suggestions_json", None), [])
    d["leetcode_practice_links"] = _loads(d.pop("leetcode_practice_links_json", None), [])
    d["source_summary"] = _loads(d.pop("source_summary_json", None), [])
    d["limitations"] = _loads(d.pop("limitations_json", None), [])
    return d


def _format_catalog_problem(row: Optional[sqlite3.Row], include_hidden_tests: bool = True) -> Optional[Dict[str, Any]]:
    if not row:
        return None
    d = dict(row)
    d["subtopics"] = _loads(d.pop("subtopics_json", None), [])
    d["constraints"] = _loads(d.pop("constraints_json", None), [])
    d["examples"] = _loads(d.pop("examples_json", None), [])
    d["complexity_targets"] = _loads(d.pop("complexity_targets_json", None), {})
    d["edge_cases"] = _loads(d.pop("edge_cases_json", None), [])
    d["starter_code"] = _loads(d.pop("starter_code_json", None), {})
    d["company_pattern_tags"] = _loads(d.pop("company_pattern_tags_json", None), [])
    d["role_tags"] = _loads(d.pop("role_tags_json", None), [])
    d["is_verified"] = bool(d.get("is_verified", 1))

    hidden = _loads(d.pop("hidden_tests_json", None), [])
    if include_hidden_tests:
        d["hidden_tests"] = hidden
    else:
        d["hidden_tests"] = []
    return d


# ── 1. Sessions CRUD ──────────────────────────────────────────────────────────

def create_session(
    username: str,
    data: Union[Dict[str, Any], Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Create a new interview session and initialize its default consent record."""
    init_interview_tables(conn)
    db = conn or get_connection()

    payload = data.model_dump() if hasattr(data, "model_dump") else dict(data)
    now = _utc_now_iso()
    session_id = payload.get("id") or f"intv_{uuid.uuid4().hex[:12]}"

    accessibility = payload.get("accessibility_options") or payload.get("accessibility") or {}
    voice_enabled = int(bool(payload.get("voice_enabled", False)))

    with db:
        db.execute("""
            INSERT INTO interview_sessions (
                id, username, job_id, resume_version_id, application_id,
                interview_mode, duration_minutes, difficulty, input_mode,
                voice_enabled, programming_language, persona, language,
                accessibility_json, state, prior_state, degraded_flags_json,
                current_section, current_turn_index, token_budget_used,
                started_at, ended_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            session_id,
            username,
            payload.get("job_id"),
            payload.get("resume_version_id"),
            payload.get("application_id"),
            payload.get("interview_mode", "full_mock"),
            int(payload.get("duration_minutes", 30)),
            payload.get("difficulty", "realistic"),
            payload.get("input_mode", "text"),
            voice_enabled,
            payload.get("programming_language", "python"),
            payload.get("persona", "neutral"),
            payload.get("language", "en"),
            _dumps(accessibility),
            "created",
            None,
            _dumps_list([]),
            "introduction",
            0,
            0,
            None,
            None,
            now,
            now,
        ))

        # Initialize default consent record
        consent_id = f"cns_{uuid.uuid4().hex[:10]}"
        db.execute("""
            INSERT INTO interview_consents (
                id, session_id, username, mic_consent, recording_consent,
                audio_retention_policy, transcript_retention_policy, consented_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            consent_id,
            session_id,
            username,
            voice_enabled,
            0,
            "none",
            "session",
            now,
        ))

    return get_session(session_id, username, conn=conn)  # type: ignore


def get_session(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve session by id strictly scoped to the requesting user."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM interview_sessions WHERE id = ? AND username = ?",
        (session_id, username),
    ).fetchone()
    return _format_session(row)


def update_session_state(
    session_id: str,
    username: str,
    state: str,
    prior_state: Optional[str] = None,
    current_section: Optional[str] = None,
    current_turn_index: Optional[int] = None,
    degraded_flags: Optional[List[str]] = None,
    token_budget_used: Optional[int] = None,
    started_at: Optional[str] = None,
    ended_at: Optional[str] = None,
    ended: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Update state machine transition and metadata for an active session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()

    updates = ["state = ?", "updated_at = ?"]
    params: List[Any] = [state, now]

    if prior_state is not None:
        updates.append("prior_state = ?")
        params.append(prior_state)
    if current_section is not None:
        updates.append("current_section = ?")
        params.append(current_section)
    if current_turn_index is not None:
        updates.append("current_turn_index = ?")
        params.append(current_turn_index)
    if degraded_flags is not None:
        updates.append("degraded_flags_json = ?")
        params.append(_dumps_list(degraded_flags))
    if token_budget_used is not None:
        updates.append("token_budget_used = ?")
        params.append(token_budget_used)
    if started_at is not None:
        updates.append("started_at = ?")
        params.append(started_at)

    if ended or state in ("completed", "cancelled", "failed"):
        effective_ended = ended_at or now
        updates.append("ended_at = ?")
        params.append(effective_ended)
    elif ended_at is not None:
        updates.append("ended_at = ?")
        params.append(ended_at)

    params.extend([session_id, username])
    query = f"UPDATE interview_sessions SET {', '.join(updates)} WHERE id = ? AND username = ?"

    with db:
        cur = db.execute(query, params)
        if cur.rowcount == 0:
            return None

    return get_session(session_id, username, conn=conn)


def list_user_sessions(
    username: str,
    limit: int = 50,
    offset: int = 0,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """List all interview sessions owned by user, joined with job title and report band."""
    init_interview_tables(conn)
    db = conn or get_connection()
    query = """
        SELECT
            s.id,
            s.username,
            s.job_id,
            s.resume_version_id,
            s.application_id,
            s.interview_mode,
            s.duration_minutes,
            s.difficulty,
            s.input_mode,
            s.voice_enabled,
            s.state,
            s.current_section,
            s.current_turn_index,
            s.started_at,
            s.ended_at,
            s.created_at,
            j.title AS job_title,
            j.company_name AS company_name,
            r.readiness_band AS readiness_band,
            r.overall_score AS overall_score
        FROM interview_sessions s
        LEFT JOIN jobs j ON s.job_id = j.id
        LEFT JOIN interview_reports r ON s.id = r.session_id
        WHERE s.username = ?
        ORDER BY s.created_at DESC
        LIMIT ? OFFSET ?
    """
    rows = db.execute(query, (username, limit, offset)).fetchall()
    results = []
    for row in rows:
        d = dict(row)
        d["voice_enabled"] = bool(d.get("voice_enabled", 0))
        results.append(d)
    return results


def delete_session(
    session_id: str,
    username: str,
    scope: str = "all",
    conn: Optional[sqlite3.Connection] = None,
) -> bool:
    """
    Account-scoped transactional deletion supporting scopes:
      - 'all' | 'session': wipes session and cascades to all child tables, deleting raw audio files.
      - 'audio': wipes encrypted audio assets and deletes physical files.
      - 'transcript' | 'transcripts': wipes transcripts and answer segments while preserving scoring.
    """
    init_interview_tables(conn)
    db = conn or get_connection()

    norm_scope = (scope or "all").lower().strip()

    with db:
        db.execute("PRAGMA foreign_keys = ON;")

        # Scope: Audio only
        if norm_scope == "audio":
            rows = db.execute(
                "SELECT encrypted_blob_path FROM interview_audio_assets WHERE session_id = ? AND username = ?",
                (session_id, username),
            ).fetchall()
            for r in rows:
                path = r["encrypted_blob_path"]
                if path and os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
            cur = db.execute(
                "DELETE FROM interview_audio_assets WHERE session_id = ? AND username = ?",
                (session_id, username),
            )
            return cur.rowcount > 0

        # Scope: Transcript only
        if norm_scope in ("transcript", "transcripts"):
            db.execute(
                "DELETE FROM interview_answer_segments WHERE session_id = ? AND username = ?",
                (session_id, username),
            )
            cur = db.execute(
                "UPDATE interview_turns SET candidate_transcript = NULL, transcription_flagged_by_user = 0 WHERE session_id = ? AND username = ?",
                (session_id, username),
            )
            return cur.rowcount > 0

        # Scope: Full session deletion
        # 1. Clean audio files on disk
        rows = db.execute(
            "SELECT encrypted_blob_path FROM interview_audio_assets WHERE session_id = ? AND username = ?",
            (session_id, username),
        ).fetchall()
        for r in rows:
            path = r["encrypted_blob_path"]
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass

        # 2. Delete child records explicitly for guaranteed cleanup across all engines
        db.execute("DELETE FROM interview_answer_segments WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_audio_assets WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_consents WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_model_calls WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_reports WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_evaluations WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_code_runs WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_turns WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_source_evidence WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_questions WHERE session_id = ? AND username = ?", (session_id, username))
        db.execute("DELETE FROM interview_plans WHERE session_id = ? AND username = ?", (session_id, username))

        # 3. Delete parent session
        cur = db.execute(
            "DELETE FROM interview_sessions WHERE id = ? AND username = ?",
            (session_id, username),
        )
        return cur.rowcount > 0


# ── 2. Plans CRUD ─────────────────────────────────────────────────────────────

def save_plan(
    session_id: str,
    username: str,
    plan_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Save or update an interview plan for a session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    plan_id = plan_data.get("id") or f"plan_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT INTO interview_plans (
                id, session_id, username, competency_matrix_json,
                section_allocations_json, plan_version, prompt_version,
                model_id, finalized_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                competency_matrix_json = excluded.competency_matrix_json,
                section_allocations_json = excluded.section_allocations_json,
                plan_version = excluded.plan_version,
                prompt_version = excluded.prompt_version,
                model_id = excluded.model_id,
                finalized_at = excluded.finalized_at
        """, (
            plan_id,
            session_id,
            username,
            _dumps_list(plan_data.get("competency_matrix", [])),
            _dumps_list(plan_data.get("section_allocations", [])),
            plan_data.get("plan_version", "v1.0.0"),
            plan_data.get("prompt_version", "v1.0.0"),
            plan_data.get("model_id", ""),
            plan_data.get("finalized_at"),
            plan_data.get("created_at") or now,
        ))

    return get_plan(session_id, username, conn=conn)  # type: ignore


def get_plan(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve interview plan for a session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM interview_plans WHERE session_id = ? AND username = ?",
        (session_id, username),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["competency_matrix"] = _loads(d.get("competency_matrix_json"), [])
    d["section_allocations"] = _loads(d.get("section_allocations_json"), [])
    return d


# ── 3. Questions CRUD ─────────────────────────────────────────────────────────

def save_questions(
    session_id: str,
    username: str,
    questions: List[Dict[str, Any]],
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Save question cards for a session."""
    init_interview_tables(conn)
    db = conn or get_connection()

    with db:
        for q in questions:
            qid = q.get("id") or f"q_{uuid.uuid4().hex[:10]}"
            has_hints = 1 if "hints" in q else 0
            db.execute("""
                INSERT INTO interview_questions (
                    id, session_id, username, plan_id, section_name, order_index,
                    question_type, competencies_json, difficulty, prompt_text,
                    allowed_clarifications_json, expected_answer_elements_json,
                    common_errors_json, follow_up_rules_json, maximum_follow_ups,
                    time_limit_seconds, score_weights_json, weights_locked_at,
                    source_ids_json, source_confidence, catalog_problem_id,
                    answer_key_visibility, hints_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    plan_id = excluded.plan_id,
                    section_name = excluded.section_name,
                    order_index = excluded.order_index,
                    question_type = excluded.question_type,
                    competencies_json = excluded.competencies_json,
                    difficulty = excluded.difficulty,
                    prompt_text = excluded.prompt_text,
                    allowed_clarifications_json = excluded.allowed_clarifications_json,
                    expected_answer_elements_json = excluded.expected_answer_elements_json,
                    common_errors_json = excluded.common_errors_json,
                    follow_up_rules_json = excluded.follow_up_rules_json,
                    maximum_follow_ups = excluded.maximum_follow_ups,
                    time_limit_seconds = excluded.time_limit_seconds,
                    score_weights_json = excluded.score_weights_json,
                    weights_locked_at = excluded.weights_locked_at,
                    source_ids_json = excluded.source_ids_json,
                    source_confidence = excluded.source_confidence,
                    catalog_problem_id = excluded.catalog_problem_id,
                    answer_key_visibility = excluded.answer_key_visibility,
                    hints_json = CASE
                        WHEN ? THEN excluded.hints_json
                        ELSE interview_questions.hints_json
                    END
            """, (
                qid,
                session_id,
                username,
                q.get("plan_id"),
                q.get("section_name", "role_technical"),
                int(q.get("order_index", 0)),
                q.get("question_type", "role_technical"),
                _dumps_list(q.get("competencies", [])),
                q.get("difficulty", "realistic"),
                q.get("prompt_text", ""),
                _dumps_list(q.get("allowed_clarifications", [])),
                _dumps_list(q.get("expected_answer_elements", [])),
                _dumps_list(q.get("common_errors", [])),
                _dumps_list(q.get("follow_up_rules", [])),
                int(q.get("maximum_follow_ups", 2)),
                int(q.get("time_limit_seconds", 300)),
                _dumps(q.get("score_weights", {})),
                q.get("weights_locked_at"),
                _dumps_list(q.get("source_ids", [])),
                q.get("source_confidence", "Generated"),
                q.get("catalog_problem_id"),
                q.get("answer_key_visibility", "hidden"),
                _dumps_list(q.get("hints", [])),
                has_hints,
            ))

    return get_questions(session_id, username, include_evaluator_only=True, conn=conn)


def save_question(
    session_id: str,
    username: str,
    question: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Persist a single question card (including hints) and return it."""
    qid = question.get("id") or f"q_{uuid.uuid4().hex[:10]}"
    payload = dict(question)
    payload["id"] = qid
    save_questions(session_id, username, [payload], conn=conn)
    return get_question(qid, session_id, username, include_evaluator_only=True, conn=conn)


def save_plan_questions(
    session_id: str,
    username: str,
    questions: List[Dict[str, Any]],
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Save plan question cards for a session (alias for save_questions)."""
    return save_questions(session_id, username, questions, conn=conn)


def get_question(
    question_id: str,
    session_id: str,
    username: str,
    include_evaluator_only: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve a single question card scoped by session and username."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM interview_questions WHERE id = ? AND session_id = ? AND username = ?",
        (question_id, session_id, username),
    ).fetchone()
    return _format_question(row, include_evaluator_only=include_evaluator_only)


def get_user_attempted_catalog_ids(
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> set[str]:
    """Return catalog problem IDs previously assigned or run by this user."""
    init_interview_tables(conn)
    db = conn or get_connection()
    q_rows = db.execute(
        """
        SELECT DISTINCT catalog_problem_id
        FROM interview_questions
        WHERE username = ?
          AND catalog_problem_id IS NOT NULL
          AND TRIM(catalog_problem_id) != ''
        """,
        (username,),
    ).fetchall()
    ids = {
        str(r["catalog_problem_id"]).strip()
        for r in q_rows
        if r["catalog_problem_id"]
    }
    run_rows = db.execute(
        """
        SELECT DISTINCT problem_id
        FROM interview_code_runs
        WHERE username = ?
          AND problem_id IS NOT NULL
          AND TRIM(problem_id) != ''
        """,
        (username,),
    ).fetchall()
    ids.update(
        str(r["problem_id"]).strip()
        for r in run_rows
        if r["problem_id"]
    )
    return ids


def get_questions(
    session_id: str,
    username: str,
    include_evaluator_only: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """
    Retrieve all questions for a session ordered by order_index.
    If include_evaluator_only is False, expected_answer_elements and common_errors
    are strictly stripped to prevent answer key leaks to models or candidates.
    """
    init_interview_tables(conn)
    db = conn or get_connection()
    rows = db.execute(
        "SELECT * FROM interview_questions WHERE session_id = ? AND username = ? ORDER BY order_index ASC",
        (session_id, username),
    ).fetchall()
    return [_format_question(r, include_evaluator_only=include_evaluator_only) for r in rows if r]


def get_active_question(
    session_id: str,
    username: str,
    order_index: Optional[int] = None,
    include_evaluator_only: bool = False,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve active question by order_index or current session cursor."""
    init_interview_tables(conn)
    db = conn or get_connection()

    if order_index is None:
        sess = get_session(session_id, username, conn=conn)
        order_index = sess.get("current_turn_index", 0) if sess else 0

    row = db.execute(
        "SELECT * FROM interview_questions WHERE session_id = ? AND username = ? AND order_index = ?",
        (session_id, username, order_index),
    ).fetchone()

    # Fallback to first available question if exact index doesn't match
    if not row:
        row = db.execute(
            "SELECT * FROM interview_questions WHERE session_id = ? AND username = ? ORDER BY order_index ASC LIMIT 1",
            (session_id, username),
        ).fetchone()

    return _format_question(row, include_evaluator_only=include_evaluator_only)


# ── 4. Source Evidence CRUD ───────────────────────────────────────────────────

def save_source_evidence(
    session_id: str,
    username: str,
    evidence_items: List[Dict[str, Any]],
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Save retrieved external / internal source evidence for an interview session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()

    with db:
        for ev in evidence_items:
            eid = ev.get("id") or f"evi_{uuid.uuid4().hex[:10]}"
            db.execute("""
                INSERT OR REPLACE INTO interview_source_evidence (
                    id, session_id, username, source_id, provider, source_type,
                    url, title, author_or_community, published_at, claimed_interview_at,
                    date_kind, company, role, location, interview_stage,
                    short_excerpt, content_hash, confidence_score, confidence_label,
                    retrieved_at, retention_expiry, usage_permission, removal_status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                eid,
                session_id,
                username,
                ev.get("source_id", eid),
                ev.get("provider", "unknown"),
                ev.get("source_type", "web"),
                ev.get("url"),
                ev.get("title"),
                ev.get("author_or_community"),
                ev.get("published_at"),
                ev.get("claimed_interview_at"),
                ev.get("date_kind", "unknown"),
                ev.get("company"),
                ev.get("role"),
                ev.get("location"),
                ev.get("interview_stage"),
                ev.get("short_excerpt"),
                ev.get("content_hash"),
                float(ev.get("confidence_score", 0.5)),
                ev.get("confidence_label", "Generated"),
                ev.get("retrieved_at", now),
                ev.get("retention_expiry"),
                ev.get("usage_permission", "discovery_only"),
                ev.get("removal_status", "active"),
            ))

    return get_source_evidence(session_id, username, conn=conn)


def get_source_evidence(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Retrieve normalized source evidence for a session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    rows = db.execute(
        "SELECT * FROM interview_source_evidence WHERE session_id = ? AND username = ? AND removal_status = 'active' ORDER BY confidence_score DESC",
        (session_id, username),
    ).fetchall()
    return [dict(r) for r in rows]


# ── 5. Turns CRUD ─────────────────────────────────────────────────────────────

def record_turn(
    session_id: str,
    username: str,
    turn_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Record an interviewer or candidate turn in the interview timeline."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    turn_id = turn_data.get("id") or f"turn_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT INTO interview_turns (
                id, session_id, username, question_id, turn_index,
                section_name, spoken_text, displayed_text, question_type,
                time_limit_seconds, candidate_transcript, transcript_confidence,
                transcription_flagged_by_user, candidate_code, candidate_diagram_text,
                clarification_requests_json, hints_given_json, follow_up_questions_json,
                evaluation_status, source_references_json, started_at, submitted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            turn_id,
            session_id,
            username,
            turn_data.get("question_id", ""),
            int(turn_data.get("turn_index", 0)),
            turn_data.get("section_name", "role_technical"),
            turn_data.get("spoken_text", ""),
            turn_data.get("displayed_text", turn_data.get("spoken_text", "")),
            turn_data.get("question_type", "role_technical"),
            int(turn_data.get("time_limit_seconds", 300)),
            turn_data.get("candidate_transcript"),
            float(turn_data.get("transcript_confidence", 1.0)),
            int(bool(turn_data.get("transcription_flagged_by_user", False))),
            turn_data.get("candidate_code"),
            turn_data.get("candidate_diagram_text"),
            _dumps_list(turn_data.get("clarification_requests", [])),
            _dumps_list(turn_data.get("hints_given", [])),
            _dumps_list(turn_data.get("follow_up_questions", [])),
            turn_data.get("evaluation_status", "pending"),
            _dumps_list(turn_data.get("source_references", [])),
            turn_data.get("started_at") or now,
            turn_data.get("submitted_at"),
        ))

    return get_turn(turn_id, session_id, username, conn=conn)  # type: ignore


def update_turn(
    turn_id: str,
    session_id: str,
    username: str,
    update_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Update candidate transcript, code submission, flags, or evaluation status."""
    init_interview_tables(conn)
    db = conn or get_connection()

    updates = []
    params: List[Any] = []

    field_map = {
        "candidate_transcript": ("candidate_transcript = ?", lambda v: v),
        "transcript_confidence": ("transcript_confidence = ?", float),
        "transcription_flagged_by_user": ("transcription_flagged_by_user = ?", lambda v: int(bool(v))),
        "candidate_code": ("candidate_code = ?", lambda v: v),
        "candidate_diagram_text": ("candidate_diagram_text = ?", lambda v: v),
        "evaluation_status": ("evaluation_status = ?", lambda v: v),
        "submitted_at": ("submitted_at = ?", lambda v: v),
        "clarification_requests": ("clarification_requests_json = ?", _dumps_list),
        "hints_given": ("hints_given_json = ?", _dumps_list),
        "follow_up_questions": ("follow_up_questions_json = ?", _dumps_list),
        "source_references": ("source_references_json = ?", _dumps_list),
    }

    for key, (sql_frag, transform) in field_map.items():
        if key in update_data:
            updates.append(sql_frag)
            params.append(transform(update_data[key]))

    if not updates:
        return get_turn(turn_id, session_id, username, conn=conn)

    params.extend([turn_id, session_id, username])
    query = f"UPDATE interview_turns SET {', '.join(updates)} WHERE id = ? AND session_id = ? AND username = ?"

    with db:
        cur = db.execute(query, params)
        if cur.rowcount == 0:
            return None

    return get_turn(turn_id, session_id, username, conn=conn)


def get_turn(
    turn_id: str,
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve turn by id strictly scoped to the session and user."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM interview_turns WHERE id = ? AND session_id = ? AND username = ?",
        (turn_id, session_id, username),
    ).fetchone()
    return _format_turn(row)


def list_turns(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """List all turns for an interview session in chronological sequence."""
    init_interview_tables(conn)
    db = conn or get_connection()
    rows = db.execute(
        "SELECT * FROM interview_turns WHERE session_id = ? AND username = ? ORDER BY turn_index ASC",
        (session_id, username),
    ).fetchall()
    return [_format_turn(r) for r in rows if r]


# ── 6. Answer Segments CRUD ───────────────────────────────────────────────────

def record_answer_segment(
    session_id: str,
    turn_id: str,
    username: str,
    segment_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Record an individual interim or final speech caption segment."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    seg_id = segment_data.get("id") or f"seg_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT INTO interview_answer_segments (
                id, session_id, turn_id, username, segment_index,
                speaker, raw_text, confidence, start_ms, end_ms, is_final, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            seg_id,
            session_id,
            turn_id,
            username,
            int(segment_data.get("segment_index", 0)),
            segment_data.get("speaker", "candidate"),
            segment_data.get("raw_text", ""),
            float(segment_data.get("confidence", 1.0)),
            int(segment_data.get("start_ms", 0)),
            int(segment_data.get("end_ms", 0)),
            int(bool(segment_data.get("is_final", True))),
            segment_data.get("created_at", now),
        ))

    return segment_data


def list_answer_segments(
    turn_id: str,
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """List speech segments belonging to a specific turn."""
    init_interview_tables(conn)
    db = conn or get_connection()
    rows = db.execute(
        "SELECT * FROM interview_answer_segments WHERE turn_id = ? AND session_id = ? AND username = ? ORDER BY segment_index ASC",
        (turn_id, session_id, username),
    ).fetchall()
    results = []
    for r in rows:
        d = dict(r)
        d["is_final"] = bool(d.get("is_final", 1))
        results.append(d)
    return results


# ── 7. Code Runs CRUD ─────────────────────────────────────────────────────────

def save_code_run(
    session_id: str,
    username: str,
    code_run_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Save code execution result (custom test or final submission)."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    run_id = code_run_data.get("id") or f"run_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT INTO interview_code_runs (
                id, session_id, turn_id, username, problem_id, language,
                source_code, is_submission, compile_ok, compile_output,
                visible_passed, visible_total, hidden_passed, hidden_total,
                runtime_ms, memory_kb, stated_time_complexity,
                stated_space_complexity, approach_explanation, error_summary,
                sandbox_backend, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            run_id,
            session_id,
            code_run_data.get("turn_id"),
            username,
            code_run_data.get("problem_id", ""),
            code_run_data.get("language", "python"),
            code_run_data.get("source_code", ""),
            int(bool(code_run_data.get("is_submission", False))),
            int(bool(code_run_data.get("compile_ok", True))),
            code_run_data.get("compile_output", ""),
            int(code_run_data.get("visible_passed", 0)),
            int(code_run_data.get("visible_total", 0)),
            int(code_run_data.get("hidden_passed", 0)),
            int(code_run_data.get("hidden_total", 0)),
            int(code_run_data.get("runtime_ms", 0)),
            int(code_run_data.get("memory_kb", 0)),
            code_run_data.get("stated_time_complexity"),
            code_run_data.get("stated_space_complexity"),
            code_run_data.get("approach_explanation"),
            code_run_data.get("error_summary"),
            code_run_data.get("sandbox_backend", "auto"),
            code_run_data.get("created_at") or now,
        ))

    return get_code_run(run_id, session_id, username, conn=conn)  # type: ignore


def get_code_run(
    run_id: str,
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve code run execution record."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM interview_code_runs WHERE id = ? AND session_id = ? AND username = ?",
        (run_id, session_id, username),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["is_submission"] = bool(d.get("is_submission", 0))
    d["compile_ok"] = bool(d.get("compile_ok", 1))
    return d


def get_code_runs(
    session_id: str,
    username: str,
    turn_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Retrieve all code runs for an interview session, optionally filtered by turn."""
    init_interview_tables(conn)
    db = conn or get_connection()
    if turn_id:
        rows = db.execute(
            "SELECT * FROM interview_code_runs WHERE session_id = ? AND username = ? AND turn_id = ? ORDER BY created_at DESC",
            (session_id, username, turn_id),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM interview_code_runs WHERE session_id = ? AND username = ? ORDER BY created_at DESC",
            (session_id, username),
        ).fetchall()

    results = []
    for r in rows:
        d = dict(r)
        d["is_submission"] = bool(d.get("is_submission", 0))
        d["compile_ok"] = bool(d.get("compile_ok", 1))
        results.append(d)
    return results


# ── 8. Evaluations CRUD ───────────────────────────────────────────────────────

def save_evaluation(
    session_id: str,
    username: str,
    eval_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Save an anchored rubric evaluation for a turn."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    eval_id = eval_data.get("id") or f"eval_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT OR REPLACE INTO interview_evaluations (
                id, session_id, turn_id, question_id, username,
                rubric_scores_json, weighted_score, strengths_json,
                gaps_json, contradictions_json, recommended_follow_up,
                evaluation_confidence, second_pass_triggered, second_pass_reason,
                not_scorable_dimensions_json, prompt_version, rubric_version,
                evaluator_version, model_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            eval_id,
            session_id,
            eval_data.get("turn_id", ""),
            eval_data.get("question_id", ""),
            username,
            _dumps_list(eval_data.get("rubric_scores", [])),
            float(eval_data.get("weighted_score", 0.0)),
            _dumps_list(eval_data.get("strengths", [])),
            _dumps_list(eval_data.get("gaps", [])),
            _dumps_list(eval_data.get("contradictions", [])),
            eval_data.get("recommended_follow_up"),
            eval_data.get("evaluation_confidence", "high"),
            int(bool(eval_data.get("second_pass_triggered", False))),
            eval_data.get("second_pass_reason"),
            _dumps_list(eval_data.get("not_scorable_dimensions", [])),
            eval_data.get("prompt_version", "v1.0.0"),
            eval_data.get("rubric_version", "v1.0.0"),
            eval_data.get("evaluator_version", "v1.0.0"),
            eval_data.get("model_id", ""),
            eval_data.get("created_at") or now,
        ))

    row = db.execute(
        "SELECT * FROM interview_evaluations WHERE id = ? AND session_id = ? AND username = ?",
        (eval_id, session_id, username),
    ).fetchone()
    return _format_evaluation(row)  # type: ignore


def get_evaluations(
    session_id: str,
    username: str,
    question_id: Optional[str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Retrieve rubric evaluations for a session, optionally filtered by question."""
    init_interview_tables(conn)
    db = conn or get_connection()
    if question_id:
        rows = db.execute(
            "SELECT * FROM interview_evaluations WHERE session_id = ? AND username = ? AND question_id = ? ORDER BY created_at ASC",
            (session_id, username, question_id),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM interview_evaluations WHERE session_id = ? AND username = ? ORDER BY created_at ASC",
            (session_id, username),
        ).fetchall()

    return [_format_evaluation(r) for r in rows if r]


# ── 9. Reports CRUD ───────────────────────────────────────────────────────────

def save_report(
    session_id: str,
    username: str,
    report_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Save or replace the defensible coaching report for an interview session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    rep_id = report_data.get("id") or f"rep_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT OR REPLACE INTO interview_reports (
                id, session_id, username, readiness_band, overall_score,
                section_scores_json, strongest_evidence_json, biggest_gaps_json,
                question_feedback_json, seven_day_plan_json,
                resume_profile_suggestions_json, leetcode_practice_links_json,
                source_summary_json, limitations_json, report_version,
                prompt_version, rubric_version, evaluator_version, generated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            rep_id,
            session_id,
            username,
            report_data.get("readiness_band", "Developing"),
            report_data.get("overall_score"),
            _dumps(report_data.get("section_scores", {})),
            _dumps_list(report_data.get("strongest_evidence", [])),
            _dumps_list(report_data.get("biggest_gaps", [])),
            _dumps_list(report_data.get("question_feedback", [])),
            _dumps_list(report_data.get("seven_day_plan", [])),
            _dumps_list(report_data.get("resume_profile_suggestions", [])),
            _dumps_list(report_data.get("leetcode_practice_links", [])),
            _dumps_list(report_data.get("source_summary", [])),
            _dumps_list(report_data.get("limitations", [])),
            report_data.get("report_version", "v1.0.0"),
            report_data.get("prompt_version", "v1.0.0"),
            report_data.get("rubric_version", "v1.0.0"),
            report_data.get("evaluator_version", "v1.0.0"),
            report_data.get("generated_at") or now,
        ))

    return get_report(session_id, username, conn=conn)  # type: ignore


def get_report(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve coaching report for a session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM interview_reports WHERE session_id = ? AND username = ?",
        (session_id, username),
    ).fetchone()
    return _format_report(row)


# ── 10. Model Calls Telemetry CRUD ────────────────────────────────────────────

def log_model_call(
    session_id: str,
    username: str,
    call_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Audit log an NVIDIA NIM or model call telemetry record (strictly excludes keys and PII)."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    call_id = call_data.get("id") or f"call_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT INTO interview_model_calls (
                id, session_id, username, task_name, idempotency_key,
                model_id, prompt_version, prompt_tokens, completion_tokens,
                latency_ms, status, repair_attempted, error_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            call_id,
            session_id,
            username,
            call_data.get("task_name", "unknown"),
            call_data.get("idempotency_key", f"idemp_{uuid.uuid4().hex[:12]}"),
            call_data.get("model_id", ""),
            call_data.get("prompt_version", "v1.0.0"),
            int(call_data.get("prompt_tokens", 0)),
            int(call_data.get("completion_tokens", 0)),
            int(call_data.get("latency_ms", 0)),
            call_data.get("status", "success"),
            int(bool(call_data.get("repair_attempted", False))),
            call_data.get("error_code"),
            call_data.get("created_at") or now,
        ))

    row = db.execute(
        "SELECT * FROM interview_model_calls WHERE id = ? AND session_id = ? AND username = ?",
        (call_id, session_id, username),
    ).fetchone()
    return dict(row) if row else call_data


# ── 11. Consents CRUD ─────────────────────────────────────────────────────────

def save_consent(
    session_id: str,
    username: str,
    consent_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Save or update candidate privacy and mic/audio recording consent preferences."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()

    with db:
        # Check if consent record already exists for this session and user
        existing = db.execute(
            "SELECT id FROM interview_consents WHERE session_id = ? AND username = ?",
            (session_id, username),
        ).fetchone()

        cid = existing["id"] if existing else (consent_data.get("id") or f"cns_{uuid.uuid4().hex[:10]}")

        db.execute("""
            INSERT INTO interview_consents (
                id, session_id, username, mic_consent, recording_consent,
                audio_retention_policy, transcript_retention_policy, consented_at, revoked_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                mic_consent = excluded.mic_consent,
                recording_consent = excluded.recording_consent,
                audio_retention_policy = excluded.audio_retention_policy,
                transcript_retention_policy = excluded.transcript_retention_policy,
                revoked_at = excluded.revoked_at
        """, (
            cid,
            session_id,
            username,
            int(bool(consent_data.get("mic_consent", False))),
            int(bool(consent_data.get("recording_consent", False))),
            consent_data.get("audio_retention_policy", "none"),
            consent_data.get("transcript_retention_policy", "session"),
            consent_data.get("consented_at") or now,
            consent_data.get("revoked_at"),
        ))

    return get_consent(session_id, username, conn=conn)  # type: ignore


def get_consent(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve consent choices for a session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM interview_consents WHERE session_id = ? AND username = ?",
        (session_id, username),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["mic_consent"] = bool(d.get("mic_consent", 0))
    d["recording_consent"] = bool(d.get("recording_consent", 0))
    return d


# ── 12. Audio Assets CRUD ─────────────────────────────────────────────────────

def save_audio_asset(
    session_id: str,
    username: str,
    asset_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Record an encrypted audio blob asset."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    aid = asset_data.get("id") or f"aud_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT INTO interview_audio_assets (
                id, session_id, turn_id, username, encrypted_blob_path,
                mime_type, duration_ms, encryption_key_id, retention_expiry,
                deleted_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            aid,
            session_id,
            asset_data.get("turn_id"),
            username,
            asset_data.get("encrypted_blob_path", ""),
            asset_data.get("mime_type", "audio/webm"),
            int(asset_data.get("duration_ms", 0)),
            asset_data.get("encryption_key_id", "primary"),
            asset_data.get("retention_expiry"),
            asset_data.get("deleted_at"),
            asset_data.get("created_at") or now,
        ))

    row = db.execute(
        "SELECT * FROM interview_audio_assets WHERE id = ? AND session_id = ? AND username = ?",
        (aid, session_id, username),
    ).fetchone()
    return dict(row) if row else asset_data


def get_audio_assets(
    session_id: str,
    username: str,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """Retrieve audio asset records for a session."""
    init_interview_tables(conn)
    db = conn or get_connection()
    rows = db.execute(
        "SELECT * FROM interview_audio_assets WHERE session_id = ? AND username = ? AND deleted_at IS NULL ORDER BY created_at ASC",
        (session_id, username),
    ).fetchall()
    return [dict(r) for r in rows]


# ── 13 & 14. Question Catalog & Source Links CRUD ────────────────────────────

def upsert_catalog_problem(
    problem_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Insert or update a problem in the curated question catalog."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    pid = problem_data["problem_id"]

    with db:
        db.execute("""
            INSERT INTO question_catalog (
                problem_id, owned_prompt, title, topic, subtopics_json,
                difficulty, expected_time_minutes, constraints_json,
                examples_json, solution_outline, complexity_targets_json,
                edge_cases_json, hidden_tests_json, starter_code_json,
                embedding_json, company_pattern_tags_json, role_tags_json,
                is_verified, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(problem_id) DO UPDATE SET
                owned_prompt = excluded.owned_prompt,
                title = excluded.title,
                topic = excluded.topic,
                subtopics_json = excluded.subtopics_json,
                difficulty = excluded.difficulty,
                expected_time_minutes = excluded.expected_time_minutes,
                constraints_json = excluded.constraints_json,
                examples_json = excluded.examples_json,
                solution_outline = excluded.solution_outline,
                complexity_targets_json = excluded.complexity_targets_json,
                edge_cases_json = excluded.edge_cases_json,
                hidden_tests_json = excluded.hidden_tests_json,
                starter_code_json = excluded.starter_code_json,
                embedding_json = excluded.embedding_json,
                company_pattern_tags_json = excluded.company_pattern_tags_json,
                role_tags_json = excluded.role_tags_json,
                is_verified = excluded.is_verified
        """, (
            pid,
            problem_data.get("owned_prompt", ""),
            problem_data.get("title", ""),
            problem_data.get("topic", "General"),
            _dumps_list(problem_data.get("subtopics", [])),
            problem_data.get("difficulty", "medium"),
            int(problem_data.get("expected_time_minutes", 20)),
            _dumps_list(problem_data.get("constraints", [])),
            _dumps_list(problem_data.get("examples", [])),
            problem_data.get("solution_outline", ""),
            _dumps(problem_data.get("complexity_targets", {})),
            _dumps_list(problem_data.get("edge_cases", [])),
            _dumps_list(problem_data.get("hidden_tests", [])),
            _dumps(problem_data.get("starter_code", {})),
            _dumps_list(problem_data.get("embedding", [])),
            _dumps_list(problem_data.get("company_pattern_tags", [])),
            _dumps_list(problem_data.get("role_tags", [])),
            int(bool(problem_data.get("is_verified", True))),
            problem_data.get("created_at") or now,
        ))

    return get_catalog_problem(pid, include_hidden_tests=True, conn=conn)  # type: ignore


def get_catalog_problem(
    problem_id: str,
    include_hidden_tests: bool = True,
    conn: Optional[sqlite3.Connection] = None,
) -> Optional[Dict[str, Any]]:
    """Retrieve catalog problem by ID with associated practice source links."""
    init_interview_tables(conn)
    db = conn or get_connection()
    row = db.execute(
        "SELECT * FROM question_catalog WHERE problem_id = ?",
        (problem_id,),
    ).fetchone()
    if not row:
        return None

    prob = _format_catalog_problem(row, include_hidden_tests=include_hidden_tests)
    if not prob:
        return None

    # Attach canonical practice source links
    links = db.execute(
        "SELECT * FROM question_source_links WHERE problem_id = ? AND curator_approved = 1",
        (problem_id,),
    ).fetchall()
    prob["source_links"] = [dict(lnk) for lnk in links]
    return prob


def list_catalog_problems(
    topic: Optional[str] = None,
    difficulty: Optional[str] = None,
    limit: int = 50,
    conn: Optional[sqlite3.Connection] = None,
) -> List[Dict[str, Any]]:
    """List catalog problems with optional topic and difficulty filters."""
    init_interview_tables(conn)
    db = conn or get_connection()
    clauses = ["is_verified = 1"]
    params: List[Any] = []

    if topic:
        clauses.append("topic = ?")
        params.append(topic)
    if difficulty:
        clauses.append("difficulty = ?")
        params.append(difficulty)

    query = f"SELECT * FROM question_catalog WHERE {' AND '.join(clauses)} ORDER BY problem_id ASC LIMIT ?"
    params.append(limit)

    rows = db.execute(query, params).fetchall()
    return [_format_catalog_problem(r, include_hidden_tests=False) for r in rows if r]


def upsert_question_source_link(
    link_data: Dict[str, Any],
    conn: Optional[sqlite3.Connection] = None,
) -> Dict[str, Any]:
    """Insert or update a practice link (e.g. canonical LeetCode link) for a catalog problem."""
    init_interview_tables(conn)
    db = conn or get_connection()
    now = _utc_now_iso()
    lid = link_data.get("id") or f"lnk_{uuid.uuid4().hex[:10]}"

    with db:
        db.execute("""
            INSERT INTO question_source_links (
                id, problem_id, destination_name, canonical_url,
                difficulty, attribution_label, curator_approved, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                destination_name = excluded.destination_name,
                canonical_url = excluded.canonical_url,
                difficulty = excluded.difficulty,
                attribution_label = excluded.attribution_label,
                curator_approved = excluded.curator_approved
        """, (
            lid,
            link_data["problem_id"],
            link_data.get("destination_name", "LeetCode"),
            link_data["canonical_url"],
            link_data.get("difficulty", "medium"),
            link_data.get("attribution_label", "Similar LeetCode Problem"),
            int(bool(link_data.get("curator_approved", True))),
            link_data.get("created_at") or now,
        ))

    row = db.execute("SELECT * FROM question_source_links WHERE id = ?", (lid,)).fetchone()
    return dict(row) if row else link_data
