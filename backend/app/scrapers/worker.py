"""
HireMe Background Worker & Live Telemetry Engine
================================================
Runs periodically every six hours by default and supports on-demand live scraping,
structured activity logging for admin dashboards, live telemetry, and
dynamic career link ingestion.
"""
from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
import logging
import os
import random
import threading
import time
from typing import Any
from urllib.parse import urlparse

from app.core.config import SITES_DIR
from app.scrapers import get_scraper_for_url, is_supported_career_url, REGISTRY
from app.scrapers.base import SearchFilters
from app.models.job import NormalizedJob
from app.db.database import (
    init_db,
    upsert_jobs,
    cleanup_expired_jobs,
    get_db_stats,
    get_active_jobs_for_verification,
    mark_job_dead,
    get_connection,
)
from app.core.cache import cache
from curl_cffi import requests
from app.services.logo_pipeline import ensure_company_logo, sync_board_logos

log = logging.getLogger(__name__)

LINKS_FILE = SITES_DIR / "links.txt"
NEW_LINKS_FILE = SITES_DIR / "new_links.txt"
def _positive_env(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        return min(maximum, max(minimum, int(os.getenv(name, str(default)))))
    except ValueError:
        return default


PERIOD_SECS = _positive_env("SCRAPE_INTERVAL_SECONDS", 21600, 1800, 86400)
SCRAPE_MAX_PAGES = _positive_env("SCRAPE_MAX_PAGES", 10, 1, 100)
_scrape_lock = asyncio.Lock()


def _next_poll_seconds() -> int:
    """Wake no later than the shortest configured board interval."""
    try:
        from app.db.source_registry import get_active_source_boards
        intervals = [max(1, int(board.get("crawl_interval_minutes") or 360)) * 60
                     for board in get_active_source_boards()]
        return min(PERIOD_SECS, min(intervals)) if intervals else PERIOD_SECS
    except Exception:
        log.exception("Could not calculate the next board poll interval")
        return PERIOD_SECS


# ── Activity Logger & Telemetry ───────────────────────────────────────────────

class ScraperLogEntry:
    def __init__(
        self,
        company: str,
        level: str,
        message: str,
        new_jobs: int = 0,
        total_scraped: int = 0,
        duration_ms: int = 0,
    ) -> None:
        self.id = f"log_{int(time.time() * 1000)}_{random.randint(100, 999)}"
        self.timestamp = datetime.now(timezone.utc).isoformat()
        self.company = company
        self.level = level  # 'info' | 'success' | 'warn' | 'error'
        self.message = message
        self.new_jobs = new_jobs
        self.total_scraped = total_scraped
        self.duration_ms = duration_ms

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "company": self.company,
            "level": self.level,
            "message": self.message,
            "newJobs": self.new_jobs,
            "totalScraped": self.total_scraped,
            "durationMs": self.duration_ms,
        }


class WorkerTelemetry:
    def __init__(self) -> None:
        self.last_sync: datetime | None = None
        self.next_sync: datetime | None = None
        self.total_scraped_all_time: int = 0
        self.scrapers_active: int = 0
        self.is_scraping_now: bool = False
        self.last_cycle_duration_secs: float = 0.0
        self.last_cycle_new_jobs: int = 0
        self.active_sites_count: int = 0
        self._logs: deque[dict[str, Any]] = deque(maxlen=200)
        self.site_statuses: dict[str, dict[str, Any]] = {}

    def log(
        self,
        company: str,
        level: str,
        message: str,
        new_jobs: int = 0,
        total_scraped: int = 0,
        duration_ms: int = 0,
    ) -> None:
        entry = ScraperLogEntry(company, level, message, new_jobs, total_scraped, duration_ms)
        self._logs.appendleft(entry.to_dict())
        log.info("[%s] %s", company.upper(), message)

    def get_recent_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        return list(self._logs)[:limit]

    def seconds_until_next_sync(self) -> int:
        if not self.next_sync:
            return PERIOD_SECS
        now = datetime.now(timezone.utc)
        diff = int((self.next_sync - now).total_seconds())
        return max(0, diff)


worker_telemetry = WorkerTelemetry()


# ── Link Management ────────────────────────────────────────────────────────────

