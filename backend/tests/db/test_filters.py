"""
Unit and integration tests for HireMe job filtering and sorting logic.
Covers:
- Numeric experience range matching (interval overlap and entry-level vs senior)
- Student filtering (graduation year, optional vs strict mode)
- Multi-currency salary normalization (USD/INR conversion and NULL salary exclusion)
- Preferred locations (up to 4) + remote_eligible handling
- Sorting by date, salary, and relevance
"""
from datetime import datetime, timezone, timedelta
import sys
from pathlib import Path
import pytest

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.models.job import NormalizedJob, SalaryRange
from app.scrapers.base import SearchFilters
from app.services.filters import apply_filters, sort_jobs, to_usd, from_usd, get_job_experience_range


def _make_job(
    id: str,
    title: str = "Software Engineer",
    company: str = "Acme Corp",
    min_exp: float | None = None,
    max_exp: float | None = None,
    experience_level: str = "mid",
    salary_min: float | None = None,
    salary_max: float | None = None,
    currency: str = "USD",
    interval: str = "yearly",
    is_disclosed: bool = True,
    is_student_eligible: bool = False,
    graduation_years: list[int] | None = None,
    city: str | None = "San Francisco",
    state: str | None = "CA",
    country: str = "USA",
    work_setup: str = "on-site",
    is_remote_eligible: bool = False,
    skills: list[str] | None = None,
    job_type: str = "full-time",
    hours_ago: float = 1.0,
) -> NormalizedJob:
    """Helper to build consistent NormalizedJob instances for filter testing."""
    posted_iso = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).isoformat()
    sal = SalaryRange(
        min=salary_min,
        max=salary_max,
        currency=currency,
        interval=interval,
        is_estimated=False,
        is_pay_disclosed=is_disclosed,
    )
    if not is_disclosed:
        sal.is_disclosed = False
        sal.is_pay_disclosed = False

    return NormalizedJob(
        id=id,
        title=title,
        company_name=company,
        company_domain=f"{company.lower().replace(' ', '')}.com",
        apply_url=f"https://{company.lower().replace(' ', '')}.com/jobs/{id}",
        min_exp=min_exp,
        max_exp=max_exp,
        min_experience=min_exp,
        max_experience=max_exp,
        experience_level=experience_level,
        salary=sal,
        is_student_eligible=is_student_eligible,
        student_friendly=is_student_eligible,
        student_eligible=is_student_eligible,
        graduation_years_eligible=graduation_years or [],
        graduation_years=graduation_years or [],
        city=city,
        state=state,
        country=country,
        work_setup=work_setup,
        is_remote_eligible=is_remote_eligible,
        skills=skills or ["Python"],
        job_type=job_type,
        posted_at=posted_iso,
    )


# ── 1. Numeric Experience Range Matching ──────────────────────────────────────

def test_experience_range_overlap_candidate_5_to_7_matches_job_4_to_6():
    """Candidate filtering 5-7 yrs matches job with 4-6 yrs (interval overlap [5, 6])."""
    job_overlapping = _make_job("job-4-6", min_exp=4, max_exp=6)
    job_too_senior = _make_job("job-8-10", min_exp=8, max_exp=10)
    job_too_junior = _make_job("job-1-3", min_exp=1, max_exp=3)

    jobs = [job_overlapping, job_too_senior, job_too_junior]
    sf = SearchFilters(min_exp=5, max_exp=7)

    results = apply_filters(jobs, sf)
    assert len(results) == 1
    assert results[0].id == "job-4-6"

    # Also test passing keyword arguments directly
    kw_results = apply_filters(jobs, min_exp=5, max_exp=7)
    assert len(kw_results) == 1
    assert kw_results[0].id == "job-4-6"


