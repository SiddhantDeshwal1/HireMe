from uuid import uuid4
from tests.api.test_account_endpoints import request
from app.models.job import NormalizedJob
from app.services.job_history import record_job_observations, record_complete_board_scan, get_job_history


def job():
    return NormalizedJob(id=str(uuid4()), title='Analyst', company_name='History Test',
                         company_domain='example.com', apply_url='https://example.com/job',
                         description_markdown='Original requirements')


def test_history_preserves_first_seen_and_records_material_changes():
    item = job()
    record_job_observations([item], '2026-01-01T00:00:00+00:00')
    record_job_observations([item], '2026-01-02T00:00:00+00:00')
    history = get_job_history(item.id)
    assert history['firstSeen'] == '2026-01-01T00:00:00+00:00'
    assert history['lastCheckedAt'] == '2026-01-02T00:00:00+00:00'
    assert len(history['events']) == 1
    item.description_markdown = 'Changed requirements'
    record_job_observations([item], '2026-01-03T00:00:00+00:00')
    history = get_job_history(item.id)
    assert history['events'][0]['type'] == 'changed'
    assert history['events'][0]['changedFields'] == ['description']
    assert history['firstSeen'] == '2026-01-01T00:00:00+00:00'


def test_empty_or_partial_batch_does_not_close_missing_jobs():
    item = job()
    record_job_observations([item], '2026-01-01T00:00:00+00:00')
    record_job_observations([], '2026-01-02T00:00:00+00:00')
    record_job_observations([job()], '2026-01-03T00:00:00+00:00')
    history = get_job_history(item.id)
    assert history['lastCheckedAt'] == '2026-01-01T00:00:00+00:00'
    assert [e['type'] for e in history['events']] == ['first_seen']


def test_history_survives_job_expiry_and_missing_jobs_return_404():
    item = job()
    record_job_observations([item])
    assert request('GET', f'/api/v1/jobs/{item.id}/history')[0] == 200
    assert request('GET', '/api/v1/jobs/does-not-exist/history')[0] == 404


def test_no_history_invents_no_observation_dates():
    history = get_job_history(str(uuid4()))
    assert history['firstSeen'] is None
    assert history['lastCheckedAt'] is None
    assert history['events'] == []


def test_closure_requires_two_complete_absences_and_reappearance_reopens():
    item = job()
    board = f'https://jobs.ashbyhq.com/history-{uuid4()}'
    record_job_observations([item], '2026-02-01T00:00:00+00:00', board_url=board)
    assert record_complete_board_scan(board, set(), '2026-02-02T00:00:00+00:00') == []
    assert [e['type'] for e in get_job_history(item.id)['events']] == ['first_seen']
    assert record_complete_board_scan(board, set(), '2026-02-03T00:00:00+00:00') == [item.id]
    assert [e['type'] for e in get_job_history(item.id)['events']] == ['closed', 'first_seen']
    assert record_complete_board_scan(board, set(), '2026-02-04T00:00:00+00:00') == []
    record_job_observations([item], '2026-02-05T00:00:00+00:00', board_url=board)
    assert [e['type'] for e in get_job_history(item.id)['events']] == ['reopened', 'closed', 'first_seen']


def test_partial_observations_do_not_count_as_missing_and_presence_resets_absences():
    item = job()
    board = f'https://jobs.ashbyhq.com/history-{uuid4()}'
    record_job_observations([item], board_url=board)
    record_complete_board_scan(board, set())
    # A partial batch records what it saw but never calls completion.
    record_job_observations([], board_url=board)
    record_job_observations([item], board_url=board)
    assert record_complete_board_scan(board, set()) == []
    assert [e['type'] for e in get_job_history(item.id)['events']] == ['first_seen']
