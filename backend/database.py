"""
HireMe SQLite Database Engine
=============================
Provides persistent storage with 5-day TTL, deduplication, indexed search,
resume skill-matching, company filtering, and full user profile storage.
"""
from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from models.job import NormalizedJob
from skill_extractor import extract_skills_from_text

log = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent / "hireme_jobs.db"


CURRENCY_TO_USD = {
    "USD": 1.0,
    "CAD": 0.74,
    "EUR": 1.08,
    "GBP": 1.28,
    "INR": 0.012,
    "AUD": 0.65,
    "SGD": 0.75,
    "JPY": 0.0067,
    "CHF": 1.13,
}

INTERVAL_ANNUAL_MULTIPLIER = {
    "hourly": 2080.0,
    "daily": 260.0,
    "weekly": 52.0,
    "monthly": 12.0,
    "yearly": 1.0,
    "annual": 1.0,
}


def normalize_salary_to_usd(amount: float | None, interval: str | None = "yearly", currency: str | None = "USD") -> float | None:
    """Normalize salary to annualized USD based on interval and currency."""
    if amount is None:
        return None
    try:
        val = float(amount)
    except (ValueError, TypeError):
        return None

    curr = (currency or "USD").upper().strip()
    rate = CURRENCY_TO_USD.get(curr, 1.0)

    inter = (interval or "yearly").lower().strip()
    multiplier = INTERVAL_ANNUAL_MULTIPLIER.get(inter, 1.0)

    return round(val * multiplier * rate, 2)


_thread_local = threading.local()


