"""
HireMe Source Registry & Board Management Engine
================================================
Defines and manages the `source_boards` database table, active source board
querying, upserts, run status tracking, and automated onboarding of curated
and legacy job boards.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from typing import Any
from urllib.parse import urlparse
import uuid

from app.core.config import SITES_DIR
from app.db.database import get_connection

log = logging.getLogger(__name__)

CURATED_BOARDS_PATH = SITES_DIR / "curated_boards.json"
LINKS_FILE = SITES_DIR / "links.txt"


def init_source_registry_db(conn: sqlite3.Connection | None = None) -> None:
    """Initialize source_boards database table and indexes."""
    c = conn if conn is not None else get_connection()
    with c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS source_boards (
                id TEXT PRIMARY KEY,
                employer_name TEXT NOT NULL,
                adapter_type TEXT NOT NULL,
                board_identifier TEXT NOT NULL,
                source_url TEXT NOT NULL UNIQUE,
                crawl_interval_minutes INTEGER DEFAULT 360,
                last_run_at TEXT,
                last_status TEXT DEFAULT 'pending',
                error_count INTEGER DEFAULT 0,
                coverage_metrics_json TEXT DEFAULT '{}',
                is_active INTEGER DEFAULT 1
            );
        """)
        c.execute("CREATE INDEX IF NOT EXISTS idx_source_boards_active ON source_boards(is_active);")
        c.execute("CREATE INDEX IF NOT EXISTS idx_source_boards_adapter ON source_boards(adapter_type);")
        c.execute("CREATE INDEX IF NOT EXISTS idx_source_boards_identifier ON source_boards(board_identifier);")


def get_active_source_boards(conn: sqlite3.Connection | None = None) -> list[dict[str, Any]]:
    """Return all active source boards from the database."""
    init_source_registry_db(conn)
    c = conn if conn is not None else get_connection()
    with c:
        cursor = c.execute(
            """
            SELECT id, employer_name, adapter_type, board_identifier, source_url,
                   crawl_interval_minutes, last_run_at, last_status, error_count,
                   coverage_metrics_json, is_active
            FROM source_boards
            WHERE is_active = 1
            ORDER BY employer_name ASC
            """
        )
        return [dict(row) for row in cursor.fetchall()]


def get_due_source_boards(
    now: datetime | None = None, conn: sqlite3.Connection | None = None
) -> list[dict[str, Any]]:
    """Return active boards whose own crawl interval has elapsed.

    Malformed or missing timestamps are due so a damaged status cannot strand
    a board indefinitely. The caller may bypass this for a manual run.
    """
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    due = []
    for board in get_active_source_boards(conn):
        last_run = board.get("last_run_at")
        try:
            last = datetime.fromisoformat(last_run.replace("Z", "+00:00")) if last_run else None
            if last is not None and last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            minutes = max(1, int(board.get("crawl_interval_minutes") or 360))
        except (TypeError, ValueError):
            last = None
            minutes = 360
        if last is None or current >= last + timedelta(minutes=minutes):
            due.append(board)
    return due


