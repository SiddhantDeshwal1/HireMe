"""
Unit and Integration Tests for Source Registry, 100 Employer Boards, and Verifier
================================================================================
Tests table schema, CRUD operations, metadata inference, curated board importing,
worker link reading, and dead-link verifier timeout/network error handling.
"""
from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import sys
import uuid
from unittest.mock import patch, MagicMock

import pytest

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.database import init_db, get_connection
from app.db.source_registry import (
    init_source_registry_db,
    get_active_source_boards,
    get_due_source_boards,
    upsert_source_board,
    update_source_board_run_status,
    infer_board_metadata,
    import_curated_boards_into_registry,
    CURATED_BOARDS_PATH,
    LINKS_FILE,
)
from app.scrapers.worker import read_links, verify_dead_links_batch


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    init_source_registry_db()


def test_init_source_registry_db():
    """Verify source_boards table and indices exist."""
    with get_connection() as conn:
        table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='source_boards'"
        ).fetchone()
        assert table is not None

        columns = {row["name"] for row in conn.execute("PRAGMA table_info(source_boards)").fetchall()}
        expected_cols = {
            "id",
            "employer_name",
            "adapter_type",
            "board_identifier",
            "source_url",
            "crawl_interval_minutes",
            "last_run_at",
            "last_status",
            "error_count",
            "coverage_metrics_json",
            "is_active",
        }
        assert expected_cols.issubset(columns)


def test_upsert_and_get_active_source_boards():
    """Verify upserting source boards and filtering active ones."""
    uid = uuid.uuid4().hex[:6]
    board_url = f"https://boards.greenhouse.io/testco_{uid}"

    board_data = {
        "employer_name": f"TestCo {uid}",
        "adapter_type": "greenhouse",
        "board_identifier": f"testco_{uid}",
        "source_url": board_url,
        "crawl_interval_minutes": 180,
        "is_active": 1,
        "coverage_metrics": {"tier": 1, "region": "India"},
    }
    board_id = upsert_source_board(board_data)
    assert board_id is not None

    # Retrieve active boards
    active = get_active_source_boards()
    matching = [b for b in active if b["id"] == board_id or b["source_url"] == board_url]
    assert len(matching) == 1
    assert matching[0]["employer_name"] == f"TestCo {uid}"
    assert matching[0]["adapter_type"] == "greenhouse"
    assert matching[0]["crawl_interval_minutes"] == 180
    assert "India" in matching[0]["coverage_metrics_json"]

    # Update existing board (deactivate)
    board_data["is_active"] = 0
    board_data["employer_name"] = f"TestCo Renamed {uid}"
    updated_id = upsert_source_board(board_data)
    assert updated_id == board_id

    # Should not appear in active boards
    active_after = get_active_source_boards()
    assert not any(b["id"] == board_id for b in active_after)

    # Cleanup
    with get_connection() as conn:
        conn.execute("DELETE FROM source_boards WHERE id = ?", (board_id,))
        conn.commit()


def test_update_source_board_run_status():
    """Verify run status updates, error counting, and metric tracking."""
    uid = uuid.uuid4().hex[:6]
    board_url = f"https://jobs.lever.co/leverco_{uid}"
    board_id = upsert_source_board({
        "employer_name": f"LeverCo {uid}",
        "adapter_type": "lever",
        "board_identifier": f"leverco_{uid}",
        "source_url": board_url,
        "is_active": 1,
    })

    # Test error status increments error_count
    success = update_source_board_run_status(
        board_id, status="error", error="Rate limit 429", metrics={"latency_ms": 120}
    )
    assert success is True

    with get_connection() as conn:
        row = conn.execute("SELECT * FROM source_boards WHERE id = ?", (board_id,)).fetchone()
        assert row["last_status"] == "error"
        assert row["error_count"] == 1
        assert "Rate limit 429" in row["coverage_metrics_json"]
        assert row["last_run_at"] is not None

    # Test error status again increments to 2
    update_source_board_run_status(board_id, status="error", error="Timeout")
    with get_connection() as conn:
        row = conn.execute("SELECT error_count FROM source_boards WHERE id = ?", (board_id,)).fetchone()
        assert row["error_count"] == 2

    # Test success resets error_count to 0 (by URL)
    success_by_url = update_source_board_run_status(
        board_url, status="success", metrics={"jobs_found": 42}
    )
    assert success_by_url is True
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM source_boards WHERE id = ?", (board_id,)).fetchone()
        assert row["last_status"] == "success"
        assert row["error_count"] == 0
        metrics = json.loads(row["coverage_metrics_json"])
        assert metrics["jobs_found"] == 42

    # Non-existent board returns False
    assert update_source_board_run_status("non_existent_id_12345", status="success") is False

    # Cleanup
    with get_connection() as conn:
        conn.execute("DELETE FROM source_boards WHERE id = ?", (board_id,))
        conn.commit()