def get_connection() -> sqlite3.Connection:
    """Return a per-thread SQLite connection. PRAGMAs are set once per thread."""
    conn = getattr(_thread_local, "conn", None)
    if conn is None:
        conn = sqlite3.connect(str(DB_PATH), timeout=25.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA cache_size=-64000;")
        conn.execute("PRAGMA temp_store=MEMORY;")
        conn.execute("PRAGMA mmap_size=268435456;")
        conn.execute("PRAGMA foreign_keys=ON;")
        _thread_local.conn = conn
    return conn


def init_db() -> None:
    with get_connection() as conn:
        # Jobs table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                id TEXT PRIMARY KEY,
                slug TEXT,
                title TEXT NOT NULL,
                company_name TEXT NOT NULL,
                company_domain TEXT NOT NULL,
                company_id TEXT,
                company_logo_url TEXT,
                city TEXT,
                state TEXT,
                country TEXT,
                is_remote_eligible INTEGER DEFAULT 0,
                work_setup TEXT DEFAULT 'on-site',
                job_type TEXT DEFAULT 'full-time',
                experience_level TEXT DEFAULT 'mid',
                salary_min REAL,
                salary_max REAL,
                salary_currency TEXT DEFAULT 'USD',
                salary_interval TEXT DEFAULT 'yearly',
                salary_is_estimated INTEGER DEFAULT 0,
                min_exp REAL,
                max_exp REAL,
                salary_min_usd REAL,
                salary_max_usd REAL,
                salary_is_disclosed INTEGER DEFAULT 0,
                is_student_eligible INTEGER DEFAULT 0,
                accepts_pursuing_degree INTEGER DEFAULT 0,
                graduation_years_json TEXT DEFAULT '[]',
                degree_requirements_json TEXT DEFAULT '[]',
                locations_json TEXT DEFAULT '[]',
                organization_name TEXT DEFAULT '',
                basic_qualifications_json TEXT DEFAULT '[]',
                preferred_qualifications_json TEXT DEFAULT '[]',
                description_markdown TEXT,
                description_html TEXT,
                skills_json TEXT DEFAULT '[]',
                sources_json TEXT DEFAULT '[]',
                posted_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                is_dead INTEGER DEFAULT 0,
                report_count INTEGER DEFAULT 0,
                apply_url TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                dedup_key TEXT NOT NULL
            );
        """)

        # Automated schema migrations for existing jobs table
        existing_job_cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        new_job_cols = [
            ("min_exp", "REAL"),
            ("max_exp", "REAL"),
            ("salary_min_usd", "REAL"),
            ("salary_max_usd", "REAL"),
            ("salary_is_disclosed", "INTEGER DEFAULT 0"),
            ("is_student_eligible", "INTEGER DEFAULT 0"),
            ("accepts_pursuing_degree", "INTEGER DEFAULT 0"),
            ("graduation_years_json", "TEXT DEFAULT '[]'"),
            ("degree_requirements_json", "TEXT DEFAULT '[]'"),
            ("locations_json", "TEXT DEFAULT '[]'"),
            ("organization_name", "TEXT DEFAULT ''"),
            ("basic_qualifications_json", "TEXT DEFAULT '[]'"),
            ("preferred_qualifications_json", "TEXT DEFAULT '[]'"),
        ]
        for col_name, col_type in new_job_cols:
            if col_name not in existing_job_cols:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {col_name} {col_type};")

        # User profiles table (Requirement 5 & 8)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_profiles (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                first_name TEXT DEFAULT '',
                last_name TEXT DEFAULT '',
                email TEXT DEFAULT '',
                phone TEXT DEFAULT '',
                location TEXT DEFAULT '',
                citizenship TEXT DEFAULT '',
                work_authorization TEXT DEFAULT '',
                current_title TEXT DEFAULT '',
                years_of_experience INTEGER DEFAULT 0,
                linkedin_url TEXT DEFAULT '',
                github_url TEXT DEFAULT '',
                portfolio_url TEXT DEFAULT '',
                leetcode_url TEXT DEFAULT '',
                codeforces_url TEXT DEFAULT '',
                best_projects_json TEXT DEFAULT '[]',
                visa_sponsorship TEXT DEFAULT 'No',
                military_veteran_status TEXT DEFAULT 'I am not a veteran',
                government_employee TEXT DEFAULT 'No',
                gender TEXT DEFAULT 'Prefer not to say',
                race_ethnicity TEXT DEFAULT 'Prefer not to say',
                disability_status TEXT DEFAULT 'Prefer not to say',
                is_student INTEGER DEFAULT 0,
                pursuing_degree INTEGER DEFAULT 0,
                degree_level TEXT DEFAULT '',
                graduation_year INTEGER DEFAULT NULL,
                resume_file_name TEXT DEFAULT '',
                resume_text TEXT DEFAULT '',
                resume_skills_json TEXT DEFAULT '[]',
                preferences_json TEXT DEFAULT '{}',
                updated_at TEXT NOT NULL
            );
        """)

        # Automated schema migrations for existing databases
        existing_cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_profiles)").fetchall()}
        new_cols = [
            ("leetcode_url", "TEXT DEFAULT ''"),
            ("codeforces_url", "TEXT DEFAULT ''"),
            ("best_projects_json", "TEXT DEFAULT '[]'"),
            ("visa_sponsorship", "TEXT DEFAULT 'No'"),
            ("military_veteran_status", "TEXT DEFAULT 'I am not a veteran'"),
            ("government_employee", "TEXT DEFAULT 'No'"),
            ("gender", "TEXT DEFAULT 'Prefer not to say'"),
            ("race_ethnicity", "TEXT DEFAULT 'Prefer not to say'"),
            ("disability_status", "TEXT DEFAULT 'Prefer not to say'"),
            ("is_student", "INTEGER DEFAULT 0"),
            ("pursuing_degree", "INTEGER DEFAULT 0"),
            ("degree_level", "TEXT DEFAULT ''"),
            ("graduation_year", "INTEGER DEFAULT NULL"),
        ]
        for col_name, col_type in new_cols:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE user_profiles ADD COLUMN {col_name} {col_type};")

        # Job applications table (Requirement 5)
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
                notes TEXT DEFAULT ''
            );
        """)

        # Users table (Phase 9 Authentication)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                email TEXT DEFAULT '',
                name TEXT DEFAULT '',
                password_hash TEXT NOT NULL,
                role TEXT DEFAULT 'user',
                onboarding_completed INTEGER DEFAULT 0,
                created_at TEXT NOT NULL
            );
        """)

        # User saved jobs table (Phase 9 Data Isolation)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_saved_jobs (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                job_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(username, job_id)
            );
        """)

        # Notification webhooks table (Phase 9 Alerts)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notification_webhooks (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                platform TEXT NOT NULL,
                url TEXT NOT NULL,
                min_score INTEGER DEFAULT 85,
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            );
        """)

        # Performance Indexes for fast multi-filter queries
        conn.execute("CREATE INDEX IF NOT EXISTS idx_apps_user ON job_applications(username, applied_at DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_saved_jobs_user ON user_saved_jobs(username, created_at DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_webhooks_active ON notification_webhooks(is_active);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_dedup ON jobs(dedup_key);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_company ON jobs(company_name);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_work_setup ON jobs(work_setup);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_job_type ON jobs(job_type);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_exp ON jobs(experience_level);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_posted ON jobs(posted_at DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_expires ON jobs(expires_at);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_active ON jobs(is_dead, expires_at);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_active_posted ON jobs(is_dead, expires_at, posted_at DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_active_comp ON jobs(is_dead, expires_at, company_name);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_active_salary ON jobs(is_dead, expires_at, salary_min);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_exp_range ON jobs(min_exp, max_exp);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_salary_usd ON jobs(salary_min_usd, salary_max_usd);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_student ON jobs(is_student_eligible);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_pay_disclosed ON jobs(salary_is_disclosed);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_org ON jobs(organization_name);")
        # Additional indexes for location and text search fallback
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_city ON jobs(city);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_country ON jobs(country);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_jobs_title ON jobs(title);")
        conn.commit()

        # FTS5 virtual table for sub-millisecond full-text search
        conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS jobs_fts USING fts5(
                id UNINDEXED,
                title,
                company_name,
                description_markdown,
                skills_json,
                tokenize='porter unicode61'
            )
        """)
        # Populate FTS5 if stale (new DB or after bulk import)
        fts_count = conn.execute("SELECT COUNT(*) FROM jobs_fts").fetchone()[0]
        jobs_count = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        if fts_count < jobs_count:
            conn.execute("DELETE FROM jobs_fts")
            conn.execute("""
                INSERT INTO jobs_fts(id, title, company_name, description_markdown, skills_json)
                SELECT id, title, company_name,
                       COALESCE(description_markdown, ''),
                       COALESCE(skills_json, '')
                FROM jobs
            """)
            log.info("FTS5 index rebuilt: %d rows indexed", jobs_count)
        # Triggers to keep FTS5 in sync with jobs table
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS jobs_fts_insert AFTER INSERT ON jobs BEGIN
                INSERT INTO jobs_fts(id, title, company_name, description_markdown, skills_json)
                VALUES (new.id, new.title, new.company_name,
                        COALESCE(new.description_markdown, ''),
                        COALESCE(new.skills_json, ''));
            END
        """)
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS jobs_fts_delete AFTER DELETE ON jobs BEGIN
                DELETE FROM jobs_fts WHERE id = old.id;
            END
        """)
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS jobs_fts_update AFTER UPDATE ON jobs BEGIN
                DELETE FROM jobs_fts WHERE id = old.id;
                INSERT INTO jobs_fts(id, title, company_name, description_markdown, skills_json)
                VALUES (new.id, new.title, new.company_name,
                        COALESCE(new.description_markdown, ''),
                        COALESCE(new.skills_json, ''));
            END
        """)
        conn.commit()

        # Seed default admin user if not present
        admin_row = conn.execute("SELECT id FROM users WHERE username = 'admin'").fetchone()
        if not admin_row:
            from auth import hash_password
            admin_id = "usr_sudo_admin"
            admin_hash = hash_password("admin")
            now_str = datetime.now(timezone.utc).isoformat()
            conn.execute("""
                INSERT OR IGNORE INTO users (id, username, email, name, password_hash, role, onboarding_completed, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (admin_id, "admin", "admin@hireme.dev", "Admin (Sudo)", admin_hash, "admin", 1, now_str))
            conn.commit()
    log.info("SQLite database initialized at %s with WAL mode, mmap & 64MB cache", DB_PATH)


def resolve_company_info(company_name: str, domain: str = "") -> tuple[str, str]:
    """
    Returns (canonical_name, logo_path).
    Maps company names & subsidiaries to standard brand names and PNG assets.
    """
    comp_lower = (company_name or "").lower()
    dom_lower = (domain or "").lower()

    if any(k in comp_lower for k in ("amazon", "aws", "adci", "asspl", "adsipl", "annapurna", "pillpack", "souq")) or "amazon" in dom_lower:
        return "Amazon", "/logos/amazon.png"
    if "google" in comp_lower or "alphabet" in comp_lower or "google" in dom_lower:
        return "Google", "/logos/google.png"
    if "microsoft" in comp_lower or "microsoft" in dom_lower:
        return "Microsoft", "/logos/microsoft.png"
    if "netflix" in comp_lower or "netflix" in dom_lower:
        return "Netflix", "/logos/netflix.png"
    if "rubrik" in comp_lower or "rubrik" in dom_lower:
        return "Rubrik", "/logos/rubrik.png"
    if "uber" in comp_lower or "uber" in dom_lower:
        return "Uber", "/logos/uber.png"
    if "meta" in comp_lower or "facebook" in comp_lower or "metacareers" in dom_lower:
        return "Meta", "/logos/meta.png"
    if "figma" in comp_lower:
        return "Figma", "/logos/figma.png"
    if "stripe" in comp_lower:
        return "Stripe", "/logos/stripe.png"
    if "linear" in comp_lower:
        return "Linear", "/logos/linear.png"
    if "supabase" in comp_lower:
        return "Supabase", "/logos/supabase.png"
    if "vercel" in comp_lower:
        return "Vercel", "/logos/vercel.png"

    clean = re.sub(r"[^a-z0-9]", "", comp_lower) or "company"
    return company_name or "Company", f"/logos/{clean}.png"


def upsert_job(job: NormalizedJob | dict[str, Any], ttl_days: int = 5) -> bool:
    """Insert or update a job with a 5-day TTL."""
    now = datetime.now(timezone.utc)
    expires_at = (now + timedelta(days=ttl_days)).isoformat()
    now_iso = now.isoformat()

    # Enrich skills from job description if present
    is_dict = isinstance(job, dict)
    if is_dict:
        desc = (
            job.get("descriptionMarkdown")
            or job.get("descriptionHtml")
            or job.get("description_markdown")
            or job.get("description_html")
            or ""
        )
        if desc:
            extracted_skills = extract_skills_from_text(desc)
            existing_skills = list(job.get("skills") or [])
            job["skills"] = list(dict.fromkeys(existing_skills + extracted_skills))

        company_name = job.get("company_name") or job.get("companyName", "")
        company_domain = job.get("company_domain") or job.get("companyDomain", "")
        canonical_company, logo_url = resolve_company_info(company_name, company_domain)

        dedup = job.get("dedup_key") or f"{canonical_company.lower().strip()}:{(job.get('title') or '').lower().strip()}"
        sources = job.get("sources") or []
        job_id = job.get("id") or str(uuid.uuid4())
        job_slug = job.get("slug") or ""
        job_title = job.get("title") or ""
        job_city = job.get("city")
        job_state = job.get("state")
        job_country = job.get("country", "Unknown")
        is_remote = 1 if (job.get("is_remote_eligible") or job.get("isRemoteEligible")) else 0
        work_setup = job.get("work_setup") or job.get("workSetup", "unknown")
        job_type = job.get("job_type") or job.get("jobType", "full-time")
        experience_level = job.get("experience_level") or job.get("experienceLevel", "mid")

        salary_data = job.get("salary") or {}
        sal_min = salary_data.get("min") if isinstance(salary_data, dict) else job.get("salary_min")
        sal_max = salary_data.get("max") if isinstance(salary_data, dict) else job.get("salary_max")
        sal_curr = salary_data.get("currency", "USD") if isinstance(salary_data, dict) else job.get("salary_currency", "USD")
        sal_interval = salary_data.get("interval", "yearly") if isinstance(salary_data, dict) else job.get("salary_interval", "yearly")
        sal_estimated = 1 if (salary_data.get("is_estimated") or job.get("salary_is_estimated")) else 0

        desc_md = job.get("description_markdown") or job.get("descriptionMarkdown", "")
        desc_html = job.get("description_html") or job.get("descriptionHtml", "")
        skills_payload = job.get("skills") or []
        posted_at = job.get("posted_at") or job.get("postedAt", now_iso)
        is_dead = 1 if job.get("is_dead") else 0
        report_count = job.get("report_count", 0)
        apply_url = job.get("apply_url") or job.get("applyUrl", "")

        # Qualification & compensation fields
        min_exp = job.get("min_exp") if job.get("min_exp") is not None else job.get("minExp")
        max_exp = job.get("max_exp") if job.get("max_exp") is not None else job.get("maxExp")
        is_student_eligible = 1 if (job.get("is_student_eligible") or job.get("isStudentEligible")) else 0
        accepts_pursuing_degree = 1 if (job.get("accepts_pursuing_degree") or job.get("acceptsPursuingDegree")) else 0
        graduation_years = job.get("graduation_years_eligible") or job.get("graduationYears") or []
        degree_requirements = job.get("degree_requirements") or job.get("degreeRequirements") or []
        organization_name = job.get("organization_name") or job.get("organizationName") or ""
        basic_qualifications = job.get("basic_qualifications") or job.get("basicQualifications") or []
        preferred_qualifications = job.get("preferred_qualifications") or job.get("preferredQualifications") or []
        locations = job.get("locations") or []

        salary_is_disclosed = 1 if (
            sal_min is not None or sal_max is not None
            or job.get("salary_is_disclosed") or job.get("salaryIsDisclosed")
            or (isinstance(salary_data, dict) and salary_data.get("isDisclosed"))
        ) else 0

        salary_min_usd = normalize_salary_to_usd(sal_min, sal_interval, sal_curr)
        salary_max_usd = normalize_salary_to_usd(sal_max, sal_interval, sal_curr)
    else:
        desc = getattr(job, "description_markdown", None) or getattr(job, "description_html", None) or ""
        if desc:
            extracted_skills = extract_skills_from_text(desc)
            existing_skills = list(getattr(job, "skills", None) or [])
            job.skills = list(dict.fromkeys(existing_skills + extracted_skills))

        canonical_company, logo_url = resolve_company_info(job.company_name, job.company_domain)
        company_domain = job.company_domain
        company_name = job.company_name
        dedup = job.dedup_key()
        sources = [s.to_dict() if hasattr(s, "to_dict") else dict(s) for s in job.sources]
        job_id = job.id
        job_slug = job.slug
        job_title = job.title
        job_city = job.city
        job_state = job.state
        job_country = job.country
        is_remote = 1 if job.is_remote_eligible else 0
        work_setup = job.work_setup
        job_type = job.job_type
        experience_level = job.experience_level
        sal_min = job.salary.min
        sal_max = job.salary.max
        sal_curr = job.salary.currency
        sal_interval = job.salary.interval
        sal_estimated = 1 if job.salary.is_estimated else 0
        desc_md = job.description_markdown
        desc_html = job.description_html
        skills_payload = job.skills
        posted_at = job.posted_at
        is_dead = 1 if job.is_dead else 0
        report_count = job.report_count
        apply_url = job.apply_url

        min_exp = job.min_exp
        max_exp = job.max_exp
        is_student_eligible = 1 if job.is_student_eligible else 0
        accepts_pursuing_degree = 1 if job.accepts_pursuing_degree else 0
        graduation_years = job.graduation_years_eligible
        degree_requirements = job.degree_requirements
        organization_name = job.organization_name
        basic_qualifications = getattr(job, "basic_qualifications", [])
        preferred_qualifications = getattr(job, "preferred_qualifications", [])
        locations = getattr(job, "locations", [])

        salary_is_disclosed = 1 if (
            sal_min is not None or sal_max is not None
            or getattr(job, "salary_is_disclosed", False)
            or getattr(job.salary, "is_disclosed", False)
        ) else 0

        salary_min_usd = normalize_salary_to_usd(sal_min, sal_interval, sal_curr)
        salary_max_usd = normalize_salary_to_usd(sal_max, sal_interval, sal_curr)

    with get_connection() as conn:
        cursor = conn.execute(
            "SELECT id, sources_json FROM jobs WHERE dedup_key = ? AND expires_at > ? LIMIT 1",
            (dedup, now_iso)
        )
        row = cursor.fetchone()
        if row:
            existing_id = row["id"]
            existing_sources = json.loads(row["sources_json"] or "[]")
            existing_urls = {s.get("url") for s in existing_sources}

            new_sources = [s for s in sources if s.get("url") not in existing_urls]
            merged = existing_sources + new_sources if new_sources else existing_sources
            conn.execute(
                """UPDATE jobs SET
                    sources_json = ?, updated_at = ?, expires_at = ?, is_dead = 0,
                    min_exp = ?, max_exp = ?, salary_min_usd = ?, salary_max_usd = ?,
                    salary_is_disclosed = ?, is_student_eligible = ?, accepts_pursuing_degree = ?,
                    organization_name = ?
                WHERE id = ?""",
                (
                    json.dumps(merged), now_iso, expires_at,
                    min_exp, max_exp, salary_min_usd, salary_max_usd,
                    salary_is_disclosed, is_student_eligible, accepts_pursuing_degree,
                    organization_name, existing_id
                )
            )
            conn.commit()
            return False

        conn.execute("""
            INSERT INTO jobs (
                id, slug, title, company_name, company_domain, company_id, company_logo_url,
                city, state, country, is_remote_eligible, work_setup, job_type, experience_level,
                salary_min, salary_max, salary_currency, salary_interval, salary_is_estimated,
                min_exp, max_exp, salary_min_usd, salary_max_usd, salary_is_disclosed,
                is_student_eligible, accepts_pursuing_degree, graduation_years_json, degree_requirements_json,
                locations_json, organization_name, basic_qualifications_json, preferred_qualifications_json,
                description_markdown, description_html, skills_json, sources_json,
                posted_at, updated_at, is_dead, report_count, apply_url,
                created_at, expires_at, dedup_key
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?,
                ?, ?, ?, ?, ?,
                ?, ?, ?
            )
            ON CONFLICT(id) DO UPDATE SET
                updated_at = excluded.updated_at,
                expires_at = excluded.expires_at,
                description_markdown = excluded.description_markdown,
                skills_json = excluded.skills_json,
                apply_url = excluded.apply_url,
                min_exp = excluded.min_exp,
                max_exp = excluded.max_exp,
                salary_min_usd = excluded.salary_min_usd,
                salary_max_usd = excluded.salary_max_usd,
                salary_is_disclosed = excluded.salary_is_disclosed,
                is_student_eligible = excluded.is_student_eligible,
                accepts_pursuing_degree = excluded.accepts_pursuing_degree,
                graduation_years_json = excluded.graduation_years_json,
                degree_requirements_json = excluded.degree_requirements_json,
                locations_json = excluded.locations_json,
                organization_name = excluded.organization_name,
                basic_qualifications_json = excluded.basic_qualifications_json,
                preferred_qualifications_json = excluded.preferred_qualifications_json
        """, (
            job_id,
            job_slug,
            job_title,
            canonical_company,
            company_domain,
            f"comp-{canonical_company.lower().replace(' ', '-')}",
            logo_url,
            job_city,
            job_state,
            job_country,
            is_remote,
            work_setup,
            job_type,
            experience_level,
            sal_min,
            sal_max,
            sal_curr,
            sal_interval,
            sal_estimated,
            min_exp,
            max_exp,
            salary_min_usd,
            salary_max_usd,
            salary_is_disclosed,
            is_student_eligible,
            accepts_pursuing_degree,
            json.dumps(graduation_years),
            json.dumps(degree_requirements),
            json.dumps(locations),
            organization_name,
            json.dumps(basic_qualifications),
            json.dumps(preferred_qualifications),
            desc_md,
            desc_html,
            json.dumps(skills_payload),
            json.dumps(sources),
            posted_at,
            now_iso,
            is_dead,
            report_count,
            apply_url,
            now_iso,
            expires_at,
            dedup,
        ))
        conn.commit()
        return True


def upsert_jobs(jobs: list[NormalizedJob], ttl_days: int = 5) -> int:
    new_count = 0
    for job in jobs:
        if upsert_job(job, ttl_days=ttl_days):
            new_count += 1
    return new_count


def row_to_dict(row: sqlite3.Row, resume_skills: list[str] | None = None) -> dict[str, Any]:
    keys = set(row.keys())
    skills = json.loads(row["skills_json"] or "[]")
    sources = json.loads(row["sources_json"] or "[]")
    canonical_company, logo_url = resolve_company_info(row["company_name"], row["company_domain"])

    # Safe extraction of newly added qualification & compensation fields
    min_exp = row["min_exp"] if "min_exp" in keys else None
    max_exp = row["max_exp"] if "max_exp" in keys else None
    salary_min_usd = row["salary_min_usd"] if "salary_min_usd" in keys else None
    salary_max_usd = row["salary_max_usd"] if "salary_max_usd" in keys else None
    salary_is_disclosed = (
        bool(row["salary_is_disclosed"])
        if "salary_is_disclosed" in keys
        else (row["salary_min"] is not None or row["salary_max"] is not None)
    )
    is_student_eligible = bool(row["is_student_eligible"]) if "is_student_eligible" in keys else False
    accepts_pursuing_degree = bool(row["accepts_pursuing_degree"]) if "accepts_pursuing_degree" in keys else False
    graduation_years = json.loads(row["graduation_years_json"] or "[]") if "graduation_years_json" in keys and row["graduation_years_json"] else []
    degree_requirements = json.loads(row["degree_requirements_json"] or "[]") if "degree_requirements_json" in keys and row["degree_requirements_json"] else []
    locations = json.loads(row["locations_json"] or "[]") if "locations_json" in keys and row["locations_json"] else []
    organization_name = (row["organization_name"] if "organization_name" in keys else "") or ""
    basic_qualifications = json.loads(row["basic_qualifications_json"] or "[]") if "basic_qualifications_json" in keys and row["basic_qualifications_json"] else []
    preferred_qualifications = json.loads(row["preferred_qualifications_json"] or "[]") if "preferred_qualifications_json" in keys and row["preferred_qualifications_json"] else []

    # Compute resume match level if resume skills provided
    resume_score = 0
    matched_resume_skills: list[str] = []
    match_level = "Standard"

    if resume_skills and len(resume_skills) > 0 and len(skills) > 0:
        r_set = {s.lower().strip() for s in resume_skills}
        j_set = {s.lower().strip() for s in skills}
        overlap = r_set & j_set
        matched_resume_skills = [s for s in skills if s.lower().strip() in overlap]
        # Match percentage
        resume_score = min(100, int((len(overlap) / max(1, len(skills))) * 100))
        if resume_score >= 70 or len(overlap) >= 3:
            match_level = "Strong Match"
        elif resume_score >= 40 or len(overlap) >= 2:
            match_level = "Good Match"
        elif len(overlap) >= 1:
            match_level = "Moderate Match"

    official_job_id = ""
    if sources and len(sources) > 0:
        first_src = sources[0]
        official_job_id = str(first_src.get("sourceJobId") or first_src.get("source_job_id") or "")
    if not official_job_id:
        official_job_id = row["id"][:8].upper()

    return {
        "id": row["id"],
        "officialJobId": official_job_id,
        "slug": row["slug"],
        "title": row["title"],
        "company": {
            "id": row["company_id"] or f"comp-{canonical_company.lower().replace(' ', '-')}",
            "name": canonical_company,
            "logoUrl": logo_url,
            "websiteUrl": f"https://{row['company_domain']}",
            "isVerified": True,
            "domain": row["company_domain"],
        },
        "location": {
            "city": row["city"],
            "state": row["state"],
            "country": row["country"] or "USA",
            "isRemoteEligible": bool(row["is_remote_eligible"]),
        },
        "locations": locations,
        "workSetup": row["work_setup"],
        "jobType": row["job_type"],
        "experienceLevel": row["experience_level"],
        "minExp": min_exp,
        "maxExp": max_exp,
        "min_exp": min_exp,
        "max_exp": max_exp,
        "isStudentEligible": is_student_eligible,
        "is_student_eligible": is_student_eligible,
        "acceptsPursuingDegree": accepts_pursuing_degree,
        "accepts_pursuing_degree": accepts_pursuing_degree,
        "graduationYears": graduation_years,
        "graduation_years": graduation_years,
        "degreeRequirements": degree_requirements,
        "degree_requirements": degree_requirements,
        "organizationName": organization_name,
        "organization_name": organization_name,
        "salaryIsDisclosed": salary_is_disclosed,
        "salary_is_disclosed": salary_is_disclosed,
        "salaryMinUsd": salary_min_usd,
        "salaryMaxUsd": salary_max_usd,
        "basicQualifications": basic_qualifications,
        "preferredQualifications": preferred_qualifications,
        "salary": {
            "min": row["salary_min"],
            "max": row["salary_max"],
            "currency": row["salary_currency"] or "USD",
            "interval": row["salary_interval"] or "yearly",
            "isEstimated": bool(row["salary_is_estimated"]),
            "isDisclosed": salary_is_disclosed,
            "minUsd": salary_min_usd,
            "maxUsd": salary_max_usd,
        },
        "descriptionMarkdown": row["description_markdown"],
        "descriptionHtml": row["description_html"],
        "skills": skills,
        "sources": sources,
        "postedAt": row["posted_at"],
        "updatedAt": row["updated_at"],
        "isDead": bool(row["is_dead"]),
        "reportCount": row["report_count"],
        "applyUrl": row["apply_url"],
        "resumeMatchScore": resume_score,
        "resumeMatchLevel": match_level,
        "matchedResumeSkills": matched_resume_skills,
    }


def get_job_by_id(job_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        cursor = conn.execute("SELECT * FROM jobs WHERE id = ? LIMIT 1", (job_id,))
        row = cursor.fetchone()
        if row:
            return row_to_dict(row)
    return None


def search_jobs_from_db(
    q: str | None = None,
    companies: list[str] | None = None,
    work_setups: list[str] | None = None,
    job_types: list[str] | None = None,
    experience_levels: list[str] | None = None,
    min_exp: float | None = None,
    max_exp: float | None = None,
    include_unmentioned_exp: bool = True,
    min_salary: float | int = 0,
    max_salary: float | None = None,
    currency: str = "USD",
    include_unmentioned_salary: bool = True,
    include_no_salary: bool | None = None,
    is_student: bool = False,
    graduation_years: list[int] | None = None,
    degrees: list[str] | None = None,
    strict_student_matching: bool = False,
    locations: list[str] | None = None,
    remote_eligible: bool | None = None,
    remote_only: bool = False,
    skills: list[str] | None = None,
    organisations: list[str] | None = None,
    date_posted: str = "all",
    sort_by: str = "relevant",
    limit: int = 10,
    offset: int = 0,
    resume_skills: list[str] | None = None,
    match_resume: bool = False,
) -> tuple[list[dict[str, Any]], int]:
    """
    Search jobs strictly from SQLite database with filtering, resume scoring,
    continuous experience overlap, multi-currency conversion, student eligibility,
    preferred locations matching, and fast index-assisted queries.
    """
    if include_no_salary is not None:
        include_unmentioned_salary = include_no_salary

    all_companies = (companies or []) + (organisations or [])

    clauses = ["is_dead = 0", "expires_at > ?"]
    now_iso = datetime.now(timezone.utc).isoformat()
    params: list[Any] = [now_iso]

    if q and q.strip():
        # FTS5 prefix search: each word becomes "word*" for prefix matching
        fts_terms = " ".join(f'"{w}"*' for w in q.strip().split() if w)
        clauses.append("id IN (SELECT id FROM jobs_fts WHERE jobs_fts MATCH ?)")
        params.append(fts_terms)

    # Filter by Company / Organisation (with alias expansion)
    if all_companies and len(all_companies) > 0:
        comp_clauses = []
        for comp in all_companies:
            if comp.lower() == "amazon":
                comp_clauses.append("(company_name LIKE '%Amazon%' OR company_name LIKE 'ADCI%' OR company_name LIKE 'ADSIPL%' OR company_name LIKE 'ASSPL%' OR company_name LIKE 'AWS%' OR company_name IN ('Annapurna Labs Ltd.', 'PillPack, LLC', 'Prime Now LLC', 'Prime Now LLC - E78'))")
            else:
                comp_clauses.append("(company_name = ? OR company_name LIKE ? OR organization_name = ? OR organization_name LIKE ?)")
                params.extend([comp, f"{comp}%", comp, f"{comp}%"])
        clauses.append(f"({' OR '.join(comp_clauses)})")

    # Work Arrangement / Setup
    if work_setups:
        norm_setups = [s.lower().replace("onsite", "on-site").strip() for s in work_setups if s.strip()]
        if norm_setups:
            placeholders = ",".join(["?"] * len(norm_setups))
            clauses.append(f"work_setup IN ({placeholders})")
            params.extend(norm_setups)

    # Job Type / Employment Type
    if job_types:
        norm_jts = [jt.lower().replace("intern", "internship").strip() for jt in job_types if jt.strip()]
        if norm_jts:
            placeholders = ",".join(["?"] * len(norm_jts))
            clauses.append(f"job_type IN ({placeholders})")
            params.extend(norm_jts)

    # Experience Levels (categorical)
    if experience_levels:
        placeholders = ",".join(["?"] * len(experience_levels))
        clauses.append(f"experience_level IN ({placeholders})")
        params.extend(experience_levels)

    # Continuous Experience Range Overlap:
    # SQL: ((min_exp IS NULL AND max_exp IS NULL) OR (COALESCE(min_exp, 0) <= ? AND COALESCE(max_exp, 99) >= ?))
    if min_exp is not None or max_exp is not None or not include_unmentioned_exp:
        eff_user_min = float(min_exp) if min_exp is not None else 0.0
        eff_user_max = float(max_exp) if max_exp is not None else 99.0
        if include_unmentioned_exp:
            clauses.append("((min_exp IS NULL AND max_exp IS NULL) OR (COALESCE(min_exp, 0) <= ? AND COALESCE(max_exp, 99) >= ?))")
            params.extend([eff_user_max, eff_user_min])
        else:
            clauses.append("((min_exp IS NOT NULL OR max_exp IS NOT NULL) AND (COALESCE(min_exp, 0) <= ? AND COALESCE(max_exp, 99) >= ?))")
            params.extend([eff_user_max, eff_user_min])

    # Salary Range & Multi-Currency Conversion to USD Base
    from filters import to_usd
    user_min_usd = to_usd(min_salary, currency) if min_salary and float(min_salary) > 0 else None
    user_max_usd = to_usd(max_salary, currency) if max_salary and float(max_salary) > 0 else None

    if not include_unmentioned_salary:
        clauses.append("(salary_min_usd IS NOT NULL OR salary_min IS NOT NULL)")
        if user_min_usd is not None:
            clauses.append("(COALESCE(salary_max_usd, salary_max, salary_min_usd, salary_min) >= ?)")
            params.append(user_min_usd)
        if user_max_usd is not None:
            clauses.append("(COALESCE(salary_min_usd, salary_min) <= ?)")
            params.append(user_max_usd)
    else:
        if user_min_usd is not None:
            clauses.append("((salary_min_usd IS NULL AND salary_min IS NULL) OR COALESCE(salary_max_usd, salary_max, salary_min_usd, salary_min) >= ?)")
            params.append(user_min_usd)
        if user_max_usd is not None:
            clauses.append("((salary_min_usd IS NULL AND salary_min IS NULL) OR COALESCE(salary_min_usd, salary_min) <= ?)")
            params.append(user_max_usd)

    # Student & Early Career Matching
    if is_student:
        if strict_student_matching:
            clauses.append("(is_student_eligible = 1 OR job_type IN ('internship', 'intern') OR LOWER(title) LIKE '%intern%' OR LOWER(title) LIKE '%student%' OR LOWER(title) LIKE '%graduate%')")
        else:
            clauses.append("(is_student_eligible = 1 OR job_type IN ('internship', 'intern') OR experience_level = 'entry' OR COALESCE(min_exp, 0) <= 1 OR LOWER(title) LIKE '%intern%' OR LOWER(title) LIKE '%student%' OR LOWER(title) LIKE '%junior%' OR LOWER(title) LIKE '%associate%' OR LOWER(title) LIKE '%entry%' OR LOWER(title) LIKE '%graduate%')")

        if graduation_years and len(graduation_years) > 0:
            grad_clauses = []
            for yr in graduation_years:
                grad_clauses.append("(graduation_years_json LIKE ? OR description_markdown LIKE ? OR title LIKE ?)")
                params.extend([f"%{yr}%", f"%{yr}%", f"%{yr}%"])
            if strict_student_matching:
                clauses.append(f"({' OR '.join(grad_clauses)})")
            else:
                clauses.append(f"((graduation_years_json IS NULL OR graduation_years_json = '[]') OR ({' OR '.join(grad_clauses)}))")

        if degrees and len(degrees) > 0:
            deg_clauses = []
            for deg in degrees:
                d_lower = deg.lower().strip()
                if "pursuing" in d_lower:
                    deg_clauses.append("(accepts_pursuing_degree = 1 OR LOWER(description_markdown) LIKE '%pursuing%' OR LOWER(description_markdown) LIKE '%enrolled%')")
                else:
                    keyword = "bachelor" if "bachelor" in d_lower else ("master" if "master" in d_lower else ("phd" if "ph" in d_lower else ("associate" if "assoc" in d_lower else d_lower)))
                    deg_clauses.append("(degree_requirements_json LIKE ? OR LOWER(description_markdown) LIKE ?)")
                    params.extend([f"%{deg}%", f"%{keyword}%"])
            if strict_student_matching:
                clauses.append(f"({' OR '.join(deg_clauses)})")
            else:
                clauses.append(f"((degree_requirements_json IS NULL OR degree_requirements_json = '[]') OR ({' OR '.join(deg_clauses)}))")

    # Locations & Remote Eligibility (unlimited locations supported)
    if remote_only:
        clauses.append("(work_setup = 'remote' OR is_remote_eligible = 1)")
    elif locations and len(locations) > 0:
        loc_subclauses = []
        for loc in locations:
            l_term = f"%{loc.strip()}%"
            loc_subclauses.append("(city LIKE ? OR state LIKE ? OR country LIKE ? OR locations_json LIKE ?)")
            params.extend([l_term, l_term, l_term, l_term])
        if remote_eligible:
            loc_subclauses.append("(is_remote_eligible = 1 OR work_setup = 'remote')")
        clauses.append(f"({' OR '.join(loc_subclauses)})")

    # Skills Match — FTS5 for fast skill lookup across skills_json and description
    if skills and len(skills) > 0:
        fts_skill_terms = " OR ".join(f'"{s.strip()}"*' for s in skills if s.strip())
        clauses.append("id IN (SELECT id FROM jobs_fts WHERE jobs_fts MATCH ?)")
        params.append(fts_skill_terms)

    # Date Posted
    if date_posted != "all":
        hours = 24 if date_posted == "24h" else (7 * 24 if date_posted == "7d" else 30 * 24)
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        clauses.append("posted_at >= ?")
        params.append(cutoff)

    where_sql = " AND ".join(clauses)

    # Sorting
    if sort_by in ("newest", "date"):
        order_sql = "ORDER BY posted_at DESC"
    elif sort_by == "salary":
        order_sql = "ORDER BY COALESCE(salary_min_usd, salary_min, 0) DESC, posted_at DESC"
    elif sort_by == "experience":
        order_sql = "ORDER BY COALESCE(min_exp, 0) ASC, posted_at DESC"
    else:
        order_sql = "ORDER BY posted_at DESC"

    with get_connection() as conn:
        count_cursor = conn.execute(f"SELECT COUNT(*) as cnt FROM jobs WHERE {where_sql}", params)
        total_matching = count_cursor.fetchone()["cnt"]

        # Fetch candidate rows (if ranking by resume or skills, re-rank in memory)
        if match_resume and resume_skills:
            paged_sql = f"SELECT * FROM jobs WHERE {where_sql} {order_sql} LIMIT 200"
            rows = conn.execute(paged_sql, params).fetchall()
            all_dicts = [row_to_dict(r, resume_skills=resume_skills) for r in rows]
            all_dicts.sort(key=lambda j: (j["resumeMatchScore"], j["postedAt"]), reverse=True)
            jobs = all_dicts[offset: offset + limit]
        elif sort_by == "relevant" and (skills or resume_skills):
            paged_sql = f"SELECT * FROM jobs WHERE {where_sql} {order_sql} LIMIT 200"
            rows = conn.execute(paged_sql, params).fetchall()
            all_dicts = [row_to_dict(r, resume_skills=resume_skills) for r in rows]
            from filters import sort_jobs
            combined_skills = (skills or []) + (resume_skills or [])
            all_dicts = sort_jobs(all_dicts, sort_by="relevant", user_skills=combined_skills)
            jobs = all_dicts[offset: offset + limit]
        else:
            paged_sql = f"SELECT * FROM jobs WHERE {where_sql} {order_sql} LIMIT ? OFFSET ?"
            rows = conn.execute(paged_sql, params + [limit, offset]).fetchall()
            jobs = [row_to_dict(r, resume_skills=resume_skills) for r in rows]

    return jobs, total_matching


def get_similar_jobs_fts(job_id: str, limit: int = 5) -> list[dict[str, Any]]:
    """Find similar jobs using FTS5 BM25 ranking on skills + title overlap."""
    source = get_job_by_id(job_id)
    if not source:
        return []

    raw_skills = source.get("skills") or []
    if isinstance(raw_skills, str):
        try:
            raw_skills = json.loads(raw_skills)
        except Exception:
            raw_skills = []

    STOP = {"the", "and", "for", "of", "at", "in", "a", "an", "or", "to", "is", "be", "with"}
    title_words = [w for w in (source.get("title") or "").split() if len(w) > 2 and w.lower() not in STOP][:5]

    all_terms = title_words + (raw_skills[:8] if isinstance(raw_skills, list) else [])
    if not all_terms:
        return []

    fts_query = " OR ".join(f'"{term.strip()}"*' for term in all_terms if term.strip())
    if not fts_query:
        return []

    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        try:
            rows = conn.execute("""
                SELECT j.*
                FROM jobs j
                JOIN jobs_fts ON jobs_fts.id = j.id
                WHERE jobs_fts MATCH ?
                  AND j.id != ?
                  AND j.is_dead = 0
                  AND j.expires_at > ?
                ORDER BY bm25(jobs_fts)
                LIMIT ?
            """, (fts_query, job_id, now_iso, limit)).fetchall()
            return [row_to_dict(r) for r in rows]
        except Exception as exc:
            log.warning("FTS similar jobs error: %s", exc)
            return []


def get_available_companies() -> list[dict[str, Any]]:
    """Return distinct active companies with their live listing count."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        cursor = conn.execute("""
            SELECT 
                CASE 
                    WHEN company_name LIKE '%Amazon%' OR company_name LIKE 'ADCI%' OR company_name LIKE 'ADSIPL%' OR company_name LIKE 'ASSPL%' OR company_name LIKE 'AWS%' OR company_name IN ('Annapurna Labs Ltd.', 'PillPack, LLC', 'Prime Now LLC', 'Prime Now LLC - E78') THEN 'Amazon'
                    WHEN company_name LIKE 'Google%' THEN 'Google'
                    WHEN company_name LIKE 'Microsoft%' THEN 'Microsoft'
                    WHEN company_name LIKE 'Meta%' THEN 'Meta'
                    WHEN company_name LIKE 'Netflix%' THEN 'Netflix'
                    WHEN company_name LIKE 'Uber%' THEN 'Uber'
                    WHEN company_name LIKE 'Rubrik%' THEN 'Rubrik'
                    ELSE company_name
                END AS canonical_name,
                COUNT(*) as job_count
            FROM jobs
            WHERE is_dead = 0 AND expires_at > ?
            GROUP BY canonical_name
            ORDER BY job_count DESC, canonical_name ASC
        """, (now_iso,))
        return [{"name": r["canonical_name"], "count": r["job_count"]} for r in cursor.fetchall()]


def get_company_compensation_summary(company_name: str) -> dict[str, Any] | None:
    """Return active opening count and disclosed USD salary bounds for a company."""
    if not company_name or not isinstance(company_name, str):
        return None
    clean_name = re.sub(r"[%_\\]", "", company_name).strip()
    if not clean_name:
        return None

    now_iso = datetime.now(timezone.utc).isoformat()
    like_pattern = f"%{clean_name.lower()}%"

    with get_connection() as conn:
        if clean_name.lower() == "amazon":
            row = conn.execute(
                """
                SELECT
                    company_name,
                    COUNT(*) AS total_active,
                    SUM(CASE WHEN salary_is_disclosed = 1 OR salary_min_usd IS NOT NULL OR salary_max_usd IS NOT NULL THEN 1 ELSE 0 END) AS disclosed_count,
                    MIN(CASE WHEN salary_min_usd > 0 THEN salary_min_usd WHEN salary_currency = 'USD' AND salary_min > 0 THEN salary_min ELSE NULL END) AS min_usd,
                    MAX(CASE WHEN salary_max_usd > 0 THEN salary_max_usd WHEN salary_min_usd > 0 THEN salary_min_usd WHEN salary_currency = 'USD' AND salary_max > 0 THEN salary_max ELSE NULL END) AS max_usd
                FROM jobs
                WHERE is_dead = 0
                  AND expires_at > ?
                  AND (
                      LOWER(company_name) LIKE ?
                      OR company_name LIKE 'ADCI%'
                      OR company_name LIKE 'ADSIPL%'
                      OR company_name LIKE 'ASSPL%'
                      OR company_name LIKE 'AWS%'
                      OR company_name IN ('Annapurna Labs Ltd.', 'PillPack, LLC', 'Prime Now LLC', 'Prime Now LLC - E78')
                  )
                """,
                (now_iso, like_pattern),
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT
                    company_name,
                    COUNT(*) AS total_active,
                    SUM(CASE WHEN salary_is_disclosed = 1 OR salary_min_usd IS NOT NULL OR salary_max_usd IS NOT NULL THEN 1 ELSE 0 END) AS disclosed_count,
                    MIN(CASE WHEN salary_min_usd > 0 THEN salary_min_usd WHEN salary_currency = 'USD' AND salary_min > 0 THEN salary_min ELSE NULL END) AS min_usd,
                    MAX(CASE WHEN salary_max_usd > 0 THEN salary_max_usd WHEN salary_min_usd > 0 THEN salary_min_usd WHEN salary_currency = 'USD' AND salary_max > 0 THEN salary_max ELSE NULL END) AS max_usd
                FROM jobs
                WHERE is_dead = 0
                  AND expires_at > ?
                  AND LOWER(company_name) LIKE ?
                """,
                (now_iso, like_pattern),
            ).fetchone()

    if not row or not row["total_active"]:
        return None

    canonical_name, _ = resolve_company_info(row["company_name"] or clean_name)
    min_usd = row["min_usd"]
    max_usd = row["max_usd"]

    return {
        "companyName": canonical_name,
        "activeCount": int(row["total_active"]),
        "disclosedCount": int(row["disclosed_count"] or 0),
        "minSalaryUsd": float(min_usd) if min_usd is not None else None,
        "maxSalaryUsd": float(max_usd) if max_usd is not None else None,
    }