def test_experience_range_candidate_0_to_2_matches_entry_and_excludes_senior():
    """Candidate filtering 0-2 yrs matches entry-level jobs and excludes senior roles."""
    entry_job_explicit = _make_job("entry-1", title="Junior SWE", min_exp=0, max_exp=2, experience_level="entry")
    entry_job_inferred = _make_job("entry-2", title="Associate Dev", min_exp=None, max_exp=None, experience_level="entry")
    senior_job_explicit = _make_job("senior-1", title="Senior SWE", min_exp=5, max_exp=8, experience_level="senior")
    lead_job_explicit = _make_job("lead-1", title="Staff Architect", min_exp=8, max_exp=12, experience_level="lead")

    jobs = [entry_job_explicit, entry_job_inferred, senior_job_explicit, lead_job_explicit]
    sf = SearchFilters(min_exp=0, max_exp=2)

    results = apply_filters(jobs, sf)
    result_ids = {j.id for j in results}

    assert "entry-1" in result_ids
    assert "entry-2" in result_ids
    assert "senior-1" not in result_ids
    assert "lead-1" not in result_ids


# ── 2. Student Filtering ──────────────────────────────────────────────────────

def test_student_filtering_with_graduation_year_2026():
    """Student with graduation year 2026 matches eligible roles and excludes non-matching batches."""
    role_2026 = _make_job(
        "intern-2026",
        title="OpenAI SWE Intern (Summer 2026)",
        job_type="internship",
        is_student_eligible=True,
        graduation_years=[2025, 2026, 2027],
    )
    role_older_batch = _make_job(
        "intern-2024",
        title="Apprentice Software Engineer",
        job_type="internship",
        is_student_eligible=True,
        graduation_years=[2023, 2024],
    )
    regular_senior_role = _make_job(
        "senior-swe",
        title="Senior Backend Engineer",
        is_student_eligible=False,
        min_exp=5,
        max_exp=8,
    )

    jobs = [role_2026, role_older_batch, regular_senior_role]

    sf = SearchFilters(is_student=True, graduation_year=2026, strict_mode=True)
    results = apply_filters(jobs, sf)

    assert len(results) == 1
    assert results[0].id == "intern-2026"


def test_student_filtering_optional_vs_strict_mode():
    """Test student filtering differences between strict and optional modes."""
    intern_job = _make_job(
        "job-intern",
        title="Shopify Associate Frontend Developer",
        job_type="full-time",
        experience_level="entry",
        is_student_eligible=True,
        min_exp=0,
        max_exp=1,
    )
    entry_job_regular = _make_job(
        "job-entry",
        title="Associate Software Engineer",
        job_type="full-time",
        experience_level="entry",
        is_student_eligible=False,
        min_exp=0,
        max_exp=2,
    )
    senior_job = _make_job(
        "job-senior",
        title="Principal Infrastructure Engineer",
        experience_level="senior",
        is_student_eligible=False,
        min_exp=7,
        max_exp=12,
    )

    all_jobs = [intern_job, entry_job_regular, senior_job]

    # Strict mode: ONLY explicitly student-eligible or internship roles allowed
    strict_results = apply_filters(all_jobs, is_student=True, strict_student_matching=True)
    strict_ids = [j.id for j in strict_results]
    assert "job-intern" in strict_ids
    assert "job-entry" not in strict_ids
    assert "job-senior" not in strict_ids

    # Optional / Non-strict mode: entry-level roles (<= 2 yrs) qualify for early career students
    optional_results = apply_filters(all_jobs, is_student=True, strict_student_matching=False)
    opt_ids = [j.id for j in optional_results]
    assert "job-intern" in opt_ids
    assert "job-entry" in opt_ids
    assert "job-senior" not in opt_ids


# ── 3. Multi-Currency Salary Normalization ─────────────────────────────────────

