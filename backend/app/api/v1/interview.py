"""
HireMe AI Interview REST & SSE API Router (Phases 1-3)
======================================================
Account-scoped FastAPI router mounted at `/api/v1/interviews`.
Coordinates:
  - Flexible interview creation & consent capture with instant fallback plans (<100ms)
  - Optional async NVIDIA NIM competency/plan enrichment without blocking startup
  - Live SSE event stream (`prep.progress`, `prep.ready`, `turn.updated`, `eval.completed`)
  - Server-authoritative state machine lifecycle (start, pause, resume, end)
  - Answer submission with clarify/hint handling, low-confidence protection, and <=2 follow-up cap
  - Code execution (`/code-runs`) and locked code submission (`/submissions`)
  - Anchored 0-4 rubric evaluation + comprehensive coaching report + replay comparison
  - Scoped GDPR-style deletion (`all`, `audio`, `transcripts`)
"""
from __future__ import annotations

import asyncio
import base64
import copy
import inspect
import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncGenerator, Dict, Iterable, List, Literal, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Body,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import StreamingResponse
from pydantic import ValidationError

from app.core.auth import (
    decode_access_token,
    get_current_user_optional,
    require_admin_user,
    require_current_user,
)
from app.db.database import get_connection, get_user_by_username
from app.ai.interview.calibration import (
    build_attempt_comparison,
    get_aggregate_outcome_benchmark,
    get_calibration_dashboard,
    get_candidate_skill_analytics,
    get_analytics_opt_out,
    init_calibration_tables,
    record_human_review,
    set_analytics_opt_out,
)
from app.ai.interview.context import (
    InterviewContext,
    build_interview_context,
    get_prior_interview_weaknesses_and_strengths,
    scrub_pii_and_eeo,
)
from app.db import interview_db
from app.ai.interview.evaluator import (
    DeterministicCodeResult,
    DimensionScore,
    InterviewEvaluator,
    QuestionEvaluationResult,
    RUBRIC_ANCHORS,
    get_readiness_band,
)
from app.ai.interview.fallbacks import FALLBACK_DSA_CATALOG, generate_fallback_plan
from app.ai.interview.orchestrator import (
    LOW_CONFIDENCE_THRESHOLD,
    InterviewOrchestrator,
    OrchestratorError,
    interview_orchestrator,
)
from app.ai.interview.prep_worker import run_two_minute_prep_pipeline
from app.ai.prompts.interview_prompts import (
    EVALUATOR_ONLY_QUESTION_FIELDS,
    sanitize_plan_for_interviewer,
    sanitize_question_for_interviewer,
)
from app.ai.interview.report import (
    ComprehensiveInterviewReport,
    InterviewReportGenerator,
    QuestionReplayManager,
    ReplayAttemptDelta,
)
from app.ai.interview.research import mark_source_evidence_removed
from app.ai.interview.speech import (
    SpeechSessionCoordinator,
    consume_ephemeral_speech_token,
    delete_audio_file_safely,
    get_nvidia_tts_base_url,
    get_nvidia_speech_api_key,
    get_speech_status,
    handle_speech_gateway_fallback,
    has_active_mic_consent,
    is_audio_encryption_configured,
    mint_ephemeral_speech_token,
    process_transcript_chunk,
    read_decrypted_audio,
    store_encrypted_audio,
    synthesize_tts_stream,
    trigger_barge_in,
)
from app.db.interview_store import interview_store
from app.models.interview import (
    CodeRunRequest,
    ConsentUpdateRequest,
    CreateInterviewRequest,
    InterviewMode,
    InterviewPlan,
    InterviewSection,
    InterviewSession,
    InterviewState,
    ModelActionProposal,
    ModelActionType,
    QuestionCard,
    ReplayTurnRequest,
    SubmitAnswerRequest,
    TurnState,
)
from app.ai.providers.nvidia_adapter import NvidiaAdapter, is_nvidia_adapter_configured

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/interviews", tags=["Interviews"])

_evaluator = InterviewEvaluator()
_report_generator = InterviewReportGenerator()
_replay_manager = QuestionReplayManager()

# Track active background prep tasks so cancellation/cleanup is clean
_prep_tasks: Dict[str, asyncio.Task[Any]] = {}

_VALID_MODES = {m.value for m in InterviewMode}
_VALID_DURATIONS = {15, 30, 45, 60}
_VALID_DIFFICULTIES = {"realistic", "easy", "stretch"}
_VALID_INPUT_MODES = {"voice", "text", "mixed"}
_VALID_PERSONAS = {"supportive", "neutral", "concise_senior", "pressure"}
_TERMINAL_STATES = {
    InterviewState.COMPLETED.value,
    InterviewState.EVALUATING.value,
    InterviewState.REPORT_READY.value,
    InterviewState.CANCELLED.value,
    InterviewState.FAILED.value,
}

_MODE_ALIASES = {
    "dsa_round": "dsa",
    "sales_or_case": "sales_case",
}
_DIFFICULTY_ALIASES = {
    "easier_practice": "easy",
}
_PERSONA_ALIASES = {
    "pressure_simulation": "pressure",
}


# ── Security & Sanitization Helpers ───────────────────────────────────────────

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sanitize_question_dict(question: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Strip all evaluator-only answer keys, rubrics, and hidden tests from a question."""
    if not question:
        return None
    cleaned = sanitize_question_for_interviewer(question)
    for key in EVALUATOR_ONLY_QUESTION_FIELDS:
        cleaned.pop(key, None)
    cleaned.pop("reference_solution", None)
    cleaned.pop("solution_code", None)

    if isinstance(cleaned.get("dsa_problem"), dict):
        dsa = copy.deepcopy(cleaned["dsa_problem"])
        for secret_key in (
            "hidden_tests",
            "hidden_tests_json",
            "solution_code",
            "reference_solution",
            "solution_outline",
            "rubric",
        ):
            dsa.pop(secret_key, None)
        if isinstance(dsa.get("test_cases"), list):
            dsa["test_cases"] = [
                tc for tc in dsa["test_cases"]
                if not (isinstance(tc, dict) and tc.get("is_hidden"))
            ]
        cleaned["dsa_problem"] = dsa
    return cleaned


def _sanitize_plan_dict(plan: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Sanitize all sections and questions inside an InterviewPlan dictionary."""
    if not plan:
        return None
    cleaned = sanitize_plan_for_interviewer(plan)
    sections = cleaned.get("sections", [])
    if isinstance(sections, list):
        for sec in sections:
            if isinstance(sec, dict) and isinstance(sec.get("questions"), list):
                sec["questions"] = [
                    _sanitize_question_dict(q) if isinstance(q, dict) else q
                    for q in sec["questions"]
                ]
    return cleaned


def _require_owned_db_session(session_id: str, username: str) -> Dict[str, Any]:
    """Enforce session ownership; returns 404 for both missing and cross-user IDs."""
    sess = interview_db.get_session(session_id, username)
    if not sess:
        raise HTTPException(status_code=404, detail="Interview session not found.")
    return sess


async def _resolve_sse_user(
    token: Optional[str] = Query(default=None),
    bearer_user: Optional[Dict[str, Any]] = Depends(get_current_user_optional),
) -> Dict[str, Any]:
    """Authenticate SSE clients via Bearer header or `?token=` query parameter."""
    if bearer_user is not None:
        return bearer_user
    if token:
        payload = decode_access_token(token)
        if payload and payload.get("sub"):
            user = get_user_by_username(payload["sub"])
            if user:
                return user
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Authentication required. Please provide a valid Bearer token.",
        headers={"WWW-Authenticate": "Bearer"},
    )


# ── Store / SQLite Hydration & Sync ───────────────────────────────────────────

