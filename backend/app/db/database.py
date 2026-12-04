"""
HireMe SQLite Database Engine
=============================
Provides persistent storage with 5-day TTL, deduplication, indexed search,
resume skill-matching, company filtering, and full user profile storage.
"""
from __future__ import annotations

import importlib
import json
import logging
import os
import re
import sqlite3
import sys
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.config import DB_PATH, DEFAULT_DB_PATH, LEGACY_REPO_DB_PATH, LOGOS_MEDIA_DIR
from app.models.job import NormalizedJob
from app.services.skill_extractor import extract_skills_from_text

log = logging.getLogger(__name__)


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
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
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


_LEGACY_BACKFILL_TABLES: tuple[str, ...] = (
    "users",
    "user_profiles",
    "user_resumes",
    "user_saved_jobs",
    "job_applications",
    "application_status_events",
    "notification_webhooks",
    "user_saved_searches",
    "user_company_watches",
    "user_alert_destinations",
    "career_profiles",
    "resume_versions",
    "interview_sessions",
    "interview_plans",
    "interview_questions",
    "interview_source_evidence",
    "interview_turns",
    "interview_answer_segments",
    "interview_code_runs",
    "interview_evaluations",
    "interview_reports",
    "interview_consents",
    "interview_audio_assets",
    "interview_human_reviews",
    "interview_analytics_preferences",
)


def _get_table_names(conn: sqlite3.Connection) -> set[str]:
    """Return the set of table names present in the SQLite connection."""
    return {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }


def _get_common_columns(
    src_conn: sqlite3.Connection,
    dst_conn: sqlite3.Connection,
    table: str,
) -> list[str]:
    """Return ordered column names shared by source and destination schemas."""
    src_cols = [row[1] for row in src_conn.execute(f'PRAGMA table_info("{table}")').fetchall()]
    dst_cols = {row[1] for row in dst_conn.execute(f'PRAGMA table_info("{table}")').fetchall()}
    return [col for col in src_cols if col in dst_cols]


def _count_users_in_db(db_path: Path) -> int:
    """Return the number of rows in `users` for `db_path`, or 0 if missing."""
    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(str(db_path), timeout=25.0)
        has_users = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
        ).fetchone()
        if not has_users:
            return 0
        return int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
    finally:
        if conn is not None:
            conn.close()


def _backfill_legacy_user_data(dst_path: Path, legacy_path: Path) -> dict[str, int]:
    """Backfill user, resume, alert, career, and interview rows from legacy DB into dst_path.

    Uses INSERT OR IGNORE across common columns in a single transaction so newer jobs
    and existing rows in `dst_path` are preserved untouched.
    """
    src_conn: sqlite3.Connection | None = None
    dst_conn: sqlite3.Connection | None = None
    counts: dict[str, int] = {}
    try:
        src_conn = sqlite3.connect(str(legacy_path), timeout=25.0)
        dst_conn = sqlite3.connect(str(dst_path), timeout=25.0, isolation_level=None)
        dst_conn.execute("PRAGMA journal_mode=WAL;")
        dst_conn.execute("PRAGMA foreign_keys=ON;")

        src_tables = _get_table_names(src_conn)
        dst_tables = _get_table_names(dst_conn)

        referenced_job_ids: set[str] = set()
        for ref_table, ref_col in (
            ("user_saved_jobs", "job_id"),
            ("job_applications", "job_id"),
            ("resume_versions", "job_id"),
            ("interview_sessions", "job_id"),
        ):
            if ref_table not in src_tables:
                continue
            ref_cols = {
                row[1]
                for row in src_conn.execute(f'PRAGMA table_info("{ref_table}")').fetchall()
            }
            if ref_col not in ref_cols:
                continue
            rows = src_conn.execute(
                f'SELECT DISTINCT "{ref_col}" FROM "{ref_table}" '
                f'WHERE "{ref_col}" IS NOT NULL AND TRIM("{ref_col}") != \'\''
            ).fetchall()
            referenced_job_ids.update(str(row[0]) for row in rows if row[0])

        dst_conn.execute("BEGIN IMMEDIATE;")
        try:
            if referenced_job_ids and "jobs" in src_tables and "jobs" in dst_tables:
                common_job_cols = _get_common_columns(src_conn, dst_conn, "jobs")
                if common_job_cols and "id" in common_job_cols:
                    col_sql = ", ".join(f'"{c}"' for c in common_job_cols)
                    val_sql = ", ".join("?" for _ in common_job_cols)
                    job_ids = sorted(referenced_job_ids)
                    inserted_jobs = 0
                    for idx in range(0, len(job_ids), 500):
                        chunk = job_ids[idx : idx + 500]
                        in_sql = ", ".join("?" for _ in chunk)
                        job_rows = src_conn.execute(
                            f'SELECT {col_sql} FROM "jobs" WHERE "id" IN ({in_sql})',
                            chunk,
                        ).fetchall()
                        if job_rows:
                            cur = dst_conn.executemany(
                                f'INSERT OR IGNORE INTO "jobs" ({col_sql}) VALUES ({val_sql})',
                                [tuple(row) for row in job_rows],
                            )
                            if cur.rowcount and cur.rowcount > 0:
                                inserted_jobs += cur.rowcount
                    counts["jobs"] = inserted_jobs

            for table in _LEGACY_BACKFILL_TABLES:
                if table not in src_tables or table not in dst_tables:
                    continue
                common_cols = _get_common_columns(src_conn, dst_conn, table)
                if not common_cols:
                    continue
                col_sql = ", ".join(f'"{c}"' for c in common_cols)
                val_sql = ", ".join("?" for _ in common_cols)
                rows = src_conn.execute(f'SELECT {col_sql} FROM "{table}"').fetchall()
                if not rows:
                    counts[table] = 0
                    continue
                cur = dst_conn.executemany(
                    f'INSERT OR IGNORE INTO "{table}" ({col_sql}) VALUES ({val_sql})',
                    [tuple(row) for row in rows],
                )
                counts[table] = cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0

            dst_conn.execute("COMMIT;")
        except Exception:
            try:
                if dst_conn.in_transaction:
                    dst_conn.execute("ROLLBACK;")
            except Exception:
                pass
            raise

        log.info(
            "Backfilled legacy user data from %s to %s (users=%d, interview_sessions=%d, user_resumes=%d, referenced_jobs=%d)",
            legacy_path,
            dst_path,
            counts.get("users", 0),
            counts.get("interview_sessions", 0),
            counts.get("user_resumes", 0),
            counts.get("jobs", 0),
        )
        return counts
    finally:
        if dst_conn is not None:
            dst_conn.close()
        if src_conn is not None:
            src_conn.close()


