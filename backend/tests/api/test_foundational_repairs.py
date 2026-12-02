"""Unit and integration tests for Foundational API, Matching Engine & Database Repairs."""
import json
import pytest
from datetime import datetime, timezone
from fastapi import FastAPI
from app.db.database import (
    init_db,
    get_connection,
    get_job_by_id,
    record_job_application,
    get_user_job_applications,
    search_jobs_from_db,
    upsert_job,
)
from app.services.job_history import init_history_db, record_job_observations
from app.services.matching_engine import calculate_match_score, calculate_composite_match_score
import app.main as main


@pytest.fixture(autouse=True)
def setup_db():
    init_db()
    init_history_db()


def test_record_job_application_stores_description_snapshot():
    username = "test_user_snapshot"
    job_id = "test_job_snap_001"

    # First, upsert a job with description
    job_payload = {
        "id": job_id,
        "title": "Senior Backend Engineer",
        "company_name": "TestCorp",
        "company_domain": "testcorp.com",
        "description_markdown": "We are seeking a senior Python and PostgreSQL specialist.",
        "skills": ["Python", "PostgreSQL"],
        "apply_url": "https://testcorp.com/apply",
    }
    upsert_job(job_payload)

    # Record application without explicitly passing snapshot; it should look it up automatically
    app_data = {
        "jobId": job_id,
        "jobTitle": "Senior Backend Engineer",
        "companyName": "TestCorp",
        "applyUrl": "https://testcorp.com/apply",
    }
    app = record_job_application(username, app_data)
    assert app is not None
    assert "description_snapshot" in app
    assert "senior Python and PostgreSQL specialist" in app["description_snapshot"]

    # Also test passing explicit description snapshot
    custom_app_data = {
        "jobId": "test_job_snap_custom",
        "jobTitle": "Frontend Engineer",
        "companyName": "OtherCorp",
        "applyUrl": "https://othercorp.com/apply",
        "descriptionSnapshot": "Custom snapshot text at time of application.",
    }
    custom_app = record_job_application(username, custom_app_data)
    assert custom_app["description_snapshot"] == "Custom snapshot text at time of application."


def test_get_job_by_id_falls_back_to_job_observations_for_expired_jobs():
    init_history_db()
    expired_job_id = "expired_pruned_job_999"

    # Ensure it's not in the main jobs table
    with get_connection() as conn:
        conn.execute("DELETE FROM jobs WHERE id = ?", (expired_job_id,))
        now = datetime.now(timezone.utc).isoformat()
        snapshot = {
            "title": "Expired Cloud Architect",
            "description": "Designing distributed systems on AWS and Kubernetes.",
            "location": {"city": "Seattle", "state": "WA", "country": "USA", "locations": ["Seattle, WA"]},
            "workSetup": "remote",
            "salary": {"min": 150000, "max": 200000, "currency": "USD", "interval": "yearly", "isEstimated": False, "isDisclosed": True},
            "applyUrl": "https://cloudcorp.com/jobs/999",
            "isDead": True,
        }
        conn.execute(
            """INSERT INTO job_observations (source_id, job_id, source_url, first_seen, last_checked_at, snapshot_json)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (expired_job_id, expired_job_id, "https://cloudcorp.com/jobs/999", now, now, json.dumps(snapshot))
        )
        conn.commit()

    # get_job_by_id should NOT return None, it should fall back to job_observations
    fallback_job = get_job_by_id(expired_job_id)
    assert fallback_job is not None
    assert fallback_job["id"] == expired_job_id
    assert fallback_job["title"] == "Expired Cloud Architect"
    assert fallback_job["workSetup"] == "remote"
    assert "AWS" in fallback_job["skills"]
    assert fallback_job["isDead"] is True
    assert fallback_job.get("isArchived") is True


def test_search_jobs_with_candidate_preferences_scores_and_ranks():
    # Insert two test jobs with different skill requirements
    job_python = {
        "id": "job_python_perf",
        "title": "Senior Python Developer",
        "company_name": "PythonHQ",
        "company_domain": "pythonhq.com",
        "description_markdown": "Seeking Python and FastAPI developer with remote setup.",
        "skills": ["Python", "FastAPI"],
        "work_setup": "remote",
        "experience_level": "senior",
        "salary": {"min": 120000, "max": 150000, "currency": "USD", "interval": "yearly", "is_estimated": False},
        "apply_url": "https://pythonhq.com/jobs/1",
    }
    job_java = {
        "id": "job_java_perf",
        "title": "Java Spring Developer",
        "company_name": "JavaCorp",
        "company_domain": "javacorp.com",
        "description_markdown": "Seeking Java Spring developer on-site.",
        "skills": ["Java", "Spring Boot"],
        "work_setup": "on-site",
        "experience_level": "entry",
        "salary": {"min": 60000, "max": 80000, "currency": "USD", "interval": "yearly", "is_estimated": False},
        "apply_url": "https://javacorp.com/jobs/2",
    }
    upsert_job(job_python)
    upsert_job(job_java)

    candidate_profile = {
        "skills": ["Python", "FastAPI"],
        "targetRoles": ["Python Developer"],
        "experienceLevels": ["senior"],
        "workSetups": ["remote"],
        "minSalary": 100000,
    }

    jobs, total = search_jobs_from_db(
        candidate_profile=candidate_profile,
        companies=["PythonHQ", "JavaCorp"],
        sort_by="relevant",
        limit=10,
    )
    assert total >= 2
    # Ensure scores are attached
    assert "compositeScore" in jobs[0]
    assert "matchBreakdown" in jobs[0]
    assert "matchReasons" in jobs[0]

    # Python job should rank higher than Java job for Python candidate
    found_python = next((j for j in jobs if j["id"] == "job_python_perf"), None)
    found_java = next((j for j in jobs if j["id"] == "job_java_perf"), None)
    assert found_python is not None
    assert found_java is not None
    assert found_python["compositeScore"] > found_java["compositeScore"]
    assert found_python["matchScore"] >= 75