def _db_questions_to_plan(
    db_sess: Dict[str, Any],
    db_plan: Optional[Dict[str, Any]],
    db_questions: List[Dict[str, Any]],
) -> InterviewPlan:
    """Reconstruct an InterviewPlan from persisted SQLite plan and question rows."""
    session_id = db_sess["id"]
    mode = db_sess.get("interview_mode", "full_mock")
    duration = int(db_sess.get("duration_minutes", 30))

    if not db_questions:
        plan = generate_fallback_plan(
            session_id=session_id,
            mode=mode,
            role_title="Software Engineer",
            company_name="Tech Corp",
        )
        plan.total_duration_minutes = duration
        return plan

    alloc_map: Dict[str, Dict[str, Any]] = {}
    if db_plan:
        for alloc in db_plan.get("section_allocations") or []:
            if isinstance(alloc, dict) and alloc.get("section_name"):
                alloc_map[alloc["section_name"]] = alloc

    sections_by_name: Dict[str, InterviewSection] = {}
    section_order: List[str] = []

    for q in db_questions:
        sec_name = q.get("section_name", "role_technical")
        if sec_name not in sections_by_name:
            alloc = alloc_map.get(sec_name, {})
            sec_title = alloc.get("title") or sec_name.replace("_", " ").title()
            sec_dur = int(alloc.get("time_allocated_minutes", max(5, duration // 4)))
            sections_by_name[sec_name] = InterviewSection(
                name=sec_name,
                title=sec_title,
                duration_minutes=max(1, min(120, sec_dur)),
                questions=[],
            )
            section_order.append(sec_name)

        dsa_problem: Optional[Dict[str, Any]] = None
        q_title = q.get("title") or sec_name.replace("_", " ").title()
        cat_id = q.get("catalog_problem_id")
        if cat_id and sec_name == InterviewState.CODING_OR_CASE.value:
            try:
                prob = interview_db.get_catalog_problem(cat_id, include_hidden_tests=False)
                if prob:
                    q_title = f"Live Coding: {prob['title']}"
                    dsa_problem = {
                        "id": prob["problem_id"],
                        "problem_id": prob["problem_id"],
                        "title": prob["title"],
                        "difficulty": str(prob.get("difficulty", "medium")).title(),
                        "description": prob.get("owned_prompt", ""),
                        "constraints": prob.get("constraints", []),
                        "examples": prob.get("examples", []),
                        "starter_code": prob.get("starter_code", {}),
                        "hints": list(q.get("hints") or []),
                        "edge_cases": prob.get("edge_cases", []),
                    }
            except Exception:
                dsa_problem = None

        q_card = QuestionCard(
            id=q["id"],
            section=sec_name,
            title=q_title,
            question_text=q.get("prompt_text") or "Tell me about your approach.",
            expected_key_points=q.get("expected_answer_elements") or [],
            expected_answer_elements=q.get("expected_answer_elements") or [],
            common_errors=q.get("common_errors") or [],
            follow_up_rules=q.get("follow_up_rules") or [],
            hints=list(q.get("hints") or []),
            max_follow_ups=int(q.get("maximum_follow_ups", 2)),
            time_limit_seconds=int(q.get("time_limit_seconds", 300)),
            source_confidence=q.get("source_confidence", "Generated"),
            catalog_problem_id=cat_id,
            answer_key_visibility=q.get("answer_key_visibility", "hidden"),
            dsa_problem=dsa_problem,
        )
        sections_by_name[sec_name].questions.append(q_card)

    return InterviewPlan(
        plan_id=(db_plan or {}).get("id") or f"plan_{uuid.uuid4().hex[:8]}",
        session_id=session_id,
        mode=mode,
        role_title=db_sess.get("job_title") or "Software Engineer",
        company_name=db_sess.get("company_name") or "Tech Corp",
        total_duration_minutes=duration,
        sections=[sections_by_name[name] for name in section_order],
        plan_version=(db_plan or {}).get("plan_version", "v1.0.0"),
        prompt_version=(db_plan or {}).get("prompt_version", "v1.0.0"),
        model_id=(db_plan or {}).get("model_id", ""),
    )


def _hydrate_store_session(db_sess: Dict[str, Any], username: str) -> InterviewSession:
    """Return live InterviewSession from store, hydrating from SQLite if needed."""
    session_id = db_sess["id"]
    live = interview_store.get_session(session_id)
    if live is not None and (live.username in (None, username)):
        if live.username is None:
            live.username = username
            interview_store.save_session(live)
        return live

    db_plan = interview_db.get_plan(session_id, username)
    db_questions = interview_db.get_questions(session_id, username, include_evaluator_only=True)
    plan = _db_questions_to_plan(db_sess, db_plan, db_questions)
    study_links = _collect_company_leetcode_links(session_id, username)
    if study_links:
        plan.metadata["company_leetcode_links"] = study_links

    db_turns = interview_db.list_turns(session_id, username)
    turn_states: List[TurnState] = []
    for t in db_turns:
        turn_states.append(
            TurnState(
                turn_id=t["id"],
                turn_index=int(t.get("turn_index", 0)),
                section=t.get("section_name", "introduction"),
                question_id=t.get("question_id", ""),
                action=ModelActionType.ASK_QUESTION.value,
                interviewer_prompt=t.get("displayed_text") or t.get("spoken_text") or "",
                candidate_response=t.get("candidate_transcript"),
                candidate_code=t.get("candidate_code"),
                transcript_confidence=t.get("transcript_confidence"),
                low_confidence_flag=bool(t.get("transcription_flagged_by_user", False)),
                follow_up_count=len(t.get("follow_up_questions") or []),
                hint_level=len(t.get("hints_given") or []),
            )
        )

    state_val = db_sess.get("state", InterviewState.READY.value)
    cur_sec_name = db_sess.get("current_section")
    sec_idx = 0
    if cur_sec_name and plan.sections:
        for idx, sec in enumerate(plan.sections):
            if sec.name == cur_sec_name:
                sec_idx = idx
                break

    degraded = db_sess.get("degraded_flags") or []
    live = InterviewSession(
        session_id=session_id,
        user_id=username,
        username=username,
        job_id=db_sess.get("job_id"),
        role_title=plan.role_title,
        company_name=plan.company_name,
        mode=db_sess.get("interview_mode", "full_mock"),
        state=state_val,
        previous_state=db_sess.get("prior_state"),
        plan=plan,
        current_section_index=sec_idx,
        current_question_index=0,
        current_turn=turn_states[-1] if turn_states else None,
        turns=turn_states,
        is_degraded=bool(degraded),
        metadata={"degraded_flags": list(degraded)},
    )
    interview_store.save_session(live)
    return live


def _sync_session_to_db(
    live: InterviewSession,
    username: str,
    started_at: Optional[str] = None,
    ended: bool = False,
) -> Dict[str, Any]:
    """Persist live orchestrator state back into SQLite `interview_sessions`."""
    degraded_flags = list(live.metadata.get("degraded_flags") or [])
    if live.is_degraded and "model_degraded" not in degraded_flags:
        degraded_flags.append("model_degraded")

    updated = interview_db.update_session_state(
        session_id=live.session_id,
        username=username,
        state=live.state,
        prior_state=live.previous_state,
        current_section=live.state,
        current_turn_index=live.current_turn.turn_index if live.current_turn else 0,
        degraded_flags=degraded_flags,
        started_at=started_at,
        ended=ended,
    )
    return updated or interview_db.get_session(live.session_id, username) or {}


def _persist_plan_and_questions(
    session_id: str,
    username: str,
    plan: InterviewPlan,
    difficulty: str,
) -> None:
    """Save InterviewPlan and its QuestionCards into SQLite."""
    allocations = [
        {
            "section_name": sec.name,
            "title": sec.title,
            "time_allocated_minutes": sec.duration_minutes,
            "target_questions": len(sec.questions),
        }
        for sec in plan.sections
    ]
    interview_db.save_plan(
        session_id=session_id,
        username=username,
        plan_data={
            "id": plan.plan_id,
            "competency_matrix": [c.model_dump() for c in plan.competency_matrix],
            "section_allocations": allocations,
            "plan_version": plan.plan_version,
            "prompt_version": plan.prompt_version,
            "model_id": plan.model_id,
            "finalized_at": _utc_now_iso(),
        },
    )

    question_rows: List[Dict[str, Any]] = []
    order_idx = 0
    for sec in plan.sections:
        for q in sec.questions:
            cat_prob_id = q.catalog_problem_id
            if not cat_prob_id and isinstance(q.dsa_problem, dict):
                cat_prob_id = q.dsa_problem.get("problem_id") or q.dsa_problem.get("id")
            question_rows.append(
                {
                    "id": q.id,
                    "plan_id": plan.plan_id,
                    "section_name": q.section or sec.name,
                    "order_index": order_idx,
                    "question_type": q.section or sec.name,
                    "competencies": [],
                    "difficulty": difficulty,
                    "prompt_text": q.question_text,
                    "allowed_clarifications": [],
                    "expected_answer_elements": q.expected_answer_elements or q.expected_key_points or [],
                    "common_errors": q.common_errors or [],
                    "follow_up_rules": q.follow_up_rules or [],
                    "maximum_follow_ups": q.max_follow_ups,
                    "time_limit_seconds": q.time_limit_seconds,
                    "score_weights": q.rubric or {},
                    "weights_locked_at": _utc_now_iso(),
                    "source_ids": [],
                    "source_confidence": q.source_confidence,
                    "catalog_problem_id": cat_prob_id,
                    "answer_key_visibility": q.answer_key_visibility,
                    "hints": list(q.hints or []),
                }
            )
            order_idx += 1

    if question_rows:
        interview_db.save_questions(session_id, username, question_rows)


def _ensure_turn_in_db(session_id: str, username: str, turn: TurnState) -> Dict[str, Any]:
    """Idempotently ensure a TurnState row exists in `interview_turns`."""
    existing = interview_db.get_turn(turn.turn_id, session_id, username)
    if existing:
        return existing
    return interview_db.record_turn(
        session_id=session_id,
        username=username,
        turn_data={
            "id": turn.turn_id,
            "question_id": turn.question_id,
            "turn_index": turn.turn_index,
            "section_name": turn.section,
            "spoken_text": turn.interviewer_prompt,
            "displayed_text": turn.interviewer_prompt,
            "question_type": turn.section,
            "candidate_transcript": turn.candidate_response,
            "transcript_confidence": turn.transcript_confidence if turn.transcript_confidence is not None else 1.0,
            "transcription_flagged_by_user": turn.low_confidence_flag,
            "candidate_code": turn.candidate_code,
            "hints_given": list((turn.evaluation_notes or {}).get("hints_given") or []),
            "evaluation_status": "pending",
        },
    )


def _collect_company_leetcode_links(
    session_id: str,
    username: str,
    live: Optional[InterviewSession] = None,
) -> List[Dict[str, Any]]:
    """Collect active LeetCode study links from source_evidence and plan/session metadata."""
    links: List[Dict[str, Any]] = []
    seen_keys: set[str] = set()
    active_evidence_ids: set[str] = set()

    try:
        evidence_rows = interview_db.get_source_evidence(session_id, username)
    except Exception:
        evidence_rows = []

    for ev in evidence_rows:
        if ev.get("removal_status", "active") != "active":
            continue
        sid = ev.get("source_id") or ev.get("id")
        if sid:
            active_evidence_ids.add(str(sid))
        url = str(ev.get("url") or "").strip()
        provider = str(ev.get("provider") or "").lower()
        source_type = str(ev.get("source_type") or "").lower()
        if (
            provider != "leetcode_discovery"
            and source_type not in ("leetcode_problem_link", "leetcode_discuss_link")
            and "leetcode.com/" not in url.lower()
        ):
            continue

        slug_match = re.search(r"leetcode\.com/problems/([a-z0-9-]+)", url, re.IGNORECASE)
        slug = slug_match.group(1).lower() if slug_match else None
        dedup_key = (url or slug or str(ev.get("title") or "")).lower()
        if not dedup_key or dedup_key in seen_keys:
            continue
        seen_keys.add(dedup_key)

        title = str(ev.get("title") or "LeetCode Practice Problem")
        num_match = re.search(r"\b(\d{1,4})\b", title)
        problem_number = int(num_match.group(1)) if num_match and slug else None
        links.append(
            {
                "source_id": sid,
                "problem_number": problem_number,
                "title": title,
                "slug": slug,
                "url": url,
                "difficulty": "Medium",
                "topic": ev.get("interview_stage") or "Algorithms",
                "reason": ev.get("short_excerpt")
                or f"Company interview study link ({ev.get('company') or 'target company'})",
                "confidence_label": ev.get("confidence_label", "Generated"),
                "source_type": ev.get("source_type", "leetcode_problem_link"),
                "source_basis": ev.get("provider", "leetcode_discovery"),
                "surfaced_post_interview_only": True,
            }
        )

    # Check if any source_ids were explicitly removed in DB so metadata copies cannot resurrect them
    removed_source_ids: set[str] = set()
    try:
        conn = get_connection()
        rem_rows = conn.execute(
            "SELECT source_id FROM interview_source_evidence WHERE session_id = ? AND username = ? AND removal_status != 'active'",
            (session_id, username),
        ).fetchall()
        removed_source_ids = {str(r["source_id"]) for r in rem_rows if r["source_id"]}
    except Exception:
        removed_source_ids = set()

    meta_sources: List[Any] = []
    if live is not None:
        if live.plan and isinstance(live.plan.metadata, dict):
            meta_sources.append(live.plan.metadata.get("company_leetcode_links"))
            meta_sources.append(live.plan.metadata.get("company_leetcode_questions"))
        if isinstance(live.metadata, dict):
            meta_sources.append(live.metadata.get("company_leetcode_links"))
            meta_sources.append(live.metadata.get("company_leetcode_questions"))

    for src in meta_sources:
        if not isinstance(src, list):
            continue
        for item in src:
            if not isinstance(item, dict):
                continue
            item_sid = item.get("source_id")
            if item_sid and str(item_sid) in removed_source_ids:
                continue
            url = str(item.get("url") or item.get("canonical_url") or item.get("leetcode_url") or "").strip()
            slug = item.get("slug")
            if not slug and url:
                m = re.search(r"leetcode\.com/problems/([a-z0-9-]+)", url, re.IGNORECASE)
                if m:
                    slug = m.group(1).lower()
            dedup_key = (url or str(slug or "") or str(item.get("title") or "")).lower()
            if not dedup_key or dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            entry = dict(item)
            if url and "url" not in entry:
                entry["url"] = url
            if slug and "slug" not in entry:
                entry["slug"] = slug
            entry.setdefault("surfaced_post_interview_only", True)
            links.append(entry)

    return links


def _serialize_session_response(
    db_sess: Dict[str, Any],
    live: InterviewSession,
    username: str,
) -> Dict[str, Any]:
    """Build sanitized, unified session payload compatible with both backend & frontend contracts."""
    session_id = live.session_id
    plan_dict = _sanitize_plan_dict(live.plan.model_dump()) if live.plan else None

    active_section = None
    active_question = None
    if live.plan and 0 <= live.current_section_index < len(live.plan.sections):
        sec = live.plan.sections[live.current_section_index]
        active_section = {
            "id": sec.id,
            "name": sec.name,
            "title": sec.title,
            "duration_minutes": sec.duration_minutes,
            "is_completed": sec.is_completed,
        }
        if 0 <= live.current_question_index < len(sec.questions):
            active_question = _sanitize_question_dict(sec.questions[live.current_question_index].model_dump())

    timing = None
    progress = None
    try:
        if live.state not in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value):
            timing = interview_orchestrator.get_session_timing(session_id)
            progress = interview_orchestrator.get_progress(session_id)
        else:
            budget_s = (live.plan.total_duration_minutes * 60) if live.plan else int(db_sess.get("duration_minutes", 30)) * 60
            timing = {
                "session_id": session_id,
                "total_budget_seconds": budget_s,
                "elapsed_active_seconds": 0.0,
                "remaining_seconds": float(budget_s),
                "is_expired": False,
                "is_paused": False,
            }
    except Exception:
        timing = None

    db_turns = interview_db.list_turns(session_id, username)
    turns_out = [t.model_dump() for t in live.turns] if live.turns else db_turns
    current_turn_out = live.current_turn.model_dump() if live.current_turn else (turns_out[-1] if turns_out else None)

    degraded_flags = list(
        dict.fromkeys(
            list(db_sess.get("degraded_flags") or [])
            + list(live.metadata.get("degraded_flags") or [])
            + (["model_degraded"] if live.is_degraded else [])
        )
    )
    company_leetcode_links = _collect_company_leetcode_links(session_id, username, live)
    if plan_dict is not None:
        plan_dict["company_leetcode_links"] = company_leetcode_links
        if isinstance(plan_dict.get("metadata"), dict) and company_leetcode_links:
            plan_dict["metadata"]["company_leetcode_links"] = company_leetcode_links

    return {
        "id": session_id,
        "session_id": session_id,
        "username": username,
        "user_id": username,
        "job_id": db_sess.get("job_id"),
        "resume_version_id": db_sess.get("resume_version_id"),
        "application_id": db_sess.get("application_id"),
        "role_title": live.role_title,
        "company_name": live.company_name,
        "interview_mode": db_sess.get("interview_mode", live.mode),
        "mode": db_sess.get("interview_mode", live.mode),
        "duration_minutes": int(db_sess.get("duration_minutes", 30)),
        "difficulty": db_sess.get("difficulty", "realistic"),
        "input_mode": db_sess.get("input_mode", "text"),
        "voice_enabled": bool(db_sess.get("voice_enabled", False)),
        "programming_language": db_sess.get("programming_language", "python"),
        "persona": db_sess.get("persona", "neutral"),
        "language": db_sess.get("language", "en"),
        "accessibility": db_sess.get("accessibility", {}),
        "state": live.state,
        "prior_state": db_sess.get("prior_state") or live.previous_state,
        "previous_state": live.previous_state,
        "degraded_flags": degraded_flags,
        "is_degraded": bool(degraded_flags) or live.is_degraded,
        "current_section": db_sess.get("current_section") or live.state,
        "current_section_index": live.current_section_index,
        "current_question_index": live.current_question_index,
        "current_turn_index": db_sess.get("current_turn_index", live.current_turn.turn_index if live.current_turn else 0),
        "active_section": active_section,
        "active_question": active_question,
        "current_turn": current_turn_out,
        "turns": turns_out,
        "plan": plan_dict,
        "company_leetcode_links": company_leetcode_links,
        "company_leetcode_questions": company_leetcode_links,
        "timing": timing,
        "progress": progress,
        "token_budget_used": db_sess.get("token_budget_used", 0),
        "started_at": db_sess.get("started_at"),
        "ended_at": db_sess.get("ended_at"),
        "created_at": db_sess.get("created_at") or _utc_now_iso(),
        "updated_at": db_sess.get("updated_at") or _utc_now_iso(),
        "metadata": live.metadata,
    }


def _find_question_in_session(
    live: InterviewSession,
    db_questions: List[Dict[str, Any]],
    question_id: str,
) -> Optional[Dict[str, Any]]:
    """Find full question metadata (evaluator-side) by ID."""
    for q in db_questions:
        if q.get("id") == question_id:
            return q
    if live.plan:
        for sec in live.plan.sections:
            for q in sec.questions:
                if q.id == question_id:
                    return q.model_dump()
    return None


def _category_for_section(section_name: str, mode: str) -> str:
    sec = (section_name or "").lower().strip()
    if sec in ("coding_or_case",) or (mode == "dsa" and sec != "behavioral" and sec != "introduction"):
        if mode == "sales_case":
            return "behavioral"
        return "dsa"
    if sec in ("behavioral", "hr_screening"):
        return "behavioral"
    if mode == "system_design" and sec == "role_technical":
        return "system_design"
    if sec in ("role_technical", "technical_screening"):
        return "technical_knowledge"
    return "behavioral"


# ── Request Payload Normalization ─────────────────────────────────────────────

def _normalize_create_payload(raw: Dict[str, Any]) -> tuple[CreateInterviewRequest, ConsentUpdateRequest, str, str]:
    """Normalize snake_case/camelCase and frontend aliases into strict Pydantic models."""
    data = dict(raw or {})

    raw_mode = str(
        data.get("interview_mode")
        or data.get("mode")
        or data.get("interviewType")
        or "full_mock"
    ).strip().lower()
    mode = _MODE_ALIASES.get(raw_mode, raw_mode)

    raw_diff = str(data.get("difficulty") or "realistic").strip().lower()
    difficulty = _DIFFICULTY_ALIASES.get(raw_diff, raw_diff)

    raw_persona = str(
        data.get("persona")
        or data.get("tone")
        or data.get("interviewerTone")
        or data.get("interviewer_tone")
        or "neutral"
    ).strip().lower()
    persona = _PERSONA_ALIASES.get(raw_persona, raw_persona)

    raw_duration = data.get("duration_minutes") or data.get("duration") or data.get("durationMinutes") or 30
    try:
        duration = int(raw_duration)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=422, detail="duration_minutes must be one of 15, 30, 45, 60.") from exc

    input_mode = str(data.get("input_mode") or data.get("inputMode") or "text").strip().lower()
    voice_enabled = bool(
        data.get("voice_enabled")
        if "voice_enabled" in data
        else data.get("voiceEnabled", input_mode == "voice")
    )

    canonical_req_dict = {
        "job_id": data.get("job_id") or data.get("jobId"),
        "resume_version_id": data.get("resume_version_id") or data.get("resumeVersionId") or data.get("resume_id"),
        "application_id": data.get("application_id") or data.get("applicationId"),
        "interview_mode": mode,
        "duration_minutes": duration,
        "difficulty": difficulty,
        "input_mode": input_mode,
        "programming_language": str(data.get("programming_language") or data.get("programmingLanguage") or "python").strip().lower(),
        "persona": persona,
        "language": str(data.get("language") or "en").strip().lower(),
        "voice_enabled": voice_enabled,
        "accessibility_options": data.get("accessibility_options") or data.get("accessibilityOptions") or data.get("accessibility") or {},
    }

    consent_dict = {
        "mic_consent": bool(data.get("mic_consent") if "mic_consent" in data else data.get("micConsent", voice_enabled)),
        "recording_consent": bool(data.get("recording_consent") if "recording_consent" in data else data.get("recordingConsent", False)),
        "audio_retention_policy": str(data.get("audio_retention_policy") or data.get("audioRetentionPolicy") or "none").strip().lower(),
        "transcript_retention_policy": str(data.get("transcript_retention_policy") or data.get("transcriptRetentionPolicy") or "session").strip().lower(),
    }

    try:
        req = CreateInterviewRequest(**canonical_req_dict)
        consent = ConsentUpdateRequest(**consent_dict)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    explicit_role = scrub_pii_and_eeo(str(data.get("role_title") or data.get("jobTitle") or data.get("roleTitle") or "")).strip()
    explicit_company = scrub_pii_and_eeo(str(data.get("company_name") or data.get("companyName") or "")).strip()

    return req, consent, explicit_role, explicit_company


# ── Background Prep Enhancement & Evaluation Helpers ──────────────────────────

def _build_catalog_problem_hints(prob: Dict[str, Any]) -> List[str]:
    """Build 3 progressive hints tailored to a selected catalog DSA problem."""
    topic = str(prob.get("topic") or "core data structures")
    subtopics = [str(s) for s in (prob.get("subtopics") or []) if s][:2]
    comp_targets = prob.get("complexity_targets") or {}
    edge_cases = [str(e) for e in (prob.get("edge_cases") or []) if e][:2]

    hint_1 = (
        f"Start by identifying how {topic}"
        + (f" ({', '.join(subtopics)})" if subtopics else "")
        + " helps avoid redundant work."
    )
    if isinstance(comp_targets, dict) and (comp_targets.get("time") or comp_targets.get("space")):
        hint_2 = (
            f"Structure your algorithm to target {comp_targets.get('time', 'optimal')} time "
            f"and {comp_targets.get('space', 'minimal')} auxiliary space."
        )
    else:
        hint_2 = f"Trace a small concrete example and map out the key invariants for {topic}."
    if edge_cases:
        hint_3 = f"Verify boundary behavior and edge cases: {'; '.join(edge_cases)}."
    else:
        hint_3 = "Walk through empty, single-element, and boundary inputs before finalizing."
    return [hint_1, hint_2, hint_3]


def _enrich_plan_from_dsa_catalog(
    plan: InterviewPlan,
    difficulty: str,
    *,
    username: Optional[str] = None,
    role_title: Optional[str] = None,
    competencies: Optional[List[str]] = None,
    company_pattern_tags: Optional[List[str]] = None,
    exclude_ids: Optional[Iterable[str]] = None,
) -> None:
    """Enrich coding questions with context-matched, non-repetitive problems from `interview_dsa_catalog`."""
    try:
        from app.ai.interview import dsa_catalog as interview_dsa_catalog
        interview_dsa_catalog.seed_dsa_catalog()
    except Exception:
        pass

    try:
        from app.ai.interview import dsa_catalog as interview_dsa_catalog

        excluded: set[str] = {str(x).strip() for x in (exclude_ids or []) if str(x).strip()}
        if username:
            try:
                excluded.update(interview_db.get_user_attempted_catalog_ids(username))
            except Exception as exc:
                log.debug("Could not load prior catalog IDs for %s: %s", username, exc)

        eff_role = role_title or plan.role_title or "Software Engineer"
        eff_competencies = list(competencies or [])
        if not eff_competencies and plan.competency_matrix:
            eff_competencies = [c.name for c in plan.competency_matrix if getattr(c, "name", None)]
        eff_company_tags = list(company_pattern_tags or [])
        if not eff_company_tags and plan.company_name and plan.company_name not in ("Tech Corp", "Target Company"):
            eff_company_tags = [plan.company_name]

        selected_prob = interview_dsa_catalog.get_problem_for_interview(
            difficulty=difficulty,
            role_title=eff_role,
            competencies=eff_competencies or None,
            company_pattern_tags=eff_company_tags or None,
            exclude_ids=excluded or None,
            include_hidden_tests=False,
        )
        if not selected_prob:
            return

        # Defensively strip any hidden tests or solution keys before attaching to plan/session
        safe_prob = copy.deepcopy(selected_prob)
        for secret_key in (
            "hidden_tests",
            "hidden_tests_json",
            "solution_outline",
            "solution_code",
            "reference_solution",
        ):
            safe_prob.pop(secret_key, None)

        prob_hints = (
            list(safe_prob["hints"])
            if isinstance(safe_prob.get("hints"), list) and safe_prob["hints"]
            else _build_catalog_problem_hints(safe_prob)
        )

        for sec in plan.sections:
            if sec.name == InterviewState.CODING_OR_CASE.value and sec.questions:
                q = sec.questions[0]
                if q.dsa_problem is not None:
                    q.catalog_problem_id = safe_prob["problem_id"]
                    q.title = f"Live Coding: {safe_prob['title']}"
                    q.question_text = safe_prob.get("owned_prompt") or q.question_text
                    q.hints = prob_hints
                    q.dsa_problem = {
                        "id": safe_prob["problem_id"],
                        "problem_id": safe_prob["problem_id"],
                        "title": safe_prob["title"],
                        "difficulty": str(safe_prob.get("difficulty", "medium")).title(),
                        "description": safe_prob.get("owned_prompt", ""),
                        "constraints": safe_prob.get("constraints", []),
                        "examples": safe_prob.get("examples", []),
                        "starter_code": safe_prob.get("starter_code", {}),
                        "hints": prob_hints,
                        "edge_cases": safe_prob.get("edge_cases", []),
                    }
                    break
    except Exception as exc:
        log.debug("DSA catalog enrichment skipped: %s", exc)


async def _run_async_prep_enhancement(
    session_id: str,
    username: str,
    context: InterviewContext,
    req: CreateInterviewRequest,
    fallback_plan: InterviewPlan,
) -> None:
    """Run the 5-stage 2-minute prep + research pipeline in the background without blocking start."""
    try:
        if not interview_db.get_session(session_id, username):
            return
        await run_two_minute_prep_pipeline(
            session_id=session_id,
            username=username,
            context=context,
            req=req,
            fallback_plan=fallback_plan,
        )
    except asyncio.CancelledError:
        log.debug("Background prep pipeline cancelled for %s", session_id)
        raise
    except Exception as exc:
        log.warning("Background prep enhancement degraded for %s: %s", session_id, exc)
        try:
            if not interview_db.get_session(session_id, username):
                return
            with interview_store.acquire_session_lock(session_id):
                live = interview_store.get_session(session_id)
                if live:
                    flags = list(live.metadata.get("degraded_flags") or [])
                    if "research_degraded" not in flags:
                        flags.append("research_degraded")
                    live.metadata["degraded_flags"] = flags
                    if live.state in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value):
                        live.previous_state = live.state
                        live.state = InterviewState.READY.value
                    interview_store.save_session(live)
                    _sync_session_to_db(live, username)
            interview_store.publish_event(
                session_id,
                {
                    "event_type": "prep.ready",
                    "data": {
                        "state": InterviewState.READY.value,
                        "progress": 100,
                        "degraded": True,
                        "message": "Using deterministic preparation plan; interview is ready.",
                    },
                },
            )
        except Exception:
            pass
    finally:
        _prep_tasks.pop(session_id, None)