def test_curated_upsert_preserves_run_state_and_due_interval():
    from datetime import datetime, timedelta, timezone

    uid = uuid.uuid4().hex[:8]
    url = f'https://jobs.ashbyhq.com/interval-{uid}'
    metadata = {'source_url': url, 'employer_name': uid, 'adapter_type': 'ashby',
                'board_identifier': uid, 'crawl_interval_minutes': 180,
                'coverage_metrics': {'tier': 1}}
    board_id = upsert_source_board(metadata)
    update_source_board_run_status(board_id, 'error', error='timeout', metrics={'jobs_found': 0})
    before = next(b for b in get_active_source_boards() if b['id'] == board_id)
    upsert_source_board(metadata)
    after = next(b for b in get_active_source_boards() if b['id'] == board_id)
    assert after['last_status'] == 'error'
    assert after['last_run_at'] == before['last_run_at']
    assert after['error_count'] == 1
    assert after['coverage_metrics_json'] == before['coverage_metrics_json']

    run_at = datetime.fromisoformat(after['last_run_at'])
    assert board_id not in {b['id'] for b in get_due_source_boards(run_at + timedelta(minutes=179))}
    assert board_id in {b['id'] for b in get_due_source_boards(run_at + timedelta(minutes=180))}
    update_source_board_run_status(board_id, 'empty', metrics={'jobs_found': 0})
    with get_connection() as conn:
        row = conn.execute('SELECT error_count, last_status, coverage_metrics_json FROM source_boards WHERE id = ?', (board_id,)).fetchone()
    assert row['error_count'] == 0
    assert row['last_status'] == 'empty'
    assert 'last_error' not in json.loads(row['coverage_metrics_json'])


def test_infer_board_metadata():
    """Verify adapter, employer name, and token inference from diverse URLs."""
    gh = infer_board_metadata("https://boards.greenhouse.io/stripe")
    assert gh["adapter_type"] == "greenhouse"
    assert gh["board_identifier"] == "stripe"
    assert gh["employer_name"] == "Stripe"

    lever = infer_board_metadata("https://jobs.lever.co/figma")
    assert lever["adapter_type"] == "lever"
    assert lever["board_identifier"] == "figma"
    assert lever["employer_name"] == "Figma"

    ashby = infer_board_metadata("https://jobs.ashbyhq.com/linear")
    assert ashby["adapter_type"] == "ashby"
    assert ashby["board_identifier"] == "linear"
    assert ashby["employer_name"] == "Linear"

    workday = infer_board_metadata("https://adobe.wd5.myworkdayjobs.com/en-US/external_experienced")
    assert workday["adapter_type"] == "workday"
    assert "adobe" in workday["board_identifier"]

    google = infer_board_metadata("https://www.google.com/about/careers/applications/jobs/results")
    assert google["adapter_type"] == "google"
    assert google["employer_name"] == "Google"

    custom = infer_board_metadata("https://careers.someunknownstartup.io/jobs")
    assert custom["adapter_type"] == "custom"


def test_import_curated_boards_into_registry():
    """Verify seeding 100 employer boards and migrating links.txt."""
    assert CURATED_BOARDS_PATH.exists()
    assert LINKS_FILE.exists()

    res = import_curated_boards_into_registry()
    assert res["curated_imported"] == 100
    assert res["links_imported"] >= 9
    assert res["total_active"] >= 100

    active_boards = get_active_source_boards()
    active_urls = {b["source_url"] for b in active_boards}
    active_names = {b["employer_name"].lower() for b in active_boards}

    # Verify required priority employers
    required_names = [
        "stripe",
        "figma",
        "rubrik",
        "datadog",
        "cloudflare",
        "razorpay",
        "swiggy",
        "zomato",
        "cred",
    ]
    for req in required_names:
        assert any(req in name for name in active_names), f"Missing priority employer: {req}"


def test_worker_read_links_uses_registry_and_fallback(tmp_path):
    """Verify read_links() prioritizes registry URLs and falls back to links.txt."""
    # When registry has active boards
    links = read_links()
    assert len(links) >= 100
    assert "https://boards.greenhouse.io/stripe" in links

    # Test fallback behavior when registry is empty
    with patch("app.db.source_registry.get_active_source_boards", return_value=[]):
        fallback_links = read_links()
        assert len(fallback_links) >= 9
        assert "https://boards.greenhouse.io/stripe" in fallback_links


def test_dead_link_verifier_timeout_and_network_error_does_not_update():
    """
    Test the fix for the dead-link verifier timeout bug:
    Network errors or timeouts must NOT update updated_at or mark the job dead.
    """
    job_id = f"test-timeout-{uuid.uuid4().hex[:8]}"
    initial_updated_at = "2020-01-01T00:00:00Z"
    test_url = f"https://example.com/jobs/{job_id}"

    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO jobs (
                id, slug, title, company_name, company_domain,
                apply_url, posted_at, updated_at, created_at, expires_at, dedup_key, is_dead
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                job_id,
                f"slug-{job_id}",
                "Network Error Test Role",
                "Timeout Inc",
                "timeout.com",
                test_url,
                "2020-01-01T00:00:00Z",
                initial_updated_at,
                "2020-01-01T00:00:00Z",
                "2099-01-01T00:00:00Z",
                f"timeout:{job_id}",
            ),
        )
        conn.commit()

    # 1. Simulate a Timeout / Network Error during verification probe
    with patch("curl_cffi.requests.Session.get", side_effect=Exception("Connection timed out after 7000ms")):
        verify_dead_links_batch(limit=5)

    with get_connection() as conn:
        row = conn.execute("SELECT updated_at, is_dead FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert row is not None
        # MUST NOT have updated updated_at
        assert row["updated_at"] == initial_updated_at
        # MUST NOT be marked dead
        assert row["is_dead"] == 0

    # 2. Simulate a successful 200 response -> updated_at MUST be refreshed
    mock_resp_200 = MagicMock()
    mock_resp_200.status_code = 200
    mock_resp_200.text = "<html><body>Welcome! Apply now for this opening.</body></html>"

    with patch("curl_cffi.requests.Session.get", return_value=mock_resp_200):
        verify_dead_links_batch(limit=5)

    with get_connection() as conn:
        row = conn.execute("SELECT updated_at, is_dead FROM jobs WHERE id = ?", (job_id,)).fetchone()
        assert row["updated_at"] != initial_updated_at
        assert row["is_dead"] == 0

    # Cleanup
    with get_connection() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        conn.commit()
