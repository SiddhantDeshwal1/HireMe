"""Application Records, Submission Evidence Tracking & Outcome Analytics.

Tracks candidate application submissions with a 3-tier evidence model:
- 'employer_page_opened': External link opened; navigation observed.
- 'user_reported': Candidate self-reported application completion.
- 'confirmation_verified': Receipt, confirmation screen text, or email confirmed.

Provides aggregate outcome analytics across role families, source portals, and
resume versions, enforcing the >= 20 sample-size threshold disclaimer to prevent
spurious causal inferences from small samples.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
from typing import Any
import uuid

from app.db.database import get_connection

log = logging.getLogger(__name__)

# ── 3-Tier Submission Evidence Constants ──────────────────────────────────────

SUBMISSION_TIER_PAGE_OPENED = "employer_page_opened"
SUBMISSION_TIER_USER_REPORTED = "user_reported"
SUBMISSION_TIER_CONFIRMATION_VERIFIED = "confirmation_verified"

SUBMISSION_TIERS = {
    SUBMISSION_TIER_PAGE_OPENED,
    SUBMISSION_TIER_USER_REPORTED,
    SUBMISSION_TIER_CONFIRMATION_VERIFIED,
}

DEFAULT_SUBMISSION_TIER = SUBMISSION_TIER_USER_REPORTED

SAMPLE_SIZE_THRESHOLD = 20

INSUFFICIENT_SAMPLE_DISCLAIMER = (
    "Sample size is insufficient (fewer than 20 applications in one or more compared groups); "
    "differences do not establish causation."
)

POSITIVE_STATUSES = {"screening", "interviewing", "offer", "offered", "accepted"}
ALL_RESPONSE_STATUSES = {"screening", "interviewing", "offer", "offered", "accepted", "rejected"}


def validate_submission_tier(tier: str | None) -> str:
    """Validate that submission evidence tier matches one of the 3 recognized tiers."""
    if not tier:
        return DEFAULT_SUBMISSION_TIER
    normalized = tier.strip().lower()
    if normalized not in SUBMISSION_TIERS:
        raise ValueError(
            f"Invalid submission tier '{tier}'. Must be one of: {sorted(SUBMISSION_TIERS)}"
        )
    return normalized


def infer_role_family(job_title: str) -> str:
    """Infer high-level role family from job title for aggregate analytics."""
    title = (job_title or "").lower()
    if any(k in title for k in ["data scientist", "machine learning", "ml", "ai", "deep learning", "nlp", "computer vision", "llm"]):
        return "Data & AI"
    if any(k in title for k in ["data engineer", "data platform", "analytics engineer", "big data", "etl"]):
        return "Data Engineering"
    if any(k in title for k in ["frontend", "front-end", "front end", "react", "vue", "angular", "ui", "web developer"]):
        return "Frontend Engineering"
    if any(k in title for k in ["backend", "back-end", "back end", "api", "systems", "distributed", "golang", "python developer"]):
        return "Backend Engineering"
    if any(k in title for k in ["devops", "sre", "site reliability", "cloud", "infrastructure", "platform engineer", "kubernetes"]):
        return "DevOps & Cloud"
    if any(k in title for k in ["product manager", "pm", "product owner", "technical product"]):
        return "Product Management"
    if any(k in title for k in ["designer", "ux", "ui/ux", "product designer"]):
        return "Design"
    if any(k in title for k in ["security", "infosec", "appsec", "cybersecurity"]):
        return "Security"
    if any(k in title for k in ["qa", "quality assurance", "test", "sdet"]):
        return "Quality Assurance"
    if any(k in title for k in ["engineer", "developer", "software", "programmer", "architect"]):
        return "Software Engineering"
    return "General / Other"


def infer_source_portal(apply_url: str) -> str:
    """Infer portal or ATS name from application URL."""
    url = (apply_url or "").lower()
    if "greenhouse.io" in url or "gh_jid" in url:
        return "Greenhouse"
    if "lever.co" in url:
        return "Lever"
    if "ashbyhq.com" in url or "ashby" in url:
        return "Ashby"
    if "workday.com" in url or "myworkdayjobs.com" in url:
        return "Workday"
    if "linkedin.com" in url:
        return "LinkedIn"
    if "indeed.com" in url:
        return "Indeed"
    if "wellfound.com" in url or "angel.co" in url:
        return "Wellfound"
    if "smartrecruiters.com" in url:
        return "SmartRecruiters"
    if "bamboohr.com" in url:
        return "BambooHR"
    if "rippling.com" in url:
        return "Rippling"
    if "recruitee.com" in url:
        return "Recruitee"
    if url.startswith("http"):
        try:
            from urllib.parse import urlparse
            netloc = urlparse(apply_url).netloc
            clean = re.sub(r"^www\.", "", netloc)
            parts = clean.split(".")
            if len(parts) >= 2:
                return parts[0].capitalize()
            return clean or "Company Direct"
        except Exception:
            return "Company Direct"
    return "Company Direct"


def init_application_tables() -> None:
    """Ensure job_applications table exists and contains all enhanced tracking columns."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS job_applications (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                job_id TEXT NOT NULL,
                job_title TEXT NOT NULL,
                company_name TEXT NOT NULL,
                company_logo_url TEXT DEFAULT '',
                apply_url TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'applied',
                applied_at TEXT NOT NULL,
                notes TEXT DEFAULT '',
                submission_evidence TEXT DEFAULT 'user_reported',
                screening_answers_json TEXT DEFAULT '[]',
                resume_version_id TEXT DEFAULT '',
                confirmation_text TEXT DEFAULT '',
                confirmation_notes TEXT DEFAULT '',
                role_family TEXT DEFAULT '',
                source_portal TEXT DEFAULT '',
                description_snapshot TEXT DEFAULT ''
            );
        """)
        cursor = conn.execute("PRAGMA table_info(job_applications);")
        existing_cols = {row[1] for row in cursor.fetchall()}
        columns_to_add = {
            "submission_evidence": "TEXT DEFAULT 'user_reported'",
            "screening_answers_json": "TEXT DEFAULT '[]'",
            "resume_version_id": "TEXT DEFAULT ''",
            "confirmation_text": "TEXT DEFAULT ''",
            "confirmation_notes": "TEXT DEFAULT ''",
            "role_family": "TEXT DEFAULT ''",
            "source_portal": "TEXT DEFAULT ''",
            "description_snapshot": "TEXT DEFAULT ''",
        }
        for col_name, col_type in columns_to_add.items():
            if col_name not in existing_cols:
                try:
                    conn.execute(f"ALTER TABLE job_applications ADD COLUMN {col_name} {col_type};")
                except Exception as exc:
                    log.warning("Column addition %s failed or already exists: %s", col_name, exc)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_apps_user ON job_applications(username, applied_at DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_apps_role_family ON job_applications(role_family);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_apps_source_portal ON job_applications(source_portal);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_apps_resume_ver ON job_applications(resume_version_id);")
        conn.commit()


def _format_application_dict(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Format row to ensure unified tier access and parsed JSON helper."""
    if not row:
        return None
    d = dict(row)
    evidence = d.get("submission_evidence") or d.get("submission_tier") or DEFAULT_SUBMISSION_TIER
    d["submission_evidence"] = evidence
    d["submission_tier"] = evidence
    screening = d.get("screening_answers_json") or "[]"
    d["screening_answers_json"] = screening
    try:
        d["screening_answers"] = json.loads(screening) if isinstance(screening, str) else screening
    except Exception:
        d["screening_answers"] = []
    d["descriptionSnapshot"] = d.get("description_snapshot", "")
    return d