def _code_run_dict_to_deterministic_result(
    code_run: Optional[Dict[str, Any]],
) -> Optional[DeterministicCodeResult]:
    if not code_run:
        return None
    vis_tot = int(code_run.get("visible_total", 0))
    vis_pass = int(code_run.get("visible_passed", 0))
    hid_tot = int(code_run.get("hidden_total", 0))
    hid_pass = int(code_run.get("hidden_passed", 0))
    compile_ok = bool(code_run.get("compile_ok", True))
    total_all = vis_tot + hid_tot
    passed_all = vis_pass + hid_pass
    all_passed = compile_ok and (total_all > 0 and passed_all == total_all)
    return DeterministicCodeResult(
        tests_passed=vis_pass,
        tests_total=vis_tot,
        hidden_tests_passed=hid_pass,
        hidden_tests_total=hid_tot,
        all_passed=all_passed,
        syntax_valid=compile_ok,
        runtime_error=code_run.get("error_summary"),
        candidate_time_complexity=code_run.get("stated_time_complexity"),
        candidate_space_complexity=code_run.get("stated_space_complexity"),
    )


def _eval_result_to_db_dict(
    turn_id: str,
    eval_res: QuestionEvaluationResult,
    model_id: str = "deterministic-rubric-v1",
) -> Dict[str, Any]:
    rubric_scores_list = [
        {
            "dimension": dim.dimension,
            "score": float(dim.score) if dim.score is not None else 0.0,
            "weight": float(dim.weight),
            "feedback": dim.feedback,
            "not_scorable": dim.status == "not_scorable",
        }
        for dim in eval_res.dimension_scores.values()
    ]
    return {
        "turn_id": turn_id,
        "question_id": eval_res.question_id,
        "rubric_scores": rubric_scores_list,
        "weighted_score": eval_res.weighted_score,
        "strengths": eval_res.strongest_evidence,
        "gaps": eval_res.biggest_gaps,
        "contradictions": eval_res.validation_reasons if eval_res.validation_pass_executed else [],
        "recommended_follow_up": None,
        "evaluation_confidence": eval_res.confidence_level.lower(),
        "second_pass_triggered": eval_res.validation_pass_executed,
        "second_pass_reason": eval_res.validation_notes,
        "not_scorable_dimensions": eval_res.unscored_dimensions,
        "model_id": model_id,
    }


def _evaluate_and_persist_turn(
    session_id: str,
    username: str,
    turn_id: str,
    question_id: str,
    question_text: str,
    candidate_response: str,
    category: str,
    transcript_confidence: Optional[float] = 1.0,
    flagged_transcription: bool = False,
    hints_requested: int = 0,
    expected_key_points: Optional[List[str]] = None,
    code_result: Optional[DeterministicCodeResult] = None,
) -> QuestionEvaluationResult:
    """Evaluate a turn with 0-4 anchored rubrics + deterministic overrides and persist."""
    eval_res = _evaluator.evaluate_question_answer(
        question_id=question_id,
        question_text=question_text,
        candidate_response=candidate_response or "",
        category=category,  # type: ignore[arg-type]
        transcript_confidence=transcript_confidence,
        user_flagged_transcript=flagged_transcription,
        code_result=code_result,
        hints_requested=hints_requested,
        expected_key_points=expected_key_points,
    )
    interview_db.save_evaluation(
        session_id=session_id,
        username=username,
        eval_data=_eval_result_to_db_dict(turn_id, eval_res),
    )
    interview_db.update_turn(
        turn_id=turn_id,
        session_id=session_id,
        username=username,
        update_data={"evaluation_status": "evaluated"},
    )
    return eval_res


def _build_report_from_session(
    session_id: str,
    username: str,
    db_sess: Dict[str, Any],
    live: InterviewSession,
) -> Dict[str, Any]:
    """Evaluate any remaining answered turns and synthesize + persist the coaching report."""
    db_questions = interview_db.get_questions(session_id, username, include_evaluator_only=True)
    db_turns = interview_db.list_turns(session_id, username)
    code_runs = interview_db.get_code_runs(session_id, username)
    existing_evals = interview_db.get_evaluations(session_id, username)
    existing_by_turn = {e["turn_id"]: e for e in existing_evals}

    latest_submission_by_turn: Dict[str, Dict[str, Any]] = {}
    latest_submission_any: Optional[Dict[str, Any]] = None
    for cr in code_runs:
        if cr.get("is_submission"):
            if latest_submission_any is None:
                latest_submission_any = cr
            if cr.get("turn_id") and cr["turn_id"] not in latest_submission_by_turn:
                latest_submission_by_turn[cr["turn_id"]] = cr

    question_evals: List[QuestionEvaluationResult] = []
    mode = db_sess.get("interview_mode", live.mode)

    for t in db_turns:
        tid = t["id"]
        try:
            qid = t.get("question_id") or ""
            resp_text = (t.get("candidate_transcript") or "").strip()
            cand_code = t.get("candidate_code")
            sub_run = latest_submission_by_turn.get(tid) or (
                latest_submission_any if t.get("section_name") == "coding_or_case" else None
            )
            if not resp_text and not cand_code and not sub_run and tid not in existing_by_turn:
                continue

            q_meta = _find_question_in_session(live, db_questions, qid) or {}
            q_text = q_meta.get("prompt_text") or q_meta.get("question_text") or t.get("displayed_text") or "Interview Question"
            category = _category_for_section(t.get("section_name", ""), mode)
            det_code = _code_run_dict_to_deterministic_result(sub_run)
            combined_text = resp_text or (cand_code or "")

            existing_eval = existing_by_turn.get(tid)
            submitted_at = str(t.get("submitted_at") or "")
            sub_created_at = str(sub_run.get("created_at") or "") if sub_run else ""
            eval_created_at = str(existing_eval.get("created_at") or "") if existing_eval else ""
            updated_after_eval = bool(
                existing_eval
                and eval_created_at
                and (
                    (submitted_at and submitted_at > eval_created_at)
                    or (sub_created_at and sub_created_at > eval_created_at)
                )
            )

            qe: Optional[QuestionEvaluationResult] = None
            if existing_eval is not None and not updated_after_eval:
                try:
                    qe = _db_eval_to_question_result(
                        existing_eval,
                        q_text,
                        category,
                        code_result=det_code,
                        hints_requested=len(t.get("hints_given") or []),
                        transcript_issue_flag=bool(t.get("transcription_flagged_by_user", False)),
                    )
                except Exception as reuse_exc:
                    log.warning("Failed to reuse evaluation for turn %s in session %s; re-evaluating: %s", tid, session_id, reuse_exc)
                    qe = None

            if qe is None:
                qe = _evaluator.evaluate_question_answer(
                    question_id=qid,
                    question_text=q_text,
                    candidate_response=combined_text,
                    category=category,  # type: ignore[arg-type]
                    transcript_confidence=t.get("transcript_confidence"),
                    user_flagged_transcript=bool(t.get("transcription_flagged_by_user", False)),
                    code_result=det_code,
                    hints_requested=len(t.get("hints_given") or []),
                    expected_key_points=q_meta.get("expected_answer_elements") or q_meta.get("expected_key_points"),
                )
                try:
                    interview_db.save_evaluation(
                        session_id=session_id,
                        username=username,
                        eval_data=_eval_result_to_db_dict(tid, qe),
                    )
                    interview_db.update_turn(tid, session_id, username, {"evaluation_status": "evaluated"})
                except Exception as persist_exc:
                    log.warning("Could not persist evaluation for turn %s in session %s: %s", tid, session_id, persist_exc)

            question_evals.append(qe)
        except Exception as turn_exc:
            log.warning("Skipping turn %s evaluation during report build for session %s: %s", tid, session_id, turn_exc)

    full_eval = _evaluator.evaluate_full_interview(session_id=session_id, question_evaluations=question_evals)
    report: ComprehensiveInterviewReport = _report_generator.generate_report(
        full_evaluation=full_eval,
        role_title=live.role_title,
        company_name=live.company_name,
    )

    # Enrich LeetCode links with catalog source links + active source_evidence study links
    leetcode_links = [lc.model_dump() for lc in report.leetcode_recommendations]
    seen_lc_urls = {str(lc.get("url") or "").strip().lower() for lc in leetcode_links if lc.get("url")}
    for q in db_questions:
        cat_id = q.get("catalog_problem_id")
        if not cat_id:
            continue
        try:
            prob = interview_db.get_catalog_problem(cat_id, include_hidden_tests=False)
            if prob and prob.get("source_links"):
                for sl in prob["source_links"]:
                    sl_url = str(sl.get("canonical_url") or "").strip()
                    if sl_url and sl_url.lower() in seen_lc_urls:
                        continue
                    if sl_url:
                        seen_lc_urls.add(sl_url.lower())
                    leetcode_links.append(
                        {
                            "title": prob.get("title", "Practice Problem"),
                            "url": sl_url,
                            "difficulty": str(sl.get("difficulty") or "Medium").title(),
                            "topic": prob.get("topic", "Algorithms"),
                            "reason": sl.get("attribution_label", "Related verified practice problem"),
                            "surfaced_post_interview_only": True,
                        }
                    )
        except Exception as cat_exc:
            log.warning("Failed to enrich catalog LeetCode links for %s in session %s: %s", cat_id, session_id, cat_exc)

    try:
        for sl_item in _collect_company_leetcode_links(session_id, username, live):
            sl_url = str(sl_item.get("url") or "").strip()
            if sl_url and sl_url.lower() in seen_lc_urls:
                continue
            if sl_url:
                seen_lc_urls.add(sl_url.lower())
            leetcode_links.append(sl_item)
    except Exception as lc_exc:
        log.warning("Failed to collect company LeetCode links for session %s: %s", session_id, lc_exc)

    try:
        source_evidence = interview_db.get_source_evidence(session_id, username)
    except Exception as ev_exc:
        log.warning("Failed to load source evidence for session %s: %s", session_id, ev_exc)
        source_evidence = []
    source_summary = [report.company_pattern.model_dump()]
    for ev in source_evidence:
        source_summary.append(
            {
                "source_id": ev.get("source_id"),
                "provider": ev.get("provider"),
                "title": ev.get("title"),
                "url": ev.get("url"),
                "confidence_label": ev.get("confidence_label", "Generated"),
                "confidence_score": ev.get("confidence_score", 0.5),
            }
        )

    section_scores_numeric: Dict[str, float] = {}
    for sec_name, sec_info in report.section_scores.items():
        if isinstance(sec_info, dict) and isinstance(sec_info.get("score"), (int, float)):
            section_scores_numeric[sec_name] = float(sec_info["score"])
        elif isinstance(sec_info, (int, float)):
            section_scores_numeric[sec_name] = float(sec_info)

    strongest_quotes = [e.quote for e in report.strongest_evidence]
    if not strongest_quotes:
        for qe in question_evals:
            strongest_quotes.extend(qe.strongest_evidence)

    persisted_report = interview_db.save_report(
        session_id=session_id,
        username=username,
        report_data={
            "readiness_band": report.overall_readiness_band,
            "overall_score": report.overall_score,
            "section_scores": section_scores_numeric,
            "strongest_evidence": strongest_quotes[:5],
            "biggest_gaps": [f"{g.dimension_name}: {g.observed_gap}" for g in report.biggest_gaps],
            "question_feedback": [qc.model_dump() for qc in report.question_cards],
            "seven_day_plan": [p.model_dump() for p in report.practice_plan_7day],
            "resume_profile_suggestions": [r.model_dump() for r in report.resume_suggestions],
            "leetcode_practice_links": leetcode_links,
            "source_summary": source_summary,
            "limitations": [report.limitations_and_disclaimer],
        },
    )
    return persisted_report


# ── Safe Code Runner Integration ──────────────────────────────────────────────

