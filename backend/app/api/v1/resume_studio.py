"""
HireMe Resume Studio & ResumeLens AI Chatbot API
=================================================
Manages multi-resume libraries, PDF/TXT uploads, pasted resumes, and
deterministic + NVIDIA NIM-assisted ResumeLens AI auditing and coaching.
"""
from __future__ import annotations

from collections import Counter
import json
import logging
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
import httpx
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import require_current_user
from app.core.cache import cache
from app.ai.providers import chat_agent
from app.ai.guardrails.chat_guardrails import (
    ThinkBlockStreamFilter,
    contains_prompt_leak,
    detect_prompt_injection,
    prepare_sanitized_history,
    scrub_pii,
)
from app.ai.prompts.chat_prompts import INJECTION_REFUSAL_MESSAGE, PROMPT_LEAK_FALLBACK_MESSAGE
from app.db import database
from app.db.database import get_connection, get_job_by_id, get_or_create_user_profile, update_user_profile
from app.ai.resume.analyzer import (
    analyze_resume_text,
    extract_text_from_pdf,
    merge_extracted_profile_fields,
)
from app.services.resume_preparation import ACTION_VERBS, METRIC_PATTERN, list_resume_versions
from app.services.skill_extractor import extract_skills_from_text

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/resumes", tags=["Resume Studio"])

MAX_RESUME_BYTES = 10 * 1024 * 1024

_WEAK_PHRASES: tuple[tuple[str, str], ...] = (
    ("responsible for", "Replace with a strong ownership verb (e.g. Architected, Led, Built) + measurable outcome."),
    ("worked on", "Specify your direct engineering contribution and the system or user impact."),
    ("helped with", "Clarify the exact piece you delivered or unblocked, and quantify the result."),
    ("duties included", "Convert job-duty wording into accomplishment bullets starting with an action verb."),
    ("assisted with", "Replace passive phrasing with what you implemented, automated, or improved."),
    ("tasked with", "Lead with the action you took rather than the assignment framing."),
    ("involved in", "State your concrete role and deliverable instead of general participation."),
    ("participated in", "Highlight the outcome or artifact you shipped."),
)

_ACTION_VERB_RE = re.compile(r"\b(" + "|".join(sorted(ACTION_VERBS)) + r")\b", re.IGNORECASE)
_METRIC_RE = re.compile(METRIC_PATTERN, re.IGNORECASE)
_EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
_PHONE_RE = re.compile(r"(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}")
_URL_RE = re.compile(r"https?://[^\s<>()\"']+", re.IGNORECASE)
_LINKEDIN_RE = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/[A-Za-z0-9_.-]+", re.IGNORECASE)
_GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[A-Za-z0-9_.-]+", re.IGNORECASE)
_BULLET_RE = re.compile(r"^\s*(?:[-*•▪◦‣]|\d+[.)])\s+\S")

_KEYWORD_STOPWORDS = frozenset({
    "about", "above", "across", "after", "again", "against", "along", "already", "also",
    "among", "another", "anyone", "anything", "apply", "applying", "around", "based",
    "because", "before", "being", "below", "between", "both", "build", "building",
    "candidate", "candidates", "company", "create", "creating", "current", "degree",
    "deliver", "delivering", "description", "design", "develop", "developing", "diverse",
    "during", "eager", "employee", "employees", "employer", "engineering", "engineers",
    "ensure", "ensuring", "environment", "equal", "every", "excellent", "experience",
    "experienced", "familiarity", "first", "focus", "focused", "following", "great",
    "growth", "have", "having", "ideal", "including", "industry", "innovative", "inside",
    "join", "knowledge", "large", "learn", "learning", "level", "looking", "maintain",
    "making", "member", "minimum", "mission", "modern", "more", "most", "multiple",
    "must", "needs", "opportunity", "other", "people", "position", "preferred", "problem",
    "problems", "product", "products", "professional", "proven", "qualifications",
    "quality", "related", "relevant", "require", "required", "requirements",
    "responsibilities", "responsible", "role", "roles", "seeking", "senior", "share",
    "should", "similar", "skills", "solutions", "someone", "strong", "success", "such",
    "support", "supporting", "systems", "team", "teams", "technical", "technologies",
    "technology", "their", "them", "there", "these", "they", "things", "this", "those",
    "through", "title", "together", "tools", "understand", "understanding", "using",
    "various", "very", "want", "well", "what", "when", "where", "which", "while", "will",
    "with", "within", "without", "work", "working", "world", "would", "years", "your",
})


class PasteResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, max_length=200)
    resumeText: str = Field(min_length=1, max_length=200000)
    setAsPrimary: bool = False


class ResumeChatMessage(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    role: str = Field(default="user", max_length=20)
    content: str = Field(default="", max_length=8000)


class ResumeChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    resumeId: str | None = Field(default=None, max_length=200)
    targetRoleOrJd: str | None = Field(default=None, max_length=20000)
    jobId: str | None = Field(default=None, max_length=200)
    messages: list[ResumeChatMessage] = Field(default_factory=list, max_length=40)


def _validate_resume_text(text: str) -> str:
    try:
        byte_length = len(text.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise HTTPException(
            status_code=422,
            detail="The resume contains unreadable characters. Paste plain text or upload a UTF-8 TXT file.",
        ) from exc
    if byte_length > MAX_RESUME_BYTES:
        raise HTTPException(
            status_code=413,
            detail="The resume exceeds 10 MB. Choose a smaller PDF or TXT file.",
        )
    if not text.strip() or not any(ch.isalnum() for ch in text):
        raise HTTPException(
            status_code=422,
            detail="No readable resume text was found. Paste your resume text or upload a PDF with selectable text.",
        )
    if any((ord(ch) < 32 and ch not in "\t\n\r\f") or ord(ch) == 127 for ch in text):
        raise HTTPException(
            status_code=422,
            detail="The resume is not readable plain text. Upload a PDF or save the text as UTF-8 TXT.",
        )
    return text


def _sync_profile_if_needed(
    username: str,
    file_name: str,
    resume_text: str,
    analysis: dict[str, Any],
    set_as_primary: bool,
) -> None:
    profile = get_or_create_user_profile(username)
    has_existing = bool((profile.get("resumeText") or "").strip())
    update_data = merge_extracted_profile_fields(profile, analysis)

    if not has_existing or set_as_primary:
        prefs = dict(profile.get("preferences") or {})
        if analysis.get("allSkills"):
            prefs["primaryTechStack"] = analysis["allSkills"][:8]
        if analysis.get("inferredSeniority"):
            prefs["experienceLevels"] = [analysis["inferredSeniority"]]
        if analysis.get("suggestedRoles"):
            prefs["targetRoles"] = analysis["suggestedRoles"]

        update_data.update({
            "resumeFileName": file_name,
            "resumeText": resume_text,
            "resumeSkills": analysis.get("allSkills") or [],
            "preferences": prefs,
        })
        if analysis.get("experienceYears") is not None:
            update_data["yearsOfExperience"] = analysis["experienceYears"]

    if not update_data:
        return

    update_user_profile(username, update_data)
    cache.invalidate_all()


@router.get("/library")
async def get_resume_library(user: dict = Depends(require_current_user)):
    """Return saved user resumes (including onboarding/profile resume) and reviewed versions."""
    username = user["username"]
    resumes = database.list_user_resumes(username)
    if not resumes:
        profile = get_or_create_user_profile(username)
        if (profile.get("resumeText") or "").strip():
            resumes = [{
                "id": "profile",
                "name": profile.get("resumeFileName") or "Primary Profile Resume",
                "fileName": profile.get("resumeFileName") or "profile_resume.txt",
                "resumeText": profile.get("resumeText") or "",
                "resumeSkills": profile.get("resumeSkills") or [],
                "isPrimary": True,
                "updatedAt": profile.get("updatedAt") or "",
            }]
    versions = list_resume_versions(username)
    return {"resumes": resumes, "versions": versions}


@router.post("/library/upload")
async def upload_resume_to_library(
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    setAsPrimary: bool = Form(default=False),
    user: dict = Depends(require_current_user),
):
    """Upload a PDF or UTF-8 TXT resume into the user's library."""
    filename = file.filename or "resume.txt"
    extension = Path(filename).suffix.lower()
    if extension not in {".pdf", ".txt"}:
        raise HTTPException(
            status_code=415,
            detail="Unsupported file type. Upload a PDF or UTF-8 TXT resume.",
        )

    content = await file.read(MAX_RESUME_BYTES + 1)
    if len(content) > MAX_RESUME_BYTES:
        raise HTTPException(
            status_code=413,
            detail="The resume exceeds 10 MB. Choose a smaller PDF or TXT file.",
        )

    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=422,
                detail="This file could not be read as a PDF. Upload a valid PDF with selectable text, or paste your resume text.",
            )
        text = extract_text_from_pdf(content)
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(
                status_code=422,
                detail="This TXT file could not be decoded. Save it as UTF-8 TXT, or upload a PDF with selectable text.",
            ) from exc

    text = _validate_resume_text(text)
    analysis = analyze_resume_text(text)
    stored_text = text[:15000]
    clean_name = (name or Path(filename).stem or "Uploaded Resume").strip()[:200]

    saved = database.save_user_resume(
        user["username"],
        clean_name,
        filename,
        stored_text,
        analysis["allSkills"],
        is_primary=bool(setAsPrimary),
    )
    _sync_profile_if_needed(
        user["username"], filename, stored_text, analysis, bool(setAsPrimary)
    )
    return {"success": True, "resume": saved, "analysis": analysis}


@router.post("/library/paste")
async def paste_resume_to_library(
    req: PasteResumeRequest,
    user: dict = Depends(require_current_user),
):
    """Save pasted resume text into the user's library."""
    text = _validate_resume_text(req.resumeText)
    analysis = analyze_resume_text(text)
    stored_text = text[:15000]
    clean_name = (req.name or "Pasted Resume").strip()[:200] or "Pasted Resume"
    slug_file = re.sub(r"[^a-z0-9_-]+", "_", clean_name.lower()).strip("_") or "pasted_resume"
    file_name = f"{slug_file}.txt"

    saved = database.save_user_resume(
        user["username"],
        clean_name,
        file_name,
        stored_text,
        analysis["allSkills"],
        is_primary=bool(req.setAsPrimary),
    )
    _sync_profile_if_needed(
        user["username"], file_name, stored_text, analysis, bool(req.setAsPrimary)
    )
    return {"success": True, "resume": saved, "analysis": analysis}


@router.delete("/library/{resume_id}")
async def remove_resume_from_library(
    resume_id: str,
    user: dict = Depends(require_current_user),
):
    """Delete a resume from the user's saved library."""
    deleted = database.delete_user_resume(user["username"], resume_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Resume not found")
    return {"success": True}


# ── Deterministic Audit & Market Gap Helpers ──────────────────────────────────

def _query_market_skills_for_role(role_text: str, limit: int = 12) -> list[dict[str, Any]]:
    """Query active SQLite jobs matching the target role title to surface benchmark skills."""
    clean = re.sub(r"[^a-zA-Z0-9+#.\s-]", " ", (role_text or "")).strip()
    if not clean:
        return []
    first_line = clean.splitlines()[0].strip()
    tokens = [tok.lower() for tok in first_line.split() if len(tok) >= 2]
    if not tokens:
        return []

    search_tokens = tokens[:4]
    clauses = " AND ".join("LOWER(title) LIKE ?" for _ in search_tokens)
    params = [f"%{tok}%" for tok in search_tokens]

    try:
        with get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT skills_json
                FROM jobs
                WHERE is_dead = 0 AND {clauses}
                LIMIT 40
                """,
                params,
            ).fetchall()
            if not rows and len(search_tokens) > 1:
                rows = conn.execute(
                    """
                    SELECT skills_json
                    FROM jobs
                    WHERE is_dead = 0 AND LOWER(title) LIKE ?
                    LIMIT 40
                    """,
                    (f"%{search_tokens[0]}%",),
                ).fetchall()
    except Exception as exc:
        log.debug("Market skill lookup skipped: %s", exc)
        return []

    counts: Counter[str] = Counter()
    for row in rows:
        try:
            skills = json.loads(row["skills_json"] or "[]")
            if isinstance(skills, list):
                for s in skills:
                    if isinstance(s, str) and s.strip():
                        counts[s.strip()] += 1
        except Exception:
            continue

    return [{"skill": skill, "count": count} for skill, count in counts.most_common(limit)]


def _extract_missing_keywords(target_text: str, resume_text: str, excluded_skills: set[str]) -> list[str]:
    if not target_text.strip():
        return []
    resume_lower = resume_text.lower()
    words = re.findall(r"\b[A-Za-z][A-Za-z0-9+.#/-]{3,28}\b", target_text)
    freq: Counter[str] = Counter()
    canonical_case: dict[str, str] = {}
    for w in words:
        low = w.lower().strip(".,;:/-")
        if len(low) < 4 or low in _KEYWORD_STOPWORDS or low in excluded_skills:
            continue
        freq[low] += 1
        canonical_case.setdefault(low, w)

    missing: list[str] = []
    for low, _ in freq.most_common(25):
        if not re.search(rf"(?<![a-z0-9]){re.escape(low)}(?![a-z0-9])", resume_lower):
            missing.append(canonical_case[low])
        if len(missing) >= 10:
            break
    return missing


def _build_resume_audit(
    resume_text: str,
    resume_skills: list[str],
    target_role_or_jd: str,
    job: dict[str, Any] | None,
) -> dict[str, Any]:
    text = (resume_text or "").strip()
    words = text.split()
    word_count = len(words)
    char_count = len(text)
    encoding_clean = "\ufffd" not in text

    has_email = bool(_EMAIL_RE.search(text))
    has_phone = bool(_PHONE_RE.search(text))
    has_linkedin = bool(_LINKEDIN_RE.search(text))
    has_github = bool(_GITHUB_RE.search(text))
    raw_urls = _URL_RE.findall(text)
    portfolio_urls = [
        u for u in raw_urls
        if "linkedin.com" not in u.lower() and "github.com" not in u.lower()
    ]
    has_portfolio = bool(portfolio_urls)

    if word_count == 0:
        length_status = "missing"
    elif word_count < 150:
        length_status = "too_sparse"
    elif word_count > 1400:
        length_status = "too_dense"
    else:
        length_status = "optimal"

    readability_issues: list[dict[str, str]] = []
    if word_count == 0:
        readability_issues.append({
            "code": "no_resume_text",
            "severity": "high",
            "message": "No resume text found. Upload a PDF/TXT or paste your resume to run a full audit.",
        })
    else:
        if not has_email:
            readability_issues.append({
                "code": "missing_email",
                "severity": "high",
                "message": "No email address detected in the resume text.",
            })
        if not has_phone:
            readability_issues.append({
                "code": "missing_phone",
                "severity": "medium",
                "message": "No phone number detected in the contact header.",
            })
        if not (has_linkedin or has_github or has_portfolio):
            readability_issues.append({
                "code": "missing_links",
                "severity": "medium",
                "message": "No LinkedIn, GitHub, or portfolio link detected.",
            })
        if not encoding_clean:
            readability_issues.append({
                "code": "encoding_artifacts",
                "severity": "high",
                "message": "Unreadable replacement characters (\\ufffd) detected—re-export your PDF or paste clean UTF-8 text.",
            })
        if length_status == "too_sparse":
            readability_issues.append({
                "code": "too_sparse",
                "severity": "medium",
                "message": f"Resume is brief ({word_count} words). Aim for 350–750 words with concrete project and impact bullets.",
            })
        elif length_status == "too_dense":
            readability_issues.append({
                "code": "too_dense",
                "severity": "medium",
                "message": f"Resume is very dense ({word_count} words). Trim older or redundant bullets toward 450–900 words.",
            })

    readability = {
        "status": "missing" if word_count == 0 else ("pass" if not readability_issues else "needs_attention"),
        "wordCount": word_count,
        "charCount": char_count,
        "lengthStatus": length_status,
        "hasEmail": has_email,
        "hasPhone": has_phone,
        "hasLinkedin": has_linkedin,
        "hasGithub": has_github,
        "hasPortfolio": has_portfolio,
        "linksCount": len(raw_urls),
        "encodingClean": encoding_clean,
        "issues": readability_issues,
    }

    # 2. Writing quality audit
    action_verbs = sorted({m.group(0).lower() for m in _ACTION_VERB_RE.finditer(text)}) if text else []
    metrics = [m.group(0).strip() for m in _METRIC_RE.finditer(text)] if text else []

    non_empty_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    bullet_lines = [ln for ln in non_empty_lines if _BULLET_RE.match(ln)]

    weak_phrase_hits: list[dict[str, str]] = []
    line_fixes: list[dict[str, str]] = []
    seen_fix_lines: set[str] = set()

    for line in non_empty_lines:
        line_lower = line.lower()
        for phrase, advice in _WEAK_PHRASES:
            if re.search(rf"\b{re.escape(phrase)}\b", line_lower):
                hit = {"phrase": phrase, "line": line[:220], "suggestion": advice}
                weak_phrase_hits.append(hit)
                if line not in seen_fix_lines and len(line_fixes) < 6:
                    seen_fix_lines.add(line)
                    line_fixes.append({
                        "originalLine": line[:220],
                        "issue": f'Passive phrasing ("{phrase}")',
                        "suggestion": advice,
                    })
                break

    for b_line in bullet_lines:
        if len(line_fixes) >= 6:
            break
        if b_line in seen_fix_lines:
            continue
        if len(b_line.split()) >= 8 and not _METRIC_RE.search(b_line):
            seen_fix_lines.add(b_line)
            line_fixes.append({
                "originalLine": b_line[:220],
                "issue": "Bullet lacks a quantifiable metric",
                "suggestion": "Add concrete scale, latency, throughput, cost, or percentage impact (if true to your work).",
            })

    writing_issues: list[dict[str, str]] = []
    if text:
        if len(action_verbs) < 4:
            writing_issues.append({
                "code": "low_action_verbs",
                "severity": "medium",
                "message": f"Only {len(action_verbs)} strong action verb(s) detected. Start experience bullets with verbs like Built, Engineered, Scaled, Reduced.",
            })
        if len(metrics) < 2:
            writing_issues.append({
                "code": "low_metrics",
                "severity": "high",
                "message": f"Only {len(metrics)} quantifiable metric(s) detected. Add measurable outcomes (%, latency ms, req/s, users, cost saved).",
            })
        if weak_phrase_hits:
            writing_issues.append({
                "code": "weak_phrases",
                "severity": "medium",
                "message": f"Found {len(weak_phrase_hits)} passive/weak phrase(s) (e.g. {', '.join(dict.fromkeys(h['phrase'] for h in weak_phrase_hits[:3]))}).",
            })
        if len(bullet_lines) < 3:
            writing_issues.append({
                "code": "weak_bullet_structure",
                "severity": "medium",
                "message": f"Detected {len(bullet_lines)} bulleted line(s). Format experience & project achievements as concise scannable bullets.",
            })

    writing_quality = {
        "actionVerbs": action_verbs,
        "actionVerbCount": len(action_verbs),
        "quantifiableMetrics": metrics[:12],
        "metricsCount": len(metrics),
        "weakPhrases": weak_phrase_hits[:8],
        "weakPhraseCount": len(weak_phrase_hits),
        "bulletCount": len(bullet_lines),
        "totalLines": len(non_empty_lines),
        "bulletStructureOk": len(bullet_lines) >= 3,
        "lineFixes": line_fixes,
        "issues": writing_issues,
    }

    # 3. Target Role / JD Gap Analysis
    target_text_parts = []
    target_label = ""
    if job:
        target_label = f"{job.get('title') or 'Target Role'} at {job.get('company_name') or 'Company'}"
        target_text_parts.append(job.get("title") or "")
        target_text_parts.append(job.get("description_markdown") or "")
    if target_role_or_jd.strip():
        if not target_label:
            first_line = target_role_or_jd.strip().splitlines()[0].strip()
            target_label = first_line[:100]
        target_text_parts.append(target_role_or_jd.strip())

    combined_target_text = "\n".join(p for p in target_text_parts if p).strip()
    extracted_resume_skills = list(dict.fromkeys(
        list(resume_skills or []) + (extract_skills_from_text(text) if text else [])
    ))
    resume_skill_keys = {s.lower() for s in extracted_resume_skills}
    text_lower = text.lower()

    gap_analysis: dict[str, Any] | None = None
    if combined_target_text:
        jd_skills = extract_skills_from_text(combined_target_text)
        if job and isinstance(job.get("skills"), list):
            for js in job["skills"]:
                if isinstance(js, str) and js.strip() and js.strip() not in jd_skills:
                    jd_skills.append(js.strip())

        role_query = (job.get("title") if job else None) or target_role_or_jd
        market_top = _query_market_skills_for_role(role_query)
        # If target is a short role title without many inline skills, include top market skills as benchmarks
        required_skills = list(jd_skills)
        if len(required_skills) < 5 and market_top:
            for item in market_top[:8]:
                if item["skill"] not in required_skills:
                    required_skills.append(item["skill"])

        matched_skills: list[str] = []
        missing_skills: list[str] = []
        for sk in required_skills:
            sk_low = sk.lower()
            in_resume = sk_low in resume_skill_keys or bool(
                re.search(rf"(?<![a-z0-9]){re.escape(sk_low)}(?![a-z0-9])", text_lower)
            )
            if in_resume:
                matched_skills.append(sk)
            else:
                missing_skills.append(sk)

        missing_keywords = _extract_missing_keywords(
            combined_target_text,
            text,
            {s.lower() for s in required_skills},
        )
        coverage_pct = (
            round((len(matched_skills) / len(required_skills)) * 100, 1)
            if required_skills
            else None
        )
        gap_analysis = {
            "targetLabel": target_label,
            "requiredSkills": required_skills,
            "matchedSkills": matched_skills,
            "missingSkills": missing_skills,
            "missingKeywords": missing_keywords,
            "marketTopSkills": market_top,
            "coveragePercent": coverage_pct,
        }

    return {
        "readability": readability,
        "writingQuality": writing_quality,
        "gapAnalysis": gap_analysis,
        "detectedSkills": extracted_resume_skills,
    }


def _build_resumelens_system_prompt(
    resume_used: dict[str, Any],
    resume_text: str,
    audit: dict[str, Any],
    target_role_or_jd: str,
    job: dict[str, Any] | None,
) -> str:
    readability = audit["readability"]
    writing = audit["writingQuality"]
    gap = audit.get("gapAnalysis")

    lines = [
        "You are ResumeLens AI, HireMe's grounded technical resume coach.",
        "Provide crisp, actionable, line-by-line resume feedback grounded strictly in the candidate's actual resume text and deterministic audit facts below.",
        "RULES:",
        "1. NEVER invent employers, metrics, degrees, projects, or skills not present in the resume.",
        "2. When suggesting rewrites for weak bullets, keep the candidate's real facts and clearly mark placeholders like [X%] or [N ms] where they should fill in their true numbers.",
        "3. Cite exact lines/phrases from the resume when pointing out issues.",
        "4. Keep the response structured in clean Markdown with short sections and concrete rewrites.",
        "",
        f"RESUME: {resume_used.get('name', 'Resume')} ({readability['wordCount']} words)",
        f"CONTACT & READABILITY: email={readability['hasEmail']}, phone={readability['hasPhone']}, "
        f"linkedin={readability['hasLinkedin']}, github={readability['hasGithub']}, "
        f"portfolio={readability['hasPortfolio']}, lengthStatus={readability['lengthStatus']}, encodingClean={readability['encodingClean']}",
        f"WRITING QUALITY: actionVerbs={writing['actionVerbCount']} ({', '.join(writing['actionVerbs'][:8])}), "
        f"metricsCount={writing['metricsCount']}, weakPhrases={writing['weakPhraseCount']}, bullets={writing['bulletCount']}",
        f"DETECTED SKILLS: {', '.join(audit.get('detectedSkills', [])[:20]) or 'None'}",
    ]
    if writing["lineFixes"]:
        lines.append("FLAGGED LINE ISSUES:")
        for fix in writing["lineFixes"][:5]:
            lines.append(f"- [{fix['issue']}] \"{fix['originalLine']}\" -> {fix['suggestion']}")

    if gap:
        lines.extend([
            "",
            f"TARGET ROLE / JD: {gap['targetLabel']}",
            f"COVERAGE: {gap['coveragePercent']}% ({len(gap['matchedSkills'])}/{len(gap['requiredSkills'])})",
            f"MATCHED SKILLS: {', '.join(gap['matchedSkills']) or 'None'}",
            f"MISSING SKILLS: {', '.join(gap['missingSkills']) or 'None'}",
            f"MISSING JD KEYWORDS: {', '.join(gap['missingKeywords']) or 'None'}",
        ])
        if gap.get("marketTopSkills"):
            top_str = ", ".join(f"{m['skill']} ({m['count']})" for m in gap["marketTopSkills"][:8])
            lines.append(f"HIREME MARKET BENCHMARK SKILLS FOR THIS ROLE: {top_str}")
    elif target_role_or_jd.strip():
        lines.append(f"TARGET INPUT: {scrub_pii(target_role_or_jd.strip()[:2000])}")
    elif job:
        lines.append(f"TARGET JOB: {job.get('title')} at {job.get('company_name')}")

    lines.extend([
        "",
        "CANDIDATE RESUME TEXT:",
        scrub_pii(resume_text[:8000]),
    ])
    return "\n".join(lines)


def _build_deterministic_coaching_reply(
    audit: dict[str, Any],
    resume_used: dict[str, Any],
    target_role_or_jd: str,
    job: dict[str, Any] | None,
    latest_user_message: str,
) -> str:
    readability = audit["readability"]
    writing = audit["writingQuality"]
    gap = audit.get("gapAnalysis")
    detected_skills = audit.get("detectedSkills") or []

    if readability["wordCount"] == 0:
        return (
            "### ResumeLens AI Audit\n\n"
            "No resume text is loaded yet for this profile. Upload a PDF/TXT resume or paste your resume text in the library, "
            "and I will run a full contact, writing-quality, and target-role gap audit."
        )

    parts: list[str] = [
        f"### ResumeLens AI Audit — **{resume_used.get('name', 'Resume')}**",
        "",
        f"- **Length & Readability:** {readability['wordCount']} words (`{readability['lengthStatus']}`), "
        f"encoding clean: {'Yes' if readability['encodingClean'] else 'No'}",
        f"- **Contact Signals:** Email {'✅' if readability['hasEmail'] else '❌'} · "
        f"Phone {'✅' if readability['hasPhone'] else '❌'} · "
        f"LinkedIn {'✅' if readability['hasLinkedin'] else '❌'} · "
        f"GitHub {'✅' if readability['hasGithub'] else '❌'}",
        f"- **Writing Impact:** {writing['actionVerbCount']} action verbs · "
        f"{writing['metricsCount']} quantifiable metrics · "
        f"{writing['bulletCount']} bullet lines · "
        f"{writing['weakPhraseCount']} passive/weak phrases",
    ]

    if detected_skills:
        parts.append(f"- **Detected Technical Stack:** {', '.join(detected_skills[:14])}")

    if gap:
        parts.extend([
            "",
            f"#### Target Role & JD Gap Analysis ({gap['targetLabel']})",
            f"- **Skill Coverage:** {gap['coveragePercent']}% "
            f"({len(gap['matchedSkills'])}/{len(gap['requiredSkills'])} required/benchmark skills matched)"
            if gap["coveragePercent"] is not None
            else "- **Skill Coverage:** No specific skills extracted from target input.",
            f"- **Matched Skills:** {', '.join(gap['matchedSkills']) or 'None yet'}",
            f"- **Missing / Gap Skills:** {', '.join(gap['missingSkills']) or 'No major skill gaps detected'}",
        ])
        if gap["missingKeywords"]:
            parts.append(f"- **Missing JD Keywords:** {', '.join(gap['missingKeywords'][:8])}")
        if gap["marketTopSkills"]:
            bench = ", ".join(f"{item['skill']} ({item['count']})" for item in gap["marketTopSkills"][:6])
            parts.append(f"- **Top Skills Across Live HireMe Listings:** {bench}")

    all_issues = readability["issues"] + writing["issues"]
    if all_issues:
        parts.extend(["", "#### Priority Fixes"])
        for issue in all_issues[:6]:
            parts.append(f"- **{issue['code'].replace('_', ' ').title()}:** {issue['message']}")

    if writing["lineFixes"]:
        parts.extend(["", "#### Line-by-Line Bullet Upgrades"])
        for fix in writing["lineFixes"][:5]:
            parts.append(f"- **Original:** `{fix['originalLine']}`")
            parts.append(f"  - **Issue:** {fix['issue']} — {fix['suggestion']}")

    if latest_user_message.strip():
        parts.extend([
            "",
            f"_Note: Generated from deterministic ResumeLens analysis for your prompt: \"{latest_user_message.strip()[:140]}\"._",
        ])

    return "\n".join(parts)


async def _call_nvidia_resumelens(
    system_prompt: str,
    messages: list[ResumeChatMessage],
) -> str | None:
    if not chat_agent.is_nvidia_configured():
        return None

    history = prepare_sanitized_history(messages)
    if not history:
        history = [{"role": "user", "content": "Audit my resume and suggest concrete improvements."}]

    api_key = chat_agent._get_api_key()
    base_url = chat_agent._get_base_url()
    model = chat_agent._get_model()
    max_tokens = chat_agent._get_max_tokens()
    temperature = chat_agent._get_temperature()

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": system_prompt}, *history],
        "reasoning_effort": chat_agent._get_reasoning_effort(),
        "temperature": temperature,
        "top_p": 0.9,
        "max_tokens": max_tokens,
        "stream": False,
    }

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(35.0, connect=10.0)) as client:
            resp = await client.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=payload,
            )
        if resp.status_code != 200:
            log.warning("ResumeLens NVIDIA NIM returned status %d", resp.status_code)
            return None
        data = resp.json()
        choices = data.get("choices") or []
        raw_reply = ""
        if choices and isinstance(choices, list):
            raw_reply = (choices[0].get("message") or {}).get("content") or ""
        think_filter = ThinkBlockStreamFilter()
        clean = (think_filter.feed(raw_reply) + think_filter.flush()).strip()
        if not clean:
            return None
        if contains_prompt_leak(clean):
            return PROMPT_LEAK_FALLBACK_MESSAGE
        return clean
    except Exception as exc:
        log.warning("ResumeLens NVIDIA NIM fallback triggered: %s", exc)
        return None


@router.post("/analyzer/chat")
async def resume_analyzer_chat(
    req: ResumeChatRequest,
    user: dict = Depends(require_current_user),
):
    """ResumeLens AI deterministic audit + NVIDIA NIM coaching chat endpoint."""
    username = user["username"]
    resume_text = ""
    resume_skills: list[str] = []
    resume_used = {"id": "profile", "name": "Primary Profile Resume"}

    if req.resumeId and req.resumeId != "profile":
        saved = database.get_user_resume(username, req.resumeId)
        if saved is None:
            raise HTTPException(status_code=404, detail="Resume not found")
        resume_text = saved.get("resumeText") or ""
        resume_skills = saved.get("resumeSkills") or []
        resume_used = {
            "id": saved.get("id") or req.resumeId,
            "name": saved.get("name") or saved.get("fileName") or "Saved Resume",
        }
    else:
        profile = get_or_create_user_profile(username)
        resume_text = profile.get("resumeText") or ""
        resume_skills = profile.get("resumeSkills") or []
        resume_used = {
            "id": "profile",
            "name": profile.get("resumeFileName") or "Primary Profile Resume",
        }
        if not resume_text.strip() and not req.resumeId:
            saved_list = database.list_user_resumes(username)
            primary = next((r for r in saved_list if r.get("isPrimary")), None) or (saved_list[0] if saved_list else None)
            if primary and (primary.get("resumeText") or "").strip():
                resume_text = primary.get("resumeText") or ""
                resume_skills = primary.get("resumeSkills") or []
                resume_used = {
                    "id": primary.get("id") or "profile",
                    "name": primary.get("name") or primary.get("fileName") or "Saved Resume",
                }

    job: dict[str, Any] | None = None
    if req.jobId:
        job = get_job_by_id(req.jobId)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")

    target_role_or_jd = (req.targetRoleOrJd or "").strip()
    audit = _build_resume_audit(resume_text, resume_skills, target_role_or_jd, job)

    latest_user_msg = ""
    for msg in reversed(req.messages):
        if msg.role == "user" and msg.content.strip():
            latest_user_msg = msg.content.strip()
            break

    if detect_prompt_injection(latest_user_msg):
        return {
            "reply": INJECTION_REFUSAL_MESSAGE,
            "audit": audit,
            "resumeUsed": resume_used,
            "aiPowered": False,
        }

    ai_reply: str | None = None
    if resume_text.strip():
        system_prompt = _build_resumelens_system_prompt(
            resume_used=resume_used,
            resume_text=resume_text,
            audit=audit,
            target_role_or_jd=target_role_or_jd,
            job=job,
        )
        ai_reply = await _call_nvidia_resumelens(system_prompt, req.messages)

    if ai_reply:
        return {
            "reply": ai_reply,
            "audit": audit,
            "resumeUsed": resume_used,
            "aiPowered": True,
        }

    reply = _build_deterministic_coaching_reply(
        audit=audit,
        resume_used=resume_used,
        target_role_or_jd=target_role_or_jd,
        job=job,
        latest_user_message=latest_user_msg,
    )
    return {
        "reply": reply,
        "audit": audit,
        "resumeUsed": resume_used,
        "aiPowered": False,
    }