def _validate_application_resume_id(username: str, job_id: str, resume_version_id: str) -> None:
    """Verify a linked resume ID is either a matching reviewed version or an owned library resume."""
    from app.db.database import get_or_create_user_profile, get_user_resume
    from app.services.resume_preparation import get_resume_version

    version = get_resume_version(username, resume_version_id)
    if version is not None:
        if version["jobId"] != job_id:
            raise ValueError("Resume version must belong to this account and match this job")
        return

    if resume_version_id == "profile":
        profile = get_or_create_user_profile(username)
        if (profile.get("resumeText") or "").strip():
            return

    if get_user_resume(username, resume_version_id) is not None:
        return

    raise ValueError("Resume version must belong to this account and match this job")


def record_application(username: str, data: dict[str, Any]) -> dict[str, Any]:
    """Record or update a user job application with enhanced tracking fields."""
    init_application_tables()
    now_iso = datetime.now(timezone.utc).isoformat()
    job_id = str(data.get("jobId") or data.get("job_id") or "")
    app_id = data.get("id") or f"app_{username}_{job_id}"
    status = data.get("status", "applied")
    if status == "offered":
        status = "offer"

    raw_tier = data.get("submission_evidence") or data.get("submission_tier") or data.get("submissionTier")
    submission_evidence = validate_submission_tier(raw_tier)

    screening_raw = data.get("screening_answers_json") or data.get("screening_answers") or data.get("screeningAnswers") or "[]"
    if isinstance(screening_raw, (dict, list)):
        screening_json = json.dumps(screening_raw)
    else:
        screening_json = str(screening_raw)

    resume_version_id = str(data.get("resume_version_id") or data.get("resumeVersionId") or "default").strip()
    if resume_version_id != "default":
        _validate_application_resume_id(username, job_id, resume_version_id)
    confirmation_text = str(data.get("confirmation_text") or data.get("confirmationText") or "").strip()
    confirmation_notes = str(data.get("confirmation_notes") or data.get("confirmationNotes") or "").strip()
    if submission_evidence == SUBMISSION_TIER_CONFIRMATION_VERIFIED and not (confirmation_text or confirmation_notes):
        raise ValueError("Confirmation details are required for this evidence level")

    job_title = data.get("jobTitle") or data.get("job_title") or "Untitled Role"
    role_family = data.get("role_family") or data.get("roleFamily") or infer_role_family(job_title)

    apply_url = data.get("applyUrl") or data.get("apply_url") or ""
    source_portal = data.get("source_portal") or data.get("sourcePortal") or infer_source_portal(apply_url)

    desc_snapshot = (
        data.get("description_snapshot")
        or data.get("descriptionSnapshot")
        or data.get("description")
        or ""
    )
    if not desc_snapshot and job_id:
        from app.db.database import get_job_by_id
        try:
            job = get_job_by_id(job_id)
            if job:
                desc_snapshot = job.get("descriptionMarkdown") or job.get("descriptionHtml") or ""
        except Exception as exc:
            log.warning("Could not snapshot description for job %s: %s", job_id, exc)

    with get_connection() as conn:
        existing = conn.execute("SELECT username FROM job_applications WHERE id = ?", (app_id,)).fetchone()
        if existing is not None and existing["username"] != username:
            raise ValueError("Application record belongs to another account")
        conn.execute("""
            INSERT INTO job_applications (
                id, username, job_id, job_title, company_name, company_logo_url, apply_url,
                status, applied_at, notes, submission_evidence, screening_answers_json,
                resume_version_id, confirmation_text, confirmation_notes, role_family, source_portal, description_snapshot
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = excluded.status,
                applied_at = excluded.applied_at,
                notes = excluded.notes,
                submission_evidence = excluded.submission_evidence,
                screening_answers_json = excluded.screening_answers_json,
                resume_version_id = excluded.resume_version_id,
                confirmation_text = excluded.confirmation_text,
                confirmation_notes = excluded.confirmation_notes,
                role_family = excluded.role_family,
                source_portal = excluded.source_portal,
                description_snapshot = CASE
                    WHEN excluded.description_snapshot != '' THEN excluded.description_snapshot
                    ELSE job_applications.description_snapshot
                END;
        """, (
            app_id,
            username,
            job_id,
            job_title,
            data.get("companyName") or data.get("company_name") or "Unknown",
            data.get("companyLogoUrl") or data.get("company_logo_url") or "",
            apply_url,
            status,
            now_iso,
            data.get("notes") or "",
            submission_evidence,
            screening_json,
            resume_version_id,
            confirmation_text,
            confirmation_notes,
            role_family,
            source_portal,
            desc_snapshot,
        ))
        conn.commit()
        row = conn.execute("SELECT * FROM job_applications WHERE id = ?", (app_id,)).fetchone()
        return _format_application_dict(dict(row) if row else {})