# ── User Profile Storage (Requirement 5 & 8) ───────────────────────────────────

def get_or_create_user_profile(username: str = "admin") -> dict[str, Any]:
    with get_connection() as conn:
        cursor = conn.execute("SELECT * FROM user_profiles WHERE username = ? LIMIT 1", (username,))
        row = cursor.fetchone()
        if row:
            keys = set(row.keys())
            first = row["first_name"] or "Admin"
            last = row["last_name"] or "User"
            return {
                "id": row["id"],
                "username": row["username"],
                "name": f"{first} {last}".strip(),
                "firstName": first,
                "lastName": last,
                "email": row["email"] or "admin@hireme.dev",
                "phone": row["phone"] or "+1 (555) 019-2834",
                "location": row["location"] or "San Francisco, CA",
                "citizenship": row["citizenship"] or "US Citizen",
                "workAuthorization": row["work_authorization"] or "Authorized to work for any employer",
                "currentTitle": row["current_title"] or "Senior Full Stack Engineer",
                "yearsOfExperience": row["years_of_experience"] or 6,
                "linkedinUrl": row["linkedin_url"] or "https://linkedin.com/in/hireme-admin",
                "githubUrl": row["github_url"] or "https://github.com/hireme-admin",
                "portfolioUrl": row["portfolio_url"] or "https://hireme.dev",
                "leetcodeUrl": (row["leetcode_url"] if "leetcode_url" in keys else "") or "https://leetcode.com/hireme-admin",
                "codeforcesUrl": (row["codeforces_url"] if "codeforces_url" in keys else "") or "https://codeforces.com/profile/hireme-admin",
                "bestProjects": json.loads(row["best_projects_json"] if "best_projects_json" in keys and row["best_projects_json"] else '[{"title": "High-Throughput Job Ingestion Engine", "skills": ["Python", "FastAPI", "SQLite", "curl_cffi"], "link": "https://github.com/hireme-admin/ingestion", "description": "Low-latency distributed crawler parsing multi-company job postings with 5-day caching and sub-millisecond querying."}]'),
                "visaSponsorship": (row["visa_sponsorship"] if "visa_sponsorship" in keys else "") or "No",
                "militaryVeteranStatus": (row["military_veteran_status"] if "military_veteran_status" in keys else "") or "I am not a veteran",
                "governmentEmployee": (row["government_employee"] if "government_employee" in keys else "") or "No",
                "gender": (row["gender"] if "gender" in keys else "") or "Prefer not to say",
                "raceEthnicity": (row["race_ethnicity"] if "race_ethnicity" in keys else "") or "Prefer not to say",
                "disabilityStatus": (row["disability_status"] if "disability_status" in keys else "") or "Prefer not to say",
                "isStudent": bool(row["is_student"]) if "is_student" in keys and row["is_student"] is not None else False,
                "is_student": bool(row["is_student"]) if "is_student" in keys and row["is_student"] is not None else False,
                "pursuingDegree": bool(row["pursuing_degree"]) if "pursuing_degree" in keys and row["pursuing_degree"] is not None else False,
                "pursuing_degree": bool(row["pursuing_degree"]) if "pursuing_degree" in keys and row["pursuing_degree"] is not None else False,
                "degreeLevel": (row["degree_level"] if "degree_level" in keys and row["degree_level"] else ""),
                "degree_level": (row["degree_level"] if "degree_level" in keys and row["degree_level"] else ""),
                "graduationYear": row["graduation_year"] if "graduation_year" in keys else None,
                "graduation_year": row["graduation_year"] if "graduation_year" in keys else None,
                "resumeFileName": row["resume_file_name"] or "Alex_Rivera_Resume.pdf",
                "resumeText": row["resume_text"] or "",
                "resumeSkills": json.loads(row["resume_skills_json"] or '["Python", "Go", "TypeScript", "React", "AWS", "Distributed Systems", "Kubernetes", "PostgreSQL", "Docker", "Next.js"]'),
                "preferences": json.loads(row["preferences_json"] or "{}"),
                "updatedAt": row["updated_at"],
            }

        # Create default profile
        now_iso = datetime.now(timezone.utc).isoformat()
        default_skills = ["Python", "Go", "TypeScript", "React", "AWS", "Distributed Systems", "Kubernetes", "PostgreSQL", "Docker", "Next.js"]
        default_projects = [
            {
                "title": "High-Throughput Job Ingestion Engine",
                "skills": ["Python", "FastAPI", "SQLite", "curl_cffi"],
                "link": "https://github.com/hireme-admin/ingestion",
                "description": "Low-latency distributed crawler parsing multi-company job postings with 5-day caching and sub-millisecond querying."
            }
        ]
        conn.execute("""
            INSERT INTO user_profiles (
                id, username, first_name, last_name, email, phone, location,
                citizenship, work_authorization, current_title, years_of_experience,
                linkedin_url, github_url, portfolio_url, leetcode_url, codeforces_url,
                best_projects_json, visa_sponsorship, military_veteran_status,
                government_employee, gender, race_ethnicity, disability_status,
                is_student, pursuing_degree, degree_level, graduation_year,
                resume_file_name, resume_text, resume_skills_json, preferences_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            f"usr_{username}", username, "Admin", "User", f"{username}@hireme.dev", "+1 (555) 019-2834", "San Francisco, CA",
            "US Citizen", "Authorized to work for any employer", "Senior Full Stack Engineer", 6,
            "https://linkedin.com/in/hireme-admin", "https://github.com/hireme-admin", "https://hireme.dev",
            "https://leetcode.com/hireme-admin", "https://codeforces.com/profile/hireme-admin",
            json.dumps(default_projects), "No", "I am not a veteran", "No", "Prefer not to say", "Prefer not to say", "Prefer not to say",
            0, 0, "", None,
            "Alex_Rivera_Resume.pdf", "", json.dumps(default_skills), "{}", now_iso
        ))
        conn.commit()
        return get_or_create_user_profile(username)


def update_user_profile(username: str, data: dict[str, Any]) -> dict[str, Any]:
    now_iso = datetime.now(timezone.utc).isoformat()
    is_student_val = None
    if "isStudent" in data:
        is_student_val = 1 if data["isStudent"] else 0
    elif "is_student" in data:
        is_student_val = 1 if data["is_student"] else 0

    pursuing_degree_val = None
    if "pursuingDegree" in data:
        pursuing_degree_val = 1 if data["pursuingDegree"] else 0
    elif "pursuing_degree" in data:
        pursuing_degree_val = 1 if data["pursuing_degree"] else 0

    degree_level_val = data.get("degreeLevel") if "degreeLevel" in data else data.get("degree_level")
    graduation_year_val = data.get("graduationYear") if "graduationYear" in data else data.get("graduation_year")

    with get_connection() as conn:
        conn.execute("""
            UPDATE user_profiles SET
                first_name = COALESCE(?, first_name),
                last_name = COALESCE(?, last_name),
                email = COALESCE(?, email),
                phone = COALESCE(?, phone),
                location = COALESCE(?, location),
                citizenship = COALESCE(?, citizenship),
                work_authorization = COALESCE(?, work_authorization),
                current_title = COALESCE(?, current_title),
                years_of_experience = COALESCE(?, years_of_experience),
                linkedin_url = COALESCE(?, linkedin_url),
                github_url = COALESCE(?, github_url),
                portfolio_url = COALESCE(?, portfolio_url),
                leetcode_url = COALESCE(?, leetcode_url),
                codeforces_url = COALESCE(?, codeforces_url),
                best_projects_json = COALESCE(?, best_projects_json),
                visa_sponsorship = COALESCE(?, visa_sponsorship),
                military_veteran_status = COALESCE(?, military_veteran_status),
                government_employee = COALESCE(?, government_employee),
                gender = COALESCE(?, gender),
                race_ethnicity = COALESCE(?, race_ethnicity),
                disability_status = COALESCE(?, disability_status),
                is_student = COALESCE(?, is_student),
                pursuing_degree = COALESCE(?, pursuing_degree),
                degree_level = COALESCE(?, degree_level),
                graduation_year = COALESCE(?, graduation_year),
                resume_file_name = COALESCE(?, resume_file_name),
                resume_text = COALESCE(?, resume_text),
                resume_skills_json = COALESCE(?, resume_skills_json),
                preferences_json = COALESCE(?, preferences_json),
                updated_at = ?
            WHERE username = ?
        """, (
            data.get("firstName") or data.get("first_name"),
            data.get("lastName") or data.get("last_name"),
            data.get("email"),
            data.get("phone"),
            data.get("location"),
            data.get("citizenship"),
            data.get("workAuthorization") or data.get("work_authorization"),
            data.get("currentTitle") or data.get("current_title"),
            data.get("yearsOfExperience") or data.get("years_of_experience"),
            data.get("linkedinUrl") or data.get("linkedin_url"),
            data.get("githubUrl") or data.get("github_url"),
            data.get("portfolioUrl") or data.get("portfolio_url"),
            data.get("leetcodeUrl") or data.get("leetcode_url"),
            data.get("codeforcesUrl") or data.get("codeforces_url"),
            json.dumps(data["bestProjects"]) if "bestProjects" in data else (json.dumps(data["best_projects"]) if "best_projects" in data else None),
            data.get("visaSponsorship") or data.get("visa_sponsorship"),
            data.get("militaryVeteranStatus") or data.get("military_veteran_status"),
            data.get("governmentEmployee") or data.get("government_employee"),
            data.get("gender"),
            data.get("raceEthnicity") or data.get("race_ethnicity"),
            data.get("disabilityStatus") or data.get("disability_status"),
            is_student_val,
            pursuing_degree_val,
            degree_level_val,
            graduation_year_val,
            data.get("resumeFileName") or data.get("resume_file_name"),
            data.get("resumeText") or data.get("resume_text"),
            json.dumps(data["resumeSkills"]) if "resumeSkills" in data else (json.dumps(data["resume_skills"]) if "resume_skills" in data else None),
            json.dumps(data["preferences"]) if "preferences" in data else None,
            now_iso,
            username,
        ))
        conn.commit()
    return get_or_create_user_profile(username)


def cleanup_expired_jobs() -> int:
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM jobs WHERE expires_at <= ?", (now_iso,))
        deleted = cursor.rowcount
        conn.commit()
    if deleted > 0:
        log.info("Cleaned up %d expired jobs from database.", deleted)
    return deleted


def report_job_dead_in_db(job_id: str) -> int:
    with get_connection() as conn:
        conn.execute("UPDATE jobs SET report_count = report_count + 1 WHERE id = ?", (job_id,))
        conn.execute("UPDATE jobs SET is_dead = 1 WHERE id = ? AND report_count >= 3", (job_id,))
        conn.commit()
        cursor = conn.execute("SELECT report_count FROM jobs WHERE id = ?", (job_id,))
        row = cursor.fetchone()
        return row["report_count"] if row else 1


def mark_job_dead(job_id: str, reason: str = "auto_verifier") -> bool:
    """Explicitly mark a job as dead (e.g. from background verifier)."""
    with get_connection() as conn:
        cursor = conn.execute("UPDATE jobs SET is_dead = 1, updated_at = ? WHERE id = ?", (datetime.now(timezone.utc).isoformat(), job_id))
        conn.commit()
        return cursor.rowcount > 0


def get_active_jobs_for_verification(limit: int = 15) -> list[dict[str, Any]]:
    """Fetch active jobs ordered by updated_at ASC to verify with the background crawler."""
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        cursor = conn.execute(
            """
            SELECT id, title, company_name, apply_url, updated_at
            FROM jobs
            WHERE is_dead = 0 AND expires_at > ?
            ORDER BY updated_at ASC
            LIMIT ?
            """,
            (now_iso, limit)
        )
        return [dict(r) for r in cursor.fetchall()]


def get_db_stats() -> dict[str, Any]:
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) as c FROM jobs").fetchone()["c"]
        active = conn.execute("SELECT COUNT(*) as c FROM jobs WHERE is_dead = 0").fetchone()["c"]
        companies = conn.execute("SELECT COUNT(DISTINCT company_name) as c FROM jobs").fetchone()["c"]
    return {
        "totalJobsIndexed": total,
        "activeJobs": active,
        "uniqueCompanies": companies,
        "databaseEngine": "SQLite (WAL Mode + 64MB Cache)",
        "ttlDays": 5,
    }


def extract_skills_from_text(text: str) -> list[str]:
    """Extract standard technical skills from resume text using regex."""
    if not text:
        return []

    skill_patterns = [
        ("Python", r"\bpython\b"),
        ("JavaScript", r"\bjavascript\b"),
        ("TypeScript", r"\btypescript\b"),
        ("React", r"\breact(?:\.js)?\b"),
        ("Next.js", r"\bnext(?:\.js)?\b"),
        ("Node.js", r"\bnode(?:\.js)?\b"),
        ("Java", r"\bjava\b"),
        ("C++", r"(?:^|[^a-zA-Z0-9#+])c\+\+(?:[^a-zA-Z0-9#+]|$)"),
        ("C#", r"(?:^|[^a-zA-Z0-9#+])c#(?:[^a-zA-Z0-9#+]|$)"),
        ("Go", r"\b(?:golang|go)\b"),
        ("Rust", r"\brust\b"),
        ("AWS", r"\b(?:aws|amazon web services)\b"),
        ("GCP", r"\b(?:gcp|google cloud)\b"),
        ("Azure", r"\bazure\b"),
        ("Docker", r"\bdocker\b"),
        ("Kubernetes", r"\b(?:kubernetes|k8s)\b"),
        ("Terraform", r"\bterraform\b"),
        ("PostgreSQL", r"\b(?:postgres|postgresql)\b"),
        ("MySQL", r"\bmysql\b"),
        ("MongoDB", r"\bmongodb\b"),
        ("Redis", r"\bredis\b"),
        ("GraphQL", r"\bgraphql\b"),
        ("REST", r"\brest(?:ful)?\b"),
        ("SQL", r"\bsql\b"),
        ("Git", r"\bgit\b"),
        ("Linux", r"\blinux\b"),
        ("CI/CD", r"\bci\/cd\b"),
        ("Distributed Systems", r"\bdistributed systems\b"),
        ("Microservices", r"\bmicroservices\b"),
        ("Machine Learning", r"\b(?:machine learning|ml)\b"),
        ("Deep Learning", r"\bdeep learning\b"),
        ("PyTorch", r"\bpytorch\b"),
        ("TensorFlow", r"\btensorflow\b"),
    ]

    found: list[str] = []
    text_lower = text.lower()
    for name, pattern in skill_patterns:
        if re.search(pattern, text_lower, re.IGNORECASE):
            found.append(name)

    return found


def record_job_application(username: str, data: dict[str, Any]) -> dict[str, Any]:
    """Record or update a user job application."""
    now_iso = datetime.now(timezone.utc).isoformat()
    app_id = f"app_{username}_{data.get('jobId', '')}"
    status = data.get("status", "applied")
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO job_applications (
                id, username, job_id, job_title, company_name, company_logo_url, apply_url, status, applied_at, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                status = excluded.status,
                applied_at = excluded.applied_at,
                notes = excluded.notes;
        """, (
            app_id,
            username,
            data.get("jobId", ""),
            data.get("jobTitle", "Untitled Role"),
            data.get("companyName", "Unknown"),
            data.get("companyLogoUrl", ""),
            data.get("applyUrl", ""),
            status,
            now_iso,
            data.get("notes", ""),
        ))
        conn.commit()
        row = conn.execute("SELECT * FROM job_applications WHERE id = ?", (app_id,)).fetchone()
        return dict(row) if row else {}


