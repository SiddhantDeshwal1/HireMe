"""Ownership, lifecycle, identity and complete ranking regressions."""
from datetime import datetime, timedelta, timezone
import uuid

import pytest

from tests.api.test_account_endpoints import accounts, request
from app.db.database import (get_connection, get_job_by_id, get_saved_job_ids_for_user,
                      record_job_application, search_jobs_from_db, upsert_job)
from app.models.job import JobSource, NormalizedJob, SalaryRange


@pytest.mark.parametrize('method,path,payload', [
    ('GET', '/api/v1/user/saved-jobs?username=admin', None),
    ('POST', '/api/v1/user/saved-jobs/example?username=admin', None),
    ('DELETE', '/api/v1/user/saved-jobs/example?username=admin', None),
])
def test_saved_jobs_require_auth(method, path, payload):
    assert request(method, path, payload=payload)[0] == 401


def test_saved_job_username_cannot_select_other_account(accounts):
    owner, other = accounts['owner'], accounts['other']
    job = uuid.uuid4().hex
    path = f'/api/v1/user/saved-jobs/{job}?username={other["username"]}'
    assert request('POST', path, token=owner['token'])[0] == 201
    assert job in get_saved_job_ids_for_user(owner['username'])
    assert job not in get_saved_job_ids_for_user(other['username'])
    assert request('DELETE', path, token=other['token'])[0] == 200
    assert job in get_saved_job_ids_for_user(owner['username'])


@pytest.mark.parametrize('method,path,payload', [
    ('GET', '/api/v1/admin/webhooks', None),
    ('POST', '/api/v1/admin/webhooks', {'name':'test','platform':'discord','url':'https://example.com/hook'}),
    ('DELETE', '/api/v1/admin/webhooks/example', None),
    ('POST', '/api/v1/admin/webhooks/test', {'name':'test','platform':'discord','url':'https://example.com/hook'}),
    ('POST', '/api/cache/clear', None),
])
def test_administration_requires_admin(accounts, method, path, payload):
    assert request(method, path, payload=payload)[0] == 401
    assert request(method, path, token=accounts['owner']['token'], payload=payload)[0] == 403


def test_application_status_is_owned_validated_and_audited(accounts):
    owner, other = accounts['owner'], accounts['other']
    app = record_job_application(owner['username'], {'jobId':'status-test','jobTitle':'Role','companyName':'Employer','applyUrl':'https://example.com'})
    path = f'/api/v1/user/applications/{app["id"]}'
    assert request('PATCH', path, payload={'status':'screening'})[0] == 401
    assert request('PATCH', path, token=other['token'], payload={'status':'screening'})[0] == 404
    assert request('PATCH', path, token=owner['token'], payload={'status':'invented'})[0] == 422
    for value in ['screening', 'interviewing', 'offered', 'accepted']:
        status, body = request('PATCH', path, token=owner['token'], payload={'status':value})
        assert status == 200
        assert body['application']['status'] == ('offer' if value == 'offered' else value)
    with get_connection() as conn:
        rows = conn.execute('SELECT status FROM application_status_events WHERE application_id = ? ORDER BY created_at', (app['id'],)).fetchall()
    assert [r['status'] for r in rows] == ['screening','interviewing','offer','accepted']


def make_job(company, identifier, **kwargs):
    return NormalizedJob(id=identifier, title='Software Engineer', company_name=company,
                         company_domain=f'{company}.example', apply_url=f'https://{company}.example/jobs/{identifier}',
                         sources=[JobSource('greenhouse', f'https://{company}.example/jobs/{identifier}', identifier, datetime.now(timezone.utc).isoformat())], **kwargs)


def test_distinct_requisitions_survive_and_same_source_refreshes():
    company = 'dedup' + uuid.uuid4().hex
    first, second = make_job(company, uuid.uuid4().hex), make_job(company, uuid.uuid4().hex)
    assert upsert_job(first)
    assert upsert_job(second)
    original_id = first.id
    first.id = uuid.uuid4().hex  # adapter changed its internal naming, same source
    first.salary = SalaryRange(min=100000, max=150000)
    first.description_markdown = 'Updated description'
    assert not upsert_job(first)
    assert get_job_by_id(original_id)['salary']['min'] == 100000
    assert get_job_by_id(original_id)['descriptionMarkdown'] == 'Updated description'
    assert get_job_by_id(second.id) is not None


def test_ranking_searches_beyond_first_200_candidates():
    company = 'ranking' + uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    for index in range(201):
        job = make_job(company, uuid.uuid4().hex, skills=['Rust'] if index == 200 else ['Python'], posted_at=(now-timedelta(minutes=index)).isoformat())
        upsert_job(job)
        if index == 200:
            expected = job.id
    jobs, count = search_jobs_from_db(companies=[company], resume_skills=['Rust'], match_resume=True, limit=10)
    assert count == 201
    assert jobs[0]['id'] == expected