def read_links() -> list[str]:
    """
    Read active site URLs from get_active_source_boards(),
    falling back to links.txt if the registry is empty.
    """
    try:
        from app.db.source_registry import get_active_source_boards, init_source_registry_db
        init_source_registry_db()
        boards = get_active_source_boards()
        if boards:
            urls = [b["source_url"] for b in boards if b.get("source_url")]
            if urls:
                return urls
    except Exception as exc:
        log.warning("Could not read active boards from source_registry: %s", exc)

    if not LINKS_FILE.exists():
        log.warning("links.txt not found at %s", LINKS_FILE)
        return []
    lines = LINKS_FILE.read_text(encoding="utf-8").splitlines()
    return [ln.strip() for ln in lines if ln.strip() and not ln.strip().startswith("#")]


def _consume_future_exception(fut: asyncio.Future[Any]) -> None:
    if fut.cancelled():
        return
    exc = fut.exception()
    if exc is not None:
        log.debug("Background logo scrape failed: %s", exc)


def _schedule_logo_scrape(company_name: str, domain: str = "", board_url: str = "") -> None:
    """Trigger company logo scraping without blocking the caller."""
    try:
        loop = asyncio.get_running_loop()
        future = loop.run_in_executor(None, ensure_company_logo, company_name, domain, board_url)
        future.add_done_callback(_consume_future_exception)
    except RuntimeError:
        threading.Thread(
            target=ensure_company_logo,
            args=(company_name, domain, board_url),
            daemon=True,
        ).start()


def add_career_link(url: str) -> dict[str, Any]:
    """
    Add a new career site URL to the pipeline.
    If scraper adapter is recognized, adds to links.txt and triggers live scrape.
    Otherwise appends to new_links.txt for automated configuration.
    """
    cleaned = url.strip().strip('"').strip("'")
    if not cleaned.startswith("http://") and not cleaned.startswith("https://"):
        cleaned = f"https://{cleaned}"

    host = urlparse(cleaned).netloc.lower()
    is_known = is_supported_career_url(cleaned)

    if is_known:
        meta: dict[str, Any] = {}
        try:
            from app.db.source_registry import infer_board_metadata, upsert_source_board
            meta = infer_board_metadata(cleaned)
            upsert_source_board(meta)
        except Exception as exc:
            log.warning("Could not upsert %s into source_registry: %s", cleaned, exc)

        active_links = read_links()
        if cleaned not in active_links:
            LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)
            with open(LINKS_FILE, "a", encoding="utf-8") as f:
                f.write(f"\n{cleaned}")
            _schedule_logo_scrape(
                meta.get("employer_name") or meta.get("board_identifier") or host,
                "",
                cleaned,
            )
            worker_telemetry.log(
                "System", "success",
                f"Added recognized link {cleaned} directly to active scraping rotation."
            )
            return {
                "success": True,
                "status": "active",
                "message": f"Career site {host} recognized (ATS Adapter matched)! Added to active links and scraping rotation.",
                "url": cleaned,
                "host": host,
            }
        return {
            "success": True,
            "status": "already_active",
            "message": f"Career site {host} is already in the active tracking rotation.",
            "url": cleaned,
            "host": host,
        }
    else:
        # Save to new_links.txt
        NEW_LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(NEW_LINKS_FILE, "a", encoding="utf-8") as f:
            f.write(f"\n{cleaned}")
        _schedule_logo_scrape(host, "", cleaned)
        worker_telemetry.log(
            "System", "info",
            f"Added new site {host} to new_links.txt for adapter configuration."
        )
        return {
            "success": True,
            "status": "pending_onboarding",
            "message": f"New site {host} queued in new_links.txt. Pipeline adapter mapping registered.",
            "url": cleaned,
            "host": host,
        }


# ── Scraping Execution ─────────────────────────────────────────────────────────

@dataclass
class ScrapeOutcome:
    jobs: list[NormalizedJob]
    site_name: str
    duration_ms: int
    status: str  # success | empty | partial | error
    complete: bool
    error: str | None = None