def test_multi_currency_salary_usd_inr_normalization():
    """USD and INR salaries are normalized using the standard 1 USD = 85 INR exchange rate."""
    # 8,500,000 INR = ~100,000 USD
    job_inr_high = _make_job("swiggy-inr-high", salary_min=8_500_000, salary_max=10_200_000, currency="INR")
    # 3,400,000 INR = ~40,000 USD
    job_inr_low = _make_job("startup-inr-low", salary_min=3_400_000, salary_max=4_250_000, currency="INR")
    # 90,000 USD
    job_usd_mid = _make_job("stripe-usd-mid", salary_min=90_000, salary_max=120_000, currency="USD")
    # 130,000 USD
    job_usd_high = _make_job("datadog-usd-high", salary_min=130_000, salary_max=150_000, currency="USD")

    jobs = [job_inr_high, job_inr_low, job_usd_mid, job_usd_high]

    # Filter with USD: min_salary = 80,000 USD
    # Should match: job_inr_high (~100k USD), job_usd_mid (90k USD), job_usd_high (130k USD)
    # Should exclude: job_inr_low (~40k USD)
    usd_results = apply_filters(jobs, min_salary=80_000, currency="USD")
    usd_result_ids = {j.id for j in usd_results}

    assert "swiggy-inr-high" in usd_result_ids
    assert "stripe-usd-mid" in usd_result_ids
    assert "datadog-usd-high" in usd_result_ids
    assert "startup-inr-low" not in usd_result_ids

    # Filter with INR: min_salary = 7,650,000 INR (equivalent to 90,000 USD)
    inr_results = apply_filters(jobs, min_salary=7_650_000, currency="INR")
    inr_result_ids = {j.id for j in inr_results}

    assert "swiggy-inr-high" in inr_result_ids
    assert "stripe-usd-mid" in inr_result_ids
    assert "datadog-usd-high" in inr_result_ids
    assert "startup-inr-low" not in inr_result_ids


def test_include_unmentioned_salary_false_excludes_null():
    """include_unmentioned_salary=False correctly excludes listings with NULL or undisclosed salary."""
    job_with_salary = _make_job("with-salary", salary_min=120_000, salary_max=150_000, is_disclosed=True)
    job_null_salary = _make_job("null-salary", salary_min=None, salary_max=None, is_disclosed=False)

    jobs = [job_with_salary, job_null_salary]

    # When False: NULL salary job must be excluded
    excluded_results = apply_filters(jobs, min_salary=100_000, include_unmentioned_salary=False)
    assert len(excluded_results) == 1
    assert excluded_results[0].id == "with-salary"

    # When True: NULL salary job is retained
    included_results = apply_filters(jobs, min_salary=100_000, include_unmentioned_salary=True)
    assert len(included_results) == 2


# ── 4. Preferred Locations (Up to 4) + Remote Eligible ───────────────────────

def test_preferred_locations_up_to_four_and_remote_eligible():
    """Preferred locations (capped at 4) matches geographical locations and remote_eligible listings."""
    # 4 preferred target locations: SF, NY, London, Bengaluru
    sf_job = _make_job("sf-onsite", city="San Francisco", country="USA", work_setup="on-site", is_remote_eligible=False)
    ny_job = _make_job("ny-hybrid", city="New York", country="USA", work_setup="hybrid", is_remote_eligible=False)
    london_job = _make_job("london-onsite", city="London", country="UK", work_setup="on-site", is_remote_eligible=False)
    bengaluru_job = _make_job("blr-hybrid", city="Bengaluru", country="India", work_setup="hybrid", is_remote_eligible=False)
    
    # Non-preferred location jobs
    tokyo_onsite = _make_job("tokyo-onsite", city="Tokyo", country="Japan", work_setup="on-site", is_remote_eligible=False)
    tokyo_remote = _make_job("tokyo-remote", city="Tokyo", country="Japan", work_setup="on-site", is_remote_eligible=True)
    worldwide_remote = _make_job("remote-anywhere", city=None, country="Global", work_setup="remote", is_remote_eligible=True)

    all_jobs = [sf_job, ny_job, london_job, bengaluru_job, tokyo_onsite, tokyo_remote, worldwide_remote]

    pref_locs = ["San Francisco", "New York", "London", "Bengaluru"]

    # Candidate filtering by locations WITHOUT remote_eligible
    loc_only_results = apply_filters(all_jobs, locations=pref_locs, remote_eligible=False)
    loc_ids = {j.id for j in loc_only_results}

    assert "sf-onsite" in loc_ids
    assert "ny-hybrid" in loc_ids
    assert "london-onsite" in loc_ids
    assert "blr-hybrid" in loc_ids
    assert "tokyo-onsite" not in loc_ids
    assert "tokyo-remote" not in loc_ids

    # Candidate filtering by locations WITH remote_eligible=True
    remote_results = apply_filters(all_jobs, locations=pref_locs, remote_eligible=True)
    remote_ids = {j.id for j in remote_results}

    assert "sf-onsite" in remote_ids
    assert "ny-hybrid" in remote_ids
    assert "tokyo-remote" in remote_ids
    assert "remote-anywhere" in remote_ids
    assert "tokyo-onsite" not in remote_ids


