"""
AI Interview Context Builder & PII/EEO Redaction Engine (Phases 1-3)
===================================================================
Constructs secure, evidence-grounded, privacy-sanitized context packets for
the AI Interview Module by aggregating:
  1. Job data & change history (`database.get_job_by_id`, `job_history.get_job_history`)
  2. Career Profile confirmed facts (`career.get_career_profile`)
     - Strictly only facts where `fact.get("confirmed") is True` are included!
     - Confirmed skills omitted from resume are explicitly flagged.
  3. Resume version text (`resume_preparation.get_resume_version` or user profile resume)
  4. Role eligibility assessment (`career.assess_job`)
  5. Past interview strengths & weaknesses from `interview_evaluations`
  6. Comprehensive PII & EEO redaction (phone, email, addresses, gender, race, disability, veteran status).
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

from app.db import database
from app.services.career import assess_job, get_career_profile, resume_coverage
from app.db.database import get_connection, get_job_by_id, get_or_create_user_profile
from app.services.job_history import get_job_history

try:
    from app.services.resume_preparation import get_resume_version
except ImportError:
    get_resume_version = None  # type: ignore

log = logging.getLogger(__name__)

# ── PII & Demographic (EEO) Scrubbing Patterns ────────────────────────────────

_PHONE_RE = re.compile(
    r"(?:\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"
    r"|(?:\+\d{1,4}[-.\s]?)?\d{2,5}[-.\s]?\d{3,5}[-.\s]?\d{3,5}\b"
)

_EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"
)

_STREET_ADDRESS_RE = re.compile(
    r"\b\d{1,5}\s+[A-Za-z0-9.\s]+(?:\b(?:Street|St|Avenue|Ave|Boulevard|Blvd|Road|Rd|Drive|Dr|Lane|Ln|Way|Court|Ct|Circle|Cir|Apartment|Apt|Suite|Ste|Unit|Building|Bldg)\b)[A-Za-z0-9.,\s-]*",
    re.IGNORECASE,
)

_ZIP_CODE_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_NVAPI_KEY_RE = re.compile(r"\bnvapi-[A-Za-z0-9_-]{12,}\b")
_OPENAI_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")
_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE)

# Protected EEO fields and demographic tokens that must never reach LLM prompts
_EEO_FIELD_NAMES = frozenset({
    "gender",
    "sex",
    "race",
    "ethnicity",
    "raceethnicity",
    "disability",
    "disabilitystatus",
    "veteran",
    "veteranstatus",
    "militaryveteranstatus",
    "citizenship",
    "visastatus",
    "dateofbirth",
    "dob",
    "age",
    "maritalstatus",
    "sexualorientation",
    "religion",
})

_DEMOGRAPHIC_EXPLICIT_RE = re.compile(
    r"\b(?:gender|sex|race|ethnicity|disability\s+status|veteran\s+status|citizenship|visa\s+status)\s*[:=]\s*[^,\n;]+",
    re.IGNORECASE,
)


def scrub_pii_and_eeo(text: str) -> str:
    """
    Completely scrubs PII (phones, emails, street addresses, postal codes, SSNs, API keys)
    and explicit protected demographic (EEO) statements from text before sending to LLM prompts.
    """
    if not text:
        return ""

    cleaned = _BEARER_RE.sub("[REDACTED_TOKEN]", text)
    cleaned = _NVAPI_KEY_RE.sub("[REDACTED_KEY]", cleaned)
    cleaned = _OPENAI_KEY_RE.sub("[REDACTED_KEY]", cleaned)
    cleaned = _SSN_RE.sub("[REDACTED_SSN]", cleaned)
    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", cleaned)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)
    cleaned = _STREET_ADDRESS_RE.sub("[REDACTED_ADDRESS]", cleaned)
    cleaned = _ZIP_CODE_RE.sub("[REDACTED_ZIP]", cleaned)
    cleaned = _DEMOGRAPHIC_EXPLICIT_RE.sub("[REDACTED_EEO_FIELD]", cleaned)

    # Neutralize XML tag delimiters to prevent prompt breakout
    cleaned = cleaned.replace("<", "(").replace(">", ")")
    return cleaned


def sanitize_facts_for_interview(facts: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """
    Separates confirmed facts from unconfirmed facts.
    Strictly scrubs all EEO and PII fields.
    Returns (confirmed_facts, excluded_unconfirmed_facts).
    """
    confirmed: list[dict[str, Any]] = []
    unconfirmed: list[dict[str, Any]] = []

    for raw_fact in facts:
        # Scrub any EEO protected fields from dictionary keys
        fact = {
            k: v for k, v in raw_fact.items()
            if k.lower() not in _EEO_FIELD_NAMES
        }

        # Recursively sanitize string values
        sanitized_fact: dict[str, Any] = {}
        for k, v in fact.items():
            if isinstance(v, str):
                sanitized_fact[k] = scrub_pii_and_eeo(v)
            elif isinstance(v, list):
                sanitized_fact[k] = [
                    scrub_pii_and_eeo(item) if isinstance(item, str) else item
                    for item in v
                ]
            elif isinstance(v, dict):
                sanitized_fact[k] = {
                    dk: scrub_pii_and_eeo(dv) if isinstance(dv, str) else dv
                    for dk, dv in v.items()
                    if dk.lower() not in _EEO_FIELD_NAMES
                }
            else:
                sanitized_fact[k] = v

        if sanitized_fact.get("confirmed") is True:
            confirmed.append(sanitized_fact)
        else:
            unconfirmed.append(sanitized_fact)

    return confirmed, unconfirmed


# ── Context Data Models ──────────────────────────────────────────────────────

@dataclass
class SanitizedJobData:
    job_id: str
    title: str
    company_name: str
    location: str
    work_setup: str
    experience_level: str
    skills: list[str]
    description_excerpt: str
    history_events_count: int
    first_seen: Optional[str] = None
    last_checked_at: Optional[str] = None


@dataclass
class SanitizedCandidateData:
    confirmed_facts: list[dict[str, Any]]
    resume_skills: list[str]
    omitted_confirmed_skills: list[str]
    omissions_notice: str
    resume_excerpt: str
    eligibility_summary: dict[str, Any]
    prior_strengths: list[str]
    prior_weaknesses: list[str]


@dataclass
class InterviewContext:
    job: SanitizedJobData
    candidate: SanitizedCandidateData
    username: str

    def to_xml_dict(self) -> dict[str, str]:
        """Convert all sanitized context into structured XML-delimited prompt blocks."""
        job_xml = (
            f"<job_context>\n"
            f"  <title>{self.job.title}</title>\n"
            f"  <company>{self.job.company_name}</company>\n"
            f"  <location>{self.job.location}</location>\n"
            f"  <work_setup>{self.job.work_setup}</work_setup>\n"
            f"  <experience_level>{self.job.experience_level}</experience_level>\n"
            f"  <required_skills>{json.dumps(self.job.skills)}</required_skills>\n"
            f"  <description_excerpt>\n{self.job.description_excerpt}\n  </description_excerpt>\n"
            f"</job_context>"
        )

        candidate_facts_xml = (
            f"<confirmed_career_facts>\n"
            f"{json.dumps(self.candidate.confirmed_facts, indent=2)}\n"
            f"</confirmed_career_facts>"
        )

        omissions_xml = (
            f"<resume_omissions_notice>\n"
            f"{self.candidate.omissions_notice}\n"
            f"</resume_omissions_notice>"
        )

        resume_xml = (
            f"<resume_excerpt>\n"
            f"{self.candidate.resume_excerpt}\n"
            f"</resume_excerpt>"
        )

        eligibility_xml = (
            f"<eligibility_assessment>\n"
            f"{json.dumps(self.candidate.eligibility_summary, indent=2)}\n"
            f"</eligibility_assessment>"
        )

        prior_perf_xml = (
            f"<prior_interview_performance>\n"
            f"  <known_strengths>{json.dumps(self.candidate.prior_strengths)}</known_strengths>\n"
            f"  <known_weaknesses>{json.dumps(self.candidate.prior_weaknesses)}</known_weaknesses>\n"
            f"</prior_interview_performance>"
        )

        return {
            "job_context": job_xml,
            "confirmed_career_facts": candidate_facts_xml,
            "resume_omissions_notice": omissions_xml,
            "resume_excerpt": resume_xml,
            "eligibility_assessment": eligibility_xml,
            "prior_interview_performance": prior_perf_xml,
        }


# ── Database Query Helpers ───────────────────────────────────────────────────

def get_prior_interview_weaknesses_and_strengths(username: str) -> tuple[list[str], list[str]]:
    """
    Extracts prior strengths (scores >= 3.0) and weaknesses/gaps (scores < 2.5)
    from previous interview evaluations for this user.
    """
    strengths: set[str] = set()
    weaknesses: set[str] = set()

    try:
        with get_connection() as conn:
            # Check if interview_evaluations table exists
            table_check = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='interview_evaluations'"
            ).fetchone()

            if table_check:
                rows = conn.execute(
                    """
                    SELECT rubric_scores_json, strengths_json, gaps_json
                    FROM interview_evaluations
                    WHERE username = ?
                    ORDER BY created_at DESC
                    LIMIT 20
                    """,
                    (username,),
                ).fetchall()

                for row in rows:
                    if row["strengths_json"]:
                        try:
                            s_list = json.loads(row["strengths_json"])
                            if isinstance(s_list, list):
                                strengths.update(str(s) for s in s_list[:3])
                        except Exception:
                            pass

                    if row["gaps_json"]:
                        try:
                            g_list = json.loads(row["gaps_json"])
                            if isinstance(g_list, list):
                                weaknesses.update(str(g) for g in g_list[:3])
                        except Exception:
                            pass

                    if row["rubric_scores_json"]:
                        try:
                            scores = json.loads(row["rubric_scores_json"])
                            if isinstance(scores, dict):
                                for dim, data in scores.items():
                                    if isinstance(data, dict):
                                        sc = data.get("score")
                                        if isinstance(sc, (int, float)):
                                            if sc >= 3.5:
                                                strengths.add(dim)
                                            elif sc <= 1.5:
                                                weaknesses.add(dim)
                        except Exception:
                            pass
    except Exception as exc:
        log.warning("Could not load past interview evaluations for %s: %s", username, exc)

    return sorted(list(strengths))[:10], sorted(list(weaknesses))[:10]


# ── Main Context Builder ─────────────────────────────────────────────────────

def build_interview_context(
    username: str,
    job_id: str,
    resume_version_id: Optional[str] = None,
    max_resume_chars: int = 3000,
    max_job_desc_chars: int = 2500,
) -> InterviewContext:
    """
    Builds a complete, PII-scrubbed, confirmed-facts-grounded context packet for an interview session.
    """
    # 1. Fetch Job Data & Observations
    raw_job = get_job_by_id(job_id)
    if not raw_job:
        raw_job = {
            "id": job_id,
            "title": "Software Engineer",
            "companyName": "Tech Corp",
            "location": "Remote",
            "workSetup": "remote",
            "experienceLevel": "mid",
            "skills": [],
            "descriptionMarkdown": "Standard software engineering role.",
        }

    raw_company = raw_job.get("companyName") or raw_job.get("company")
    if isinstance(raw_company, dict):
        raw_company = raw_company.get("name") or raw_company.get("companyName") or "Company"
    company_name = scrub_pii_and_eeo(str(raw_company or "Company"))

    raw_location = raw_job.get("location")
    if isinstance(raw_location, dict):
        loc_parts = [
            str(raw_location.get(k)).strip()
            for k in ("city", "state", "country")
            if raw_location.get(k)
        ]
        raw_location = ", ".join(loc_parts) or ("Remote" if raw_location.get("isRemoteEligible") else "Remote")
    location = scrub_pii_and_eeo(str(raw_location or "Remote"))

    job_title = scrub_pii_and_eeo(str(raw_job.get("title") or "Software Engineer"))
    work_setup = str(raw_job.get("workSetup") or raw_job.get("work_setup") or "remote")
    experience_level = str(raw_job.get("experienceLevel") or raw_job.get("experience_level") or "mid")
    job_skills = [scrub_pii_and_eeo(str(s)) for s in (raw_job.get("skills") or []) if s]

    raw_desc = (
        raw_job.get("descriptionMarkdown")
        or raw_job.get("description_markdown")
        or raw_job.get("descriptionHtml")
        or raw_job.get("description")
        or ""
    )
    clean_desc = scrub_pii_and_eeo(raw_desc)[:max_job_desc_chars]

    # Fetch Job History
    history_events_count = 0
    first_seen = None
    last_checked_at = None
    try:
        history_data = get_job_history(job_id)
        if history_data:
            first_seen = history_data.get("firstSeen")
            last_checked_at = history_data.get("lastCheckedAt")
            history_events_count = len(history_data.get("events") or [])
    except Exception as exc:
        log.debug("Job history lookup failed for %s: %s", job_id, exc)

    sanitized_job = SanitizedJobData(
        job_id=job_id,
        title=job_title,
        company_name=company_name,
        location=location,
        work_setup=work_setup,
        experience_level=experience_level,
        skills=job_skills,
        description_excerpt=clean_desc,
        history_events_count=history_events_count,
        first_seen=first_seen,
        last_checked_at=last_checked_at,
    )

    # 2. Fetch Career Profile & Enforce Confirmed-Facts-Only Invariant
    career_profile = get_career_profile(username)
    raw_facts = career_profile.get("facts") or []
    confirmed_facts, _ = sanitize_facts_for_interview(raw_facts)

    # 3. Fetch Resume Version, Library Resume, or Profile Resume Text
    resume_text = ""
    resume_skills: list[str] = []

    if resume_version_id and get_resume_version is not None:
        try:
            rv = get_resume_version(username, resume_version_id)
            if rv:
                resume_text = rv.get("reviewed_text") or rv.get("reviewedText") or ""
        except Exception as exc:
            log.warning("Failed to fetch resume_version %s: %s", resume_version_id, exc)

    if not resume_text and resume_version_id and resume_version_id not in ("default", "profile"):
        try:
            saved_resume = database.get_user_resume(username, resume_version_id)
            if saved_resume:
                resume_text = saved_resume.get("resumeText") or ""
                resume_skills = [str(s) for s in (saved_resume.get("resumeSkills") or [])]
        except Exception as exc:
            log.warning("Failed to fetch user_resume %s: %s", resume_version_id, exc)

    if not resume_text:
        # Fallback to user profile resume text
        try:
            user_profile = get_or_create_user_profile(username)
            resume_text = user_profile.get("resumeText") or ""
            if user_profile.get("resumeSkills"):
                if isinstance(user_profile["resumeSkills"], list):
                    resume_skills = [str(s) for s in user_profile["resumeSkills"]]
                elif isinstance(user_profile["resumeSkills"], str):
                    try:
                        resume_skills = json.loads(user_profile["resumeSkills"])
                    except Exception:
                        pass
        except Exception as exc:
            log.warning("Failed to fetch user profile resume text for %s: %s", username, exc)

    if not resume_text:
        try:
            saved_resumes = database.list_user_resumes(username)
            primary_resume = next((r for r in saved_resumes if r.get("isPrimary")), None) or (
                saved_resumes[0] if saved_resumes else None
            )
            if primary_resume:
                resume_text = primary_resume.get("resumeText") or ""
                if not resume_skills:
                    resume_skills = [str(s) for s in (primary_resume.get("resumeSkills") or [])]
        except Exception as exc:
            log.warning("Failed to fetch fallback library resume for %s: %s", username, exc)

    sanitized_resume_excerpt = scrub_pii_and_eeo(resume_text)[:max_resume_chars]

    # If resume_skills wasn't loaded from profile, infer from text or confirmed facts
    if not resume_skills and sanitized_resume_excerpt:
        resume_lower = sanitized_resume_excerpt.lower()
        for skill in job_skills:
            if skill.lower() in resume_lower:
                resume_skills.append(skill)

    # 4. Compute Resume Coverage & Flag Omissions Explicitly
    coverage = resume_coverage(job_skills, confirmed_facts, resume_skills)
    omitted_confirmed_skills = coverage.get("omitted") or []

    if omitted_confirmed_skills:
        omissions_notice = (
            "IMPORTANT EVALUATION NOTICE: The following confirmed skills exist in the candidate's verified "
            f"Career Profile but were omitted from this specific submitted resume version: {', '.join(omitted_confirmed_skills)}. "
            "Do NOT treat the absence of these skills on the resume as a lack of ability or negative signal."
        )
    else:
        omissions_notice = (
            "All verified Career Profile skills relevant to the role are accounted for in the candidate materials."
        )

    # 5. Assess Job Eligibility
    eligibility_summary: dict[str, Any] = {}
    try:
        eligibility = assess_job(raw_job, career_profile, resume_skills)
        eligibility_summary = {
            "checks": eligibility.get("eligibility") or eligibility.get("checks", []),
            "resumeCoverage": eligibility.get("resumeCoverage") or {},
        }
    except Exception as exc:
        log.warning("assess_job failed for %s / %s: %s", username, job_id, exc)

    # 6. Fetch Prior Interview Weaknesses & Strengths
    prior_strengths, prior_weaknesses = get_prior_interview_weaknesses_and_strengths(username)

    sanitized_candidate = SanitizedCandidateData(
        confirmed_facts=confirmed_facts,
        resume_skills=resume_skills,
        omitted_confirmed_skills=omitted_confirmed_skills,
        omissions_notice=omissions_notice,
        resume_excerpt=sanitized_resume_excerpt,
        eligibility_summary=eligibility_summary,
        prior_strengths=prior_strengths,
        prior_weaknesses=prior_weaknesses,
    )

    return InterviewContext(
        job=sanitized_job,
        candidate=sanitized_candidate,
        username=username,
    )