def upsert_source_board(board_data: dict[str, Any], conn: sqlite3.Connection | None = None) -> str:
    """
    Insert or update a source board record in source_boards.
    Returns the board's id.
    """
    init_source_registry_db(conn)
    source_url = board_data["source_url"].strip()
    employer_name = (board_data.get("employer_name") or "Unknown Employer").strip()
    adapter_type = (board_data.get("adapter_type") or "custom").strip().lower()
    board_identifier = (board_data.get("board_identifier") or "unknown").strip()
    crawl_interval_minutes = int(board_data.get("crawl_interval_minutes") or 360)

    raw_active = board_data.get("is_active", 1)
    is_active = 1 if raw_active in (1, True, "1", "true") else 0

    last_status = board_data.get("last_status")
    last_run_at = board_data.get("last_run_at")
    error_count = int(board_data["error_count"]) if board_data.get("error_count") is not None else None

    metrics = board_data.get("coverage_metrics_json") or board_data.get("coverage_metrics")
    if isinstance(metrics, dict):
        coverage_metrics_json = json.dumps(metrics, sort_keys=True)
    elif isinstance(metrics, str):
        coverage_metrics_json = metrics
    else:
        coverage_metrics_json = None

    c = conn if conn is not None else get_connection()
    with c:
        existing = None
        board_id = board_data.get("id")
        if board_id:
            existing = c.execute("SELECT id, coverage_metrics_json FROM source_boards WHERE id = ?", (board_id,)).fetchone()
        if not existing:
            existing = c.execute("SELECT id, coverage_metrics_json FROM source_boards WHERE source_url = ?", (source_url,)).fetchone()

        if existing:
            board_id = existing["id"]
            if coverage_metrics_json is not None:
                try:
                    previous_metrics = json.loads(existing["coverage_metrics_json"] or "{}")
                    supplied_metrics = json.loads(coverage_metrics_json)
                    if isinstance(previous_metrics, dict) and isinstance(supplied_metrics, dict):
                        coverage_metrics_json = json.dumps({**previous_metrics, **supplied_metrics}, sort_keys=True)
                except (TypeError, ValueError):
                    pass
            c.execute(
                """
                UPDATE source_boards
                SET employer_name = ?,
                    adapter_type = ?,
                    board_identifier = ?,
                    source_url = ?,
                    crawl_interval_minutes = ?,
                    coverage_metrics_json = COALESCE(?, coverage_metrics_json),
                    is_active = ?,
                    last_status = COALESCE(?, last_status),
                    last_run_at = COALESCE(?, last_run_at),
                    error_count = COALESCE(?, error_count)
                WHERE id = ?
                """,
                (
                    employer_name,
                    adapter_type,
                    board_identifier,
                    source_url,
                    crawl_interval_minutes,
                    coverage_metrics_json,
                    is_active,
                    last_status,
                    last_run_at,
                    error_count,
                    board_id,
                ),
            )
        else:
            if not board_id:
                safe_slug = "".join(ch if ch.isalnum() else "_" for ch in board_identifier.lower())[:32]
                board_id = f"board_{safe_slug}_{uuid.uuid4().hex[:6]}"
            c.execute(
                """
                INSERT INTO source_boards (
                    id, employer_name, adapter_type, board_identifier, source_url,
                    crawl_interval_minutes, last_run_at, last_status, error_count,
                    coverage_metrics_json, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    board_id,
                    employer_name,
                    adapter_type,
                    board_identifier,
                    source_url,
                    crawl_interval_minutes,
                    last_run_at,
                    last_status or "pending",
                    error_count if error_count is not None else 0,
                    coverage_metrics_json or "{}",
                    is_active,
                ),
            )
    return board_id


def update_source_board_run_status(
    board_id: str,
    status: str,
    error: str | None = None,
    metrics: dict[str, Any] | None = None,
    conn: sqlite3.Connection | None = None,
) -> bool:
    """
    Update run status, error count, last_run_at, and coverage metrics for a source board.
    Accepts either board_id or source_url for convenience.
    Returns True if an entry was updated, False otherwise.
    """
    init_source_registry_db(conn)
    now_iso = datetime.now(timezone.utc).isoformat()
    c = conn if conn is not None else get_connection()
    with c:
        row = c.execute(
            "SELECT id, error_count, coverage_metrics_json FROM source_boards WHERE id = ? OR source_url = ?",
            (board_id, board_id),
        ).fetchone()
        if not row:
            return False

        current_id = row["id"]
        current_error_count = row["error_count"] or 0
        if status in {"success", "empty"}:
            new_error_count = 0
        elif status == "error":
            new_error_count = current_error_count + 1
        else:
            new_error_count = current_error_count

        existing_metrics = {}
        try:
            if row["coverage_metrics_json"]:
                existing_metrics = json.loads(row["coverage_metrics_json"])
        except Exception:
            existing_metrics = {}

        if metrics:
            existing_metrics.update(metrics)
        if error:
            existing_metrics["last_error"] = error
        elif status in {"success", "empty"}:
            existing_metrics.pop("last_error", None)

        c.execute(
            """
            UPDATE source_boards
            SET last_run_at = ?,
                last_status = ?,
                error_count = ?,
                coverage_metrics_json = ?
            WHERE id = ?
            """,
            (
                now_iso,
                status,
                new_error_count,
                json.dumps(existing_metrics, sort_keys=True),
                current_id,
            ),
        )
        return True


def infer_board_metadata(url: str) -> dict[str, Any]:
    """
    Infer employer name, adapter type, and board identifier from a career URL.
    """
    cleaned = url.strip().strip('"').strip("'").strip(",")
    if not cleaned.startswith("http://") and not cleaned.startswith("https://"):
        cleaned = f"https://{cleaned}"

    parsed = urlparse(cleaned)
    host = parsed.hostname or ""

    # 1. Ashby
    if host in {"jobs.ashbyhq.com", "api.ashbyhq.com"}:
        try:
            from app.scrapers.ashby_scraper import extract_ashby_board
            token = extract_ashby_board(cleaned)
            name = token.replace("-", " ").replace("_", " ").title()
            return {
                "employer_name": name,
                "adapter_type": "ashby",
                "board_identifier": token,
                "source_url": cleaned,
                "crawl_interval_minutes": 360,
                "is_active": 1,
            }
        except Exception:
            pass

    # 2. Greenhouse
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards-api.greenhouse.io"}:
        try:
            from app.scrapers.greenhouse_scraper import extract_greenhouse_company_token
            token = extract_greenhouse_company_token(cleaned)
            name = token.replace("-", " ").replace("_", " ").title()
            return {
                "employer_name": name,
                "adapter_type": "greenhouse",
                "board_identifier": token,
                "source_url": cleaned,
                "crawl_interval_minutes": 360,
                "is_active": 1,
            }
        except Exception:
            pass

    # 3. Lever
    if host in {"jobs.lever.co", "jobs.eu.lever.co", "api.lever.co", "api.eu.lever.co"}:
        try:
            from app.scrapers.lever_scraper import extract_lever_company_token
            token = extract_lever_company_token(cleaned)
            name = token.replace("-", " ").replace("_", " ").title()
            return {
                "employer_name": name,
                "adapter_type": "lever",
                "board_identifier": token,
                "source_url": cleaned,
                "crawl_interval_minutes": 360,
                "is_active": 1,
            }
        except Exception:
            pass

    # 4. Workday
    if host.endswith(".myworkdayjobs.com"):
        try:
            from app.scrapers.workday_scraper import parse_workday_url
            _, tenant, site_slug = parse_workday_url(cleaned)
            name = tenant.replace("-", " ").replace("_", " ").title()
            return {
                "employer_name": name,
                "adapter_type": "workday",
                "board_identifier": f"{tenant}/{site_slug}",
                "source_url": cleaned,
                "crawl_interval_minutes": 360,
                "is_active": 1,
            }
        except Exception:
            pass

    # 5. Core mapped platforms
    core_map = {
        "amazon.jobs": ("Amazon", "amazon", "amazon"),
        "www.amazon.jobs": ("Amazon", "amazon", "amazon"),
        "apply.careers.microsoft.com": ("Microsoft", "microsoft", "microsoft"),
        "careers.microsoft.com": ("Microsoft", "microsoft", "microsoft"),
        "explore.jobs.netflix.net": ("Netflix", "netflix", "netflix"),
        "jobs.netflix.com": ("Netflix", "netflix", "netflix"),
        "www.rubrik.com": ("Rubrik", "rubrik", "rubrik"),
        "rubrik.com": ("Rubrik", "rubrik", "rubrik"),
        "www.google.com": ("Google", "google", "google"),
        "careers.google.com": ("Google", "google", "google"),
        "www.metacareers.com": ("Meta", "meta", "meta"),
        "metacareers.com": ("Meta", "meta", "meta"),
        "jobs.uber.com": ("Uber", "uber", "uber"),
        "www.uber.com": ("Uber", "uber", "uber"),
    }
    if host in core_map:
        name, adapter, identifier = core_map[host]
        return {
            "employer_name": name,
            "adapter_type": adapter,
            "board_identifier": identifier,
            "source_url": cleaned,
            "crawl_interval_minutes": 360,
            "is_active": 1,
        }

    # Generic fallback
    ident = host.split(".")[0] if "." in host else host
    return {
        "employer_name": ident.title(),
        "adapter_type": "custom",
        "board_identifier": ident,
        "source_url": cleaned,
        "crawl_interval_minutes": 360,
        "is_active": 1,
    }


def import_curated_boards_into_registry(
    json_path: Path | str | None = None,
    links_path: Path | str | None = None,
    conn: sqlite3.Connection | None = None,
) -> dict[str, int]:
    """
    Seed source_boards from curated_boards.json and migrate backend/sites/links.txt.
    Returns summary metrics:
      {'curated_imported': count, 'links_imported': count, 'total_active': count}
    """
    init_source_registry_db(conn)
    jpath = Path(json_path) if json_path else CURATED_BOARDS_PATH
    lpath = Path(links_path) if links_path else LINKS_FILE

    curated_count = 0
    if jpath.exists():
        try:
            with open(jpath, "r", encoding="utf-8") as f:
                curated_list = json.load(f)
            if isinstance(curated_list, list):
                for item in curated_list:
                    if isinstance(item, dict) and "source_url" in item:
                        upsert_source_board(item, conn=conn)
                        curated_count += 1
        except Exception as exc:
            log.error("Failed importing curated boards from %s: %s", jpath, exc)

    links_count = 0
    if lpath.exists():
        try:
            lines = lpath.read_text(encoding="utf-8").splitlines()
            for line in lines:
                raw_url = line.strip()
                if not raw_url or raw_url.startswith("#"):
                    continue
                meta = infer_board_metadata(raw_url)
                upsert_source_board(meta, conn=conn)
                links_count += 1
        except Exception as exc:
            log.error("Failed migrating links from %s: %s", lpath, exc)

    active_boards = get_active_source_boards(conn=conn)
    return {
        "curated_imported": curated_count,
        "links_imported": links_count,
        "total_active": len(active_boards),
    }