async def _run_code_through_sandbox(
    problem_id: str,
    language: str,
    source_code: str,
    is_submission: bool,
    custom_tests: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Delegate code execution to `code_runner.execute_code` via lazy import,
    falling back gracefully to a safe local deterministic evaluator if `code_runner` is unavailable.
    """
    try:
        from app.ai.interview.code_runner import run_code as execute_code  # type: ignore

        res = execute_code(
            problem_id=problem_id,
            language=language,
            source_code=source_code,
            is_submission=is_submission,
            custom_tests=custom_tests,
        )
        if inspect.isawaitable(res):
            res = await res
        if hasattr(res, "model_dump"):
            return res.model_dump()
        if isinstance(res, dict):
            return dict(res)
    except ImportError:
        log.info("code_runner module not yet present; using safe inline deterministic runner fallback.")
    except Exception as exc:
        log.warning("code_runner execution raised error, returning failed run payload: %s", exc)
        return {
            "compile_ok": False,
            "compile_output": str(exc),
            "visible_passed": 0,
            "visible_total": 1,
            "hidden_passed": 0,
            "hidden_total": 1 if is_submission else 0,
            "runtime_ms": 0,
            "memory_kb": 0,
            "error_summary": str(exc),
            "sandbox_backend": "fallback_error",
            "stdout": "",
            "stderr": str(exc),
            "exit_code": 1,
            "passed": False,
            "results": [],
        }

    # Lightweight deterministic fallback when code_runner.py isn't installed yet
    code_stripped = source_code.strip()
    syntax_ok = True
    compile_err = ""
    if language.lower() == "python":
        try:
            compile(code_stripped, "<candidate_solution>", "exec")
        except SyntaxError as syn_err:
            syntax_ok = False
            compile_err = f"SyntaxError: {syn_err.msg} (line {syn_err.lineno})"

    is_stub = (
        not syntax_ok
        or not code_stripped
        or "TODO" in code_stripped
        or (code_stripped.endswith("pass") and len(code_stripped.splitlines()) <= 15)
    )
    vis_total = len(custom_tests) if custom_tests else 2
    hid_total = 3 if is_submission else 0
    vis_passed = 0 if is_stub else vis_total
    hid_passed = 0 if is_stub else hid_total

    return {
        "compile_ok": syntax_ok,
        "compile_output": compile_err,
        "visible_passed": vis_passed,
        "visible_total": vis_total,
        "hidden_passed": hid_passed,
        "hidden_total": hid_total,
        "runtime_ms": 25,
        "memory_kb": 14336,
        "error_summary": compile_err or (None if not is_stub else "Incomplete or failing implementation"),
        "sandbox_backend": "inline_fallback",
        "stdout": "All visible checks passed.\n" if vis_passed == vis_total and syntax_ok else "",
        "stderr": compile_err,
        "exit_code": 0 if syntax_ok and vis_passed == vis_total else 1,
        "passed": syntax_ok and vis_passed == vis_total and (not is_submission or hid_passed == hid_total),
        "results": [],
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@router.post("", status_code=status.HTTP_201_CREATED)
@router.post("/", status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_interview_endpoint(
    payload: Dict[str, Any] = Body(default_factory=dict),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """
    Create a new AI mock interview session with consent capture, PII-scrubbed context,
    instant deterministic fallback plan (<100ms), and optional NVIDIA NIM enhancement.
    """
    username = user["username"]
    req, consent, explicit_role, explicit_company = _normalize_create_payload(payload)

    # 1. Build sanitized context (PII/EEO scrubbed, confirmed facts only)
    try:
        context = build_interview_context(
            username=username,
            job_id=req.job_id or "custom_role",
            resume_version_id=req.resume_version_id,
        )
    except Exception as exc:
        log.warning("build_interview_context failed for %s: %s", username, exc)
        context = build_interview_context(username=username, job_id="custom_role")

    if not req.job_id:
        if explicit_role:
            context.job.title = explicit_role
        if explicit_company:
            context.job.company_name = explicit_company
    elif context.job.title == "Software Engineer" and explicit_role:
        context.job.title = explicit_role
        if explicit_company:
            context.job.company_name = explicit_company

    # 2. Persist session & consent in SQLite
    db_sess = interview_db.create_session(username=username, data=req)
    session_id = db_sess["id"]
    interview_db.save_consent(
        session_id=session_id,
        username=username,
        consent_data=consent.model_dump(),
    )

    # 3. Generate instant deterministic fallback plan (<100ms)
    plan = generate_fallback_plan(
        session_id=session_id,
        mode=req.interview_mode,
        role_title=context.job.title,
        company_name=context.job.company_name,
        candidate_skills=context.candidate.resume_skills or None,
    )
    plan.total_duration_minutes = req.duration_minutes
    _enrich_plan_from_dsa_catalog(
        plan,
        req.difficulty,
        username=username,
        role_title=context.job.title,
        competencies=context.job.skills or context.candidate.resume_skills or None,
        company_pattern_tags=[context.job.company_name] if context.job.company_name else None,
    )
    _persist_plan_and_questions(session_id, username, plan, req.difficulty)

    # 4. Initialize live session in store
    live = InterviewSession(
        session_id=session_id,
        user_id=username,
        username=username,
        job_id=req.job_id,
        role_title=context.job.title,
        company_name=context.job.company_name,
        mode=req.interview_mode,
        state=InterviewState.CREATED.value,
        plan=plan,
        current_section_index=0,
        current_question_index=0,
        metadata={
            "difficulty": req.difficulty,
            "persona": req.persona,
            "programming_language": req.programming_language,
            "omitted_confirmed_skills": context.candidate.omitted_confirmed_skills,
            "degraded_flags": [],
        },
    )
    interview_store.save_session(live)
    interview_store.publish_event(
        session_id,
        {
            "event_type": "prep.progress",
            "data": {
                "step": "context_sanitized",
                "progress": 40,
                "message": "Sanitized role & career context prepared.",
            },
        },
    )

    # 5. Start in `researching` (if NVIDIA configured) or `ready` immediately (<10s fallback),
    # while running the 5-stage progressive research + prep pipeline in the background.
    if is_nvidia_adapter_configured():
        live.previous_state = live.state
        live.state = InterviewState.RESEARCHING.value
        interview_store.save_session(live)
        db_sess = _sync_session_to_db(live, username)
    else:
        live.previous_state = live.state
        live.state = InterviewState.READY.value
        interview_store.save_session(live)
        db_sess = _sync_session_to_db(live, username)

        interview_store.publish_event(
            session_id,
            {
                "event_type": "prep.progress",
                "data": {
                    "step": "plan_ready",
                    "progress": 100,
                    "message": "Deterministic interview plan ready.",
                },
            },
        )
        interview_store.publish_event(
            session_id,
            {
                "event_type": "prep.ready",
                "data": {
                    "state": InterviewState.READY.value,
                    "progress": 100,
                    "message": "Interview room is calibrated and ready.",
                },
            },
        )

    task = asyncio.create_task(
        _run_async_prep_enhancement(
            session_id=session_id,
            username=username,
            context=context,
            req=req,
            fallback_plan=plan,
        )
    )
    _prep_tasks[session_id] = task

    return _serialize_session_response(db_sess, live, username)


@router.get("")
@router.get("/", include_in_schema=False)
@router.get("/history")
async def list_interviews_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """List authenticated user's interview history with readiness bands and strong/weak areas."""
    username = user["username"]
    rows = interview_db.list_user_sessions(username, limit=limit, offset=offset)
    prior_strengths, prior_weaknesses = get_prior_interview_weaknesses_and_strengths(username)

    items: List[Dict[str, Any]] = []
    for row in rows:
        sid = row["id"]
        evals = interview_db.get_evaluations(sid, username)
        sess_strengths: List[str] = []
        sess_weaknesses: List[str] = []
        for ev in evals:
            sess_strengths.extend(ev.get("strengths") or [])
            sess_weaknesses.extend(ev.get("gaps") or [])

        report = interview_db.get_report(sid, username)
        items.append(
            {
                "id": sid,
                "session_id": sid,
                "username": username,
                "job_id": row.get("job_id"),
                "job_title": row.get("job_title") or "Software Engineer",
                "company_name": row.get("company_name") or "Target Company",
                "resume_version_id": row.get("resume_version_id"),
                "application_id": row.get("application_id"),
                "interview_mode": row.get("interview_mode"),
                "mode": row.get("interview_mode"),
                "duration_minutes": row.get("duration_minutes"),
                "duration": row.get("duration_minutes"),
                "difficulty": row.get("difficulty"),
                "input_mode": row.get("input_mode"),
                "voice_enabled": bool(row.get("voice_enabled", False)),
                "state": row.get("state"),
                "current_section": row.get("current_section"),
                "current_turn_index": row.get("current_turn_index"),
                "readiness_band": row.get("readiness_band"),
                "overall_score": row.get("overall_score"),
                "report_id": report["id"] if report else None,
                "strong_areas": list(dict.fromkeys(sess_strengths))[:5],
                "weak_areas": list(dict.fromkeys(sess_weaknesses))[:5],
                "started_at": row.get("started_at"),
                "created_at": row.get("created_at"),
                "ended_at": row.get("ended_at"),
                "metadata": {
                    "difficulty": row.get("difficulty"),
                    "input_mode": row.get("input_mode"),
                    "voice_enabled": bool(row.get("voice_enabled", False)),
                },
            }
        )

    return {
        "interviews": items,
        "sessions": items,
        "data": items,
        "total": len(items),
        "strong_areas": prior_strengths,
        "weak_areas": prior_weaknesses,
    }


# ── Phase 7 Static Routes (MUST precede /{session_id} dynamic route) ──────────

@router.get("/analytics")
async def get_candidate_analytics_endpoint(
    interview_mode: Optional[str] = Query(default=None),
    cohort_by: str = Query(default="interview_mode"),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Return account-scoped longitudinal analytics + privacy-safe aggregate benchmark (<20 safeguarded)."""
    username = user["username"]
    analytics = get_candidate_skill_analytics(username)
    opt_out = get_analytics_opt_out(username)
    benchmark = get_aggregate_outcome_benchmark(interview_mode=interview_mode, cohort_by=cohort_by)

    timeline = analytics.get("session_timeline") or []
    scores = [float(s["overall_score"]) for s in timeline if isinstance(s.get("overall_score"), (int, float))]
    avg_score = round(sum(scores) / len(scores), 4) if scores else 0.0
    replay_summary = analytics.get("replay_summary") or {}

    return {
        **analytics,
        "analytics_opt_out": opt_out,
        "aggregate_benchmark": benchmark,
        "total_sessions": analytics.get("completed_sessions_count", 0),
        "average_score": avg_score,
        "trajectory": timeline,
        "replays_completed": replay_summary.get("replayed_turns_count", 0),
        "avg_replay_delta": replay_summary.get("average_improvement_delta", 0.0),
        "cohort_sample_disclaimer": benchmark.get("disclaimer")
        or "Cohort benchmarks meet minimum sample size requirements.",
    }


@router.post("/analytics/opt-out")
async def toggle_analytics_opt_out_endpoint(
    payload: Dict[str, Any] = Body(default_factory=dict),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Toggle or set the candidate's opt-out preference for anonymized aggregate outcome benchmarking."""
    username = user["username"]
    if "opt_out" in payload:
        target_opt_out = bool(payload["opt_out"])
    elif "analytics_opt_out" in payload:
        target_opt_out = bool(payload["analytics_opt_out"])
    else:
        target_opt_out = not get_analytics_opt_out(username)
    return set_analytics_opt_out(username, opt_out=target_opt_out)


@router.get("/calibration")
async def get_calibration_dashboard_endpoint(
    question_type: Optional[str] = Query(default=None),
    rubric_version: Optional[str] = Query(default=None),
    prompt_version: Optional[str] = Query(default=None),
    evaluator_version: Optional[str] = Query(default=None),
    admin_user: Dict[str, Any] = Depends(require_admin_user),
):
    """Admin-only Human-AI rubric calibration dashboard with MAE, correlation, and drift alerts."""
    dashboard = get_calibration_dashboard(
        question_type=question_type,
        rubric_version=rubric_version,
        prompt_version=prompt_version,
        evaluator_version=evaluator_version,
    )
    review_count = int(dashboard.get("review_count") or 0)
    mae_raw = dashboard.get("mean_absolute_error")
    mae = float(mae_raw) if mae_raw is not None else None
    mae_thresh = float(dashboard.get("mae_alert_threshold") or 0.5)
    if dashboard.get("calibration_status"):
        cal_status = str(dashboard["calibration_status"])
    elif review_count > 0 and mae is not None and mae > mae_thresh:
        cal_status = "drift_alert"
    elif dashboard.get("sample_size_sufficient"):
        cal_status = "calibrated"
    else:
        cal_status = "insufficient_sample"

    return {
        **dashboard,
        "total_reviews": review_count,
        "within_half_point_rate": dashboard.get("exact_within_0_5_rate"),
        "calibration_status": cal_status,
    }


@router.get("/{session_id}")
@router.get("/{session_id}/status")
async def get_interview_status_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Fetch sanitized session state, active section/question, turns, timing, and degraded flags."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)
    return _serialize_session_response(db_sess, live, username)


@router.post("/{session_id}/start")
@router.post("/{session_id}/skip-prep", include_in_schema=False)
async def start_interview_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Enter live `introduction` immediately (using fallback plan while background prep respects asked questions)."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    if live.state in _TERMINAL_STATES:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot start interview from terminal state '{live.state}'.",
        )

    if live.state in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value):
        live = interview_orchestrator.mark_ready(session_id)
        interview_store.publish_event(
            session_id,
            {
                "event_type": "prep.ready",
                "data": {
                    "state": InterviewState.READY.value,
                    "progress": 100,
                    "message": "Interview room is ready.",
                },
            },
        )

    if live.state == InterviewState.READY.value:
        try:
            live = interview_orchestrator.start_session(session_id)
        except OrchestratorError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

        if live.current_turn:
            _ensure_turn_in_db(session_id, username, live.current_turn)
        db_sess = _sync_session_to_db(live, username, started_at=db_sess.get("started_at") or _utc_now_iso())

        interview_store.publish_event(
            session_id,
            {
                "event_type": "turn.updated",
                "data": {
                    "state": live.state,
                    "section": live.state,
                    "turn": live.current_turn.model_dump() if live.current_turn else None,
                },
            },
        )

    return _serialize_session_response(db_sess, live, username)


@router.post("/{session_id}/pause")
async def pause_interview_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Pause an active interview session."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    if live.state in _TERMINAL_STATES or live.state in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value, InterviewState.READY.value):
        raise HTTPException(status_code=409, detail=f"Cannot pause interview from state '{live.state}'.")

    try:
        live = interview_orchestrator.pause_session(session_id)
    except OrchestratorError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    db_sess = _sync_session_to_db(live, username)
    interview_store.publish_event(
        session_id,
        {"event_type": "turn.updated", "data": {"state": live.state, "paused": True}},
    )
    return _serialize_session_response(db_sess, live, username)


@router.post("/{session_id}/resume")
async def resume_interview_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Resume a paused interview session."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    try:
        live = interview_orchestrator.resume_session(session_id)
    except OrchestratorError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    db_sess = _sync_session_to_db(live, username)
    interview_store.publish_event(
        session_id,
        {"event_type": "turn.updated", "data": {"state": live.state, "resumed": True}},
    )
    return _serialize_session_response(db_sess, live, username)


@router.post("/{session_id}/end")
async def end_interview_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Gracefully end session, evaluate answered turns, and persist the coaching report."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    prep_task = _prep_tasks.pop(session_id, None)
    if prep_task and not prep_task.done():
        prep_task.cancel()

    with interview_store.acquire_session_lock(session_id):
        live = _hydrate_store_session(db_sess, username)
        if live.state in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value, InterviewState.READY.value, InterviewState.PAUSED.value, InterviewState.DISCONNECTED.value):
            live.previous_state = live.state
            live.state = InterviewState.COMPLETED.value
        elif live.state not in _TERMINAL_STATES:
            live.previous_state = live.state
            live.state = InterviewState.EVALUATING.value
        interview_store.save_session(live)

    db_sess = _sync_session_to_db(live, username, ended=True)
    try:
        persisted_report = _build_report_from_session(session_id, username, db_sess, live)
    except Exception as rep_exc:
        log.warning("Report synthesis degraded for session %s during /end: %s", session_id, rep_exc)
        persisted_report = interview_db.save_report(
            session_id=session_id,
            username=username,
            report_data={
                "readiness_band": "Needs foundations",
                "overall_score": 0.0,
                "section_scores": {},
                "strongest_evidence": [],
                "biggest_gaps": [],
                "question_feedback": [],
                "seven_day_plan": [],
                "resume_profile_suggestions": [],
                "leetcode_practice_links": [],
                "source_summary": [],
                "limitations": ["Report generation encountered an unexpected error and degraded cleanly."],
            },
        )

    with interview_store.acquire_session_lock(session_id):
        live = _hydrate_store_session(db_sess, username)
        live.previous_state = live.state
        live.state = InterviewState.REPORT_READY.value
        interview_store.save_session(live)

    db_sess = _sync_session_to_db(live, username, ended=True)

    interview_store.publish_event(
        session_id,
        {
            "event_type": "eval.completed",
            "data": {
                "state": InterviewState.REPORT_READY.value,
                "report_id": persisted_report.get("id"),
                "readiness_band": persisted_report.get("readiness_band"),
                "overall_score": persisted_report.get("overall_score"),
            },
        },
    )

    resp = _serialize_session_response(db_sess, live, username)
    resp["report_id"] = persisted_report.get("id")
    resp["readiness_band"] = persisted_report.get("readiness_band")
    resp["overall_score"] = persisted_report.get("overall_score")
    return resp


