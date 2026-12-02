"""
Unit and integration tests for Backend Filters, Query Logic, and API Endpoints.
Covers:
- Continuous experience interval overlap
- Multi-currency salary conversion
- Student mode & degree filtering
- Location preferences & remote eligibility
- Sorting options ('newest', 'date', 'salary', 'experience', 'relevant')
- Query parameter aliases and dual route mounting (/api/jobs and /api/v1/jobs)
"""
import pytest
import sys
import asyncio
from datetime import datetime, timezone, timedelta
from pathlib import Path

# Ensure backend directory is in sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models.job import NormalizedJob, SalaryRange
from app.services.filters import apply_filters, sort_jobs, to_usd, from_usd, get_annualized_salary_usd, get_job_experience_range
from app.db.database import init_db, search_jobs_from_db, upsert_job, get_connection
from app.main import app, get_jobs


def test_currency_conversion():
    assert to_usd(100, "USD") == 100.0
    # 85 INR per USD -> 8500 INR = 100 USD
    assert round(to_usd(8500, "INR"), 2) == 100.0
    assert round(from_usd(100, "INR"), 2) == 8500.0
    # 1 EUR = 1.08 USD
    assert round(to_usd(100, "EUR"), 2) == 108.0


def test_experience_range_detection():
    j1 = NormalizedJob(title="Junior Dev", company_name="Co", company_domain="co.com", apply_url="http://co.com", min_exp=1.0, max_exp=3.0)
    low, high, mentioned = get_job_experience_range(j1)
    assert mentioned is True
    assert low == 1.0
    assert high == 3.0

    j2 = NormalizedJob(title="Dev", company_name="Co", company_domain="co.com", apply_url="http://co.com")
    low2, high2, mentioned2 = get_job_experience_range(j2)
    assert mentioned2 is False


def test_continuous_experience_overlap():
    # Job requires 3 to 6 years exp
    j_mid = NormalizedJob(title="Mid Dev", company_name="CoA", company_domain="coa.com", apply_url="http://coa.com", min_exp=3.0, max_exp=6.0)
    # Job requires 0 to 2 years exp
    j_entry = NormalizedJob(title="Entry Dev", company_name="CoB", company_domain="cob.com", apply_url="http://cob.com", min_exp=0.0, max_exp=2.0)
    # Job unmentioned exp
    j_unmentioned = NormalizedJob(title="Dev", company_name="CoC", company_domain="coc.com", apply_url="http://coc.com")

    jobs = [j_mid, j_entry, j_unmentioned]

    # Filter: candidate has 2 to 4 years experience
    # Overlap with j_mid: eff_min(3) <= c_max(4) and eff_max(6) >= c_min(2) -> TRUE
    # Overlap with j_entry: eff_min(0) <= c_max(4) and eff_max(2) >= c_min(2) -> TRUE
    res = apply_filters(jobs, min_exp=2.0, max_exp=4.0, include_unmentioned_exp=False)
    assert len(res) == 2
    comps = {j.company_name for j in res}
    assert comps == {"CoA", "CoB"}

    # Filter: candidate has 5 to 8 years experience
    # Overlap with j_mid: 3 <= 8 and 6 >= 5 -> TRUE
    # Overlap with j_entry: 0 <= 8 and 2 >= 5 -> FALSE
    res_sr = apply_filters(jobs, min_exp=5.0, max_exp=8.0, include_unmentioned_exp=False)
    assert len(res_sr) == 1
    assert res_sr[0].company_name == "CoA"

    # include_unmentioned_exp = True
    res_with_unmentioned = apply_filters(jobs, min_exp=5.0, max_exp=8.0, include_unmentioned_exp=True)
    assert len(res_with_unmentioned) == 2
    assert {j.company_name for j in res_with_unmentioned} == {"CoA", "CoC"}