def get_user_job_applications(username: str) -> list[dict[str, Any]]:
    """Retrieve all job applications submitted by the user."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM job_applications WHERE username = ? ORDER BY applied_at DESC",
            (username,)
        ).fetchall()
        return [dict(r) for r in rows]


def delete_job_application(username: str, app_id: str) -> bool:
    """Delete a job application from history."""
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM job_applications WHERE id = ? AND username = ?",
            (app_id, username)
        )
        conn.commit()
        return cursor.rowcount > 0


# ── Phase 9: Users & Multi-User Identity ──────────────────────────────────────

def create_user(
    username: str,
    password_hash: str,
    email: str = "",
    name: str = "",
    role: str = "user",
    onboarding_completed: bool = False,
) -> dict[str, Any]:
    """Create a new user account with hashed password."""
    user_id = f"usr_{re.sub(r'[^a-zA-Z0-9]', '', username.lower())}_{datetime.now(timezone.utc).strftime('%s')}"
    now_iso = datetime.now(timezone.utc).isoformat()
    cleaned_username = username.strip().lower()
    cleaned_email = email.strip() or f"{cleaned_username}@hireme.dev"
    cleaned_name = name.strip() or cleaned_username.capitalize()

    with get_connection() as conn:
        conn.execute("""
            INSERT INTO users (id, username, email, name, password_hash, role, onboarding_completed, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            user_id,
            cleaned_username,
            cleaned_email,
            cleaned_name,
            password_hash,
            role,
            1 if onboarding_completed else 0,
            now_iso,
        ))
        conn.commit()

        # Also initialize user profile record
        get_or_create_user_profile(cleaned_username)

        row = conn.execute("SELECT id, username, email, name, role, onboarding_completed FROM users WHERE id = ?", (user_id,)).fetchone()
        return {
            "id": row["id"],
            "username": row["username"],
            "email": row["email"],
            "name": row["name"],
            "role": row["role"],
            "onboardingCompleted": bool(row["onboarding_completed"]),
        }