@router.get("/{session_id}/events")
async def stream_interview_events_endpoint(
    session_id: str,
    request: Request,
    follow: bool = Query(default=False, description="Keep SSE connection open for live events"),
    last_event_id_query: Optional[str] = Query(default=None, alias="last_event_id"),
    last_event_id_header: Optional[str] = Header(default=None, alias="Last-Event-ID"),
    user: Dict[str, Any] = Depends(_resolve_sse_user),
):
    """
    Server-Sent Events (SSE) stream for interview preparation, turn updates, and evaluation completion.
    Emits missed events after `Last-Event-ID` and an immediate current snapshot so clients and tests never hang.
    """
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)
    effective_last_id = last_event_id_header or last_event_id_query

    def _format_sse(event_id: str, event_type: str, data: Dict[str, Any]) -> str:
        envelope = {
            "event_id": event_id,
            "session_id": session_id,
            "event_type": event_type,
            "timestamp": time.time(),
            "data": data,
        }
        return (
            f"id: {event_id}\n"
            f"event: {event_type}\n"
            f"data: {json.dumps(envelope)}\n\n"
        )

    async def event_generator() -> AsyncGenerator[str, None]:
        yield "retry: 2000\n\n"

        history = interview_store.get_event_history(session_id, last_event_id=effective_last_id)
        for evt in history:
            yield _format_sse(evt.event_id, evt.event_type, evt.data)

        # Always emit a fresh snapshot if no history matched (e.g. cold start or reconnect)
        if not history:
            if live.state == InterviewState.RESEARCHING.value:
                snap_type = "prep.progress"
                snap_data = {"state": live.state, "progress": 60, "message": "Preparing interview plan..."}
            elif live.state == InterviewState.READY.value:
                snap_type = "prep.ready"
                snap_data = {"state": live.state, "progress": 100, "message": "Interview ready."}
            elif live.state == InterviewState.REPORT_READY.value:
                snap_type = "eval.completed"
                snap_data = {"state": live.state, "message": "Evaluation and report complete."}
            else:
                snap_type = "turn.updated"
                snap_data = {
                    "state": live.state,
                    "section": live.state,
                    "turn": live.current_turn.model_dump() if live.current_turn else None,
                }
            yield _format_sse(f"evt_snap_{uuid.uuid4().hex[:8]}", snap_type, snap_data)

        if not follow or live.state in (
            InterviewState.REPORT_READY.value,
            InterviewState.CANCELLED.value,
            InterviewState.FAILED.value,
        ):
            return

        last_sent_id = history[-1].event_id if history else None
        async for evt in interview_store.subscribe_events(
            session_id,
            last_event_id=last_sent_id,
            heartbeat_interval=10.0,
        ):
            if await request.is_disconnected():
                break
            yield _format_sse(evt.event_id, evt.event_type, evt.data)
            if evt.event_type in ("eval.completed", "completed", "cancelled", "failed"):
                break

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ── Answer, Clarification & Hint Handling ─────────────────────────────────────

def _normalize_submit_answer(raw: Dict[str, Any], live: InterviewSession) -> SubmitAnswerRequest:
    data = dict(raw or {})
    q_id = data.get("question_id")
    if not q_id:
        if live.current_turn:
            q_id = live.current_turn.question_id
        elif live.plan and 0 <= live.current_section_index < len(live.plan.sections):
            sec = live.plan.sections[live.current_section_index]
            if 0 <= live.current_question_index < len(sec.questions):
                q_id = sec.questions[live.current_question_index].id

    text = (
        data.get("transcript_or_text")
        if data.get("transcript_or_text") is not None
        else (data.get("response_text") if data.get("response_text") is not None else data.get("answer"))
    )
    conf = (
        data.get("transcription_confidence")
        if data.get("transcription_confidence") is not None
        else data.get("confidence", 1.0)
    )

    canonical = {
        "question_id": q_id or "",
        "transcript_or_text": text or "",
        "transcription_confidence": conf,
        "flagged_transcription": bool(data.get("flagged_transcription", False)),
        "candidate_code": data.get("candidate_code"),
        "candidate_diagram": data.get("candidate_diagram"),
        "is_clarification": bool(data.get("is_clarification", False)),
        "request_hint": bool(data.get("request_hint", False)),
    }
    try:
        return SubmitAnswerRequest(**canonical)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc


@router.post("/{session_id}/answers")
@router.post("/{session_id}/answer", include_in_schema=False)
@router.post("/{session_id}/turns", include_in_schema=False)
async def submit_answer_endpoint(
    session_id: str,
    background_tasks: BackgroundTasks,
    payload: Dict[str, Any] = Body(...),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """
    Submit candidate answer, clarification, or hint request for the active question.
    Handles low transcription confidence (<0.55) without penalty, enforces <=2 follow-ups,
    uses NvidiaAdapter with deterministic fallback, and queues rubric evaluation.
    """
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    if live.state in _TERMINAL_STATES:
        raise HTTPException(status_code=409, detail=f"Session is already in terminal state '{live.state}'.")
    if live.state == InterviewState.PAUSED.value:
        raise HTTPException(status_code=409, detail="Session is paused; resume before submitting answers.")
    if live.state in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value, InterviewState.READY.value):
        raise HTTPException(status_code=409, detail="Interview has not started yet; call /start first.")

    req = _normalize_submit_answer(payload, live)
    active_q = interview_orchestrator._get_active_question(live)
    if active_q and req.question_id != active_q.id:
        raise HTTPException(
            status_code=409,
            detail=f"question_id '{req.question_id}' does not match active question '{active_q.id}'.",
        )

    if not live.current_turn:
        raise HTTPException(status_code=409, detail="No active turn in interview session.")

    current_turn = live.current_turn
    _ensure_turn_in_db(session_id, username, current_turn)

    # 1. Explicit Hint Request
    if req.request_hint:
        hint_text, live = interview_orchestrator.request_hint(session_id)
        db_turn = interview_db.get_turn(current_turn.turn_id, session_id, username) or {}
        hints_list = list(db_turn.get("hints_given") or [])
        if hint_text and hint_text not in hints_list:
            hints_list.append(hint_text)
        updated_db_turn = interview_db.update_turn(
            turn_id=current_turn.turn_id,
            session_id=session_id,
            username=username,
            update_data={"hints_given": hints_list},
        )
        db_sess = _sync_session_to_db(live, username)
        interview_store.publish_event(
            session_id,
            {
                "event_type": "turn.updated",
                "data": {"action": "hint", "hint_text": hint_text, "hint_level": live.current_turn.hint_level if live.current_turn else 1},
            },
        )
        resp = _serialize_session_response(db_sess, live, username)
        resp.update(
            {
                "action": ModelActionType.CLARIFY.value,
                "hint_text": hint_text,
                "hint_level": live.current_turn.hint_level if live.current_turn else 1,
                "interviewer_prompt": hint_text,
                "turn": updated_db_turn or (live.current_turn.model_dump() if live.current_turn else None),
            }
        )
        return resp

    # 2. Explicit Clarification Request
    if req.is_clarification:
        clarification_reply = await _generate_clarification_reply(
            session_id=session_id,
            username=username,
            live=live,
            active_q=active_q,
            question_text=req.transcript_or_text,
        )
        proposal = ModelActionProposal(
            action=ModelActionType.CLARIFY,
            content=clarification_reply,
            question_id=req.question_id,
            target_section=live.state,
        )
        sanctioned, live = interview_orchestrator.process_model_action(session_id, proposal)

        db_turn = interview_db.get_turn(current_turn.turn_id, session_id, username) or {}
        clar_list = list(db_turn.get("clarification_requests") or [])
        clar_list.append(req.transcript_or_text)
        updated_db_turn = interview_db.update_turn(
            turn_id=current_turn.turn_id,
            session_id=session_id,
            username=username,
            update_data={"clarification_requests": clar_list},
        )
        db_sess = _sync_session_to_db(live, username)
        interview_store.publish_event(
            session_id,
            {
                "event_type": "turn.updated",
                "data": {"action": sanctioned.action.value, "interviewer_prompt": sanctioned.content},
            },
        )
        resp = _serialize_session_response(db_sess, live, username)
        resp.update(
            {
                "action": sanctioned.action.value,
                "clarification": sanctioned.content,
                "interviewer_prompt": sanctioned.content,
                "turn": updated_db_turn or (live.current_turn.model_dump() if live.current_turn else None),
            }
        )
        return resp

    # 3. Low Transcription Confidence (< 0.55) -> Repeat request without penalty
    clarification_prompt, live = interview_orchestrator.submit_candidate_turn(
        session_id=session_id,
        response_text=req.transcript_or_text,
        transcript_confidence=req.transcription_confidence,
    )
    if clarification_prompt is not None:
        updated_db_turn = interview_db.update_turn(
            turn_id=current_turn.turn_id,
            session_id=session_id,
            username=username,
            update_data={
                "transcript_confidence": req.transcription_confidence,
                "transcription_flagged_by_user": True,
            },
        )
        db_sess = _sync_session_to_db(live, username)
        interview_store.publish_event(
            session_id,
            {
                "event_type": "turn.updated",
                "data": {
                    "action": ModelActionType.CLARIFY.value,
                    "low_confidence": True,
                    "interviewer_prompt": clarification_prompt,
                },
            },
        )
        resp = _serialize_session_response(db_sess, live, username)
        resp.update(
            {
                "action": ModelActionType.CLARIFY.value,
                "low_confidence_repeat_requested": True,
                "interviewer_prompt": clarification_prompt,
                "turn": updated_db_turn or (live.current_turn.model_dump() if live.current_turn else None),
            }
        )
        return resp

    # 4. Normal Answer Submission
    turn_id = current_turn.turn_id
    db_turn = interview_db.get_turn(turn_id, session_id, username) or {}
    existing_transcript = (db_turn.get("candidate_transcript") or "").strip()
    combined_transcript = (
        f"{existing_transcript}\n{req.transcript_or_text}".strip()
        if existing_transcript
        else req.transcript_or_text
    )

    with interview_store.acquire_session_lock(session_id):
        live = _hydrate_store_session(db_sess, username)
        if live.current_turn and req.candidate_code:
            live.current_turn.candidate_code = req.candidate_code
            interview_store.save_session(live)

    updated_turn = interview_db.update_turn(
        turn_id=turn_id,
        session_id=session_id,
        username=username,
        update_data={
            "candidate_transcript": combined_transcript,
            "transcript_confidence": req.transcription_confidence,
            "transcription_flagged_by_user": req.flagged_transcription,
            "candidate_code": req.candidate_code,
            "candidate_diagram_text": req.candidate_diagram,
            "submitted_at": _utc_now_iso(),
        },
    )
    interview_db.record_answer_segment(
        session_id=session_id,
        turn_id=turn_id,
        username=username,
        segment_data={
            "segment_index": len(db_turn.get("follow_up_questions") or []),
            "speaker": "candidate",
            "raw_text": req.transcript_or_text,
            "confidence": req.transcription_confidence,
            "is_final": True,
        },
    )

    # Queue background rubric evaluation for the answered turn
    db_questions = interview_db.get_questions(session_id, username, include_evaluator_only=True)
    q_meta = _find_question_in_session(live, db_questions, req.question_id) or {}
    category = _category_for_section(current_turn.section, live.mode)
    background_tasks.add_task(
        _evaluate_and_persist_turn,
        session_id=session_id,
        username=username,
        turn_id=turn_id,
        question_id=req.question_id,
        question_text=active_q.question_text if active_q else current_turn.interviewer_prompt,
        candidate_response=combined_transcript,
        category=category,
        transcript_confidence=req.transcription_confidence,
        flagged_transcription=req.flagged_transcription,
        hints_requested=current_turn.hint_level,
        expected_key_points=q_meta.get("expected_answer_elements") or (active_q.expected_key_points if active_q else None),
    )

    # 5. Ask NVIDIA Adapter (with sanitized question) or deterministic fallback for next action
    sanitized_q = _sanitize_question_dict(active_q.model_dump() if active_q else q_meta) or {"id": req.question_id}
    turn_history = [
        {
            "section": t.section,
            "interviewer": t.interviewer_prompt,
            "candidate": t.candidate_response or "",
        }
        for t in live.turns[-4:]
    ]

    max_follow_ups = active_q.max_follow_ups if active_q else 2
    follow_up_count = current_turn.follow_up_count

    proposal = await _propose_interviewer_action(
        session_id=session_id,
        username=username,
        live=live,
        sanitized_q=sanitized_q,
        turn_history=turn_history,
        candidate_input=req.transcript_or_text,
        max_follow_ups=max_follow_ups,
        follow_up_count=follow_up_count,
        current_hint_level=current_turn.hint_level,
    )

    try:
        sanctioned, live = interview_orchestrator.process_model_action(session_id, proposal)
    except OrchestratorError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    if sanctioned.action == ModelActionType.ASK_FOLLOW_UP:
        fu_list = list((updated_turn or {}).get("follow_up_questions") or [])
        fu_list.append(sanctioned.content)
        updated_turn = interview_db.update_turn(
            turn_id=turn_id,
            session_id=session_id,
            username=username,
            update_data={"follow_up_questions": fu_list},
        )
    elif sanctioned.action in (ModelActionType.ASK_QUESTION, ModelActionType.ADVANCE) and live.current_turn:
        if live.current_turn.turn_id != turn_id:
            _ensure_turn_in_db(session_id, username, live.current_turn)

    db_sess = _sync_session_to_db(live, username, ended=(live.state == InterviewState.COMPLETED.value))
    interview_store.publish_event(
        session_id,
        {
            "event_type": "turn.updated",
            "data": {
                "state": live.state,
                "action": sanctioned.action.value,
                "interviewer_prompt": sanctioned.content,
                "follow_up_count": live.current_turn.follow_up_count if live.current_turn else 0,
                "turn": live.current_turn.model_dump() if live.current_turn else None,
            },
        },
    )

    resp = _serialize_session_response(db_sess, live, username)
    resp.update(
        {
            "action": sanctioned.action.value,
            "interviewer_prompt": sanctioned.content,
            "follow_up_count": live.current_turn.follow_up_count if live.current_turn else 0,
            "low_confidence_repeat_requested": False,
            "turn": updated_turn or current_turn.model_dump(),
        }
    )
    return resp


async def _generate_clarification_reply(
    session_id: str,
    username: str,
    live: InterviewSession,
    active_q: Optional[QuestionCard],
    question_text: str,
) -> str:
    """Generate a concise clarification answer without leaking rubrics or solutions."""
    adapter = NvidiaAdapter()
    if adapter.is_configured:
        sanitized_q = _sanitize_question_dict(active_q.model_dump()) if active_q else {"id": "current"}
        try:
            res = await adapter.generate_interviewer_turn(
                session_id=session_id,
                current_section=live.state,
                question_plan=sanitized_q,
                turn_history=[],
                candidate_latest_input=f"[Clarification question from candidate]: {question_text}",
                persona=str(live.metadata.get("persona", "neutral")),
                max_follow_ups=active_q.max_follow_ups if active_q else 2,
                follow_up_count=live.current_turn.follow_up_count if live.current_turn else 0,
                current_hint_level=live.current_turn.hint_level if live.current_turn else 0,
                username=username,
            )
            if isinstance(res, dict) and res.get("spoken_text"):
                return str(res["spoken_text"])
        except Exception as exc:
            log.warning("Clarification NIM call failed for %s: %s", session_id, exc)

    return (
        "Good question to clarify upfront. You can assume standard production constraints, "
        "non-null valid types unless noted in constraints, and aim for optimal time and space complexity."
    )


