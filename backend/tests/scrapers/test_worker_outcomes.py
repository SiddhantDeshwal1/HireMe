"""Worker run classification and per-board scheduling without network calls."""
import asyncio
from uuid import uuid4

import app.scrapers.worker as worker
from app.db.database import init_db, get_connection
from app.scrapers.base import SearchFilters
from app.db.source_registry import init_source_registry_db, upsert_source_board


def test_scraper_result_only_claims_completeness_for_authoritative_adapter(monkeypatch):
    class AshbyJobsScraper:
        site_name = 'ashby-test'
        def scrape_jobs(self, filters):
            return []

    class GreenhouseJobsScraper:
        site_name = 'greenhouse-test'
        def scrape_jobs(self, filters):
            return []

    monkeypatch.setattr(worker, 'get_scraper_for_url', lambda url: AshbyJobsScraper())
    result = worker._run_scraper_sync('https://example.com/ashby', SearchFilters())
    assert (result.status, result.complete) == ('empty', True)

    monkeypatch.setattr(worker, 'get_scraper_for_url', lambda url: GreenhouseJobsScraper())
    result = worker._run_scraper_sync('https://example.com/greenhouse', SearchFilters())
    assert (result.status, result.complete) == ('partial', False)

    monkeypatch.setattr(worker, 'get_scraper_for_url', lambda url: None)
    result = worker._run_scraper_sync('https://example.com/unknown', SearchFilters())
    assert (result.status, result.complete) == ('error', False)


def test_scheduler_wakes_for_shortest_board_interval(monkeypatch):
    monkeypatch.setattr('app.db.source_registry.get_active_source_boards',
                        lambda: [{'crawl_interval_minutes': 45}, {'crawl_interval_minutes': 180}])
    assert worker._next_poll_seconds() == min(worker.PERIOD_SECS, 45 * 60)


def test_scheduled_run_skips_not_due_board_and_manual_empty_records_outcome(monkeypatch):
    init_db()
    init_source_registry_db()
    token = uuid4().hex
    url = f'https://jobs.ashbyhq.com/{token}'
    board_id = upsert_source_board({'source_url': url, 'employer_name': token,
                                    'adapter_type': 'ashby', 'board_identifier': token})
    board = {'id': board_id, 'source_url': url}
    monkeypatch.setattr('app.db.source_registry.get_active_source_boards', lambda: [board])
    monkeypatch.setattr('app.db.source_registry.get_due_source_boards', lambda: [])
    monkeypatch.setattr(worker, '_run_scraper_sync', lambda *_: worker.ScrapeOutcome([], token, 2, 'empty', True))
    monkeypatch.setattr(worker, 'cleanup_expired_jobs', lambda: None)
    monkeypatch.setattr(worker, 'verify_dead_links_batch', lambda _: 0)
    # This sandbox's event loop does not wake for thread-pool completions;
    # execute the mocked scraper inline while preserving the awaitable contract.
    def inline_executor(loop, executor, function, *args):
        future = loop.create_future()
        future.set_result(function(*args))
        return future
    monkeypatch.setattr(asyncio.BaseEventLoop, 'run_in_executor', inline_executor)

    scheduled = asyncio.run(worker.scrape_all_sites())
    assert scheduled['sitesScraped'] == 0
    with get_connection() as conn:
        assert conn.execute('SELECT last_run_at FROM source_boards WHERE id = ?', (board_id,)).fetchone()['last_run_at'] is None

    manual = asyncio.run(worker.scrape_all_sites(is_manual=True))
    assert manual['outcomes']['empty'] == 1
    with get_connection() as conn:
        row = conn.execute('SELECT last_status, last_run_at FROM source_boards WHERE id = ?', (board_id,)).fetchone()
    assert row['last_status'] == 'empty'
    assert row['last_run_at'] is not None

    monkeypatch.setattr(worker, '_run_scraper_sync', lambda *_: worker.ScrapeOutcome([], token, 3, 'partial', False))
    partial = asyncio.run(worker.scrape_all_sites(is_manual=True))
    assert partial['outcomes']['partial'] == 1
    with get_connection() as conn:
        assert conn.execute('SELECT last_status FROM source_boards WHERE id = ?', (board_id,)).fetchone()['last_status'] == 'partial'

    monkeypatch.setattr(worker, '_run_scraper_sync', lambda *_: worker.ScrapeOutcome([], token, 4, 'error', False, 'timeout'))
    failed = asyncio.run(worker.scrape_all_sites(is_manual=True))
    assert failed['outcomes']['error'] == 1
    with get_connection() as conn:
        row = conn.execute('SELECT last_status, error_count FROM source_boards WHERE id = ?', (board_id,)).fetchone()
    assert row['last_status'] == 'error'
    assert row['error_count'] == 1