def _migrate_legacy_db_if_needed(backfill: bool = True) -> None:
    """Safely migrate legacy in-repo DB to DEFAULT_DB_PATH or backfill empty user data."""
    if os.getenv("HIREME_DB_PATH"):
        return
    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        return
    if DB_PATH != DEFAULT_DB_PATH:
        return
    if not LEGACY_REPO_DB_PATH.exists():
        return

    if not DB_PATH.exists():
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = DB_PATH.with_name(f"{DB_PATH.name}.tmp")
        tmp_path.unlink(missing_ok=True)

        src: sqlite3.Connection | None = None
        dst: sqlite3.Connection | None = None
        try:
            src = sqlite3.connect(str(LEGACY_REPO_DB_PATH), timeout=25.0)
            dst = sqlite3.connect(str(tmp_path), timeout=25.0)
            src.backup(dst)
        except Exception:
            if dst is not None:
                dst.close()
                dst = None
            if src is not None:
                src.close()
                src = None
            tmp_path.unlink(missing_ok=True)
            raise
        finally:
            if dst is not None:
                dst.close()
            if src is not None:
                src.close()

        tmp_path.replace(DB_PATH)
        log.info("Migrated legacy database from %s to %s", LEGACY_REPO_DB_PATH, DB_PATH)
        return

    if not backfill:
        return

    if _count_users_in_db(DB_PATH) == 0 and _count_users_in_db(LEGACY_REPO_DB_PATH) > 0:
        _backfill_legacy_user_data(DB_PATH, LEGACY_REPO_DB_PATH)