def get_application(username: str, app_id: str) -> dict[str, Any] | None:
    """Retrieve a single application record for a user."""
    init_application_tables()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM job_applications WHERE id = ? AND username = ?",
            (app_id, username)
        ).fetchone()
        return _format_application_dict(dict(row)) if row else None


def get_user_applications(username: str) -> list[dict[str, Any]]:
    """Retrieve all applications submitted by the user."""
    init_application_tables()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM job_applications WHERE username = ? ORDER BY applied_at DESC",
            (username,)
        ).fetchall()
        return [_format_application_dict(dict(r)) for r in rows]


def update_submission_evidence(
    username: str,
    app_id: str,
    tier: str,
    confirmation_text: str = "",
    confirmation_notes: str = "",
) -> dict[str, Any] | None:
    """Update application submission evidence tier with validation and optional confirmation details."""
    validated_tier = validate_submission_tier(tier)
    init_application_tables()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM job_applications WHERE id = ? AND username = ?",
            (app_id, username)
        ).fetchone()
        if row is None:
            return None
        if validated_tier == SUBMISSION_TIER_CONFIRMATION_VERIFIED and not (
            confirmation_text.strip() or confirmation_notes.strip()
            or (row["confirmation_text"] or "").strip()
            or (row["confirmation_notes"] or "").strip()
        ):
            raise ValueError("Confirmation details are required for this evidence level")

        updates = ["submission_evidence = ?"]
        params: list[Any] = [validated_tier]

        if confirmation_text:
            updates.append("confirmation_text = ?")
            params.append(confirmation_text)
        if confirmation_notes:
            updates.append("confirmation_notes = ?")
            params.append(confirmation_notes)

        params.extend([app_id, username])
        conn.execute(
            f"UPDATE job_applications SET {', '.join(updates)} WHERE id = ? AND username = ?",
            params
        )
        conn.commit()
        updated = conn.execute(
            "SELECT * FROM job_applications WHERE id = ? AND username = ?",
            (app_id, username)
        ).fetchone()
        return _format_application_dict(dict(updated)) if updated else None