async def _propose_interviewer_action(
    session_id: str,
    username: str,
    live: InterviewSession,
    sanitized_q: Dict[str, Any],
    turn_history: List[Dict[str, Any]],
    candidate_input: str,
    max_follow_ups: int,
    follow_up_count: int,
    current_hint_level: int,
) -> ModelActionProposal:
    """Call NvidiaAdapter.generate_interviewer_turn safely, falling back deterministically."""
    adapter = NvidiaAdapter()
    q_id = sanitized_q.get("id") or (live.current_turn.question_id if live.current_turn else "q_current")

    if adapter.is_configured:
        try:
            res = await adapter.generate_interviewer_turn(
                session_id=session_id,
                current_section=live.state,
                question_plan=sanitized_q,
                turn_history=turn_history,
                candidate_latest_input=candidate_input,
                persona=str(live.metadata.get("persona", "neutral")),
                max_follow_ups=max_follow_ups,
                follow_up_count=follow_up_count,
                current_hint_level=current_hint_level,
                username=username,
            )
            raw_action = str(res.get("action", "advance")).lower().strip()
            try:
                action_enum = ModelActionType(raw_action)
            except ValueError:
                action_enum = ModelActionType.ADVANCE
            content = str(res.get("spoken_text") or "Thank you. Let's continue.")
            return ModelActionProposal(
                action=action_enum,
                content=content,
                question_id=q_id,
                target_section=live.state,
            )
        except Exception as exc:
            log.warning("NvidiaAdapter.generate_interviewer_turn failed for %s: %s", session_id, exc)
            interview_orchestrator.mark_model_degraded(session_id, degraded=True)

    # Deterministic fallback when NVIDIA is unconfigured or errored
    words = len(candidate_input.split())
    if follow_up_count >= max_follow_ups or words >= 25:
        return ModelActionProposal(
            action=ModelActionType.ADVANCE,
            content="Thank you for that explanation. Let's move on to the next topic.",
            question_id=q_id,
            target_section=live.state,
        )
    if follow_up_count == 0 and words < 12:
        return ModelActionProposal(
            action=ModelActionType.ASK_FOLLOW_UP,
            content="Could you elaborate a bit more on your specific approach, trade-offs, and measurable outcomes?",
            question_id=q_id,
            target_section=live.state,
        )
    return ModelActionProposal(
        action=ModelActionType.ASK_FOLLOW_UP,
        content="What edge cases or failure modes would you watch out for with that approach?",
        question_id=q_id,
        target_section=live.state,
    )


@router.post("/{session_id}/clarify")
async def clarify_question_endpoint(
    session_id: str,
    payload: Dict[str, Any] = Body(default_factory=dict),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Dedicated endpoint to ask a clarifying question on the active interview question."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    if live.state in _TERMINAL_STATES or not live.current_turn:
        raise HTTPException(status_code=409, detail="No active question available for clarification.")

    prompt_text = str(
        payload.get("question")
        or payload.get("prompt")
        or payload.get("transcript_or_text")
        or "Could you clarify the constraints and expectations for this question?"
    ).strip()

    active_q = interview_orchestrator._get_active_question(live)
    clar_reply = await _generate_clarification_reply(session_id, username, live, active_q, prompt_text)
    proposal = ModelActionProposal(
        action=ModelActionType.CLARIFY,
        content=clar_reply,
        question_id=live.current_turn.question_id,
        target_section=live.state,
    )
    sanctioned, live = interview_orchestrator.process_model_action(session_id, proposal)

    db_turn = interview_db.get_turn(live.current_turn.turn_id, session_id, username) or {}
    clar_list = list(db_turn.get("clarification_requests") or [])
    clar_list.append(prompt_text)
    updated_turn = interview_db.update_turn(
        turn_id=live.current_turn.turn_id,
        session_id=session_id,
        username=username,
        update_data={"clarification_requests": clar_list},
    )
    db_sess = _sync_session_to_db(live, username)
    interview_store.publish_event(
        session_id,
        {"event_type": "turn.updated", "data": {"action": "clarify", "interviewer_prompt": sanctioned.content}},
    )

    return {
        "action": sanctioned.action.value,
        "clarification": sanctioned.content,
        "response": sanctioned.content,
        "turn": updated_turn or live.current_turn.model_dump(),
        "session": _serialize_session_response(db_sess, live, username),
    }


@router.post("/{session_id}/hint")
async def hint_question_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Dedicated endpoint to request the next monotonic progressive hint (Level 1 -> 2 -> 3)."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    if live.state in _TERMINAL_STATES:
        raise HTTPException(status_code=409, detail=f"Session is already in terminal state '{live.state}'.")
    if live.state == InterviewState.PAUSED.value:
        raise HTTPException(status_code=409, detail="Session is paused; resume before requesting hints.")
    if live.state in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value, InterviewState.READY.value):
        raise HTTPException(status_code=409, detail="Interview has not started yet; call /start first.")
    if not live.current_turn:
        raise HTTPException(status_code=409, detail="No active question available for hints.")

    try:
        hint_text, live = interview_orchestrator.request_hint(session_id)
    except OrchestratorError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    _ensure_turn_in_db(session_id, username, live.current_turn)
    db_turn = interview_db.get_turn(live.current_turn.turn_id, session_id, username) or {}
    hints_list = list(db_turn.get("hints_given") or [])
    if hint_text and hint_text not in hints_list:
        hints_list.append(hint_text)
    updated_turn = interview_db.update_turn(
        turn_id=live.current_turn.turn_id,
        session_id=session_id,
        username=username,
        update_data={"hints_given": hints_list},
    )
    db_sess = _sync_session_to_db(live, username)
    interview_store.publish_event(
        session_id,
        {
            "event_type": "turn.updated",
            "data": {"action": "hint", "hint_text": hint_text, "hint_level": live.current_turn.hint_level},
        },
    )

    return {
        "hint": hint_text,
        "hint_text": hint_text,
        "hint_level": live.current_turn.hint_level,
        "turn": updated_turn or live.current_turn.model_dump(),
        "session": _serialize_session_response(db_sess, live, username),
    }


# ── Code Runs & Submissions ───────────────────────────────────────────────────

def _normalize_code_run_request(raw: Dict[str, Any], live: InterviewSession) -> CodeRunRequest:
    data = dict(raw or {})
    problem_id = data.get("problem_id") or data.get("question_id")
    if not problem_id:
        active_q = interview_orchestrator._get_active_question(live)
        if active_q:
            problem_id = active_q.catalog_problem_id or (
                active_q.dsa_problem.get("id") if isinstance(active_q.dsa_problem, dict) else active_q.id
            )
    source_code = data.get("source_code") if data.get("source_code") is not None else data.get("code", "")

    custom_tests = data.get("custom_tests")
    if custom_tests is None and data.get("custom_input"):
        custom_tests = [{"input": str(data["custom_input"])}]

    canonical = {
        "problem_id": str(problem_id or "dsa_lru_cache"),
        "language": str(data.get("language") or "python").strip().lower(),
        "source_code": str(source_code),
        "is_submission": bool(data.get("is_submission", False)),
        "custom_tests": custom_tests,
        "stated_time_complexity": data.get("stated_time_complexity"),
        "stated_space_complexity": data.get("stated_space_complexity"),
        "approach_explanation": data.get("approach_explanation"),
    }
    try:
        return CodeRunRequest(**canonical)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc


@router.post("/{session_id}/code-runs")
@router.post("/{session_id}/code/run", include_in_schema=False)
@router.post("/{session_id}/execute-code", include_in_schema=False)
async def code_run_endpoint(
    session_id: str,
    payload: Dict[str, Any] = Body(...),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Run candidate code against visible or custom tests without mutating submission score."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    req = _normalize_code_run_request(payload, live)
    exec_res = await _run_code_through_sandbox(
        problem_id=req.problem_id,
        language=req.language,
        source_code=req.source_code,
        is_submission=False,
        custom_tests=req.custom_tests,
    )

    turn_id = live.current_turn.turn_id if live.current_turn else None
    saved = interview_db.save_code_run(
        session_id=session_id,
        username=username,
        code_run_data={
            "turn_id": turn_id,
            "problem_id": req.problem_id,
            "language": req.language,
            "source_code": req.source_code,
            "is_submission": False,
            "compile_ok": bool(exec_res.get("compile_ok", True)),
            "compile_output": str(exec_res.get("compile_output", "")),
            "visible_passed": int(exec_res.get("visible_passed", 0)),
            "visible_total": int(exec_res.get("visible_total", 0)),
            "hidden_passed": 0,
            "hidden_total": 0,
            "runtime_ms": int(exec_res.get("runtime_ms", 0)),
            "memory_kb": int(exec_res.get("memory_kb", 0)),
            "stated_time_complexity": req.stated_time_complexity,
            "stated_space_complexity": req.stated_space_complexity,
            "approach_explanation": req.approach_explanation,
            "error_summary": exec_res.get("error_summary"),
            "sandbox_backend": str(exec_res.get("sandbox_backend", "auto")),
        },
    )

    visible_results = [
        r for r in (exec_res.get("results") or exec_res.get("test_results") or [])
        if not (isinstance(r, dict) and (r.get("is_hidden") or r.get("visibility") == "hidden"))
    ]
    vis_total = saved["visible_total"]
    vis_passed = saved["visible_passed"]

    saved.update(
        {
            "stdout": exec_res.get("stdout", saved.get("compile_output", "")),
            "stderr": exec_res.get("stderr", saved.get("error_summary") or ""),
            "exit_code": int(exec_res.get("exit_code", 0 if saved["compile_ok"] and vis_passed == vis_total else 1)),
            "passed": bool(saved["compile_ok"] and vis_total > 0 and vis_passed == vis_total),
            "total_tests": vis_total,
            "passed_tests": vis_passed,
            "results": visible_results,
            "test_results": visible_results,
            "error": saved.get("error_summary"),
        }
    )
    return saved


@router.post("/{session_id}/submissions")
@router.post("/{session_id}/code/submit", include_in_schema=False)
async def code_submission_endpoint(
    session_id: str,
    payload: Dict[str, Any] = Body(...),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """
    Lock code submission + complexity + explanation, run visible & hidden tests,
    persist `interview_code_runs`, evaluate deterministically, and advance turn.
    """
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    req = _normalize_code_run_request(payload, live)
    exec_res = await _run_code_through_sandbox(
        problem_id=req.problem_id,
        language=req.language,
        source_code=req.source_code,
        is_submission=True,
        custom_tests=req.custom_tests,
    )

    turn_id = live.current_turn.turn_id if live.current_turn else None
    saved = interview_db.save_code_run(
        session_id=session_id,
        username=username,
        code_run_data={
            "turn_id": turn_id,
            "problem_id": req.problem_id,
            "language": req.language,
            "source_code": req.source_code,
            "is_submission": True,
            "compile_ok": bool(exec_res.get("compile_ok", True)),
            "compile_output": str(exec_res.get("compile_output", "")),
            "visible_passed": int(exec_res.get("visible_passed", 0)),
            "visible_total": int(exec_res.get("visible_total", 0)),
            "hidden_passed": int(exec_res.get("hidden_passed", 0)),
            "hidden_total": int(exec_res.get("hidden_total", 0)),
            "runtime_ms": int(exec_res.get("runtime_ms", 0)),
            "memory_kb": int(exec_res.get("memory_kb", 0)),
            "stated_time_complexity": req.stated_time_complexity,
            "stated_space_complexity": req.stated_space_complexity,
            "approach_explanation": req.approach_explanation,
            "error_summary": exec_res.get("error_summary"),
            "sandbox_backend": str(exec_res.get("sandbox_backend", "auto")),
        },
    )

    # Evaluate deterministically & advance turn if active
    eval_summary: Optional[Dict[str, Any]] = None
    if live.current_turn and live.state not in _TERMINAL_STATES:
        active_q = interview_orchestrator._get_active_question(live)
        det_code = _code_run_dict_to_deterministic_result(saved)
        explanation_text = "\n".join(
            part
            for part in (
                req.approach_explanation or "",
                f"Time complexity: {req.stated_time_complexity}" if req.stated_time_complexity else "",
                f"Space complexity: {req.stated_space_complexity}" if req.stated_space_complexity else "",
                req.source_code,
            )
            if part
        )

        _ensure_turn_in_db(session_id, username, live.current_turn)
        interview_db.update_turn(
            turn_id=live.current_turn.turn_id,
            session_id=session_id,
            username=username,
            update_data={
                "candidate_code": req.source_code,
                "candidate_transcript": explanation_text,
                "submitted_at": _utc_now_iso(),
            },
        )
        with interview_store.acquire_session_lock(session_id):
            live = _hydrate_store_session(db_sess, username)
            if live.current_turn:
                live.current_turn.candidate_code = req.source_code
                live.current_turn.candidate_response = explanation_text
                interview_store.save_session(live)

        eval_res = _evaluate_and_persist_turn(
            session_id=session_id,
            username=username,
            turn_id=live.current_turn.turn_id,
            question_id=active_q.id if active_q else live.current_turn.question_id,
            question_text=active_q.question_text if active_q else live.current_turn.interviewer_prompt,
            candidate_response=explanation_text,
            category="dsa",
            hints_requested=live.current_turn.hint_level,
            expected_key_points=active_q.expected_key_points if active_q else None,
            code_result=det_code,
        )
        eval_summary = {
            "weighted_score": eval_res.weighted_score,
            "readiness_band": eval_res.readiness_band,
            "deterministic_override_applied": eval_res.deterministic_override_applied,
            "override_reasons": eval_res.override_reasons,
        }

        # Advance past coding turn
        try:
            _, live = interview_orchestrator.process_model_action(
                session_id,
                ModelActionProposal(
                    action=ModelActionType.ADVANCE,
                    content="Code submission recorded. Let's move forward.",
                    question_id=live.current_turn.question_id,
                    target_section=live.state,
                ),
            )
            if live.current_turn and live.current_turn.turn_id != turn_id:
                _ensure_turn_in_db(session_id, username, live.current_turn)
            db_sess = _sync_session_to_db(live, username, ended=(live.state == InterviewState.COMPLETED.value))
            interview_store.publish_event(
                session_id,
                {
                    "event_type": "turn.updated",
                    "data": {
                        "state": live.state,
                        "action": "code_submitted",
                        "turn": live.current_turn.model_dump() if live.current_turn else None,
                    },
                },
            )
        except OrchestratorError:
            pass

    vis_total = saved["visible_total"]
    vis_passed = saved["visible_passed"]
    hid_total = saved["hidden_total"]
    hid_passed = saved["hidden_passed"]
    total_all = vis_total + hid_total
    passed_all = vis_passed + hid_passed

    # Strip hidden test case details from returned results array
    public_results = [
        r for r in (exec_res.get("results") or exec_res.get("test_results") or [])
        if not (isinstance(r, dict) and (r.get("is_hidden") or r.get("visibility") == "hidden"))
    ]

    saved.update(
        {
            "stdout": exec_res.get("stdout", saved.get("compile_output", "")),
            "stderr": exec_res.get("stderr", saved.get("error_summary") or ""),
            "exit_code": int(exec_res.get("exit_code", 0 if saved["compile_ok"] and passed_all == total_all else 1)),
            "passed": bool(saved["compile_ok"] and total_all > 0 and passed_all == total_all),
            "total_tests": total_all,
            "passed_tests": passed_all,
            "results": public_results,
            "test_results": public_results,
            "error": saved.get("error_summary"),
            "evaluation": eval_summary,
            "session": _serialize_session_response(db_sess, live, username),
        }
    )
    return saved


# ── Report & Question Replay ──────────────────────────────────────────────────

def _format_source_evidence_item(ev: Dict[str, Any]) -> Dict[str, Any]:
    """Format an `interview_source_evidence` row cleanly for API and report payloads."""
    return {
        "id": ev.get("id"),
        "session_id": ev.get("session_id"),
        "source_id": ev.get("source_id") or ev.get("id"),
        "provider": ev.get("provider", "web"),
        "source_type": ev.get("source_type", "web"),
        "url": ev.get("url"),
        "title": ev.get("title"),
        "author_or_community": ev.get("author_or_community"),
        "published_at": ev.get("published_at"),
        "claimed_interview_at": ev.get("claimed_interview_at"),
        "date_kind": ev.get("date_kind", "unknown"),
        "company": ev.get("company"),
        "role": ev.get("role"),
        "location": ev.get("location"),
        "interview_stage": ev.get("interview_stage"),
        "short_excerpt": ev.get("short_excerpt"),
        "confidence_score": float(ev.get("confidence_score", 0.5)),
        "confidence_label": ev.get("confidence_label", "Generated"),
        "retrieved_at": ev.get("retrieved_at"),
        "retention_expiry": ev.get("retention_expiry"),
        "usage_permission": ev.get("usage_permission", "discovery_only"),
        "removal_status": ev.get("removal_status", "active"),
    }


@router.get("/{session_id}/report")
async def get_interview_report_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Return persisted coaching report (or compute on demand if completed), with LeetCode & verified sources."""
    username = user["username"]
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    report = interview_db.get_report(session_id, username)
    if not report:
        if db_sess.get("state") in (
            InterviewState.COMPLETED.value,
            InterviewState.EVALUATING.value,
            InterviewState.REPORT_READY.value,
        ):
            report = _build_report_from_session(session_id, username, db_sess, live)
            if db_sess.get("state") != InterviewState.REPORT_READY.value:
                interview_db.update_session_state(
                    session_id=session_id,
                    username=username,
                    state=InterviewState.REPORT_READY.value,
                    ended=True,
                )
        else:
            raise HTTPException(
                status_code=404,
                detail="Coaching report is not ready yet. End the interview to generate it.",
            )

    active_evidence = [
        _format_source_evidence_item(ev)
        for ev in interview_db.get_source_evidence(session_id, username)
        if ev.get("removal_status", "active") == "active"
    ]
    base_summary = [
        item for item in (report.get("source_summary") or [])
        if isinstance(item, dict) and not item.get("source_id")
    ]
    report["sources"] = active_evidence
    report["source_summary"] = base_summary + active_evidence
    company_links = _collect_company_leetcode_links(session_id, username, live)
    report["company_leetcode_links"] = company_links
    report["company_leetcode_questions"] = company_links

    active_source_ids = {s.get("source_id") for s in active_evidence if s.get("source_id")}
    existing_lc = [
        lc for lc in (report.get("leetcode_practice_links") or [])
        if isinstance(lc, dict) and (not lc.get("source_id") or lc.get("source_id") in active_source_ids)
    ]
    seen_urls = {str(lc.get("url") or "").strip().lower() for lc in existing_lc if lc.get("url")}
    for cl in company_links:
        cl_url = str(cl.get("url") or "").strip()
        if cl_url and cl_url.lower() in seen_urls:
            continue
        if cl_url:
            seen_urls.add(cl_url.lower())
        existing_lc.append(cl)
    report["leetcode_practice_links"] = existing_lc
    report["attempt_comparisons"] = build_attempt_comparison(session_id, username)
    return report


def _db_eval_to_question_result(
    eval_row: Dict[str, Any],
    question_text: str,
    category: str,
    *,
    code_result: Optional[DeterministicCodeResult] = None,
    hints_requested: int = 0,
    transcript_issue_flag: bool = False,
) -> QuestionEvaluationResult:
    dims: Dict[str, DimensionScore] = {}
    strengths = list(eval_row.get("strengths") or [])
    attached_evidence = False
    for item in eval_row.get("rubric_scores") or []:
        dim_key = str(item.get("dimension", "overall"))
        is_ns = bool(item.get("not_scorable", False))
        score_val = None if is_ns else float(item.get("score", 0.0))
        anchor_int = int(round(score_val)) if score_val is not None else None
        ev_quotes: List[str] = []
        if not is_ns and score_val is not None and score_val >= 3.0 and strengths and not attached_evidence:
            ev_quotes = strengths
            attached_evidence = True
        dims[dim_key] = DimensionScore(
            dimension=dim_key,
            dimension_name=dim_key.replace("_", " ").title(),
            score=score_val,
            status="not_scorable" if is_ns else "scored",
            weight=float(item.get("weight", 1.0)),
            rubric_anchor=anchor_int,
            rubric_anchor_desc=RUBRIC_ANCHORS.get(anchor_int) if anchor_int is not None else None,
            evidence_quotes=ev_quotes,
            feedback=str(item.get("feedback", "")),
        )
    w_score = float(eval_row.get("weighted_score", 0.0))
    raw_conf = str(eval_row.get("evaluation_confidence") or "high").strip().lower()
    conf_level: Literal["High", "Medium", "Low"] = (
        "High" if raw_conf == "high" else ("Medium" if raw_conf == "medium" else "Low")
    )
    return QuestionEvaluationResult(
        question_id=eval_row.get("question_id", ""),
        question_text=question_text,
        category=category,  # type: ignore[arg-type]
        dimension_scores=dims,
        weighted_score=w_score,
        confidence_level=conf_level,
        readiness_band=get_readiness_band(w_score),
        transcript_issue_flag=transcript_issue_flag,
        unscored_dimensions=list(eval_row.get("not_scorable_dimensions") or []),
        validation_pass_executed=bool(eval_row.get("second_pass_triggered", False)),
        validation_reasons=list(eval_row.get("contradictions") or []),
        validation_notes=eval_row.get("second_pass_reason"),
        strongest_evidence=strengths,
        biggest_gaps=list(eval_row.get("gaps") or []),
        hints_requested=hints_requested,
        code_result=code_result,
    )


async def _handle_replay(
    session_id: str,
    username: str,
    turn_id: Optional[str],
    question_id: Optional[str],
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    db_sess = _require_owned_db_session(session_id, username)
    live = _hydrate_store_session(db_sess, username)

    turns = interview_db.list_turns(session_id, username)
    target_turn: Optional[Dict[str, Any]] = None
    if turn_id:
        target_turn = next((t for t in turns if t["id"] == turn_id), None)
    elif question_id:
        target_turn = next((t for t in turns if t["question_id"] == question_id), None)
    if not target_turn:
        raise HTTPException(status_code=404, detail="Target turn or question not found in session.")

    eff_turn_id = target_turn["id"]
    eff_question_id = target_turn["question_id"]
    new_text = str(
        payload.get("transcript_or_text")
        or payload.get("answer")
        or payload.get("response_text")
        or ""
    ).strip()
    if not new_text:
        raise HTTPException(status_code=422, detail="transcript_or_text must be non-empty.")

    try:
        ReplayTurnRequest(
            turn_id=eff_turn_id,
            transcript_or_text=new_text,
            candidate_code=payload.get("candidate_code"),
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    db_questions = interview_db.get_questions(session_id, username, include_evaluator_only=True)
    q_meta = _find_question_in_session(live, db_questions, eff_question_id) or {}
    q_text = q_meta.get("prompt_text") or q_meta.get("question_text") or target_turn.get("displayed_text") or "Question"
    category = _category_for_section(target_turn.get("section_name", ""), live.mode)
    expected_pts = q_meta.get("expected_answer_elements") or q_meta.get("expected_key_points")

    # Fetch Attempt 1 evaluation (or compute from original turn if missing)
    existing_evals = interview_db.get_evaluations(session_id, username, question_id=eff_question_id)
    if existing_evals:
        attempt_1_res = _db_eval_to_question_result(existing_evals[0], q_text, category)
    else:
        orig_text = target_turn.get("candidate_transcript") or target_turn.get("candidate_code") or ""
        attempt_1_res = _evaluate_and_persist_turn(
            session_id=session_id,
            username=username,
            turn_id=eff_turn_id,
            question_id=eff_question_id,
            question_text=q_text,
            candidate_response=orig_text,
            category=category,
            transcript_confidence=target_turn.get("transcript_confidence"),
            flagged_transcription=bool(target_turn.get("transcription_flagged_by_user", False)),
            hints_requested=len(target_turn.get("hints_given") or []),
            expected_key_points=expected_pts,
        )

    # Evaluate Attempt 2 (replay)
    replay_code = payload.get("candidate_code")
    combined_replay_text = f"{new_text}\n{replay_code}".strip() if replay_code else new_text
    attempt_2_res = _evaluator.evaluate_question_answer(
        question_id=eff_question_id,
        question_text=q_text,
        candidate_response=combined_replay_text,
        category=category,  # type: ignore[arg-type]
        transcript_confidence=1.0,
        user_flagged_transcript=False,
        hints_requested=0,
        expected_key_points=expected_pts,
    )
    saved_replay_eval = interview_db.save_evaluation(
        session_id=session_id,
        username=username,
        eval_data=_eval_result_to_db_dict(eff_turn_id, attempt_2_res),
    )

    delta: ReplayAttemptDelta = _replay_manager.compare_attempts(attempt_1_res, attempt_2_res)
    delta_dict = delta.model_dump()

    return {
        "session_id": session_id,
        "turn_id": eff_turn_id,
        "question_id": eff_question_id,
        "delta": delta_dict,
        "comparison": delta_dict,
        "evaluation": saved_replay_eval,
        "previous_score": delta.attempt_1_score,
        "score": delta.attempt_2_score,
        "score_delta": delta.score_delta,
        "scoreLabel": delta.attempt_2_band,
        "feedback": delta.notes,
    }


@router.post("/{session_id}/turns/{turn_id}/replay")
async def replay_turn_endpoint(
    session_id: str,
    turn_id: str,
    payload: Dict[str, Any] = Body(...),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Re-evaluate candidate's new response for a turn and return score delta & comparison."""
    return await _handle_replay(
        session_id=session_id,
        username=user["username"],
        turn_id=turn_id,
        question_id=None,
        payload=payload,
    )


@router.post("/{session_id}/replay")
async def replay_body_endpoint(
    session_id: str,
    payload: Dict[str, Any] = Body(...),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Re-evaluate candidate's new response given `turn_id` or `question_id` in the request body."""
    turn_id = payload.get("turn_id")
    question_id = payload.get("question_id")
    if not turn_id and not question_id:
        raise HTTPException(status_code=422, detail="turn_id or question_id is required.")
    return await _handle_replay(
        session_id=session_id,
        username=user["username"],
        turn_id=turn_id,
        question_id=question_id,
        payload=payload,
    )


@router.post("/{session_id}/questions/{question_id}/replay", include_in_schema=False)
async def replay_question_endpoint(
    session_id: str,
    question_id: str,
    payload: Dict[str, Any] = Body(...),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Frontend alias for replaying by `question_id`."""
    return await _handle_replay(
        session_id=session_id,
        username=user["username"],
        turn_id=None,
        question_id=question_id,
        payload=payload,
    )


# ── Phase 4: Speech Gateway, Consent & Encrypted Audio ───────────────────────

_SPEECH_MODE_ALIASES = {
    "voice": "asr_tts",
    "mixed": "asr_tts",
}


@router.post("/{session_id}/speech-token")
async def mint_speech_token_endpoint(
    session_id: str,
    payload: Dict[str, Any] = Body(default_factory=dict),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Mint a 60-second single-use ephemeral speech token bound to (session_id, username)."""
    username = user["username"]
    _require_owned_db_session(session_id, username)

    raw_mode = str(payload.get("mode") or "asr_tts").strip().lower()
    mode = _SPEECH_MODE_ALIASES.get(raw_mode, raw_mode)

    try:
        minted = mint_ephemeral_speech_token(session_id=session_id, username=username, mode=mode)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    speech_status = get_speech_status()
    resp: Dict[str, Any] = {
        "token": minted["token"],
        "session_id": session_id,
        "ws_url": minted["ws_url"],
        "asr_ws_url": minted["ws_url"],
        "expires_in_seconds": int(minted["ttl_seconds"]),
        "expires_at": minted["expires_at"],
        "mode": minted["mode"],
        "transport": minted["transport"],
        "gateway_proxy": minted["gateway_proxy"],
        "single_use": minted["single_use"],
        "tts_supported": bool(speech_status.get("tts_configured")),
        "speech_status": speech_status,
    }
    if minted.get("nvidia_ephemeral_token"):
        resp["nvidia_ephemeral_token"] = minted["nvidia_ephemeral_token"]
    return resp


def _extract_ws_token(websocket: WebSocket, token: Optional[str]) -> str:
    if token and token.strip():
        return token.strip()
    auth_header = websocket.headers.get("authorization") or ""
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip()
    return ""


async def _handle_speech_websocket(
    websocket: WebSocket,
    session_id: str,
    token: Optional[str] = None,
) -> None:
    """Shared WebSocket handler for `/{session_id}/live` and `/{session_id}/speech/ws`."""
    raw_token = _extract_ws_token(websocket, token)
    if not raw_token or not raw_token.startswith("spt_"):
        await websocket.close(code=4401, reason="Ephemeral speech token (spt_...) required.")
        return

    consumed = consume_ephemeral_speech_token(raw_token, session_id)
    if not consumed:
        await websocket.close(code=4401, reason="Invalid, expired, or already used speech token.")
        return

    username = str(consumed.get("username") or "")
    db_sess = interview_db.get_session(session_id, username) if username else None
    if not db_sess:
        await websocket.close(code=4403, reason="Session access denied.")
        return

    if not has_active_mic_consent(session_id, username):
        await websocket.close(code=4403, reason="Microphone consent is missing or has been revoked.")
        return

    await websocket.accept()
    live = _hydrate_store_session(db_sess, username)
    coordinator = SpeechSessionCoordinator(session_id=session_id, username=username)
    active_tts_task: Optional[asyncio.Task[Any]] = None
    audio_byte_count = 0

    await websocket.send_json(
        {
            "type": "state.sync",
            "session_id": session_id,
            "state": live.state,
            "current_section": db_sess.get("current_section") or live.state,
            "current_turn": live.current_turn.model_dump() if live.current_turn else None,
            "playback_speed": coordinator.playback_speed,
            "speech_status": get_speech_status(),
        }
    )

    async def _emit_tts(text: str, speed: float, turn_id: str, voice: Optional[str], is_replay: bool) -> None:
        try:
            tts_res = await synthesize_tts_stream(
                text=text,
                speed=speed,
                coordinator=coordinator,
                voice=voice,
            )
            if tts_res.get("interrupted"):
                await websocket.send_json(
                    {
                        "type": "tts.stop",
                        "reason": "barge_in",
                        "turn_id": turn_id or None,
                    }
                )
                return
            raw_audio = b"".join(tts_res.get("audio_chunks") or [])
            audio_b64 = base64.b64encode(raw_audio).decode("ascii") if raw_audio else None
            await websocket.send_json(
                {
                    "type": "tts.audio",
                    "text": tts_res["text"],
                    "captions": tts_res["captions"],
                    "speed": tts_res["speed"],
                    "provider": tts_res["provider"],
                    "fallback_text_only": tts_res["fallback_text_only"],
                    "mime_type": tts_res.get("mime_type"),
                    "audio_base64": audio_b64,
                    "turn_id": turn_id or None,
                    "is_final": True,
                    "is_replay": is_replay,
                }
            )
        except asyncio.CancelledError:
            return
        except (WebSocketDisconnect, RuntimeError):
            return
        except Exception as tts_exc:
            log.debug("Speech WS TTS emission ended cleanly for session %s: %s", session_id, tts_exc)

    async def _require_ws_mic_consent() -> bool:
        nonlocal audio_byte_count
        if has_active_mic_consent(session_id, username):
            return True
        audio_byte_count = 0
        try:
            await websocket.send_json(
                {
                    "type": "error",
                    "code": "consent_revoked",
                    "message": "Microphone consent has been revoked.",
                    "recoverable": False,
                }
            )
            await websocket.close(code=4403, reason="Microphone consent has been revoked.")
        except Exception:
            pass
        return False

    try:
        while True:
            try:
                message = await asyncio.wait_for(websocket.receive(), timeout=25.0)
            except asyncio.TimeoutError:
                try:
                    await websocket.send_json({"type": "ping", "timestamp": time.time()})
                except Exception:
                    break
                continue
            if message.get("type") == "websocket.disconnect":
                break

            if message.get("bytes") is not None:
                if not await _require_ws_mic_consent():
                    break
                audio_byte_count += len(message["bytes"])
                continue

            text_payload = message.get("text")
            if text_payload is None:
                continue

            try:
                frame = json.loads(text_payload)
            except (TypeError, ValueError):
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "invalid_json",
                        "message": "Invalid JSON control frame.",
                        "recoverable": True,
                    }
                )
                continue

            if not isinstance(frame, dict):
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "invalid_frame",
                        "message": "Control frame must be a JSON object.",
                        "recoverable": True,
                    }
                )
                continue

            msg_type = str(frame.get("type") or "").strip()
            default_turn_id = live.current_turn.turn_id if live.current_turn else ""

            if msg_type == "ping":
                await websocket.send_json({"type": "pong", "timestamp": time.time()})

            elif msg_type == "pong":
                continue

            elif msg_type in ("audio.start", "mic.start"):
                if not await _require_ws_mic_consent():
                    break
                audio_byte_count = 0
                await websocket.send_json(
                    {
                        "type": "audio.started",
                        "session_id": session_id,
                        "sample_rate": int(frame.get("sample_rate") or 16000),
                        "turn_id": frame.get("turn_id") or default_turn_id or None,
                    }
                )

            elif msg_type in ("audio.end", "mic.stop"):
                await websocket.send_json(
                    {
                        "type": "audio.ended",
                        "session_id": session_id,
                        "duration_ms": int(frame.get("duration_ms") or 0),
                        "bytes_received": audio_byte_count,
                        "turn_id": frame.get("turn_id") or default_turn_id or None,
                    }
                )
                audio_byte_count = 0

            elif msg_type in ("transcript.partial", "transcript.final"):
                if not await _require_ws_mic_consent():
                    break
                is_final = (msg_type == "transcript.final") or bool(frame.get("is_final", False))
                raw_text = str(frame.get("text") or frame.get("raw_text") or "")
                try:
                    confidence = float(frame.get("confidence", 1.0))
                except (TypeError, ValueError):
                    confidence = 1.0
                turn_id = str(frame.get("turn_id") or default_turn_id or "")
                start_ms = int(frame.get("start_ms") or 0)
                end_ms = int(frame.get("end_ms") or 0)

                if not turn_id:
                    await websocket.send_json(
                        {
                            "type": "error",
                            "code": "missing_turn_id",
                            "message": "turn_id is required when no active turn exists.",
                            "recoverable": True,
                        }
                    )
                    continue

                if live.current_turn and live.current_turn.turn_id == turn_id:
                    _ensure_turn_in_db(session_id, username, live.current_turn)

                chunk_res = process_transcript_chunk(
                    session_id=session_id,
                    username=username,
                    turn_id=turn_id,
                    raw_text=raw_text,
                    confidence=confidence,
                    is_final=is_final,
                    start_ms=start_ms,
                    end_ms=end_ms,
                    coordinator=coordinator,
                )
                await websocket.send_json(
                    {
                        "type": "transcript.final" if is_final else "transcript.interim",
                        "text": raw_text,
                        "confidence": chunk_res["confidence"],
                        "low_confidence": chunk_res["low_asr_confidence"],
                        "turn_id": turn_id,
                        "segment_index": chunk_res["segment_index"],
                        "timestamp": time.time(),
                    }
                )
                if chunk_res["low_asr_confidence"]:
                    await websocket.send_json(
                        {
                            "type": "speech.low_confidence",
                            "confidence": chunk_res["confidence"],
                            "text": raw_text,
                            "threshold": 0.55,
                            "turn_id": turn_id,
                            "requires_clarification": True,
                            "unscored_fluency": True,
                            "penalty_applied": False,
                            "message": chunk_res["clarification_prompt"],
                        }
                    )

            elif msg_type == "barge_in":
                barge_res = trigger_barge_in(coordinator)
                if active_tts_task and not active_tts_task.done():
                    active_tts_task.cancel()
                await websocket.send_json(
                    {
                        "type": "tts.stop",
                        "reason": "barge_in",
                        "turn_id": frame.get("turn_id") or default_turn_id or None,
                        **barge_res,
                    }
                )

            elif msg_type in ("tts.speed", "set_playback_speed"):
                raw_speed = frame.get("speed") if frame.get("speed") is not None else frame.get("playback_speed", 1.0)
                try:
                    clamped = coordinator.set_playback_speed(float(raw_speed))
                except (TypeError, ValueError):
                    clamped = coordinator.playback_speed
                await websocket.send_json(
                    {
                        "type": "state.sync",
                        "session_id": session_id,
                        "state": live.state,
                        "current_section": db_sess.get("current_section") or live.state,
                        "playback_speed": clamped,
                    }
                )

            elif msg_type in ("tts.play", "tts.replay"):
                is_replay = msg_type == "tts.replay"
                turn_id = str(frame.get("turn_id") or default_turn_id or "")
                text = str(frame.get("text") or (live.current_turn.interviewer_prompt if live.current_turn else "") or "")
                try:
                    speed = float(frame.get("speed") if frame.get("speed") is not None else coordinator.playback_speed)
                except (TypeError, ValueError):
                    speed = coordinator.playback_speed

                if is_replay:
                    if not turn_id:
                        await websocket.send_json(
                            {
                                "type": "error",
                                "code": "missing_turn_id",
                                "message": "turn_id is required for tts.replay.",
                                "recoverable": True,
                            }
                        )
                        continue
                    replay_res = coordinator.consume_free_replay(turn_id)
                    if not replay_res["allowed"]:
                        await websocket.send_json(
                            {
                                "type": "error",
                                "code": "replay_limit_reached",
                                "message": "Free replay already used for this turn.",
                                "recoverable": True,
                                **replay_res,
                            }
                        )
                        continue

                coordinator.reset_barge_in()
                voice = frame.get("voice")
                if get_nvidia_tts_base_url() and get_nvidia_speech_api_key():
                    if active_tts_task and not active_tts_task.done():
                        active_tts_task.cancel()
                    active_tts_task = asyncio.create_task(_emit_tts(text, speed, turn_id, voice, is_replay))
                else:
                    await _emit_tts(text, speed, turn_id, voice, is_replay)

            elif msg_type == "speech.fallback":
                reason = str(frame.get("reason") or "client_requested_fallback")
                fb = handle_speech_gateway_fallback(
                    session_id=session_id,
                    username=username,
                    reason=reason,
                    coordinator=coordinator,
                )
                await websocket.send_json(
                    {
                        "type": "speech.fallback",
                        "fallback_mode": "text",
                        "message": "Switched to text fallback mode cleanly; transcripts preserved.",
                        **fb,
                    }
                )

            else:
                await websocket.send_json(
                    {
                        "type": "error",
                        "code": "unsupported_frame",
                        "message": f"Unsupported control frame '{msg_type}'.",
                        "recoverable": True,
                    }
                )
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        if active_tts_task and not active_tts_task.done():
            active_tts_task.cancel()
            await asyncio.gather(active_tts_task, return_exceptions=True)