def _run_scraper_sync(url: str, filters: SearchFilters) -> ScrapeOutcome:
    """
    Run a scraper synchronously in thread pool.
    Only the Ashby adapter currently guarantees a complete board response and
    propagates request/shape errors. Other adapters cap pages or swallow request
    failures, so their returned lists are partial until their contracts improve.
    """
    t0 = time.perf_counter()
    try:
        scraper = get_scraper_for_url(url)
        if scraper is None:
            raise ValueError(f"No scraper registered for URL: {url}")
        jobs = scraper.scrape_jobs(filters)
        if not isinstance(jobs, list):
            raise TypeError("Scraper returned a non-list result")
        duration_ms = int((time.perf_counter() - t0) * 1000)
        scraper_error = getattr(scraper, "last_error", None)
        if scraper_error and not jobs:
            return ScrapeOutcome([], scraper.site_name, duration_ms, "error", False, str(scraper_error))
        complete = scraper.__class__.__name__ == "AshbyJobsScraper"
        status = ("success" if jobs else "empty") if complete else "partial"
        return ScrapeOutcome(jobs, scraper.site_name, duration_ms, status, complete)
    except Exception as exc:
        duration_ms = int((time.perf_counter() - t0) * 1000)
        site_name = getattr(locals().get("scraper"), "site_name", urlparse(url).netloc)
        log.error("[%s] Scraper raised error: %s", site_name.upper(), exc)
        return ScrapeOutcome([], site_name, duration_ms, "error", False, str(exc))


def _persist_board_outcome_sync(
    board: dict[str, Any], outcome: ScrapeOutcome
) -> tuple[int, str, str | None]:
    """Persist scraped jobs, observations, and board absence closures synchronously."""
    url = board["source_url"]
    jobs = outcome.jobs
    site_name = outcome.site_name
    status = outcome.status
    error = outcome.error
    new_count = 0
    try:
        if jobs and status != "error":
            new_count = upsert_jobs(jobs, ttl_days=5)
            from app.services.job_history import record_job_observations
            record_job_observations(jobs, board_url=url)
        if outcome.complete and status != "error":
            from app.services.job_history import record_complete_board_scan
            closed_ids = record_complete_board_scan(url, {job.id for job in jobs})
            for job_id in closed_ids:
                mark_job_dead(job_id, reason="complete_board_absence")
    except Exception as exc:
        log.exception("Could not persist scrape outcome for %s", site_name)
        status = "error"
        error = f"Persistence failed: {exc}"
    return new_count, status, error