def get_user_by_username(username: str) -> dict[str, Any] | None:
    """Lookup user by username."""
    cleaned = username.strip().lower()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE username = ?", (cleaned,)).fetchone()
        if not row:
            return None
        return {
            "id": row["id"],
            "username": row["username"],
            "email": row["email"],
            "name": row["name"],
            "role": row["role"],
            "password_hash": row["password_hash"],
            "onboardingCompleted": bool(row["onboarding_completed"]),
            "createdAt": row["created_at"],
        }


def authenticate_user(username: str, password: str) -> dict[str, Any] | None:
    """Validate username and password, returns user dict or None."""
    from auth import verify_password
    user = get_user_by_username(username)
    if not user:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    # Strip sensitive hash before returning
    user.pop("password_hash", None)
    return user


# ── Phase 9: User-Isolated Saved Jobs ────────────────────────────────────────

def save_job_for_user(username: str, job_id: str) -> bool:
    """Bookmark a job for the specified user."""
    cleaned = username.strip().lower()
    entry_id = f"saved_{cleaned}_{job_id}"
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        try:
            conn.execute("""
                INSERT INTO user_saved_jobs (id, username, job_id, created_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(username, job_id) DO NOTHING
            """, (entry_id, cleaned, job_id, now_iso))
            conn.commit()
            return True
        except Exception as exc:
            log.warning("Failed to save job %s for user %s: %s", job_id, cleaned, exc)
            return False