def test_locations_list_supports_unlimited_locations():
    """Ensure that more than 4 locations are evaluated and matched without truncation."""
    loc1 = _make_job("loc-1", city="Boston", country="USA")
    loc2 = _make_job("loc-2", city="Seattle", country="USA")
    loc3 = _make_job("loc-3", city="Austin", country="USA")
    loc4 = _make_job("loc-4", city="Denver", country="USA")
    loc5 = _make_job("loc-5", city="Miami", country="USA")

    jobs = [loc1, loc2, loc3, loc4, loc5]

    # Provide 5 locations: all 5 should be matched
    five_locs = ["Boston", "Seattle", "Austin", "Denver", "Miami"]
    results = apply_filters(jobs, locations=five_locs)
    result_ids = {j.id for j in results}

    assert "loc-1" in result_ids
    assert "loc-2" in result_ids
    assert "loc-3" in result_ids
    assert "loc-4" in result_ids
    assert "loc-5" in result_ids


# ── 5. Sorting by Date, Relevance, and Salary ─────────────────────────────────

def test_sorting_by_date():
    """Sort by date / newest orders jobs newest first."""
    job_new = _make_job("job-new", hours_ago=1.0)
    job_mid = _make_job("job-mid", hours_ago=12.0)
    job_old = _make_job("job-old", hours_ago=48.0)

    unsorted = [job_mid, job_old, job_new]
    sorted_date = sort_jobs(unsorted, sort_by="date")
    assert [j.id for j in sorted_date] == ["job-new", "job-mid", "job-old"]

    sorted_newest = sort_jobs(unsorted, sort_by="newest")
    assert [j.id for j in sorted_newest] == ["job-new", "job-mid", "job-old"]


def test_sorting_by_salary():
    """Sort by salary converts hourly and currencies to annualized USD, placing unmentioned salaries last."""
    # Hourly $150/hr = $300,000/yr USD
    job_hourly = _make_job("job-hourly-300k", salary_min=150, salary_max=150, interval="hourly", currency="USD")
    # Yearly $210,000 USD
    job_yearly = _make_job("job-yearly-210k", salary_min=210_000, salary_max=210_000, interval="yearly", currency="USD")
    # 12,750,000 INR = ~$150,000 USD
    job_inr = _make_job("job-inr-150k", salary_min=12_750_000, salary_max=12_750_000, interval="yearly", currency="INR")
    # Undisclosed / NULL salary
    job_undisclosed = _make_job("job-null-sal", salary_min=None, salary_max=None, is_disclosed=False)

    unsorted = [job_inr, job_undisclosed, job_hourly, job_yearly]
    sorted_sal = sort_jobs(unsorted, sort_by="salary")

    # Expected order: $300k (hourly) > $210k (yearly) > $150k (inr) > undisclosed
    assert [j.id for j in sorted_sal] == [
        "job-hourly-300k",
        "job-yearly-210k",
        "job-inr-150k",
        "job-null-sal",
    ]


def test_sorting_by_relevance():
    """Sort by relevance ranks jobs with greater candidate skill overlap highest."""
    user_skills = ["TypeScript", "React", "Next.js"]

    job_3_matches = _make_job("job-3", skills=["TypeScript", "React", "Next.js"], hours_ago=2.0)
    job_1_match = _make_job("job-1", skills=["React", "Django"], hours_ago=2.0)
    job_0_matches = _make_job("job-0", skills=["Rust", "C++"], hours_ago=2.0)

    unsorted = [job_0_matches, job_3_matches, job_1_match]
    sorted_rel = sort_jobs(unsorted, sort_by="relevant", user_skills=user_skills)

    assert [j.id for j in sorted_rel] == ["job-3", "job-1", "job-0"]