def test_salary_filters_and_currency():
    # USD 150k yearly
    j_usd = NormalizedJob(title="Staff", company_name="Co1", company_domain="co1.com", apply_url="http://co1.com", salary=SalaryRange(min=150000, max=180000, currency="USD"))
    # INR 8,500,000 (~100,000 USD) yearly
    j_inr = NormalizedJob(title="Lead", company_name="Co2", company_domain="co2.com", apply_url="http://co2.com", salary=SalaryRange(min=8500000, max=10000000, currency="INR"))
    # No salary disclosed
    j_none = NormalizedJob(title="Dev", company_name="Co3", company_domain="co3.com", apply_url="http://co3.com")

    jobs = [j_usd, j_inr, j_none]

    # Filter: min_salary 120,000 USD, include_unmentioned_salary=False
    res1 = apply_filters(jobs, min_salary=120000, currency="USD", include_unmentioned_salary=False)
    assert len(res1) == 1
    assert res1[0].company_name == "Co1"

    # Filter in INR: min_salary 6,000,000 INR (~70k USD)
    res2 = apply_filters(jobs, min_salary=6000000, currency="INR", include_unmentioned_salary=False)
    assert len(res2) == 2
    assert {j.company_name for j in res2} == {"Co1", "Co2"}

    # Include unmentioned salary = True
    res3 = apply_filters(jobs, min_salary=120000, currency="USD", include_unmentioned_salary=True)
    assert len(res3) == 2
    assert {j.company_name for j in res3} == {"Co1", "Co3"}


def test_student_and_degrees_filtering():
    j_intern = NormalizedJob(
        title="Software Engineer Intern - Summer 2025",
        company_name="Google",
        company_domain="google.com",
        apply_url="http://google.com/intern",
        is_student_eligible=True,
        job_type="internship",
        graduation_years_eligible=[2025, 2026],
        degree_requirements=["Bachelors", "Masters"],
    )
    j_senior = NormalizedJob(
        title="Senior Infrastructure Engineer",
        company_name="Google",
        company_domain="google.com",
        apply_url="http://google.com/sr",
        min_exp=6.0,
        max_exp=10.0,
        job_type="full-time",
    )

    jobs = [j_intern, j_senior]

    # Student filter active
    res = apply_filters(jobs, is_student=True, strict_student_matching=True)
    assert len(res) == 1
    assert res[0].company_name == "Google" and "Intern" in res[0].title

    # Graduation year filter
    res_grad = apply_filters(jobs, is_student=True, graduation_years=[2025])
    assert len(res_grad) == 1

    res_grad_mismatch = apply_filters(jobs, is_student=True, graduation_years=[2028], strict_student_matching=True)
    assert len(res_grad_mismatch) == 0


def test_locations_and_remote():
    j_remote = NormalizedJob(title="Remote Dev", company_name="CoA", company_domain="coa.com", apply_url="http://coa.com", work_setup="remote", is_remote_eligible=True)
    j_sf = NormalizedJob(title="SF Dev", company_name="CoB", company_domain="cob.com", apply_url="http://cob.com", city="San Francisco", state="CA", country="USA")
    j_ny = NormalizedJob(title="NY Dev", company_name="CoC", company_domain="coc.com", apply_url="http://coc.com", city="New York", state="NY", country="USA")

    jobs = [j_remote, j_sf, j_ny]

    # Locations matching
    res_loc = apply_filters(jobs, locations=["San Francisco"])
    assert len(res_loc) == 1
    assert res_loc[0].company_name == "CoB"

    # Locations with remote_eligible=True
    res_loc_remote = apply_filters(jobs, locations=["San Francisco"], remote_eligible=True)
    assert len(res_loc_remote) == 2
    assert {j.company_name for j in res_loc_remote} == {"CoA", "CoB"}

    # remote_only=True
    res_remote_only = apply_filters(jobs, remote_only=True)
    assert len(res_remote_only) == 1
    assert res_remote_only[0].company_name == "CoA"


