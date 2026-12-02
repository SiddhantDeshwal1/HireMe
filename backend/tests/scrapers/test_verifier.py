import pytest
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.database import (
    init_db,
    get_connection,
    mark_job_dead,
    get_active_jobs_for_verification,
)
from app.scrapers.worker import verify_dead_links_batch


@pytest.fixture(autouse=True)
def setup_database():
    init_db()


def test_mark_job_dead_and_active_verification():
    test_id = f"test-job-{uuid.uuid4().hex[:8]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    future_iso = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()

    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO jobs (
                id, slug, title, company_name, company_domain,
                apply_url, posted_at, updated_at, created_at, expires_at, dedup_key, is_dead
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                test_id,
                f"test-slug-{test_id}",
                "Test Verification Engineer",
                "Acme Corp",
                "acme.com",
                "https://acme.com/jobs/test-verification-404",
                now_iso,
                "2020-01-01T00:00:00Z",  # very old updated_at to ensure it's picked up first
                now_iso,
                future_iso,
                f"acmecorp:testverificationengineer_{test_id}",
                0,
            ),
        )
        conn.commit()

    # Verify job is retrievable in active verification list
    active_jobs = get_active_jobs_for_verification(limit=100)
    job_ids = [j["id"] for j in active_jobs]
    assert test_id in job_ids

    # Mark dead
    success = mark_job_dead(test_id, reason="unit_test")
    assert success is True

    # Verify is_dead is now 1
    with get_connection() as conn:
        row = conn.execute("SELECT is_dead FROM jobs WHERE id = ?", (test_id,)).fetchone()
        assert row["is_dead"] == 1

    # Clean up test row
    with get_connection() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", (test_id,))
        conn.commit()


def test_verify_dead_links_batch_with_mock_404():
    test_id = f"test-dead-{uuid.uuid4().hex[:8]}"
    now_iso = datetime.now(timezone.utc).isoformat()
    future_iso = (datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    dead_url = f"https://example.com/jobs/{test_id}"

    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO jobs (
                id, slug, title, company_name, company_domain,
                apply_url, posted_at, updated_at, created_at, expires_at, dedup_key, is_dead
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                test_id,
                f"slug-{test_id}",
                "Software Engineer",
                "Example Inc",
                "example.com",
                dead_url,
                now_iso,
                "2020-01-01T00:00:00Z",  # very old updated_at to ensure it's picked up first
                now_iso,
                future_iso,
                f"exampleinc:softwareengineer_{test_id}",
                0,
            ),
        )
        conn.commit()

    # Mock curl_cffi session returning 404 for this URL
    mock_resp = MagicMock()
    mock_resp.status_code = 404

    with patch("curl_cffi.requests.Session.get", return_value=mock_resp):
        pruned_count = verify_dead_links_batch(limit=5)
        assert pruned_count >= 1

    with get_connection() as conn:
        row = conn.execute("SELECT is_dead FROM jobs WHERE id = ?", (test_id,)).fetchone()
        assert row["is_dead"] == 1
        # Clean up
        conn.execute("DELETE FROM jobs WHERE id = ?", (test_id,))
        conn.commit()
