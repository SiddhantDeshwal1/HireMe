"""
Tests for legacy database full migration and partial-DB user/resume/interview backfill.
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Iterator

import pytest

import app.core.config as app_config
import app.db.database as database


def _close_thread_conn() -> None:
    conn = getattr(database._thread_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except Exception:
            pass
        database._thread_local.conn = None


@pytest.fixture()
def migration_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[Path, Path]]:
    """Isolate DB_PATH, DEFAULT_DB_PATH, LEGACY_REPO_DB_PATH and thread-local connection."""
    orig_db_path = database.DB_PATH
    orig_default_path = database.DEFAULT_DB_PATH
    orig_legacy_path = database.LEGACY_REPO_DB_PATH
    orig_cfg_db_path = app_config.DB_PATH

    _close_thread_conn()

    dst_path = tmp_path / "persistent" / "hireme_jobs.db"
    legacy_path = tmp_path / "repo" / "db" / "hireme_jobs.db"
    legacy_path.parent.mkdir(parents=True, exist_ok=True)

    yield dst_path, legacy_path

    _close_thread_conn()
    monkeypatch.undo()
    database.DB_PATH = orig_db_path
    database.DEFAULT_DB_PATH = orig_default_path
    database.LEGACY_REPO_DB_PATH = orig_legacy_path
    app_config.DB_PATH = orig_cfg_db_path


def _point_to(
    monkeypatch: pytest.MonkeyPatch,
    dst_path: Path,
    legacy_path: Path,
    *,
    allow_migration: bool = True,
) -> None:
    _close_thread_conn()
    monkeypatch.setattr(database, "DB_PATH", dst_path)
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", dst_path)
    monkeypatch.setattr(database, "LEGACY_REPO_DB_PATH", legacy_path)
    monkeypatch.setattr(app_config, "DB_PATH", dst_path)
    if allow_migration:
        monkeypatch.delenv("HIREME_DB_PATH", raising=False)
        monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
        monkeypatch.delitem(sys.modules, "pytest", raising=False)


def _insert_minimal_job(
    conn: sqlite3.Connection,
    job_id: str,
    title: str,
    company: str = "Acme",
    domain: str = "acme.com",
) -> None:
    now = "2026-12-01T00:00:00+00:00"
    expires = "2026-12-10T00:00:00+00:00"
    conn.execute(
        """
        INSERT INTO jobs (
            id, slug, title, company_name, company_domain,
            posted_at, updated_at, apply_url, created_at, expires_at, dedup_key
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            job_id,
            job_id,
            title,
            company,
            domain,
            now,
            now,
            f"https://{domain}/jobs/{job_id}",
            now,
            expires,
            f"{company.lower()}:{title.lower()}",
        ),
    )


