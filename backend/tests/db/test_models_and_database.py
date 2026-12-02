"""
Tests for Data Models, Database Migrations, and Salary Normalization.
"""
import uuid
import pytest
from app.models.job import NormalizedJob, SalaryRange
from app.models.user import UserPreferences, UserProfile, ProfileUpdateRequest
from app.db.database import (
    init_db,
    get_connection,
    upsert_job,
    get_job_by_id,
    normalize_salary_to_usd,
    get_or_create_user_profile,
    update_user_profile,
)


def test_salary_range_disclosure():
    """Verify SalaryRange is_disclosed defaults to False unless min or max provided."""
    s_empty = SalaryRange()
    assert s_empty.is_disclosed is False
    assert s_empty.to_dict()["isDisclosed"] is False

    s_min = SalaryRange(min=90000)
    assert s_min.is_disclosed is True
    assert s_min.to_dict()["isDisclosed"] is True

    s_max = SalaryRange(max=150000)
    assert s_max.is_disclosed is True
    assert s_max.to_dict()["isDisclosed"] is True


def test_normalized_job_to_api_dict_backwards_compatibility():
    """Verify NormalizedJob exports both new fields and legacy keys."""
    job = NormalizedJob(
        title="Software Engineer Intern",
        company_name="TechCorp",
        company_domain="techcorp.com",
        apply_url="https://techcorp.com/apply/1",
        min_exp=0.0,
        max_exp=1.0,
        is_student_eligible=True,
        accepts_pursuing_degree=True,
        graduation_years_eligible=[2025, 2026],
        degree_requirements=["BS Computer Science"],
        organization_name="TechCorp Engineering",
        salary=SalaryRange(min=45, max=55, interval="hourly"),
    )
    d = job.to_api_dict()

    # New fields
    assert d["minExp"] == 0.0
    assert d["maxExp"] == 1.0
    assert d["isStudentEligible"] is True
    assert d["acceptsPursuingDegree"] is True
    assert d["graduationYears"] == [2025, 2026]
    assert d["degreeRequirements"] == ["BS Computer Science"]
    assert d["organizationName"] == "TechCorp Engineering"
    assert d["salaryIsDisclosed"] is True

    # Legacy keys
    assert "experienceLevel" in d
    assert "salary" in d
    assert "location" in d
    assert "workSetup" in d
    assert "jobType" in d
    assert "applyUrl" in d
    assert "sources" in d
    assert d["salary"]["min"] == 45
    assert d["salary"]["max"] == 55
    assert d["salary"]["interval"] == "hourly"
    assert d["salary"]["isDisclosed"] is True


def test_normalize_salary_to_usd():
    """Verify salary normalization across intervals and currencies."""
    # Yearly USD
    assert normalize_salary_to_usd(120000, "yearly", "USD") == 120000.0

    # Hourly USD (2080 hours/year)
    assert normalize_salary_to_usd(50, "hourly", "USD") == 104000.0

    # Monthly USD (12 months/year)
    assert normalize_salary_to_usd(10000, "monthly", "USD") == 120000.0

    # CAD to USD (0.74 rate)
    assert normalize_salary_to_usd(100000, "yearly", "CAD") == 74000.0

    # None handling
    assert normalize_salary_to_usd(None) is None


def test_database_migrations_and_indexes():
    """Verify automated schema migration adds all new columns and performance indexes."""
    init_db()
    with get_connection() as conn:
        job_cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        expected_job_cols = {
            "min_exp", "max_exp", "salary_min_usd", "salary_max_usd",
            "salary_is_disclosed", "is_student_eligible", "accepts_pursuing_degree",
            "graduation_years_json", "degree_requirements_json", "locations_json",
            "organization_name", "basic_qualifications_json", "preferred_qualifications_json",
        }
        for col in expected_job_cols:
            assert col in job_cols, f"Column {col} missing in jobs table"

        profile_cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_profiles)").fetchall()}
        expected_profile_cols = {"is_student", "pursuing_degree", "degree_level", "graduation_year"}
        for col in expected_profile_cols:
            assert col in profile_cols, f"Column {col} missing in user_profiles table"

        indexes = {r["name"] for r in conn.execute("PRAGMA index_list(jobs)").fetchall()}
        expected_indexes = {
            "idx_jobs_exp_range",
            "idx_jobs_salary_usd",
            "idx_jobs_student",
            "idx_jobs_pay_disclosed",
            "idx_jobs_org",
        }
        for idx in expected_indexes:
            assert idx in indexes, f"Index {idx} missing on jobs table"


def test_job_upsert_and_row_to_dict_qualification_fields():
    """Verify upserting a NormalizedJob saves and retrieves new columns correctly."""
    init_db()
    uid = uuid.uuid4().hex[:8]
    job_id = f"test-qual-{uid}"
    job = NormalizedJob(
        id=job_id,
        title=f"Junior Cloud Architect {uid}",
        company_name=f"CloudScale {uid}",
        company_domain=f"cloudscale-{uid}.io",
        apply_url=f"https://cloudscale-{uid}.io/apply/arch",
        min_exp=1.0,
        max_exp=3.0,
        is_student_eligible=False,
        accepts_pursuing_degree=False,
        graduation_years_eligible=[2024, 2025],
        degree_requirements=["BS Software Engineering", "BS Computer Science"],
        organization_name=f"CloudScale Infrastructure {uid}",
        salary=SalaryRange(min=60, max=80, interval="hourly", currency="USD"),
    )

    success = upsert_job(job)
    assert success is True

    retrieved = get_job_by_id(job_id)
    assert retrieved is not None
    assert retrieved["minExp"] == 1.0
    assert retrieved["maxExp"] == 3.0
    assert retrieved["isStudentEligible"] is False
    assert retrieved["acceptsPursuingDegree"] is False
    assert retrieved["graduationYears"] == [2024, 2025]
    assert retrieved["degreeRequirements"] == ["BS Software Engineering", "BS Computer Science"]
    assert retrieved["organizationName"] == f"CloudScale Infrastructure {uid}"
    assert retrieved["salaryIsDisclosed"] is True
    assert retrieved["salaryMinUsd"] == 60 * 2080.0
    assert retrieved["salaryMaxUsd"] == 80 * 2080.0
    assert retrieved["salary"]["isDisclosed"] is True


def test_user_preferences_and_profile_student_fields():
    """Verify student and degree fields on UserPreferences and user profile endpoints."""
    prefs = UserPreferences(
        isStudent=True,
        pursuingDegree=True,
        degreeLevel="Bachelors",
        graduationYear=2026,
    )
    assert prefs.is_student is True
    assert prefs.pursuing_degree is True
    assert prefs.degree_level == "Bachelors"
    assert prefs.graduation_year == 2026

    # Test update_user_profile
    test_user = f"student_{uuid.uuid4().hex[:6]}"
    get_or_create_user_profile(test_user)

    updated = update_user_profile(test_user, {
        "isStudent": True,
        "pursuingDegree": True,
        "degreeLevel": "Masters",
        "graduationYear": 2027,
    })

    assert updated["isStudent"] is True
    assert updated["pursuingDegree"] is True
    assert updated["degreeLevel"] == "Masters"
    assert updated["graduationYear"] == 2027