def init_db() -> None:
    _migrate_legacy_db_if_needed(backfill=False)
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
                telegram_chat_id TEXT DEFAULT '',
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
            ("telegram_chat_id", "TEXT DEFAULT ''"),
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
                notes TEXT DEFAULT '',
                description_snapshot TEXT DEFAULT ''
            );
        """)

        # Automated schema migration for job_applications
        existing_app_cols = {r["name"] for r in conn.execute("PRAGMA table_info(job_applications)").fetchall()}
        if "description_snapshot" not in existing_app_cols:
            conn.execute("ALTER TABLE job_applications ADD COLUMN description_snapshot TEXT DEFAULT '';")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS application_status_events (
                id TEXT PRIMARY KEY,
                application_id TEXT NOT NULL,
                username TEXT NOT NULL,
                previous_status TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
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

        # User resume library table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_resumes (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                name TEXT NOT NULL,
                file_name TEXT DEFAULT '',
                resume_text TEXT NOT NULL,
                resume_skills_json TEXT DEFAULT '[]',
                is_primary INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_user_resumes_user ON user_resumes(username, updated_at DESC);")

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

        # User saved searches & company watches
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_saved_searches (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                name TEXT NOT NULL,
                search_query_json TEXT NOT NULL DEFAULT '{}',
                alert_channel TEXT DEFAULT 'webhook',
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_saved_searches_user ON user_saved_searches(username, is_active);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_company_watches (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                company_name TEXT NOT NULL,
                company_domain TEXT DEFAULT '',
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE(username, company_name)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_company_watches_user ON user_company_watches(username, is_active);")

        # Notification deduplication log
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notification_sent_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                job_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                sent_at TEXT NOT NULL
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_notification_sent_dedup ON notification_sent_log(username, job_id, sent_at);")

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

        # Initialize source registry table
        try:
            from app.db.source_registry import init_source_registry_db
            init_source_registry_db(conn)
        except Exception as reg_err:
            log.warning("Source registry auto-init skipped: %s", reg_err)

    # Ensure secondary domain tables exist before legacy user backfill runs
    for _init_mod, _init_fn in (
        ("app.services.applications", "init_application_tables"),
        ("app.db.saved_searches_repo", "init_saved_searches_db"),
        ("app.services.career", "init_career_tables"),
        ("app.services.resume_preparation", "init_resume_version_tables"),
        ("app.db.interview_db", "init_interview_tables"),
        ("app.ai.interview.calibration", "init_calibration_tables"),
    ):
        try:
            mod = importlib.import_module(_init_mod)
            getattr(mod, _init_fn)()
        except Exception as init_err:
            log.warning("Domain table auto-init skipped for %s.%s: %s", _init_mod, _init_fn, init_err)

    _migrate_legacy_db_if_needed(backfill=True)

    with get_connection() as conn:
        # Disable only the known legacy seeded credential. Explicitly bootstrapped
        # administrators have different IDs and are preserved.
        seeded = conn.execute("SELECT id, password_hash FROM users WHERE id = 'usr_sudo_admin'").fetchone()
        if seeded:
            from app.core.auth import hash_password, verify_password
            if verify_password("admin", seeded["password_hash"]):
                conn.execute(
                    "UPDATE users SET role = 'user', password_hash = ? WHERE id = 'usr_sudo_admin'",
                    (hash_password(uuid.uuid4().hex + uuid.uuid4().hex),),
                )
                conn.commit()

    log.info("SQLite database initialized at %s with WAL mode, mmap & 64MB cache", DB_PATH)


_LOGOS_DIR = LOGOS_MEDIA_DIR
_LOGO_MANIFEST_PATH = _LOGOS_DIR / "manifest.json"
_LOGO_EXTENSIONS = (".png", ".svg", ".jpg", ".jpeg", ".webp", ".ico")
_logo_manifest_cache: dict[str, Any] = {"mtime": None, "entries": {}}
_logo_manifest_lock = threading.Lock()


def _normalize_manifest_entry(raw_val: Any) -> tuple[str, str] | None:
    """Return (canonical_name, logo_path) from a manifest entry if valid."""
    canonical_name = ""
    raw_path = ""
    if isinstance(raw_val, str):
        raw_path = raw_val.strip()
    elif isinstance(raw_val, dict):
        canonical_name = str(
            raw_val.get("canonicalName")
            or raw_val.get("companyName")
            or raw_val.get("name")
            or ""
        ).strip()
        raw_path = str(
            raw_val.get("logoUrl")
            or raw_val.get("logo_url")
            or raw_val.get("logo")
            or raw_val.get("path")
            or raw_val.get("file")
            or raw_val.get("filename")
            or ""
        ).strip()
    if not raw_path:
        return None
    if not raw_path.startswith(("/", "http://", "https://")):
        raw_path = f"/logos/{raw_path.lstrip('/')}"
    return canonical_name, raw_path


def _get_logo_manifest() -> dict[str, tuple[str, str]]:
    """Load backend/media/logos/manifest.json cached in memory with mtime invalidation."""
    try:
        if not _LOGO_MANIFEST_PATH.is_file():
            with _logo_manifest_lock:
                _logo_manifest_cache["mtime"] = None
                _logo_manifest_cache["entries"] = {}
            return {}
        mtime = _LOGO_MANIFEST_PATH.stat().st_mtime
        with _logo_manifest_lock:
            if _logo_manifest_cache["mtime"] == mtime:
                return _logo_manifest_cache["entries"]
            raw = json.loads(_LOGO_MANIFEST_PATH.read_text(encoding="utf-8"))
            mapping = raw
            if isinstance(raw, dict):
                if isinstance(raw.get("logos"), dict):
                    mapping = raw["logos"]
                elif isinstance(raw.get("companies"), dict):
                    mapping = raw["companies"]
            entries: dict[str, tuple[str, str]] = {}
            if isinstance(mapping, dict):
                for key, val in mapping.items():
                    norm = _normalize_manifest_entry(val)
                    if not norm:
                        continue
                    key_lower = str(key).strip().lower()
                    key_slug = re.sub(r"[^a-z0-9]", "", key_lower)
                    if key_lower:
                        entries[key_lower] = norm
                    if key_slug:
                        entries[key_slug] = norm
            _logo_manifest_cache["mtime"] = mtime
            _logo_manifest_cache["entries"] = entries
            return entries
    except Exception as exc:
        log.debug("Could not read logo manifest %s: %s", _LOGO_MANIFEST_PATH, exc)
        return {}


def resolve_company_info(company_name: str, domain: str = "") -> tuple[str, str]:
    """
    Returns (canonical_name, logo_path).
    Maps company names & subsidiaries to standard brand names and logo assets.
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

    clean = re.sub(r"[^a-z0-9]", "", comp_lower)
    dom_host = dom_lower.split(":")[0].split("/")[0]
    dom_base = dom_host.removeprefix("www.").split(".")[0] if dom_host else ""
    dom_clean = re.sub(r"[^a-z0-9]", "", dom_base)

    manifest = _get_logo_manifest()
    if manifest:
        for candidate in (comp_lower.strip(), clean, dom_host, dom_clean):
            if candidate and candidate in manifest:
                m_name, m_logo = manifest[candidate]
                return m_name or company_name or "Company", m_logo

    for slug in dict.fromkeys(s for s in (clean, dom_clean) if s):
        for ext in _LOGO_EXTENSIONS:
            if (_LOGOS_DIR / f"{slug}{ext}").is_file():
                return company_name or "Company", f"/logos/{slug}{ext}"

    return company_name or "Company", f"/logos/{clean or 'company'}.png"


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
        # A shared title does not identify a requisition. Prefer stable row/source
        # identities and canonical application URLs, scoped to the employer.
        row = conn.execute("SELECT id, sources_json FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None and apply_url:
            row = conn.execute(
                "SELECT id, sources_json FROM jobs WHERE company_domain = ? AND apply_url = ? LIMIT 1",
                (company_domain, apply_url),
            ).fetchone()
        if row is None:
            for source in sources:
                source_id = source.get("sourceJobId") or source.get("source_job_id")
                platform = source.get("platform")
                if not source_id or not platform:
                    continue
                row = conn.execute(
                    """SELECT jobs.id, jobs.sources_json FROM jobs, json_each(jobs.sources_json) AS src
                    WHERE company_domain = ? AND json_extract(src.value, '$.platform') = ?
                    AND COALESCE(json_extract(src.value, '$.sourceJobId'),
                                 json_extract(src.value, '$.source_job_id')) = ? LIMIT 1""",
                    (company_domain, platform, str(source_id)),
                ).fetchone()
                if row is not None:
                    break
        is_new = row is None
        if row is not None:
            job_id = row["id"]
            previous_sources = json.loads(row["sources_json"] or "[]")
            # Replace refreshed source entries while retaining other origins.
            current_urls = {source.get("url") for source in sources}
            sources = [source for source in previous_sources if source.get("url") not in current_urls] + sources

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
                slug = excluded.slug,
                title = excluded.title,
                company_name = excluded.company_name,
                company_domain = excluded.company_domain,
                company_id = excluded.company_id,
                company_logo_url = excluded.company_logo_url,
                city = excluded.city,
                state = excluded.state,
                country = excluded.country,
                is_remote_eligible = excluded.is_remote_eligible,
                work_setup = excluded.work_setup,
                job_type = excluded.job_type,
                experience_level = excluded.experience_level,
                salary_min = excluded.salary_min,
                salary_max = excluded.salary_max,
                salary_currency = excluded.salary_currency,
                salary_interval = excluded.salary_interval,
                salary_is_estimated = excluded.salary_is_estimated,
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
                preferred_qualifications_json = excluded.preferred_qualifications_json,
                description_markdown = excluded.description_markdown,
                description_html = excluded.description_html,
                skills_json = excluded.skills_json,
                sources_json = excluded.sources_json,
                posted_at = excluded.posted_at,
                updated_at = excluded.updated_at,
                is_dead = excluded.is_dead,
                report_count = excluded.report_count,
                apply_url = excluded.apply_url,
                expires_at = excluded.expires_at,
                dedup_key = excluded.dedup_key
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
        return is_new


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

        # Fallback 1: check job_observations (snapshot_json) from backend/job_history.py
        try:
            obs_row = conn.execute(
                "SELECT * FROM job_observations WHERE job_id = ? OR source_id = ? ORDER BY last_checked_at DESC LIMIT 1",
                (job_id, job_id)
            ).fetchone()
            if obs_row:
                try:
                    snapshot = json.loads(obs_row["snapshot_json"])
                except Exception:
                    snapshot = {}

                title = snapshot.get("title") or "Untitled Role"
                desc_md = snapshot.get("description") or ""
                skills = extract_skills_from_text(desc_md)
                loc_data = snapshot.get("location") or {}
                work_setup = snapshot.get("workSetup") or "on-site"
                sal_data = snapshot.get("salary") or {}
                apply_url = snapshot.get("applyUrl") or obs_row["source_url"] or ""

                domain = ""
                if apply_url:
                    try:
                        parsed = urlparse(apply_url)
                        domain = parsed.netloc.lower().replace("www.", "")
                    except Exception:
                        domain = ""
                canonical_company, logo_url = resolve_company_info("", domain)
                if not canonical_company and domain:
                    canonical_company = domain.split(".")[0].capitalize()
                if not canonical_company:
                    canonical_company = "Company"

                is_dead = bool(snapshot.get("isDead", True))
                sal_min = sal_data.get("min")
                sal_max = sal_data.get("max")
                sal_curr = sal_data.get("currency") or "USD"
                sal_interval = sal_data.get("interval") or "yearly"
                sal_min_usd = normalize_salary_to_usd(sal_min, sal_interval, sal_curr)
                sal_max_usd = normalize_salary_to_usd(sal_max, sal_interval, sal_curr)
                salary_is_disclosed = 1 if (sal_data.get("isDisclosed") or sal_min is not None or sal_max is not None) else 0

                slug_text = re.sub(r"[^a-zA-Z0-9]+", "-", title).strip("-").lower()
                return {
                    "id": job_id,
                    "officialJobId": job_id[:8].upper(),
                    "slug": f"{slug_text}-{job_id[:8]}",
                    "title": title,
                    "company": {
                        "id": f"comp-{canonical_company.lower().replace(' ', '-')}",
                        "name": canonical_company,
                        "logoUrl": logo_url or None,
                        "websiteUrl": f"https://{domain}" if domain else "",
                        "isVerified": False,
                        "domain": domain,
                    },
                    "location": {
                        "city": loc_data.get("city"),
                        "state": loc_data.get("state"),
                        "country": loc_data.get("country") or "USA",
                        "isRemoteEligible": work_setup == "remote",
                    },
                    "locations": loc_data.get("locations") or [],
                    "workSetup": work_setup,
                    "jobType": "full-time",
                    "experienceLevel": "mid",
                    "minExp": None,
                    "maxExp": None,
                    "min_exp": None,
                    "max_exp": None,
                    "isStudentEligible": False,
                    "is_student_eligible": False,
                    "acceptsPursuingDegree": False,
                    "accepts_pursuing_degree": False,
                    "graduationYears": [],
                    "graduation_years": [],
                    "degreeRequirements": [],
                    "degree_requirements": [],
                    "organizationName": "",
                    "organization_name": "",
                    "salaryIsDisclosed": salary_is_disclosed,
                    "salary_is_disclosed": salary_is_disclosed,
                    "salaryMinUsd": sal_min_usd,
                    "salaryMaxUsd": sal_max_usd,
                    "basicQualifications": [],
                    "preferredQualifications": [],
                    "salary": {
                        "min": sal_min,
                        "max": sal_max,
                        "currency": sal_curr,
                        "interval": sal_interval,
                        "isEstimated": bool(sal_data.get("isEstimated")),
                        "isDisclosed": bool(salary_is_disclosed),
                        "minUsd": sal_min_usd,
                        "maxUsd": sal_max_usd,
                    },
                    "descriptionMarkdown": desc_md,
                    "descriptionHtml": "",
                    "skills": skills,
                    "sources": [{
                        "platform": "history_archive",
                        "url": apply_url,
                        "sourceJobId": obs_row["source_id"],
                        "scrapedAt": obs_row["last_checked_at"],
                    }],
                    "postedAt": obs_row["first_seen"],
                    "updatedAt": obs_row["last_checked_at"],
                    "isDead": is_dead,
                    "reportCount": 0,
                    "applyUrl": apply_url,
                    "resumeMatchScore": 0,
                    "resumeMatchLevel": "Standard",
                    "matchedResumeSkills": [],
                    "isArchived": True,
                }
        except Exception as exc:
            log.warning("Fallback to job_observations failed: %s", exc)

        # Fallback 2: check job_applications
        try:
            app_row = conn.execute(
                "SELECT * FROM job_applications WHERE job_id = ? LIMIT 1",
                (job_id,)
            ).fetchone()
            if app_row:
                desc_md = app_row["description_snapshot"] if "description_snapshot" in app_row.keys() else ""
                skills = extract_skills_from_text(desc_md)
                return {
                    "id": job_id,
                    "officialJobId": job_id[:8].upper(),
                    "slug": job_id,
                    "title": app_row["job_title"],
                    "company": {
                        "id": f"comp-{app_row['company_name'].lower().replace(' ', '-')}",
                        "name": app_row["company_name"],
                        "logoUrl": app_row["company_logo_url"] or None,
                        "websiteUrl": "",
                        "isVerified": False,
                        "domain": "",
                    },
                    "location": {
                        "city": None,
                        "state": None,
                        "country": "USA",
                        "isRemoteEligible": False,
                    },
                    "locations": [],
                    "workSetup": "on-site",
                    "jobType": "full-time",
                    "experienceLevel": "mid",
                    "minExp": None,
                    "maxExp": None,
                    "min_exp": None,
                    "max_exp": None,
                    "isStudentEligible": False,
                    "is_student_eligible": False,
                    "acceptsPursuingDegree": False,
                    "accepts_pursuing_degree": False,
                    "graduationYears": [],
                    "graduation_years": [],
                    "degreeRequirements": [],
                    "degree_requirements": [],
                    "organizationName": "",
                    "organization_name": "",
                    "salaryIsDisclosed": 0,
                    "salary_is_disclosed": 0,
                    "salaryMinUsd": None,
                    "salaryMaxUsd": None,
                    "basicQualifications": [],
                    "preferredQualifications": [],
                    "salary": {
                        "min": None,
                        "max": None,
                        "currency": "USD",
                        "interval": "yearly",
                        "isEstimated": False,
                        "isDisclosed": False,
                        "minUsd": None,
                        "maxUsd": None,
                    },
                    "descriptionMarkdown": desc_md,
                    "descriptionHtml": "",
                    "skills": skills,
                    "sources": [],
                    "postedAt": app_row["applied_at"],
                    "updatedAt": app_row["applied_at"],
                    "isDead": True,
                    "reportCount": 0,
                    "applyUrl": app_row["apply_url"],
                    "resumeMatchScore": 0,
                    "resumeMatchLevel": "Standard",
                    "matchedResumeSkills": [],
                    "isArchived": True,
                }
        except Exception:
            pass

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
    candidate_profile: dict[str, Any] | None = None,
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
    from app.services.filters import to_usd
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
            loc_str = loc.strip()
            loc_clean = loc_str.lower()
            l_term = f"%{loc_str}%"
            item_clauses = ["(city LIKE ? OR state LIKE ? OR country LIKE ? OR locations_json LIKE ?)"]
            params.extend([l_term, l_term, l_term, l_term])

            # Smart geographic synonym & abbreviation expansion
            if loc_clean in ("india", "ind", "in"):
                item_clauses.append("(country IN ('IN', 'IND', 'India') OR city LIKE '%bengaluru%' OR city LIKE '%bangalore%' OR city LIKE '%hyderabad%' OR city LIKE '%pune%' OR city LIKE '%mumbai%' OR city LIKE '%chennai%' OR city LIKE '%delhi%' OR state IN ('KA', 'MH', 'TN', 'TS', 'TG', 'DL', 'UP', 'HR', 'GJ', 'WB', 'KL'))")
            elif loc_clean in ("karnataka", "ka", "karnataka, india"):
                item_clauses.append("(state IN ('KA', 'Karnataka') OR city LIKE '%bengaluru%' OR city LIKE '%bangalore%')")
            elif loc_clean in ("maharashtra", "mh", "maharashtra, india"):
                item_clauses.append("(state IN ('MH', 'Maharashtra') OR city LIKE '%mumbai%' OR city LIKE '%pune%')")
            elif loc_clean in ("telangana", "ts", "tg", "telangana, india"):
                item_clauses.append("(state IN ('TS', 'TG', 'Telangana') OR city LIKE '%hyderabad%')")
            elif loc_clean in ("tamil nadu", "tn", "tamil nadu, india"):
                item_clauses.append("(state IN ('TN', 'Tamil Nadu') OR city LIKE '%chennai%' OR city LIKE '%coimbatore%')")
            elif loc_clean in ("delhi", "delhi ncr", "dl", "new delhi", "delhi, india"):
                item_clauses.append("(city LIKE '%delhi%' OR city LIKE '%noida%' OR city LIKE '%gurugram%' OR city LIKE '%gurgaon%' OR state IN ('DL', 'Delhi'))")
            elif loc_clean in ("uttar pradesh", "up", "uttar pradesh, india"):
                item_clauses.append("(state IN ('UP', 'Uttar Pradesh') OR city LIKE '%noida%' OR city LIKE '%lucknow%')")
            elif loc_clean in ("haryana", "hr", "haryana, india"):
                item_clauses.append("(state IN ('HR', 'Haryana') OR city LIKE '%gurugram%' OR city LIKE '%gurgaon%')")
            elif loc_clean in ("gujarat", "gj", "gujarat, india"):
                item_clauses.append("(state IN ('GJ', 'Gujarat') OR city LIKE '%ahmedabad%' OR city LIKE '%surat%')")
            elif loc_clean in ("kerala", "kl", "kerala, india"):
                item_clauses.append("(state IN ('KL', 'Kerala') OR city LIKE '%kochi%')")
            elif loc_clean in ("west bengal", "wb", "west bengal, india"):
                item_clauses.append("(state IN ('WB', 'West Bengal') OR city LIKE '%kolkata%')")
            elif loc_clean in ("united states", "usa", "us", "u.s.", "u.s.a."):
                item_clauses.append("(country IN ('US', 'USA', 'United States', 'United States of America') OR country LIKE '%United States%')")
            elif loc_clean in ("united kingdom", "uk", "u.k.", "great britain"):
                item_clauses.append("(country IN ('GB', 'GBR', 'UK', 'United Kingdom', 'England') OR country LIKE '%United Kingdom%')")
            elif loc_clean in ("canada", "can"):
                item_clauses.append("(country IN ('CA', 'CAN', 'Canada'))")
            elif loc_clean in ("germany", "de", "deu", "deutschland"):
                item_clauses.append("(country IN ('DE', 'DEU', 'Germany'))")

            # Handle "City, Country" or "State, Country" like "Bengaluru, India"
            if "," in loc_str:
                parts = [p.strip() for p in loc_str.split(",") if p.strip()]
                if len(parts) >= 2:
                    p0, p1 = parts[0], parts[1]
                    p1_lower = p1.lower()
                    if p1_lower in ("india", "ind", "in"):
                        item_clauses.append("((city LIKE ? OR state LIKE ? OR locations_json LIKE ?) AND (country IN ('IN', 'IND', 'India') OR state = 'KA' OR state = 'MH' OR state = 'TS' OR state = 'TN' OR country LIKE ?))")
                        params.extend([f"%{p0}%", f"%{p0}%", f"%{p0}%", f"%{p1}%"])
                    elif p1_lower in ("united states", "usa", "us"):
                        item_clauses.append("((city LIKE ? OR state LIKE ? OR locations_json LIKE ?) AND (country IN ('US', 'USA', 'United States', 'United States of America') OR country LIKE ?))")
                        params.extend([f"%{p0}%", f"%{p0}%", f"%{p0}%", f"%{p1}%"])
                    else:
                        item_clauses.append("((city LIKE ? OR state LIKE ? OR locations_json LIKE ?) AND (country LIKE ? OR state LIKE ? OR locations_json LIKE ?))")
                        params.extend([f"%{p0}%", f"%{p0}%", f"%{p0}%", f"%{p1}%", f"%{p1}%", f"%{p1}%"])

            loc_subclauses.append(f"({' OR '.join(item_clauses)})")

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

        # Fetch candidate rows (if ranking by candidate profile, resume, or skills, re-rank in memory)
        has_cand_prefs = bool(
            candidate_profile and any(candidate_profile.get(k) for k in ("skills", "targetRoles", "experienceLevels", "workSetups", "minSalary", "salaryMin"))
        )
        if has_cand_prefs or (match_resume and resume_skills):
            from app.services.matching_engine import calculate_match_score
            paged_sql = f"SELECT * FROM jobs WHERE {where_sql} {order_sql}"
            rows = conn.execute(paged_sql, params).fetchall()
            cand_skills = (candidate_profile.get("skills") if candidate_profile else None) or resume_skills or []
            all_dicts = [row_to_dict(r, resume_skills=cand_skills) for r in rows]
            cand_for_scoring = candidate_profile if has_cand_prefs else {"skills": resume_skills}
            for j in all_dicts:
                score_info = calculate_match_score(cand_for_scoring, j)
                j["matchScore"] = score_info["compositeScore"]
                j["compositeScore"] = score_info["compositeScore"]
                j["matchLevel"] = score_info["matchLevel"]
                j["matchedSkills"] = score_info["matchedSkills"]
                j["missingSkills"] = score_info["missingSkills"]
                j["matchedResumeSkills"] = score_info["matchedSkills"]
                j["resumeMatchScore"] = score_info["compositeScore"]
                j["resumeMatchLevel"] = score_info["matchLevel"]
                j["matchBreakdown"] = score_info["breakdown"]
                j["matchReasons"] = score_info.get("matchReasons", [])

            if sort_by == "relevant" or match_resume:
                all_dicts.sort(key=lambda j: (j["compositeScore"], j["postedAt"]), reverse=True)
            elif sort_by in ("newest", "date"):
                all_dicts.sort(key=lambda j: j["postedAt"], reverse=True)
            elif sort_by == "salary":
                all_dicts.sort(key=lambda j: (j.get("salaryMinUsd") or 0, j["postedAt"]), reverse=True)
            elif sort_by == "experience":
                all_dicts.sort(key=lambda j: (j.get("minExp") or 0, j["postedAt"]), reverse=True)

            jobs = all_dicts[offset: offset + limit]
        elif sort_by == "relevant" and (skills or resume_skills):
            paged_sql = f"SELECT * FROM jobs WHERE {where_sql} {order_sql}"
            rows = conn.execute(paged_sql, params).fetchall()
            all_dicts = [row_to_dict(r, resume_skills=resume_skills) for r in rows]
            from app.services.filters import sort_jobs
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
            first = row["first_name"] or ""
            last = row["last_name"] or ""
            return {
                "id": row["id"],
                "username": row["username"],
                "name": f"{first} {last}".strip(),
                "firstName": first,
                "lastName": last,
                "email": row["email"] or "",
                "phone": row["phone"] or "",
                "location": row["location"] or "",
                "citizenship": row["citizenship"] or "",
                "workAuthorization": row["work_authorization"] or "",
                "currentTitle": row["current_title"] or "",
                "yearsOfExperience": row["years_of_experience"] if row["years_of_experience"] is not None else 0,
                "linkedinUrl": row["linkedin_url"] or "",
                "githubUrl": row["github_url"] or "",
                "portfolioUrl": row["portfolio_url"] or "",
                "leetcodeUrl": (row["leetcode_url"] if "leetcode_url" in keys else "") or "",
                "codeforcesUrl": (row["codeforces_url"] if "codeforces_url" in keys else "") or "",
                "bestProjects": json.loads((row["best_projects_json"] if "best_projects_json" in keys else "") or "[]"),
                "visaSponsorship": (row["visa_sponsorship"] if "visa_sponsorship" in keys else "") or "",
                "militaryVeteranStatus": (row["military_veteran_status"] if "military_veteran_status" in keys else "") or "",
                "governmentEmployee": (row["government_employee"] if "government_employee" in keys else "") or "",
                "gender": (row["gender"] if "gender" in keys else "") or "",
                "raceEthnicity": (row["race_ethnicity"] if "race_ethnicity" in keys else "") or "",
                "disabilityStatus": (row["disability_status"] if "disability_status" in keys else "") or "",
                "isStudent": bool(row["is_student"]) if "is_student" in keys and row["is_student"] is not None else False,
                "is_student": bool(row["is_student"]) if "is_student" in keys and row["is_student"] is not None else False,
                "pursuingDegree": bool(row["pursuing_degree"]) if "pursuing_degree" in keys and row["pursuing_degree"] is not None else False,
                "pursuing_degree": bool(row["pursuing_degree"]) if "pursuing_degree" in keys and row["pursuing_degree"] is not None else False,
                "degreeLevel": (row["degree_level"] if "degree_level" in keys and row["degree_level"] else ""),
                "degree_level": (row["degree_level"] if "degree_level" in keys and row["degree_level"] else ""),
                "graduationYear": row["graduation_year"] if "graduation_year" in keys else None,
                "graduation_year": row["graduation_year"] if "graduation_year" in keys else None,
                "resumeFileName": row["resume_file_name"] or "",
                "resumeText": row["resume_text"] or "",
                "resumeSkills": json.loads(row["resume_skills_json"] or "[]"),
                "telegramChatId": (row["telegram_chat_id"] if "telegram_chat_id" in keys else "") or "",
                "preferences": json.loads(row["preferences_json"] or "{}"),
                "updatedAt": row["updated_at"],
            }

        # Populate only known account identity; other profile fields are unprovided.
        user = conn.execute("SELECT id, name, email FROM users WHERE username = ? LIMIT 1", (username,)).fetchone()
        name_parts = (user["name"] or "").split(maxsplit=1) if user else []
        first_name = name_parts[0] if name_parts else ""
        last_name = name_parts[1] if len(name_parts) > 1 else ""
        email = (user["email"] or "") if user else ""
        profile_id = user["id"] if user else f"usr_{username}"
        now_iso = datetime.now(timezone.utc).isoformat()
        conn.execute("""
            INSERT INTO user_profiles (
                id, username, first_name, last_name, email, phone, location,
                citizenship, work_authorization, current_title, years_of_experience,
                linkedin_url, github_url, portfolio_url, leetcode_url, codeforces_url,
                best_projects_json, visa_sponsorship, military_veteran_status,
                government_employee, gender, race_ethnicity, disability_status,
                is_student, pursuing_degree, degree_level, graduation_year,
                resume_file_name, resume_text, resume_skills_json, telegram_chat_id,
                preferences_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            profile_id, username, first_name, last_name, email, "", "",
            "", "", "", 0,
            "", "", "", "", "",
            "[]", "", "", "", "", "", "",
            0, 0, "", None,
            "", "", "[]", "", "{}", now_iso
        ))
        conn.commit()
        return get_or_create_user_profile(username)


def update_user_profile(username: str, data: dict[str, Any]) -> dict[str, Any]:
    def profile_field(camel_name: str, snake_name: str) -> Any:
        # An explicit empty string or zero is an edit, not an omitted field.
        return data[camel_name] if camel_name in data else data.get(snake_name)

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
                telegram_chat_id = COALESCE(?, telegram_chat_id),
                preferences_json = COALESCE(?, preferences_json),
                updated_at = ?
            WHERE username = ?
        """, (
            profile_field("firstName", "first_name"),
            profile_field("lastName", "last_name"),
            data.get("email"),
            data.get("phone"),
            data.get("location"),
            data.get("citizenship"),
            profile_field("workAuthorization", "work_authorization"),
            profile_field("currentTitle", "current_title"),
            profile_field("yearsOfExperience", "years_of_experience"),
            profile_field("linkedinUrl", "linkedin_url"),
            profile_field("githubUrl", "github_url"),
            profile_field("portfolioUrl", "portfolio_url"),
            profile_field("leetcodeUrl", "leetcode_url"),
            profile_field("codeforcesUrl", "codeforces_url"),
            json.dumps(data["bestProjects"]) if "bestProjects" in data else (json.dumps(data["best_projects"]) if "best_projects" in data else None),
            profile_field("visaSponsorship", "visa_sponsorship"),
            profile_field("militaryVeteranStatus", "military_veteran_status"),
            profile_field("governmentEmployee", "government_employee"),
            data.get("gender"),
            profile_field("raceEthnicity", "race_ethnicity"),
            profile_field("disabilityStatus", "disability_status"),
            is_student_val,
            pursuing_degree_val,
            degree_level_val,
            graduation_year_val,
            profile_field("resumeFileName", "resume_file_name"),
            profile_field("resumeText", "resume_text"),
            json.dumps(data["resumeSkills"]) if "resumeSkills" in data else (json.dumps(data["resume_skills"]) if "resume_skills" in data else None),
            profile_field("telegramChatId", "telegram_chat_id"),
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
    """Record or update a user job application with 3-tier evidence tracking."""
    from app.services.applications import record_application
    return record_application(username, data)


def get_user_job_applications(username: str) -> list[dict[str, Any]]:
    """Retrieve all job applications submitted by the user."""
    from app.services.applications import get_user_applications
    return get_user_applications(username)


def update_job_application_status(username: str, app_id: str, status: str) -> dict[str, Any] | None:
    """Apply an owner-confirmed status correction and retain its audit event."""
    if status == "offered":
        status = "offer"
    allowed = {"preparing", "applied", "screening", "interviewing", "offer", "accepted", "rejected", "withdrawn", "closed"}
    if status not in allowed:
        raise ValueError("Unsupported application status")
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS application_status_events (
            id TEXT PRIMARY KEY, application_id TEXT NOT NULL, username TEXT NOT NULL,
            previous_status TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        row = conn.execute("SELECT * FROM job_applications WHERE id = ? AND username = ?", (app_id, username)).fetchone()
        if row is None:
            return None
        if row["status"] != status:
            conn.execute("UPDATE job_applications SET status = ? WHERE id = ? AND username = ?", (status, app_id, username))
            conn.execute("INSERT INTO application_status_events VALUES (?, ?, ?, ?, ?, ?)",
                         (str(uuid.uuid4()), app_id, username, row["status"], status, datetime.now(timezone.utc).isoformat()))
        conn.commit()
        return dict(conn.execute("SELECT * FROM job_applications WHERE id = ? AND username = ?", (app_id, username)).fetchone())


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
    cleaned_email = email.strip()
    cleaned_name = name.strip()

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
    from app.core.auth import verify_password
    user = get_user_by_username(username)
    if not user:
        return None
    if not verify_password(password, user["password_hash"]):
        return None
    # Strip sensitive hash before returning
    user.pop("password_hash", None)
    return user


def set_user_onboarding_completed(username: str, completed: bool = True) -> bool:
    """Update the onboarding_completed flag for a user account."""
    cleaned = username.strip().lower()
    val = 1 if completed else 0
    with get_connection() as conn:
        cursor = conn.execute(
            "UPDATE users SET onboarding_completed = ? WHERE username = ?",
            (val, cleaned),
        )
        conn.commit()
        return cursor.rowcount > 0


# ── User Resume Library ──────────────────────────────────────────────────────

def _resume_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "username": row["username"],
        "name": row["name"],
        "fileName": row["file_name"] or "",
        "resumeText": row["resume_text"] or "",
        "resumeSkills": json.loads(row["resume_skills_json"] or "[]"),
        "isPrimary": bool(row["is_primary"]),
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def save_user_resume(
    username: str,
    name: str,
    file_name: str,
    resume_text: str,
    resume_skills: list[str] | None = None,
    is_primary: bool = False,
    resume_id: str | None = None,
) -> dict[str, Any]:
    """Insert or update a saved resume in the user_resumes library table."""
    cleaned_user = username.strip()
    clean_name = (name or file_name or "Resume").strip()
    clean_file_name = (file_name or "").strip()
    skills_json = json.dumps(list(resume_skills or []))
    now_iso = datetime.now(timezone.utc).isoformat()
    primary_val = 1 if is_primary else 0

    with get_connection() as conn:
        if is_primary:
            conn.execute("UPDATE user_resumes SET is_primary = 0 WHERE username = ?", (cleaned_user,))

        existing = None
        if resume_id:
            existing = conn.execute(
                "SELECT id FROM user_resumes WHERE id = ? AND username = ? LIMIT 1",
                (resume_id, cleaned_user),
            ).fetchone()

        if existing is not None:
            conn.execute(
                """
                UPDATE user_resumes
                SET name = ?, file_name = ?, resume_text = ?, resume_skills_json = ?,
                    is_primary = ?, updated_at = ?
                WHERE id = ? AND username = ?
                """,
                (clean_name, clean_file_name, resume_text, skills_json, primary_val, now_iso, resume_id, cleaned_user),
            )
            target_id = resume_id
        else:
            target_id = resume_id or f"res_{uuid.uuid4().hex[:12]}"
            conn.execute(
                """
                INSERT INTO user_resumes (
                    id, username, name, file_name, resume_text, resume_skills_json,
                    is_primary, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (target_id, cleaned_user, clean_name, clean_file_name, resume_text, skills_json, primary_val, now_iso, now_iso),
            )
        conn.commit()
        row = conn.execute("SELECT * FROM user_resumes WHERE id = ? AND username = ?", (target_id, cleaned_user)).fetchone()
        return _resume_row_to_dict(row)


def list_user_resumes(username: str) -> list[dict[str, Any]]:
    """List saved resumes for a user, auto-seeding from user_profiles if empty."""
    cleaned_user = username.strip()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM user_resumes WHERE username = ? ORDER BY is_primary DESC, updated_at DESC",
            (cleaned_user,),
        ).fetchall()
        if rows:
            return [_resume_row_to_dict(r) for r in rows]

        prof = conn.execute(
            "SELECT resume_file_name, resume_text, resume_skills_json FROM user_profiles WHERE username = ? LIMIT 1",
            (cleaned_user,),
        ).fetchone()
        if prof and ((prof["resume_text"] or "").strip() or (prof["resume_file_name"] or "").strip()):
            file_name = prof["resume_file_name"] or "resume.txt"
            display_name = Path(file_name).stem.replace("_", " ").replace("-", " ").strip() or file_name
            skills = json.loads(prof["resume_skills_json"] or "[]")
            seeded = save_user_resume(
                username=cleaned_user,
                name=display_name,
                file_name=file_name,
                resume_text=prof["resume_text"] or "",
                resume_skills=skills,
                is_primary=True,
            )
            return [seeded]
        return []


def get_user_resume(username: str, resume_id: str) -> dict[str, Any] | None:
    """Fetch a single saved resume owned by username."""
    cleaned_user = username.strip()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM user_resumes WHERE id = ? AND username = ? LIMIT 1",
            (resume_id, cleaned_user),
        ).fetchone()
        return _resume_row_to_dict(row) if row else None


def delete_user_resume(username: str, resume_id: str) -> bool:
    """Delete a saved resume owned by username."""
    cleaned_user = username.strip()
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM user_resumes WHERE id = ? AND username = ?",
            (resume_id, cleaned_user),
        )
        conn.commit()
        return cursor.rowcount > 0


def preload_hot_data_into_cache() -> dict[str, Any]:
    """Warm SQLite mmap/page cache and pre-populate RAM query cache with hot data."""
    from app.core.cache import cache

    stats = get_db_stats()
    companies = get_available_companies()
    cache.set("stats:db", stats, ttl=60)
    cache.set("companies:list", companies, ttl=60)

    default_jobs_params = {
        "q": "",
        "companies": [],
        "date_posted": "all",
        "work_setup": [],
        "job_type": [],
        "experience_level": [],
        "min_exp": None,
        "max_exp": None,
        "include_unmentioned_exp": True,
        "min_salary": 0.0,
        "max_salary": None,
        "currency": "USD",
        "include_unmentioned_salary": True,
        "is_student": False,
        "graduation_years": [],
        "degrees": [],
        "strict_student_matching": False,
        "locations": [],
        "remote_eligible": None,
        "remote_only": False,
        "skills": [],
        "sort_by": "relevant",
        "page": 1,
        "limit": 10,
        "match_resume": False,
        "resume_skills": [],
    }
    jobs, total_matching = search_jobs_from_db(limit=10, offset=0)
    total_pages = max(1, (total_matching + 10 - 1) // 10)
    has_next = total_pages > 1
    first_page = {
        "data": jobs,
        "pagination": {
            "page": 1,
            "limit": 10,
            "totalMatching": total_matching,
            "totalPages": total_pages,
            "hasNextPage": has_next,
            "hasPrevPage": False,
            "nextCursor": jobs[-1]["id"] if jobs and has_next else None,
            "hasMore": has_next,
            "duplicatesMergedCount": 0,
        },
        "fromCache": False,
    }
    cache.set(cache.make_key("jobs", default_jobs_params), first_page, ttl=60)
    log.info(
        "Preloaded hot data into RAM cache: %d active jobs, %d companies, %d first-page listings",
        stats.get("activeJobs", 0),
        len(companies),
        len(jobs),
    )
    return {"stats": stats, "companiesCount": len(companies), "firstPageJobsCount": len(jobs)}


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