async def scrape_all_sites(is_manual: bool = False) -> dict[str, Any]:
    """
    Scrape all sites in links.txt, update live telemetry, log results,
    and persist into SQLite with 5-day TTL.
    """
    if _scrape_lock.locked():
        return {"totalNew": 0, "totalScraped": 0, "durationSecs": 0.0, "status": "already_running"}

    async with _scrape_lock:
        from app.db.source_registry import get_active_source_boards, get_due_source_boards, infer_board_metadata, update_source_board_run_status
        active_boards = get_active_source_boards()
        if active_boards:
            boards = active_boards if is_manual else get_due_source_boards()
        else:
            boards = [infer_board_metadata(url) for url in read_links()]
        if not boards:
            log.warning("No active links in %s", LINKS_FILE)
            return {"totalNew": 0, "totalScraped": 0, "durationSecs": 0.0, "sitesScraped": 0}

        start_time = time.time()
        worker_telemetry.is_scraping_now = True
        worker_telemetry.scrapers_active = min(len(boards), 4)
        worker_telemetry.active_sites_count = len(active_boards) or len(boards)

        worker_telemetry.log(
            "Worker", "info",
            f"{'Manual live scrape' if is_manual else 'Scheduled scrape cycle'} initiated across {len(boards)} career portals."
        )

        filters = SearchFilters(keyword="", max_pages=SCRAPE_MAX_PAGES)
        loop = asyncio.get_running_loop()
        total_new = 0
        total_scraped_cycle = 0
        outcome_counts = {"success": 0, "empty": 0, "partial": 0, "error": 0}
        semaphore = asyncio.Semaphore(4)

        async def run_board(index: int, board: dict[str, Any]) -> tuple[dict[str, Any], ScrapeOutcome]:
            url = board["source_url"]
            parsed_comp = urlparse(url).netloc
            worker_telemetry.site_statuses[url] = {
                "url": url,
                "company": parsed_comp,
                "status": "scraping",
                "lastScrapedAt": datetime.now(timezone.utc).isoformat(),
            }
            try:
                async with semaphore:
                    if index:
                        await asyncio.sleep(random.uniform(1.0, 4.0))
                    outcome = await loop.run_in_executor(None, _run_scraper_sync, url, filters)
            except Exception as exc:
                log.exception("Board task failed unexpectedly for %s", url)
                outcome = ScrapeOutcome([], parsed_comp, 0, "error", False, str(exc))
            return board, outcome

        try:
            tasks = [asyncio.create_task(run_board(index, board)) for index, board in enumerate(boards)]
            for completed in asyncio.as_completed(tasks):
                try:
                    board, outcome = await completed
                except Exception as exc:
                    log.exception("Unexpected error awaiting board task: %s", exc)
                    outcome_counts["error"] += 1
                    continue

                url = board["source_url"]
                jobs = outcome.jobs
                site_name = outcome.site_name
                duration_ms = outcome.duration_ms
                new_count, status, error = await loop.run_in_executor(
                    None, _persist_board_outcome_sync, board, outcome
                )
                outcome.error = error

                try:
                    if jobs and status != "error":
                        total_new += new_count
                        total_scraped_cycle += len(jobs)
                        worker_telemetry.total_scraped_all_time += len(jobs)

                        comp_name = (getattr(jobs[0], "company_name", None) or board.get("employer_name") or site_name or "").strip()
                        comp_domain = (getattr(jobs[0], "company_domain", None) or "").strip()
                        _schedule_logo_scrape(comp_name, comp_domain, url)

                        # Dispatch notification alerts for newly discovered roles
                        if new_count > 0:
                            try:
                                from app.core.notifications import dispatch_job_alerts
                                await loop.run_in_executor(None, dispatch_job_alerts, jobs)
                            except Exception as alert_err:
                                log.warning("Notification alert dispatch error: %s", alert_err)
                        worker_telemetry.log(
                            site_name.capitalize(),
                            "success" if status == "success" else "warn",
                            f"Scraped {len(jobs)} listings (+{new_count} new openings, {len(jobs) - new_count} merged) in {duration_ms}ms.",
                            new_jobs=new_count,
                            total_scraped=len(jobs),
                            duration_ms=duration_ms,
                        )
                        worker_telemetry.site_statuses[url] = {
                            "url": url,
                            "company": site_name.capitalize(),
                            "status": status,
                            "lastScrapedAt": datetime.now(timezone.utc).isoformat(),
                            "lastNewJobs": new_count,
                            "totalFound": len(jobs),
                            "durationMs": duration_ms,
                        }
                    else:
                        worker_telemetry.log(
                            site_name.capitalize(),
                            "error" if status == "error" else "warn",
                            f"Scrape {status}: {error or '0 openings returned'} in {duration_ms}ms.",
                            duration_ms=duration_ms,
                        )
                        worker_telemetry.site_statuses[url] = {
                            "url": url,
                            "company": site_name.capitalize(),
                            "status": status,
                            "lastScrapedAt": datetime.now(timezone.utc).isoformat(),
                            "lastNewJobs": 0,
                            "totalFound": 0,
                            "durationMs": duration_ms,
                        }

                    outcome_counts[status] += 1
                    await loop.run_in_executor(
                        None,
                        partial(
                            update_source_board_run_status,
                            board.get("id") or url,
                            status,
                            error=error,
                            metrics={
                                "jobs_found": len(jobs),
                                "new_jobs": new_count,
                                "duration_ms": duration_ms,
                                "complete": outcome.complete and status != "error",
                            },
                        ),
                    )
                except Exception as exc:
                    log.exception("Failed post-scrape telemetry/status update for %s: %s", site_name, exc)

            # Invalidate query cache and clean up expired jobs only if jobs were scraped
            if total_scraped_cycle > 0:
                cache.invalidate_all()
                await loop.run_in_executor(None, cleanup_expired_jobs)

            # Automated dead-link background verification
            dead_pruned = await loop.run_in_executor(None, verify_dead_links_batch, 5)
            if dead_pruned > 0:
                worker_telemetry.log(
                    "Verifier", "info",
                    f"Automated verifier inspected active listings and pruned {dead_pruned} dead/closed openings."
                )
        finally:
            worker_telemetry.is_scraping_now = False
            worker_telemetry.scrapers_active = 0

        now = datetime.now(timezone.utc)
        duration_secs = round(time.time() - start_time, 2)
        worker_telemetry.last_sync = now
        poll_seconds = _next_poll_seconds()
        worker_telemetry.next_sync = now + timedelta(seconds=poll_seconds)
        worker_telemetry.last_cycle_duration_secs = duration_secs
        worker_telemetry.last_cycle_new_jobs = total_new

        worker_telemetry.log(
            "Worker", "success",
            f"Cycle completed in {duration_secs}s. Total scraped: {total_scraped_cycle} (+{total_new} new). Next sync in {poll_seconds // 60}m.",
            new_jobs=total_new,
            total_scraped=total_scraped_cycle,
            duration_ms=int(duration_secs * 1000),
        )

        return {
            "totalNew": total_new,
            "totalScraped": total_scraped_cycle,
            "durationSecs": duration_secs,
            "sitesScraped": len(boards),
            "outcomes": outcome_counts,
        }


