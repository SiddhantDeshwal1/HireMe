"""
HireMe AI Interview 2-Minute Background Preparation Worker (Phase 6)
=====================================================================
Runs progressive 5-stage background preparation while the candidate completes
onboarding and microphone/warmup checks, without ever blocking interview start:
  1. 0-10s   : context_loaded
  2. 10-30s  : competencies_extracted
  3. 30-60s  : research_retrieved
  4. 60-100s : questions_selected
  5. 100-120s: plan_finalized

Enforces a strict Non-Mutation Checkpoint before committing any updated questions
or rubrics: checks existing turns in SQLite (`interview_db.list_turns`) and
`interview_store` and NEVER alters or overwrites questions or sections that have
already been asked to the candidate.
"""
from __future__ import annotations

import asyncio
import copy
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

# Ensure backend root is on sys.path
_BACKEND_DIR = str(Path(__file__).resolve().parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import interview_db
from interview_dsa_catalog import DSA_CATALOG_PROBLEMS
from interview_research import (
    discover_company_leetcode_problems,
    run_company_interview_research,
)
from interview_store import interview_store
from models.interview import (
    CompetencyItem,
    InterviewPlan,
    InterviewSection,
    InterviewState,
    QuestionCard,
    SectionAllocation,
)
from nvidia_adapter import NvidiaAdapter, is_nvidia_adapter_configured

log = logging.getLogger(__name__)

# ── Stage Definitions ─────────────────────────────────────────────────────────

PREP_STAGES: List[Dict[str, Any]] = [
    {"stage": "context_loaded", "window": "0-10s", "progress": 20},
    {"stage": "competencies_extracted", "window": "10-30s", "progress": 40},
    {"stage": "research_retrieved", "window": "30-60s", "progress": 65},
    {"stage": "questions_selected", "window": "60-100s", "progress": 85},
    {"stage": "plan_finalized", "window": "100-120s", "progress": 100},
]

_VALID_CONFIDENCE_LABELS = frozenset({"High", "Medium", "Low", "Generated"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_req_field(req: Any, field: str, default: Any) -> Any:
    if isinstance(req, dict):
        return req.get(field, default)
    return getattr(req, field, default)


def _extract_context_summary(context: Any, fallback_plan: InterviewPlan) -> Dict[str, Any]:
    if isinstance(context, dict):
        job = context.get("job") if isinstance(context.get("job"), dict) else context
        cand = context.get("candidate") if isinstance(context.get("candidate"), dict) else {}
        return {
            "title": str(job.get("title") or fallback_plan.role_title or "Software Engineer"),
            "company": str(job.get("company_name") or job.get("company") or fallback_plan.company_name or "Tech Corp"),
            "location": str(job.get("location") or ""),
            "experience_level": str(job.get("experience_level") or "mid"),
            "skills": list(job.get("skills") or []),
            "description_excerpt": str(job.get("description_excerpt") or ""),
            "confirmed_facts": list(cand.get("confirmed_facts") or []),
            "omissions_notice": str(cand.get("omissions_notice") or ""),
            "prior_strengths": list(cand.get("prior_strengths") or []),
            "prior_weaknesses": list(cand.get("prior_weaknesses") or []),
        }

    job = getattr(context, "job", None)
    cand = getattr(context, "candidate", None)
    return {
        "title": str(getattr(job, "title", None) or fallback_plan.role_title or "Software Engineer"),
        "company": str(getattr(job, "company_name", None) or fallback_plan.company_name or "Tech Corp"),
        "location": str(getattr(job, "location", "") or ""),
        "experience_level": str(getattr(job, "experience_level", "mid") or "mid"),
        "skills": list(getattr(job, "skills", []) or []),
        "description_excerpt": str(getattr(job, "description_excerpt", "") or ""),
        "confirmed_facts": list(getattr(cand, "confirmed_facts", []) or []),
        "omissions_notice": str(getattr(cand, "omissions_notice", "") or ""),
        "prior_strengths": list(getattr(cand, "prior_strengths", []) or []),
        "prior_weaknesses": list(getattr(cand, "prior_weaknesses", []) or []),
    }


def _publish_progress(
    session_id: str,
    stage: str,
    window: str,
    progress: int,
    message: str,
    extra: Optional[Dict[str, Any]] = None,
) -> None:
    payload: Dict[str, Any] = {
        "stage": stage,
        "step": stage,
        "window": window,
        "progress": progress,
        "message": message,
    }
    if extra:
        payload.update(extra)
    interview_store.publish_event(
        session_id,
        {
            "event_type": "prep.progress",
            "data": payload,
        },
    )


# ── Non-Mutation Checkpoint Helpers ───────────────────────────────────────────

def get_asked_question_and_section_markers(
    session_id: str,
    username: str,
) -> Tuple[Set[str], Set[str]]:
    """
    Collect all question IDs and section names already delivered/asked to the candidate
    across both SQLite (`interview_turns`) and the live `interview_store`.
    """
    asked_question_ids: Set[str] = set()
    asked_sections: Set[str] = set()

    try:
        db_turns = interview_db.list_turns(session_id, username)
        for t in db_turns:
            qid = t.get("question_id")
            sec = t.get("section_name")
            if qid:
                asked_question_ids.add(str(qid))
            if sec:
                asked_sections.add(str(sec))
    except Exception as exc:
        log.debug("Could not inspect DB turns for %s: %s", session_id, exc)

    try:
        live = interview_store.get_session(session_id)
        if live:
            for t in live.turns or []:
                if t.question_id:
                    asked_question_ids.add(str(t.question_id))
                if t.section:
                    asked_sections.add(str(t.section))
            if live.current_turn:
                if live.current_turn.question_id:
                    asked_question_ids.add(str(live.current_turn.question_id))
                if live.current_turn.section:
                    asked_sections.add(str(live.current_turn.section))
    except Exception as exc:
        log.debug("Could not inspect live store turns for %s: %s", session_id, exc)

    return asked_question_ids, asked_sections


def _build_enriched_sections(
    base_plan: InterviewPlan,
    competencies: List[CompetencyItem],
    research_bundle: Dict[str, Any],
    difficulty: str,
) -> Tuple[List[InterviewSection], Dict[str, List[str]]]:
    """
    Build enriched upcoming sections incorporating generalized research patterns and
    extracted competencies without mutating `base_plan` in place.
    Returns `(candidate_sections, question_source_ids_map)`.
    """
    patterns = list(research_bundle.get("patterns") or [])
    evidence_items = list(research_bundle.get("evidence_items") or [])
    top_source_ids = [str(ev.get("source_id")) for ev in evidence_items[:5] if ev.get("source_id")]
    best_conf = str(evidence_items[0].get("confidence_label", "Generated")) if evidence_items else "Generated"
    if best_conf not in _VALID_CONFIDENCE_LABELS:
        best_conf = "Generated"

    comp_names = [c.name for c in competencies[:4] if c.name]
    enriched_sections: List[InterviewSection] = []
    q_source_map: Dict[str, List[str]] = {}

    pattern_by_stage: Dict[str, Dict[str, Any]] = {}
    for pat in patterns:
        if isinstance(pat, dict):
            stage = str(pat.get("stage") or "technical").lower()
            pattern_by_stage.setdefault(stage, pat)

    for sec in base_plan.sections:
        sec_copy = copy.deepcopy(sec)
        # Never rewrite introduction or candidate_questions beyond minor metadata
        if sec_copy.name in (InterviewState.INTRODUCTION.value, InterviewState.CANDIDATE_QUESTIONS.value):
            enriched_sections.append(sec_copy)
            continue

        matched_pattern = None
        if sec_copy.name == InterviewState.ROLE_TECHNICAL.value:
            matched_pattern = pattern_by_stage.get("system_design") or pattern_by_stage.get("technical")
        elif sec_copy.name == InterviewState.CODING_OR_CASE.value:
            matched_pattern = pattern_by_stage.get("coding")
        elif sec_copy.name == InterviewState.BEHAVIORAL.value:
            matched_pattern = pattern_by_stage.get("behavioral")

        for q in sec_copy.questions:
            if matched_pattern:
                pat_topic = str(matched_pattern.get("topic") or "").strip()
                pat_concept = str(matched_pattern.get("abstract_concept") or "").strip()
                pat_conf = str(matched_pattern.get("confidence_label") or best_conf)
                if pat_conf not in _VALID_CONFIDENCE_LABELS:
                    pat_conf = "Generated"
                pat_sources = [str(s) for s in (matched_pattern.get("source_ids") or top_source_ids) if s]

                q.source_confidence = pat_conf  # type: ignore[assignment]
                if pat_topic and pat_concept:
                    q.context = f"{q.context} Focus area ({pat_topic}): {pat_concept}".strip()
                    if pat_concept not in q.expected_key_points:
                        q.expected_key_points = list(q.expected_key_points) + [f"Addresses {pat_topic}: {pat_concept}"]
                if pat_sources:
                    q_source_map[q.id] = pat_sources
            elif comp_names:
                q.context = f"{q.context} Target competencies: {', '.join(comp_names[:2])}.".strip()

            if difficulty == "stretch" and q.max_follow_ups < 3:
                q.max_follow_ups = min(5, q.max_follow_ups + 1)

        enriched_sections.append(sec_copy)

    return enriched_sections, q_source_map


def merge_plan_without_mutating_asked(
    base_plan: InterviewPlan,
    candidate_sections: List[InterviewSection],
    asked_question_ids: Set[str],
    asked_sections: Set[str],
) -> Tuple[InterviewPlan, List[str], List[str]]:
    """
    Non-Mutation Checkpoint:
    Merge enriched upcoming sections into `base_plan` while strictly preserving any
    question or section that has already been asked to the candidate.

    Returns `(merged_plan, preserved_question_ids, updated_question_ids)`.
    """
    merged = copy.deepcopy(base_plan)
    candidate_by_name = {sec.name: sec for sec in candidate_sections}

    preserved_ids: List[str] = []
    updated_ids: List[str] = []
    final_sections: List[InterviewSection] = []

    for orig_sec in base_plan.sections:
        cand_sec = candidate_by_name.get(orig_sec.name)
        section_was_asked = orig_sec.name in asked_sections

        if cand_sec is None or section_was_asked:
            # Preserve entire section untouched
            kept = copy.deepcopy(orig_sec)
            preserved_ids.extend(q.id for q in kept.questions)
            final_sections.append(kept)
            continue

        orig_q_by_id = {q.id: q for q in orig_sec.questions}
        merged_questions: List[QuestionCard] = []

        # Keep exact asked questions; allow enrichment only for unasked questions
        for idx, orig_q in enumerate(orig_sec.questions):
            if orig_q.id in asked_question_ids:
                merged_questions.append(copy.deepcopy(orig_q))
                preserved_ids.append(orig_q.id)
            else:
                replacement = next((cq for cq in cand_sec.questions if cq.id == orig_q.id), None)
                if replacement is None and idx < len(cand_sec.questions):
                    candidate_q = cand_sec.questions[idx]
                    if candidate_q.id not in asked_question_ids:
                        replacement = candidate_q
                if replacement is not None:
                    merged_questions.append(copy.deepcopy(replacement))
                    updated_ids.append(replacement.id)
                else:
                    merged_questions.append(copy.deepcopy(orig_q))
                    preserved_ids.append(orig_q.id)

        # Include any additional unasked questions added in candidate_sec
        existing_ids = {q.id for q in merged_questions}
        for cq in cand_sec.questions:
            if cq.id not in existing_ids and cq.id not in asked_question_ids and cq.id not in orig_q_by_id:
                merged_questions.append(copy.deepcopy(cq))
                updated_ids.append(cq.id)

        new_sec = copy.deepcopy(cand_sec)
        new_sec.questions = merged_questions
        final_sections.append(new_sec)

    merged.sections = final_sections
    merged.section_allocations = [
        SectionAllocation(
            section_name=sec.name,
            time_allocated_minutes=sec.duration_minutes,
            target_questions=len(sec.questions),
        )
        for sec in final_sections
    ]
    return merged, preserved_ids, updated_ids


def _persist_unasked_plan_updates(
    session_id: str,
    username: str,
    plan: InterviewPlan,
    difficulty: str,
    asked_question_ids: Set[str],
    asked_sections: Set[str],
    q_source_map: Dict[str, List[str]],
) -> None:
    """Persist updated plan metadata and ONLY unasked question rows to SQLite."""
    allocations = [
        {
            "section_name": sec.name,
            "title": sec.title,
            "time_allocated_minutes": sec.duration_minutes,
            "target_questions": len(sec.questions),
        }
        for sec in plan.sections
    ]
    try:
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
    except Exception as exc:
        log.warning("Failed to persist updated plan for %s: %s", session_id, exc)
        return

    question_rows: List[Dict[str, Any]] = []
    order_idx = 0
    for sec in plan.sections:
        for q in sec.questions:
            if q.id in asked_question_ids or sec.name in asked_sections:
                order_idx += 1
                continue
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
                    "competencies": [c.name for c in plan.competency_matrix[:4]],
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
                    "source_ids": q_source_map.get(q.id, []),
                    "source_confidence": q.source_confidence,
                    "catalog_problem_id": cat_prob_id,
                    "answer_key_visibility": q.answer_key_visibility,
                }
            )
            order_idx += 1

    if question_rows:
        try:
            interview_db.save_questions(session_id, username, question_rows)
        except Exception as exc:
            log.warning("Failed to persist unasked questions for %s: %s", session_id, exc)


def _fallback_competencies(ctx_summary: Dict[str, Any]) -> List[CompetencyItem]:
    skills = [str(s) for s in (ctx_summary.get("skills") or []) if s][:3]
    items = [
        CompetencyItem(
            name=f"Core Technical Depth ({', '.join(skills)})" if skills else "Core Software Engineering",
            weight=1.0,
            description="Problem solving, code quality, and foundational engineering concepts.",
        ),
        CompetencyItem(
            name="System Architecture & Reliability",
            weight=0.9,
            description="Scalability, data modeling, fault tolerance, and trade-off reasoning.",
        ),
        CompetencyItem(
            name="Behavioral Ownership & Collaboration",
            weight=0.8,
            description="Structured communication, conflict resolution, and execution accountability.",
        ),
    ]
    return items


# ── Main 2-Minute Background Preparation Pipeline ─────────────────────────────

async def run_two_minute_prep_pipeline(
    session_id: str,
    username: str,
    context: Any,
    req: Any,
    fallback_plan: InterviewPlan,
    adapter: Optional[NvidiaAdapter] = None,
    research_fn: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    Execute the 5-stage progressive preparation pipeline in the background:
      Stage 1 (0-10s)   : context_loaded
      Stage 2 (10-30s)  : competencies_extracted
      Stage 3 (30-60s)  : research_retrieved
      Stage 4 (60-100s) : questions_selected
      Stage 5 (100-120s): plan_finalized

    Publishes SSE `prep.progress` events + `prep.ready` (and `research_degraded` /
    `model_degraded` if partial failure occurred) and enforces the non-mutation
    checkpoint so already-asked turns are never overwritten.
    """
    stages_completed: List[str] = []
    degraded_flags: List[str] = []
    difficulty = str(_extract_req_field(req, "difficulty", "realistic"))
    nim = adapter or NvidiaAdapter()
    run_research = research_fn or run_company_interview_research

    # ── Stage 1 (0-10s): context_loaded ───────────────────────────────────────
    ctx_summary = _extract_context_summary(context, fallback_plan)
    stages_completed.append("context_loaded")
    _publish_progress(
        session_id=session_id,
        stage="context_loaded",
        window="0-10s",
        progress=20,
        message=f"Loaded sanitized context for {ctx_summary['title']} at {ctx_summary['company']}.",
        extra={
            "company": ctx_summary["company"],
            "role": ctx_summary["title"],
            "confirmed_facts_count": len(ctx_summary["confirmed_facts"]),
        },
    )

    # ── Stage 2 (10-30s): competencies_extracted ──────────────────────────────
    competencies: List[CompetencyItem] = []
    competencies_source = "deterministic_fallback"
    try:
        comp_res = await asyncio.wait_for(
            nim.extract_competencies(
                job_title=ctx_summary["title"],
                job_description=ctx_summary["description_excerpt"],
                company=ctx_summary["company"],
                requirements=ctx_summary["skills"],
                session_id=session_id,
                username=username,
            ),
            timeout=20.0,
        )
        raw_comps = comp_res.get("competencies") if isinstance(comp_res, dict) else None
        if isinstance(raw_comps, list) and raw_comps:
            competencies = [
                CompetencyItem(
                    name=str(c.get("name", "Engineering")),
                    weight=1.0,
                    description=str(c.get("description", "")),
                )
                for c in raw_comps[:8]
                if isinstance(c, dict)
            ]
            competencies_source = "nvidia_nim" if is_nvidia_adapter_configured() else "deterministic_fallback"
    except Exception as exc:
        log.warning("Stage competencies_extracted degraded for %s: %s", session_id, exc)
        if "model_degraded" not in degraded_flags:
            degraded_flags.append("model_degraded")

    if not competencies:
        competencies = _fallback_competencies(ctx_summary)

    stages_completed.append("competencies_extracted")
    _publish_progress(
        session_id=session_id,
        stage="competencies_extracted",
        window="10-30s",
        progress=40,
        message="Extracted target role competencies.",
        extra={
            "competencies_count": len(competencies),
            "competencies_source": competencies_source,
        },
    )

    # ── Stage 3 (30-60s): research_retrieved ──────────────────────────────────
    research_bundle: Dict[str, Any] = {
        "evidence_items": [],
        "patterns": [],
        "date_window_months": 18,
        "expanded_to_36m": False,
        "cache_hit": False,
    }
    try:
        res_out = await asyncio.wait_for(
            run_research(
                session_id=session_id,
                username=username,
                context=context,
            ),
            timeout=30.0,
        )
        if isinstance(res_out, dict):
            research_bundle = res_out
            statuses = res_out.get("adapter_statuses") or {}
            if statuses.get("brave_search") == "error" and not res_out.get("evidence_items"):
                if "research_degraded" not in degraded_flags:
                    degraded_flags.append("research_degraded")
    except Exception as exc:
        log.warning("Stage research_retrieved degraded for %s: %s", session_id, exc)
        if "research_degraded" not in degraded_flags:
            degraded_flags.append("research_degraded")

    # Discover company/role LeetCode-only self-study links (cross-verified across Brave/NIM/catalog)
    company_leetcode_links: List[Dict[str, Any]] = []
    try:
        extra_lc = research_bundle.get("company_leetcode_links") if isinstance(research_bundle, dict) else None
        discovered_lc = await asyncio.wait_for(
            discover_company_leetcode_problems(
                company=ctx_summary["company"],
                role=ctx_summary["title"],
                level=ctx_summary["experience_level"],
                research_snippets=research_bundle.get("evidence_items"),
                catalog_items=DSA_CATALOG_PROBLEMS,
                session_id=session_id,
                username=username,
                adapter=nim,
            ),
            timeout=20.0,
        )
        seen_lc_slugs: set[str] = set()
        for lc_item in (list(extra_lc or []) + list(discovered_lc or [])):
            if isinstance(lc_item, dict) and lc_item.get("slug") and lc_item.get("url"):
                slug_key = str(lc_item["slug"]).lower()
                if slug_key not in seen_lc_slugs:
                    seen_lc_slugs.add(slug_key)
                    company_leetcode_links.append(lc_item)
    except Exception as exc:
        log.warning("Company LeetCode discovery degraded for %s: %s", session_id, exc)

    if company_leetcode_links:
        try:
            external_lc_links = [
                lc
                for lc in company_leetcode_links
                if lc.get("source_basis") in ("web_search", "llm_knowledge")
                or lc.get("verified_via") in ("web_search", "llm_suggested")
            ]
            if external_lc_links and interview_db.get_session(session_id, username):
                lc_evidence_rows: List[Dict[str, Any]] = []
                for lc in external_lc_links:
                    slug = str(lc.get("slug") or "")
                    num = lc.get("problem_number")
                    title_str = str(lc.get("title") or slug.replace("-", " ").title())
                    display_title = f"#{num}. {title_str}" if num else title_str
                    diff = str(lc.get("difficulty") or "Medium")
                    topic = str(lc.get("topic") or "Algorithms & Data Structures")
                    source_basis = str(lc.get("source_basis") or "catalog")
                    verified_via = str(lc.get("verified_via") or "catalog")
                    role_rel = str(lc.get("role_relevance") or "")
                    conf_score = 0.85 if verified_via == "catalog" else (0.78 if verified_via == "web_search" else 0.55)
                    conf_label = "High" if verified_via in ("catalog", "web_search") else "Medium"
                    lc_evidence_rows.append(
                        {
                            "id": f"evi_lc_{session_id[:8]}_{slug[:24]}",
                            "source_id": f"lc_prob_{slug}",
                            "provider": "company_leetcode_discovery",
                            "source_type": "leetcode_problem_link",
                            "url": lc["url"],
                            "title": display_title,
                            "author_or_community": f"LeetCode ({verified_via})",
                            "date_kind": "unknown",
                            "company": ctx_summary["company"],
                            "role": ctx_summary["title"],
                            "interview_stage": "coding",
                            "short_excerpt": f"[{diff} | {topic} | source_basis={source_basis} | verified_via={verified_via}] {role_rel}"[:350],
                            "confidence_score": conf_score,
                            "confidence_label": conf_label,
                            "usage_permission": "discovery_only",
                            "removal_status": "active",
                        }
                    )
                interview_db.save_source_evidence(session_id, username, lc_evidence_rows)
        except Exception as exc:
            log.debug("Could not persist company LeetCode evidence for %s: %s", session_id, exc)

    stages_completed.append("research_retrieved")
    _publish_progress(
        session_id=session_id,
        stage="research_retrieved",
        window="30-60s",
        progress=65,
        message="Normalized company interview patterns and source confidence.",
        extra={
            "evidence_count": len(research_bundle.get("evidence_items") or []),
            "patterns_count": len(research_bundle.get("patterns") or []),
            "company_leetcode_count": len(company_leetcode_links),
            "date_window_months": research_bundle.get("date_window_months", 18),
            "expanded_to_36m": bool(research_bundle.get("expanded_to_36m", False)),
            "degraded": "research_degraded" in degraded_flags,
        },
    )

    # ── Stage 4 (60-100s): questions_selected ─────────────────────────────────
    working_base = copy.deepcopy(fallback_plan)
    working_base.competency_matrix = competencies
    working_base.metadata["competencies_source"] = competencies_source
    working_base.metadata["research_patterns_count"] = len(research_bundle.get("patterns") or [])
    working_base.metadata["company_leetcode_links"] = list(company_leetcode_links)

    candidate_sections, q_source_map = _build_enriched_sections(
        base_plan=working_base,
        competencies=competencies,
        research_bundle=research_bundle,
        difficulty=difficulty,
    )

    # Check non-mutation before finalizing selection preview
    asked_q_ids, asked_secs = get_asked_question_and_section_markers(session_id, username)
    merged_plan, preserved_ids, updated_ids = merge_plan_without_mutating_asked(
        base_plan=working_base,
        candidate_sections=candidate_sections,
        asked_question_ids=asked_q_ids,
        asked_sections=asked_secs,
    )

    stages_completed.append("questions_selected")
    _publish_progress(
        session_id=session_id,
        stage="questions_selected",
        window="60-100s",
        progress=85,
        message="Selected and calibrated upcoming interview questions.",
        extra={
            "updated_questions_count": len(updated_ids),
            "preserved_asked_count": len(preserved_ids),
        },
    )

    # ── Stage 5 (100-120s): plan_finalized (with Non-Mutation Checkpoint) ─────
    # Re-check turns right before committing so any turn started during stage 4 is respected
    with interview_store.acquire_session_lock(session_id):
        asked_q_ids, asked_secs = get_asked_question_and_section_markers(session_id, username)
        merged_plan, preserved_ids, updated_ids = merge_plan_without_mutating_asked(
            base_plan=working_base,
            candidate_sections=candidate_sections,
            asked_question_ids=asked_q_ids,
            asked_sections=asked_secs,
        )

        # Persist plan + unasked questions only
        _persist_unasked_plan_updates(
            session_id=session_id,
            username=username,
            plan=merged_plan,
            difficulty=difficulty,
            asked_question_ids=asked_q_ids,
            asked_sections=asked_secs,
            q_source_map=q_source_map,
        )

        live = interview_store.get_session(session_id)
        final_state = InterviewState.READY.value
        if live:
            live.plan = merged_plan
            live.metadata["company_leetcode_links"] = list(company_leetcode_links)
            existing_flags = list(live.metadata.get("degraded_flags") or [])
            for fl in degraded_flags:
                if fl not in existing_flags:
                    existing_flags.append(fl)
            live.metadata["degraded_flags"] = existing_flags
            if "model_degraded" in existing_flags:
                live.is_degraded = True

            if live.state in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value):
                live.previous_state = live.state
                live.state = InterviewState.READY.value
            final_state = live.state
            interview_store.save_session(live)

        try:
            db_sess = interview_db.get_session(session_id, username)
            if db_sess:
                merged_db_flags = list(db_sess.get("degraded_flags") or [])
                for fl in degraded_flags:
                    if fl not in merged_db_flags:
                        merged_db_flags.append(fl)
                db_state = (
                    InterviewState.READY.value
                    if db_sess.get("state") in (InterviewState.CREATED.value, InterviewState.RESEARCHING.value)
                    else str(db_sess.get("state"))
                )
                interview_db.update_session_state(
                    session_id=session_id,
                    username=username,
                    state=db_state,
                    prior_state=db_sess.get("state") if db_state != db_sess.get("state") else db_sess.get("prior_state"),
                    degraded_flags=merged_db_flags,
                )
        except Exception as exc:
            log.debug("DB session state update skipped for %s: %s", session_id, exc)

    stages_completed.append("plan_finalized")
    _publish_progress(
        session_id=session_id,
        stage="plan_finalized",
        window="100-120s",
        progress=100,
        message="Interview preparation finalized.",
        extra={
            "preserved_asked_count": len(preserved_ids),
            "updated_questions_count": len(updated_ids),
            "degraded_flags": list(degraded_flags),
        },
    )

    # Publish partial-failure degraded events if any occurred
    for flag in degraded_flags:
        interview_store.publish_event(
            session_id,
            {
                "event_type": flag,
                "data": {
                    "state": final_state,
                    "degraded_flag": flag,
                    "message": (
                        "External research partially degraded; continuing with fallback patterns."
                        if flag == "research_degraded"
                        else "Model enrichment partially degraded; continuing with deterministic plan."
                    ),
                },
            },
        )

    interview_store.publish_event(
        session_id,
        {
            "event_type": "prep.ready",
            "data": {
                "state": final_state,
                "progress": 100,
                "degraded": bool(degraded_flags),
                "degraded_flags": list(degraded_flags),
                "evidence_count": len(research_bundle.get("evidence_items") or []),
                "patterns_count": len(research_bundle.get("patterns") or []),
                "company_leetcode_count": len(company_leetcode_links),
                "preserved_asked_count": len(preserved_ids),
                "updated_questions_count": len(updated_ids),
                "message": (
                    "Interview prepared with degraded external/model enrichment; ready to begin."
                    if degraded_flags
                    else "Interview room is calibrated and ready."
                ),
            },
        },
    )

    return {
        "session_id": session_id,
        "state": final_state,
        "stages_completed": stages_completed,
        "degraded_flags": degraded_flags,
        "evidence_count": len(research_bundle.get("evidence_items") or []),
        "patterns_count": len(research_bundle.get("patterns") or []),
        "company_leetcode_count": len(company_leetcode_links),
        "company_leetcode_links": company_leetcode_links,
        "preserved_question_ids": preserved_ids,
        "updated_question_ids": updated_ids,
        "plan": merged_plan,
    }
