"""Observed listing history. Dates are observations, never inferred posting dates."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from app.db.database import get_connection
from app.models.job import NormalizedJob


def init_history_db() -> None:
    with get_connection() as conn:
        conn.executescript('''
            CREATE TABLE IF NOT EXISTS job_observations (
                source_id TEXT PRIMARY KEY, job_id TEXT NOT NULL,
                source_url TEXT NOT NULL, first_seen TEXT NOT NULL,
                last_checked_at TEXT NOT NULL, snapshot_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_job_observation_job ON job_observations(job_id);
            CREATE TABLE IF NOT EXISTS job_history_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT, job_id TEXT NOT NULL,
                source_id TEXT NOT NULL, event_type TEXT NOT NULL,
                observed_at TEXT NOT NULL, source_url TEXT NOT NULL,
                changed_fields_json TEXT NOT NULL, snapshot_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_job_history_events_job ON job_history_events(job_id, id DESC);
        ''')
        columns = {row['name'] for row in conn.execute('PRAGMA table_info(job_observations)')}
        if 'board_url' not in columns:
            conn.execute('ALTER TABLE job_observations ADD COLUMN board_url TEXT')
        if 'consecutive_absences' not in columns:
            conn.execute('ALTER TABLE job_observations ADD COLUMN consecutive_absences INTEGER NOT NULL DEFAULT 0')
        if 'is_closed' not in columns:
            conn.execute('ALTER TABLE job_observations ADD COLUMN is_closed INTEGER NOT NULL DEFAULT 0')
        conn.execute('CREATE INDEX IF NOT EXISTS idx_job_observation_board ON job_observations(board_url)')


def record_job_observations(
    jobs: list[NormalizedJob], observed_at: str | None = None, board_url: str | None = None
) -> None:
    """Call after successful upsert; absent listings are deliberately untouched."""
    init_history_db()
    now = observed_at or datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        for job in jobs:
            # Existing storage can merge source IDs; associate history with its canonical ID.
            canonical = conn.execute('SELECT id FROM jobs WHERE id = ?', (job.id,)).fetchone()
            if canonical is None:
                canonical = conn.execute('SELECT id FROM jobs WHERE company_domain = ? AND apply_url = ? LIMIT 1', (job.company_domain, job.apply_url)).fetchone()
            job_id = canonical['id'] if canonical else job.id
            snapshot = {
                'title': job.title, 'description': job.description_markdown,
                'location': {'city': job.city, 'state': job.state, 'country': job.country, 'locations': job.locations},
                'workSetup': job.work_setup, 'salary': job.salary.to_dict(),
                'applyUrl': job.apply_url, 'isDead': job.is_dead,
            }
            encoded = json.dumps(snapshot, sort_keys=True)
            prior = conn.execute('SELECT * FROM job_observations WHERE source_id = ?', (job.id,)).fetchone()
            prior_snapshot = json.loads(prior['snapshot_json']) if prior else {}
            changed = [] if not prior else [k for k, v in snapshot.items() if prior_snapshot.get(k) != v and k != 'isDead']
            if prior is None or changed:
                conn.execute('INSERT INTO job_history_events(job_id,source_id,event_type,observed_at,source_url,changed_fields_json,snapshot_json) VALUES (?,?,?,?,?,?,?)',
                             (job_id, job.id, 'first_seen' if prior is None else 'changed', now, job.apply_url, json.dumps(changed), encoded))
            if prior is not None and prior['is_closed']:
                conn.execute('INSERT INTO job_history_events(job_id,source_id,event_type,observed_at,source_url,changed_fields_json,snapshot_json) VALUES (?,?,?,?,?,?,?)',
                             (job_id, job.id, 'reopened', now, job.apply_url, '[]', encoded))
            conn.execute('''INSERT INTO job_observations(source_id,job_id,source_url,first_seen,last_checked_at,snapshot_json,board_url,consecutive_absences,is_closed)
                VALUES (?,?,?,?,?,?,?,?,0) ON CONFLICT(source_id) DO UPDATE SET job_id=excluded.job_id,
                source_url=excluded.source_url,last_checked_at=excluded.last_checked_at,snapshot_json=excluded.snapshot_json,
                board_url=COALESCE(excluded.board_url,job_observations.board_url),consecutive_absences=0,is_closed=0''',
                         (job.id, job_id, job.apply_url, now, now, encoded, board_url, 0))


def record_complete_board_scan(
    board_url: str, present_source_ids: set[str], observed_at: str | None = None
) -> list[str]:
    """Close listings missing from two consecutive authoritative full-board scans.

    Call only after a complete, successful board result has been persisted.
    Partial and failed runs must never reach this function.
    """
    if not board_url:
        raise ValueError('board_url is required for closure tracking')
    init_history_db()
    now = observed_at or datetime.now(timezone.utc).isoformat()
    closed_job_ids = []
    with get_connection() as conn:
        rows = conn.execute('SELECT * FROM job_observations WHERE board_url = ?', (board_url,)).fetchall()
        for row in rows:
            if row['source_id'] in present_source_ids or row['is_closed']:
                continue
            count = row['consecutive_absences'] + 1
            conn.execute('UPDATE job_observations SET consecutive_absences = ?, last_checked_at = ? WHERE source_id = ?',
                         (count, now, row['source_id']))
            if count < 2:
                continue
            snapshot = json.loads(row['snapshot_json'])
            snapshot['isDead'] = True
            encoded = json.dumps(snapshot, sort_keys=True)
            conn.execute('UPDATE job_observations SET is_closed = 1, snapshot_json = ? WHERE source_id = ?',
                         (encoded, row['source_id']))
            conn.execute('INSERT INTO job_history_events(job_id,source_id,event_type,observed_at,source_url,changed_fields_json,snapshot_json) VALUES (?,?,?,?,?,?,?)',
                         (row['job_id'], row['source_id'], 'closed', now, row['source_url'], '[]', encoded))
            still_open = conn.execute(
                'SELECT 1 FROM job_observations WHERE job_id = ? AND is_closed = 0 LIMIT 1',
                (row['job_id'],),
            ).fetchone()
            if still_open is None:
                closed_job_ids.append(row['job_id'])
    return closed_job_ids


def get_job_history(job_id: str) -> dict:
    init_history_db()
    with get_connection() as conn:
        dates = conn.execute('SELECT MIN(first_seen) AS first_seen, MAX(last_checked_at) AS last_checked_at FROM job_observations WHERE job_id = ?', (job_id,)).fetchone()
        events = conn.execute('SELECT * FROM job_history_events WHERE job_id = ? ORDER BY id DESC LIMIT 100', (job_id,)).fetchall()
    return {
        'jobId': job_id, 'firstSeen': dates['first_seen'], 'lastCheckedAt': dates['last_checked_at'],
        'events': [{'type': e['event_type'], 'observedAt': e['observed_at'], 'sourceUrl': e['source_url'], 'changedFields': json.loads(e['changed_fields_json'])} for e in events],
    }