def verify_dead_links_batch(limit: int = 5) -> int:
    """
    Verify active jobs in the database by sending a lightweight HTTP request.
    Marks dead if 404, 410, or redirected to an expired listing notice.
    """
    jobs = get_active_jobs_for_verification(limit=limit)
    if not jobs:
        return 0

    dead_count = 0
    now_iso = datetime.now(timezone.utc).isoformat()
    session = requests.Session(impersonate="chrome120")
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    })

    dead_indicators = (
        "job no longer available",
        "position has been filled",
        "posting has expired",
        "job opening is closed",
        "no longer accepting applications",
        "this job has expired",
    )

    for job in jobs:
        url = job.get("apply_url")
        job_id = job.get("id")
        if not url or not job_id:
            continue

        is_dead = False
        verified = False
        try:
            resp = session.get(url, timeout=7, allow_redirects=True)
            if resp.status_code in (404, 410):
                is_dead = True
                verified = True
            elif resp.status_code == 200:
                text_lower = resp.text[:4000].lower()
                if any(indicator in text_lower for indicator in dead_indicators):
                    is_dead = True
                verified = True
            elif 200 <= resp.status_code < 400:
                verified = True
        except Exception as exc:
            log.debug("Verification probe for %s failed (network error/timeout): %s", url, exc)
            verified = False

        if not verified:
            # Do not update updated_at on network errors or timeouts; keep job in verification queue
            continue

        if is_dead:
            mark_job_dead(job_id, reason="auto_verifier")
            dead_count += 1
            worker_telemetry.log(
                job.get("company_name", "System"),
                "warn",
                f"Automated verifier flagged job {job_id} as dead/closed ({url}).",
            )
        else:
            with get_connection() as conn:
                conn.execute("UPDATE jobs SET updated_at = ? WHERE id = ?", (now_iso, job_id))
                conn.commit()

    if dead_count > 0:
        cache.invalidate_all()
        log.info("Dead link verifier identified and pruned %d dead jobs.", dead_count)

    return dead_count


async def periodic_worker() -> None:
    """Async background loop with a configurable, bounded interval."""
    log.info("HireMe periodic worker loop initialized. Interval: %ds.", PERIOD_SECS)
    init_db()
    try:
        from app.db.source_registry import init_source_registry_db, import_curated_boards_into_registry
        init_source_registry_db()
        import_curated_boards_into_registry()
    except Exception as exc:
        log.warning("Failed to initialize or import curated boards in worker: %s", exc)

    # Kick off non-blocking startup logo sync for configured boards
    try:
        logo_task = asyncio.create_task(sync_board_logos())
        logo_task.add_done_callback(lambda t: None if t.cancelled() else t.exception())
    except Exception as exc:
        log.warning("Failed to schedule startup logo sync: %s", exc)

    # First initial scrape
    worker_telemetry.next_sync = datetime.now(timezone.utc) + timedelta(seconds=_next_poll_seconds())
    while True:
        try:
            log.info("Scheduled scrape cycle starting")
            await scrape_all_sites()
        except Exception as exc:
            log.error("Periodic worker loop encountered error: %s", exc)
            worker_telemetry.log("Worker", "error", f"Scrape loop error: {exc}")

        finally:
            worker_telemetry.is_scraping_now = False
            worker_telemetry.scrapers_active = 0

        try:
            from app.ai.interview.research import purge_expired_interview_assets_and_evidence
            purge_res = purge_expired_interview_assets_and_evidence()
            if purge_res.get("purged_evidence_count") or purge_res.get("purged_audio_count"):
                log.info(
                    "Purged %d expired interview evidence rows and %d expired audio assets.",
                    purge_res.get("purged_evidence_count", 0),
                    purge_res.get("purged_audio_count", 0),
                )
        except Exception as exc:
            log.warning("Interview retention purge failed: %s", exc)

        await asyncio.sleep(_next_poll_seconds())