def link_resume_version(username: str, app_id: str, version_id: str) -> dict[str, Any] | None:
    """Attach a saved version or owned library resume to an owned application."""
    init_application_tables()
    with get_connection() as conn:
        row = conn.execute("SELECT job_id FROM job_applications WHERE id = ? AND username = ?", (app_id, username)).fetchone()
        if row is None:
            return None
        if version_id:
            _validate_application_resume_id(username, row["job_id"], version_id)
        conn.execute("UPDATE job_applications SET resume_version_id = ? WHERE id = ? AND username = ?",
                     (version_id or "default", app_id, username))
        conn.commit()
        updated = conn.execute("SELECT * FROM job_applications WHERE id = ? AND username = ?", (app_id, username)).fetchone()
        return _format_application_dict(dict(updated)) if updated else None


def _calculate_group_stats(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate counts and response rates for a group of applications."""
    total = len(records)
    positive_responses = sum(1 for r in records if r.get("status") in POSITIVE_STATUSES)
    rejections = sum(1 for r in records if r.get("status") == "rejected")
    all_responses = sum(1 for r in records if r.get("status") in ALL_RESPONSE_STATUSES)

    response_rate = round(positive_responses / total, 4) if total > 0 else 0.0
    positive_response_rate = response_rate
    all_response_rate = round(all_responses / total, 4) if total > 0 else 0.0

    is_sufficient = total >= SAMPLE_SIZE_THRESHOLD

    return {
        "count": total,
        "responses": positive_responses,
        "response_rate": response_rate,
        "positive_responses": positive_responses,
        "positive_response_rate": positive_response_rate,
        "all_responses": all_responses,
        "all_response_rate": all_response_rate,
        "rejections": rejections,
        "sample_size_sufficient": is_sufficient,
        "disclaimer": None if is_sufficient else INSUFFICIENT_SAMPLE_DISCLAIMER,
    }


def calculate_application_outcomes(username: str) -> dict[str, Any]:
    """Aggregate counts and response rates by role family, source portal, and resume version.

    Enforces the >= 20 applications rule: if count < 20 in any compared group, displays
    a disclaimer that the sample size is insufficient and differences do not establish causation.
    """
    init_application_tables()
    applications = get_user_applications(username)

    by_role_family_records: dict[str, list[dict[str, Any]]] = {}
    by_source_portal_records: dict[str, list[dict[str, Any]]] = {}
    by_resume_version_records: dict[str, list[dict[str, Any]]] = {}

    for app in applications:
        role_family = app.get("role_family") or infer_role_family(app.get("job_title", ""))
        source_portal = app.get("source_portal") or infer_source_portal(app.get("apply_url", ""))
        resume_version = app.get("resume_version_id") or "default"

        by_role_family_records.setdefault(role_family, []).append(app)
        by_source_portal_records.setdefault(source_portal, []).append(app)
        by_resume_version_records.setdefault(resume_version, []).append(app)

    by_role_family = {
        k: _calculate_group_stats(v) for k, v in sorted(by_role_family_records.items())
    }
    by_source_portal = {
        k: _calculate_group_stats(v) for k, v in sorted(by_source_portal_records.items())
    }
    by_resume_version = {
        k: _calculate_group_stats(v) for k, v in sorted(by_resume_version_records.items())
    }

    all_groups = list(by_role_family.values()) + list(by_source_portal.values()) + list(by_resume_version.values())
    total_applications = len(applications)

    # Any group with < 20 applications triggers insufficient sample disclaimer
    has_insufficient = (
        total_applications < SAMPLE_SIZE_THRESHOLD
        or any(not g["sample_size_sufficient"] for g in all_groups)
    )

    disclaimer = INSUFFICIENT_SAMPLE_DISCLAIMER if has_insufficient else None

    return {
        "username": username,
        "total_applications": total_applications,
        "role_family": by_role_family,
        "source_portal": by_source_portal,
        "resume_version": by_resume_version,
        "by_role_family": by_role_family,
        "by_source_portal": by_source_portal,
        "by_resume_version": by_resume_version,
        "sample_size_threshold": SAMPLE_SIZE_THRESHOLD,
        "sample_size_sufficient": not has_insufficient,
        "has_insufficient_sample": has_insufficient,
        "disclaimer": disclaimer,
    }