def _seed_legacy_db(legacy_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Populate a legacy DB with user, profile, resume, alert, career, and interview data."""
    _point_to(monkeypatch, legacy_path, legacy_path.with_name("nonexistent.db"), allow_migration=False)
    database.init_db()

    with database.get_connection() as conn:
        now = "2026-12-01T12:00:00+00:00"
        _insert_minimal_job(conn, "job-ref-missing", "Staff Backend Engineer")
        _insert_minimal_job(conn, "job-shared", "Old Legacy Title")
        _insert_minimal_job(conn, "job-old-unreferenced", "Unreferenced Legacy Job")

        conn.execute(
            """
            INSERT INTO users (id, username, email, name, password_hash, role, onboarding_completed, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("usr_1", "alice@example.com", "alice@example.com", "Alice", "hash123", "user", 1, now),
        )
        conn.execute(
            """
            INSERT INTO user_profiles (id, username, first_name, last_name, email, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("prof_1", "alice@example.com", "Alice", "Smith", "alice@example.com", now),
        )
        conn.execute(
            """
            INSERT INTO user_resumes (id, username, name, file_name, resume_text, resume_skills_json, is_primary, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("res_1", "alice@example.com", "Main Resume", "alice.pdf", "Python SQLite FastAPI", '["Python"]', 1, now, now),
        )
        conn.execute(
            "INSERT INTO user_saved_jobs (id, username, job_id, created_at) VALUES (?, ?, ?, ?)",
            ("sav_1", "alice@example.com", "job-shared", now),
        )
        conn.execute(
            """
            INSERT INTO job_applications (id, username, job_id, job_title, company_name, apply_url, status, applied_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("app_1", "alice@example.com", "job-ref-missing", "Staff Backend Engineer", "Acme", "https://acme.com/jobs/1", "applied", now),
        )
        conn.execute(
            """
            INSERT INTO application_status_events (id, application_id, username, previous_status, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("ase_1", "app_1", "alice@example.com", "preparing", "applied", now),
        )
        conn.execute(
            """
            INSERT INTO notification_webhooks (id, name, platform, url, min_score, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("wh_1", "Slack", "slack", "https://hooks.example.com/1", 85, 1, now),
        )
        conn.execute(
            """
            INSERT INTO user_saved_searches (id, username, name, search_query_json, alert_channel, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("ss_1", "alice@example.com", "Backend Roles", '{"q":"backend"}', "email", 1, now),
        )
        conn.execute(
            """
            INSERT INTO user_company_watches (id, username, company_name, company_domain, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("cw_1", "alice@example.com", "Acme", "acme.com", 1, now),
        )
        conn.execute(
            """
            INSERT INTO user_alert_destinations (username, channel, destination, verified_at, requested_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("alice@example.com", "email", "alice@example.com", now, now),
        )
        conn.execute(
            """
            INSERT INTO career_profiles (username, facts_json, constraints_json, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            ("alice@example.com", json.dumps([{"id": "f1", "text": "Built distributed cache"}]), "{}", now),
        )
        conn.execute(
            """
            INSERT INTO resume_versions (id, username, job_id, job_title, template, reviewed_text, suggested_fact_ids_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("rv_1", "alice@example.com", "job-ref-missing", "Staff Backend Engineer", "classic", "Reviewed resume", '["f1"]', now),
        )
        conn.execute(
            """
            INSERT INTO interview_sessions (
                id, username, job_id, resume_version_id, interview_mode, duration_minutes,
                difficulty, input_mode, state, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("intv_1", "alice@example.com", "job-ref-missing", "res_1", "technical", 30, "medium", "text", "report_ready", now, now),
        )
        conn.execute(
            """
            INSERT INTO interview_plans (id, session_id, username, created_at)
            VALUES (?, ?, ?, ?)
            """,
            ("plan_1", "intv_1", "alice@example.com", now),
        )
        conn.execute(
            """
            INSERT INTO interview_questions (
                id, session_id, username, plan_id, section_name, order_index,
                question_type, difficulty, prompt_text
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("q_1", "intv_1", "alice@example.com", "plan_1", "coding", 0, "coding", "medium", "Implement LRU cache"),
        )
        conn.execute(
            """
            INSERT INTO interview_source_evidence (
                id, session_id, username, source_id, provider, source_type, retrieved_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("ev_1", "intv_1", "alice@example.com", "src_1", "internal", "problem", now),
        )
        conn.execute(
            """
            INSERT INTO interview_turns (
                id, session_id, username, question_id, turn_index, section_name,
                spoken_text, displayed_text, question_type, started_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("turn_1", "intv_1", "alice@example.com", "q_1", 0, "coding", "Explain LRU", "Explain LRU", "coding", now),
        )
        conn.execute(
            """
            INSERT INTO interview_answer_segments (
                id, session_id, turn_id, username, segment_index, speaker, raw_text, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("seg_1", "intv_1", "turn_1", "alice@example.com", 0, "candidate", "Use OrderedDict", now),
        )
        conn.execute(
            """
            INSERT INTO interview_code_runs (
                id, session_id, turn_id, username, problem_id, language, source_code, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("run_1", "intv_1", "turn_1", "alice@example.com", "prob_1", "python", "print(1)", now),
        )
        conn.execute(
            """
            INSERT INTO interview_evaluations (
                id, session_id, turn_id, question_id, username, weighted_score, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ("eval_1", "intv_1", "turn_1", "q_1", "alice@example.com", 4.5, now),
        )
        conn.execute(
            """
            INSERT INTO interview_reports (
                id, session_id, username, readiness_band, overall_score, generated_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("rep_1", "intv_1", "alice@example.com", "ready", 4.5, now),
        )
        conn.execute(
            """
            INSERT INTO interview_consents (
                id, session_id, username, mic_consent, recording_consent, consented_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("cons_1", "intv_1", "alice@example.com", 1, 0, now),
        )
        conn.execute(
            """
            INSERT INTO interview_audio_assets (
                id, session_id, turn_id, username, encrypted_blob_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("aud_1", "intv_1", "turn_1", "alice@example.com", "/tmp/enc.webm", now),
        )
        conn.execute(
            """
            INSERT INTO interview_human_reviews (
                id, session_id, turn_id, question_id, reviewer_username, reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("hr_1", "intv_1", "turn_1", "q_1", "reviewer@example.com", now),
        )
        conn.execute(
            """
            INSERT INTO interview_analytics_preferences (username, analytics_opt_out, updated_at)
            VALUES (?, ?, ?)
            """,
            ("alice@example.com", 1, now),
        )
        # Add an extra legacy-only column to verify dynamic common-column intersection
        conn.execute("ALTER TABLE user_profiles ADD COLUMN legacy_only_note TEXT DEFAULT 'old';")
        conn.commit()
    _close_thread_conn()


def test_full_migration_when_db_path_missing(
    migration_paths: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When DB_PATH does not exist yet, init_db() performs full .backup() from legacy DB."""
    dst_path, legacy_path = migration_paths
    _seed_legacy_db(legacy_path, monkeypatch)

    assert not dst_path.exists()
    _point_to(monkeypatch, dst_path, legacy_path, allow_migration=True)

    database.init_db()

    assert dst_path.exists()
    with database.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert conn.execute("SELECT username FROM users").fetchone()[0] == "alice@example.com"
        assert conn.execute("SELECT COUNT(*) FROM user_resumes").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_sessions").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 3


def test_partial_db_backfill_preserves_scraped_jobs_and_is_idempotent(
    migration_paths: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When DB_PATH exists with scraped jobs + 0 users, init_db() backfills user/resume/interview rows."""
    dst_path, legacy_path = migration_paths
    _seed_legacy_db(legacy_path, monkeypatch)

    # Create a partial destination DB containing newer scraped jobs and 0 users
    _point_to(monkeypatch, dst_path, legacy_path.with_name("nonexistent.db"), allow_migration=False)
    database.init_db()
    with database.get_connection() as conn:
        _insert_minimal_job(conn, "job-new-1", "New Scraped Job 1")
        _insert_minimal_job(conn, "job-new-2", "New Scraped Job 2")
        _insert_minimal_job(conn, "job-shared", "Newer Persistent Title")
        conn.commit()
    _close_thread_conn()

    # Now enable migration pointing to legacy_path and run init_db()
    _point_to(monkeypatch, dst_path, legacy_path, allow_migration=True)
    database.init_db()

    with database.get_connection() as conn:
        # User, profile, resumes, alerts, career, and all interview tables restored
        assert conn.execute("SELECT username FROM users").fetchone()[0] == "alice@example.com"
        assert conn.execute("SELECT first_name FROM user_profiles WHERE username = 'alice@example.com'").fetchone()[0] == "Alice"
        assert conn.execute("SELECT COUNT(*) FROM user_resumes").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM user_saved_jobs").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM job_applications").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM application_status_events").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM notification_webhooks").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM user_saved_searches").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM user_company_watches").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM user_alert_destinations").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM career_profiles").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM resume_versions").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_sessions").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_plans").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_questions").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_source_evidence").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_turns").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_answer_segments").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_code_runs").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_evaluations").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_reports").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_consents").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_audio_assets").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_human_reviews").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_analytics_preferences").fetchone()[0] == 1

        # Existing scraped jobs preserved, missing referenced job restored, unreferenced old job excluded
        job_titles = {
            r[0]: r[1]
            for r in conn.execute("SELECT id, title FROM jobs").fetchall()
        }
        assert set(job_titles.keys()) == {"job-new-1", "job-new-2", "job-shared", "job-ref-missing"}
        assert job_titles["job-shared"] == "Newer Persistent Title"
        assert job_titles["job-ref-missing"] == "Staff Backend Engineer"

        # FTS5 stays in sync with restored missing job
        fts_hits = conn.execute("SELECT id FROM jobs_fts WHERE id = 'job-ref-missing'").fetchall()
        assert len(fts_hits) == 1

    # Running init_db() a second time is completely idempotent
    database.init_db()
    with database.get_connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM user_resumes").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM interview_sessions").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 4


def test_backfill_skipped_when_dst_already_has_users(
    migration_paths: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If DB_PATH already has >= 1 user, legacy backfill must not run."""
    dst_path, legacy_path = migration_paths
    _seed_legacy_db(legacy_path, monkeypatch)

    _point_to(monkeypatch, dst_path, legacy_path.with_name("nonexistent.db"), allow_migration=False)
    database.init_db()
    with database.get_connection() as conn:
        conn.execute(
            """
            INSERT INTO users (id, username, email, name, password_hash, role, onboarding_completed, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ("usr_existing", "bob@example.com", "bob@example.com", "Bob", "hash456", "user", 1, "2026-12-02T00:00:00+00:00"),
        )
        conn.commit()
    _close_thread_conn()

    _point_to(monkeypatch, dst_path, legacy_path, allow_migration=True)
    database.init_db()

    with database.get_connection() as conn:
        usernames = [r[0] for r in conn.execute("SELECT username FROM users").fetchall()]
        assert usernames == ["bob@example.com"]
        assert conn.execute("SELECT COUNT(*) FROM interview_sessions").fetchone()[0] == 0


def test_migration_guards_skip_when_env_or_path_differs(
    migration_paths: tuple[Path, Path],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guardrails skip migration when HIREME_DB_PATH is set, pytest is active, or DB_PATH != DEFAULT_DB_PATH."""
    dst_path, legacy_path = migration_paths
    _seed_legacy_db(legacy_path, monkeypatch)

    # 1. pytest active (default during test run) -> skipped even when dst_path missing
    _point_to(monkeypatch, dst_path, legacy_path, allow_migration=False)
    database._migrate_legacy_db_if_needed()
    assert not dst_path.exists()

    # 2. HIREME_DB_PATH set -> skipped
    _point_to(monkeypatch, dst_path, legacy_path, allow_migration=True)
    monkeypatch.setenv("HIREME_DB_PATH", str(dst_path))
    database._migrate_legacy_db_if_needed()
    assert not dst_path.exists()
    monkeypatch.delenv("HIREME_DB_PATH", raising=False)

    # 3. DB_PATH != DEFAULT_DB_PATH -> skipped
    monkeypatch.setattr(database, "DEFAULT_DB_PATH", dst_path.with_name("other.db"))
    database._migrate_legacy_db_if_needed()
    assert not dst_path.exists()

