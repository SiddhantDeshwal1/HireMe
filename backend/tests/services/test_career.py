"""Career evidence must remain account-owned and conservative."""
import asyncio
import json
import uuid

import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from app.core.auth import create_access_token
from app.services.career import assess_job, generate_confirmation_question, get_career_profile, resume_coverage, save_career_profile
from app.api.v1.career import CareerFact, CareerProfileUpdate, router
from app.db.database import create_user


def profile(**constraints):
    return {"facts": [], "constraints": constraints}


def check(description, **constraints):
    result = assess_job({"descriptionMarkdown": description, "skills": []}, profile(**constraints), [])
    return {item["criterion"]: item for item in result["eligibility"]}


def test_coverage_recovers_omitted_confirmed_experience_without_inventing_skills():
    facts = [
        {"kind": "project", "skills": ["Postgres"], "confirmed": True},
        {"kind": "skill", "title": "Kubernetes", "confirmed": False},
    ]
    assert resume_coverage(["Python", "PostgreSQL", "Kubernetes", "Go", "python"], facts, ["Python"]) == {
        "present": ["Python"], "omitted": ["PostgreSQL"], "unconfirmed": ["Kubernetes"], "missing": ["Go"],
    }


def test_unknown_sponsorship_and_remote_are_not_global_eligibility():
    checks = check("Remote Python role. Offices in India and USA.", country="India", requiresSponsorship=True)
    assert checks["sponsorship"]["status"] == "unknown"
    assert checks["residency"]["status"] == "unknown"


def test_explicit_restrictions_have_original_evidence():
    checks = check("No visa sponsorship available. Candidates must reside in the United States. Minimum 3 years of experience.",
                   country="India", requiresSponsorship=True, maxExperience=2)
    assert all(item["status"] == "conflicts" for item in checks.values())
    assert checks["residency"]["evidence"] == "Candidates must reside in the United States."


def test_available_sponsorship_is_not_guaranteed_individual_eligibility():
    assert check("Visa sponsorship is available.", requiresSponsorship=True)["sponsorship"]["status"] == "needs_confirmation"


def test_contradictory_sponsorship_needs_confirmation():
    assert check("Visa sponsorship is available. No sponsorship.", requiresSponsorship=True)["sponsorship"]["status"] == "needs_confirmation"


@pytest.mark.parametrize("text", ["Minimum 3 years preferred.", "Ideally at least 5 years.", "3 years of experience is a bonus."])
def test_preferred_experience_is_not_mandatory(text):
    assert check(text, maxExperience=0)["experience"]["status"] == "unknown"


@pytest.mark.parametrize("text", [
    "Candidates must reside in India or Canada.",
    "Candidates must reside in India or be willing to relocate.",
    "Applicants based in India are encouraged to apply.",
])
def test_ambiguous_residency_does_not_exclude(text):
    assert check(text, country="Germany")["residency"]["status"] == "unknown"


def test_missing_candidate_constraints_ask_for_confirmation():
    checks = check("No sponsorship. Must reside in India. At least 2 years experience.")
    assert all(item["status"] == "needs_confirmation" for item in checks.values())


def test_validation_rejects_duplicates_and_owner_injection():
    fact = {"id": "one", "kind": "skill", "title": "Python"}
    with pytest.raises(ValidationError):
        CareerProfileUpdate(facts=[fact, fact])
    with pytest.raises(ValidationError):
        CareerProfileUpdate(username="someone_else")
    with pytest.raises(ValidationError):
        CareerProfileUpdate(constraints={"maxExperience": -1})