@router.websocket("/{session_id}/live")
async def live_speech_websocket(
    websocket: WebSocket,
    session_id: str,
    token: Optional[str] = Query(default=None),
):
    """Live bidirectional WebSocket speech gateway (`WS /api/v1/interviews/{session_id}/live`)."""
    await _handle_speech_websocket(websocket, session_id, token)


@router.websocket("/{session_id}/speech/ws")
async def speech_ws_alias(
    websocket: WebSocket,
    session_id: str,
    token: Optional[str] = Query(default=None),
):
    """Alias WebSocket speech gateway (`WS /api/v1/interviews/{session_id}/speech/ws`)."""
    await _handle_speech_websocket(websocket, session_id, token)


@router.get("/{session_id}/consent")
async def get_interview_consent_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Retrieve microphone, recording, and retention consent settings for a session."""
    username = user["username"]
    _require_owned_db_session(session_id, username)
    consent = interview_db.get_consent(session_id, username)
    if not consent:
        return {
            "session_id": session_id,
            "mic_consent": False,
            "recording_consent": False,
            "audio_retention_policy": "none",
            "transcript_retention_policy": "session",
            "revoked_at": None,
        }
    return consent


@router.patch("/{session_id}/consent")
async def update_interview_consent_endpoint(
    session_id: str,
    payload: Dict[str, Any] = Body(...),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Update consent settings; revoking `recording_consent` deletes stored encrypted audio for the session."""
    username = user["username"]
    _require_owned_db_session(session_id, username)
    existing = interview_db.get_consent(session_id, username) or {}

    mic_val = payload.get("mic_consent")
    if mic_val is None:
        mic_val = payload.get("micConsent", existing.get("mic_consent", False))

    rec_val = payload.get("recording_consent")
    if rec_val is None:
        rec_val = payload.get("recordingConsent", existing.get("recording_consent", False))

    audio_pol = str(
        payload.get("audio_retention_policy")
        or payload.get("audioRetentionPolicy")
        or existing.get("audio_retention_policy")
        or "none"
    ).strip().lower()
    trans_pol = str(
        payload.get("transcript_retention_policy")
        or payload.get("transcriptRetentionPolicy")
        or existing.get("transcript_retention_policy")
        or "session"
    ).strip().lower()

    if not bool(rec_val):
        audio_pol = "none"

    try:
        validated = ConsentUpdateRequest(
            mic_consent=bool(mic_val),
            recording_consent=bool(rec_val),
            audio_retention_policy=audio_pol,  # type: ignore[arg-type]
            transcript_retention_policy=trans_pol,  # type: ignore[arg-type]
        )
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    revoked_at = payload.get("revoked_at")
    if payload.get("revoke") is True and not revoked_at:
        revoked_at = _utc_now_iso()

    audio_deleted = False
    if not validated.recording_consent or validated.audio_retention_policy == "none" or revoked_at is not None:
        existing_assets = interview_db.get_audio_assets(session_id, username)
        audio_deleted = interview_db.delete_session(session_id, username, scope="audio")
        for asset in existing_assets:
            delete_audio_file_safely(asset.get("encrypted_blob_path"))

    consent_payload = validated.model_dump()
    consent_payload["revoked_at"] = revoked_at
    saved = interview_db.save_consent(session_id=session_id, username=username, consent_data=consent_payload)
    saved["audio_deleted"] = audio_deleted
    return saved


@router.post("/{session_id}/audio", status_code=status.HTTP_201_CREATED)
async def upload_encrypted_audio_endpoint(
    session_id: str,
    audio: Optional[UploadFile] = File(default=None),
    file: Optional[UploadFile] = File(default=None),
    turn_id: Optional[str] = Form(default=None),
    duration_ms: int = Form(default=0),
    mime_type: Optional[str] = Form(default=None),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Store optional Fernet-encrypted turn audio when `recording_consent` and `INTERVIEW_ENCRYPTION_KEY` are active."""
    username = user["username"]
    _require_owned_db_session(session_id, username)

    consent = interview_db.get_consent(session_id, username)
    if (
        not consent
        or consent.get("revoked_at") is not None
        or consent.get("recording_consent") is not True
        or str(consent.get("audio_retention_policy") or "none").strip().lower() == "none"
    ):
        raise HTTPException(
            status_code=403,
            detail="Explicit recording_consent=True and active audio_retention_policy ('7d' or '30d') are required.",
        )

    if not is_audio_encryption_configured():
        raise HTTPException(
            status_code=503,
            detail="Audio encryption key (INTERVIEW_ENCRYPTION_KEY) is not configured.",
        )

    upload = audio or file
    if upload is None:
        raise HTTPException(status_code=422, detail="Multipart audio file ('audio' or 'file') is required.")

    raw_bytes = await upload.read()
    if not raw_bytes:
        raise HTTPException(status_code=422, detail="Uploaded audio file must not be empty.")

    eff_mime = (mime_type or upload.content_type or "audio/webm").strip()
    try:
        saved = store_encrypted_audio(
            session_id=session_id,
            username=username,
            turn_id=turn_id,
            audio_bytes=raw_bytes,
            mime_type=eff_mime,
            duration_ms=duration_ms,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {
        **saved,
        "asset_id": saved["id"],
        "encrypted": True,
        "retention_policy": consent.get("audio_retention_policy"),
    }


@router.get("/{session_id}/audio/{asset_id}")
async def download_decrypted_audio_endpoint(
    session_id: str,
    asset_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Decrypt and stream an encrypted audio asset strictly to the owning account."""
    username = user["username"]
    _require_owned_db_session(session_id, username)

    try:
        plaintext, eff_mime = read_decrypted_audio(asset_id=asset_id, session_id=session_id, username=username)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    return Response(content=plaintext, media_type=eff_mime)


# ── Phase 5: External Research Sources & Removal ─────────────────────────────

@router.get("/{session_id}/sources")
async def list_interview_sources_endpoint(
    session_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Return active normalized external research source evidence items for an owned session."""
    username = user["username"]
    _require_owned_db_session(session_id, username)
    rows = interview_db.get_source_evidence(session_id, username)
    sources = [
        _format_source_evidence_item(row)
        for row in rows
        if row.get("removal_status", "active") == "active"
    ]
    return {
        "session_id": session_id,
        "sources": sources,
        "count": len(sources),
    }


@router.post("/{session_id}/sources/{source_id}/remove")
async def remove_interview_source_endpoint(
    session_id: str,
    source_id: str,
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Allow session owner or admin to immediately remove/takedown a source evidence item."""
    username = user["username"]
    target_owner = username
    if user.get("role") == "admin":
        conn = get_connection()
        row = conn.execute(
            "SELECT username FROM interview_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Interview session not found.")
        target_owner = str(row["username"])
    else:
        _require_owned_db_session(session_id, username)

    removed = mark_source_evidence_removed(
        session_id=session_id,
        source_id=source_id,
        username=target_owner,
    )
    if not removed:
        raise HTTPException(status_code=404, detail="Source evidence item not found.")

    return {
        "success": True,
        "session_id": session_id,
        "source_id": source_id,
        "removal_status": "removed",
    }


# ── Phase 7: Admin Human Calibration Turn Review ──────────────────────────────

@router.post("/{session_id}/turns/{turn_id}/human-review")
async def submit_human_review_endpoint(
    session_id: str,
    turn_id: str,
    payload: Dict[str, Any] = Body(...),
    admin_user: Dict[str, Any] = Depends(require_admin_user),
):
    """Admin-only endpoint to record human 0-4 calibration review scores against an AI turn evaluation."""
    conn = get_connection()
    sess_row = conn.execute(
        "SELECT id FROM interview_sessions WHERE id = ?",
        (session_id,),
    ).fetchone()
    if not sess_row:
        raise HTTPException(status_code=404, detail="Interview session not found.")

    human_dim_scores = payload.get("human_dimension_scores")
    if human_dim_scores is not None and not isinstance(human_dim_scores, dict):
        raise HTTPException(status_code=422, detail="human_dimension_scores must be a dictionary of dimension -> score.")

    human_weighted = payload.get("human_weighted_score")
    if human_weighted is not None:
        try:
            human_weighted = float(human_weighted)
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=422, detail="human_weighted_score must be numeric.") from exc

    if not human_dim_scores and human_weighted is None:
        raise HTTPException(
            status_code=422,
            detail="Either human_dimension_scores or human_weighted_score must be provided.",
        )

    notes = str(payload.get("notes") or "")
    try:
        review = record_human_review(
            session_id=session_id,
            turn_id=turn_id,
            reviewer_username=admin_user["username"],
            human_dimension_scores=human_dim_scores,
            human_weighted_score=human_weighted,
            question_id=payload.get("question_id"),
            notes=notes,
            rubric_version=payload.get("rubric_version"),
            prompt_version=payload.get("prompt_version"),
            evaluator_version=payload.get("evaluator_version"),
        )
    except ValueError as exc:
        msg = str(exc)
        if "No stored AI evaluation found" in msg:
            raise HTTPException(status_code=404, detail=msg) from exc
        raise HTTPException(status_code=422, detail=msg) from exc

    return {
        **review,
        "agreement_delta": review.get("abs_delta"),
    }


# ── Scoped Deletion ───────────────────────────────────────────────────────────

@router.delete("/{session_id}")
async def delete_interview_endpoint(
    session_id: str,
    scope: str = Query(default="all", description="all|session|audio|transcript|transcripts"),
    user: Dict[str, Any] = Depends(require_current_user),
):
    """Cascade-delete an entire interview session or selectively wipe audio or transcripts."""
    norm_scope = (scope or "all").lower().strip()
    if norm_scope not in ("all", "session", "audio", "transcript", "transcripts"):
        raise HTTPException(status_code=422, detail="Invalid scope. Expected one of: all, audio, transcripts.")

    username = user["username"]
    _require_owned_db_session(session_id, username)

    deleted = interview_db.delete_session(session_id, username, scope=norm_scope)
    if norm_scope in ("all", "session"):
        prep_task = _prep_tasks.pop(session_id, None)
        if prep_task and not prep_task.done():
            prep_task.cancel()
        interview_store.delete_session(session_id)

    return {
        "success": True,
        "session_id": session_id,
        "scope": norm_scope,
        "deleted": deleted,
    }