def remove_saved_job_for_user(username: str, job_id: str) -> bool:
    """Remove a bookmarked job for the specified user."""
    cleaned = username.strip().lower()
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM user_saved_jobs WHERE username = ? AND job_id = ?",
            (cleaned, job_id)
        )
        conn.commit()
        return cursor.rowcount > 0


def get_saved_job_ids_for_user(username: str) -> list[str]:
    """Get all saved job IDs for a user."""
    cleaned = username.strip().lower()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT job_id FROM user_saved_jobs WHERE username = ? ORDER BY created_at DESC",
            (cleaned,)
        ).fetchall()
        return [r["job_id"] for r in rows]


def get_saved_jobs_for_user(username: str) -> list[dict[str, Any]]:
    """Retrieve full job objects bookmarked by the user."""
    job_ids = get_saved_job_ids_for_user(username)
    if not job_ids:
        return []
    jobs = []
    for jid in job_ids:
        job = get_job_by_id(jid)
        if job:
            jobs.append(job)
    return jobs


# ── Phase 9: Notification Webhooks ───────────────────────────────────────────

def create_webhook(name: str, platform: str, url: str, min_score: int = 85) -> dict[str, Any]:
    """Create a new notification webhook target."""
    webhook_id = f"wh_{int(datetime.now(timezone.utc).timestamp() * 1000)}"
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO notification_webhooks (id, name, platform, url, min_score, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, 1, ?)
        """, (webhook_id, name.strip(), platform.strip().lower(), url.strip(), min_score, now_iso))
        conn.commit()
        row = conn.execute("SELECT * FROM notification_webhooks WHERE id = ?", (webhook_id,)).fetchone()
        return dict(row) if row else {}


def list_webhooks() -> list[dict[str, Any]]:
    """List all registered notification webhooks."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM notification_webhooks ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]


def delete_webhook(webhook_id: str) -> bool:
    """Delete a notification webhook by ID."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM notification_webhooks WHERE id = ?", (webhook_id,))
        conn.commit()
        return cursor.rowcount > 0


def get_active_webhooks() -> list[dict[str, Any]]:
    """Retrieve all active notification webhooks."""
    with get_connection() as conn:
        rows = conn.execute("SELECT * FROM notification_webhooks WHERE is_active = 1").fetchall()
        return [dict(r) for r in rows]