def request(method, path, token=None, payload=None):
    app = FastAPI()
    app.include_router(router)
    messages = []
    headers = [(b"content-type", b"application/json")]
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))

    delivered = False

    async def receive():
        nonlocal delivered
        if delivered:
            return {"type": "http.disconnect"}
        delivered = True
        return {"type": "http.request", "body": json.dumps(payload).encode() if payload is not None else b"", "more_body": False}

    async def send(message):
        messages.append(message)

    async def run():
        await app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                   "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
                   "root_path": "", "headers": headers, "server": ("testserver", 80), "client": ("127.0.0.1", 1234)}, receive, send)
    asyncio.run(run())
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    return status, json.loads(b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body"))


@pytest.mark.parametrize("method,path", [("GET", "/api/v1/career-profile"), ("PUT", "/api/v1/career-profile"), ("GET", "/api/v1/jobs/unknown/assessment")])
def test_routes_reject_unauthenticated_requests(method, path):
    assert request(method, path, payload={} if method == "PUT" else None)[0] == 401


def test_profile_persistence_and_account_isolation():
    names = [f"career_{uuid.uuid4().hex}" for _ in range(2)]
    for name in names:
        create_user(name, password_hash="unused", email=f"{name}@example.com", name=name, role="user")
    token = create_access_token({"sub": names[0], "role": "user"})
    payload = {"facts": [{"id": "project", "kind": "project", "title": "Inventory", "skills": ["Python"], "confirmed": True}],
               "constraints": {"country": "India", "requiresSponsorship": True, "maxExperience": 2}}
    status, saved = request("PUT", "/api/v1/career-profile", token, payload)
    assert status == 200
    assert saved["facts"][0]["title"] == "Inventory"
    assert request("GET", "/api/v1/career-profile", token)[1] == saved
    assert get_career_profile(names[1])["facts"] == []
    assert request("GET", "/api/v1/jobs/missing-job/assessment", token)[0] == 404
    assert request("PUT", "/api/v1/career-profile", token, {"username": names[1]})[0] == 422


def test_career_fact_certification_and_structured_employment():
    fact = CareerFact(
        id="cert-1",
        kind="certification",
        title="AWS Solutions Architect",
        description="Passed exam with 920 score",
        skills=["AWS", "Cloud"],
        confirmed=True,
        company_name="Amazon Web Services",
        role_title="Solutions Architect",
        start_date="2022-01",
        end_date="2025-01",
    )
    assert fact.kind == "certification"
    assert fact.company_name == "Amazon Web Services"
    assert fact.companyName == "Amazon Web Services"
    assert fact.role_title == "Solutions Architect"
    assert fact.roleTitle == "Solutions Architect"
    assert fact.start_date == "2022-01"
    assert fact.end_date == "2025-01"

    # Also test camelCase input normalization
    fact2 = CareerFact(
        id="exp-1",
        kind="experience",
        title="Staff Engineer",
        companyName="Stripe",
        roleTitle="Staff Software Engineer",
        startDate="2020-03",
        endDate="2023-08",
    )
    assert fact2.company_name == "Stripe"
    assert fact2.role_title == "Staff Software Engineer"
    assert fact2.start_date == "2020-03"
    assert fact2.end_date == "2023-08"


def test_generate_confirmation_question():
    facts = [
        {
            "id": "proj-1",
            "kind": "project",
            "title": "Inventory Management System",
            "description": "Fullstack app",
            "skills": ["Postgres", "Redis"],
            "confirmed": False,
        },
        {
            "id": "exp-1",
            "kind": "experience",
            "title": "Backend Developer",
            "company_name": "Acme Corp",
            "role_title": "Senior Engineer",
            "skills": ["Kubernetes", "Docker"],
            "confirmed": False,
        },
    ]

    # Category 3 unconfirmed skill matched to a project
    q1 = generate_confirmation_question("Redis", facts)
    assert "Redis" in q1
    assert "Inventory Management System" in q1

    # Category 3 unconfirmed skill matched to experience with role and company
    q2 = generate_confirmation_question("Docker", facts)
    assert "Docker" in q2
    assert "Senior Engineer" in q2
    assert "Acme Corp" in q2

    # Unconfirmed skill not directly in facts list
    q3 = generate_confirmation_question("GraphQL", facts)
    assert "GraphQL" in q3

    # Empty facts
    q4 = generate_confirmation_question("Python", [])
    assert "Python" in q4