def test_sorting_options():
    now = datetime.now(timezone.utc)
    j1 = NormalizedJob(
        title="Job 1", company_name="C1", company_domain="c1.com", apply_url="http://c1.com",
        posted_at=(now - timedelta(days=5)).isoformat(),
        min_exp=2.0,
        salary=SalaryRange(min=100000, max=120000, currency="USD"),
        skills=["Python", "FastAPI"],
    )
    j2 = NormalizedJob(
        title="Job 2", company_name="C2", company_domain="c2.com", apply_url="http://c2.com",
        posted_at=now.isoformat(),
        min_exp=5.0,
        salary=SalaryRange(min=200000, max=250000, currency="USD"),
        skills=["React", "TypeScript"],
    )
    j3 = NormalizedJob(
        title="Job 3", company_name="C3", company_domain="c3.com", apply_url="http://c3.com",
        posted_at=(now - timedelta(days=1)).isoformat(),
        min_exp=0.0,
        salary=SalaryRange(min=50000, max=70000, currency="USD"),
        skills=["Python", "PostgreSQL", "Docker"],
    )

    jobs = [j1, j2, j3]

    # Date / Newest
    by_date = sort_jobs(jobs, sort_by="date")
    assert [j.company_name for j in by_date] == ["C2", "C3", "C1"]

    # Salary descending
    by_sal = sort_jobs(jobs, sort_by="salary")
    assert [j.company_name for j in by_sal] == ["C2", "C1", "C3"]

    # Experience ascending
    by_exp = sort_jobs(jobs, sort_by="experience")
    assert [j.company_name for j in by_exp] == ["C3", "C1", "C2"]

    # Relevant: Python matching
    by_rel = sort_jobs(jobs, sort_by="relevant", user_skills=["Python", "Docker"])
    # j3 has 2 matches (Python, Docker), j1 has 1 match (Python), j2 has 0
    assert by_rel[0].company_name == "C3"
    assert by_rel[1].company_name == "C1"
    assert by_rel[2].company_name == "C2"


def test_database_and_main_endpoint_aliases():
    init_db()
    with get_connection() as conn:
        conn.execute("DELETE FROM jobs WHERE company_name = 'Google' AND title LIKE 'Alias Test Engineer%'")
        conn.commit()

    # Insert test job
    test_job = NormalizedJob(
        title="Alias Test Engineer",
        company_name="Google",
        company_domain="google.com",
        apply_url="https://careers.google.com/alias-test",
        work_setup="on-site",
        job_type="full-time",
        experience_level="mid",
        min_exp=3.0,
        max_exp=5.0,
        salary=SalaryRange(min=160000, max=210000, currency="USD"),
        skills=["Python", "Go"],
    )
    upsert_job(test_job)

    # Test search_jobs_from_db with aliases and filters
    res_db, total = search_jobs_from_db(
        organisations=["Google"],
        work_setups=["on-site"],
        job_types=["full-time"],
        min_exp=2.0,
        max_exp=4.0,
        min_salary=150000,
        currency="USD",
        sort_by="salary",
    )
    assert total >= 1
    found = any(j["title"] == "Alias Test Engineer" for j in res_db)
    assert found is True

    # Test get_jobs FastAPI endpoint handler directly
    loop = asyncio.new_event_loop()
    try:
        resp = loop.run_until_complete(
            get_jobs(
                organisations="Google",
                employment_type="Full-time",
                work_arrangement="Onsite",
                min_exp=2.0,
                max_exp=6.0,
                sort_by="experience",
            )
        )
        assert "data" in resp
        assert "pagination" in resp
        assert resp["pagination"]["page"] == 1
    finally:
        loop.close()

    # Verify FastAPI routes
    routes = {r.path for r in app.routes if hasattr(r, "path")}
    assert "/api/jobs" in routes
    assert "/api/v1/jobs" in routes
    assert "/api/jobs/{job_id}" in routes
    assert "/api/v1/jobs/{job_id}" in routes
