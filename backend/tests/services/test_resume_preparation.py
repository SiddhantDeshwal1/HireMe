"""Content preparation must not invent or save candidate claims."""
import asyncio
from copy import deepcopy
import json
import uuid

from fastapi import FastAPI
from app.core.auth import create_access_token
from app.db.database import create_user
from app.services.resume_preparation import prepare_resume
from app.api.v1.resume_prep import router


def test_only_confirmed_relevant_facts_are_selected_without_rewriting():
    facts = [
        {"id": "p", "kind": "project", "title": "Inventory", "description": "Built an inventory system.", "skills": ["Postgres"], "confirmed": True},
        {"id": "u", "kind": "skill", "title": "Kubernetes", "skills": [], "confirmed": False},
        {"id": "x", "kind": "skill", "title": "Java", "skills": [], "confirmed": True},
    ]
    profile = {"resumeText": "Original resume\nPython experience", "resumeSkills": ["Python"]}
    before = deepcopy((facts, profile))
    result = prepare_resume({"id": "job", "title": "Engineer", "skills": ["Python", "PostgreSQL", "Kubernetes", "Go"]}, {"facts": facts}, profile)
    assert [fact["factId"] for fact in result["selectedFacts"]] == ["p"]
    assert result["selectedFacts"][0]["description"] == facts[0]["description"]
    assert result["coverage"] == {"present": ["Python"], "omitted": ["PostgreSQL"], "unconfirmed": ["Kubernetes"], "missing": ["Go"]}
    assert result["originalResumeText"] == profile["resumeText"]
    assert "Kubernetes" not in result["draftText"]
    assert "Java" not in result["draftText"]
    assert (facts, profile) == before


def test_missing_information_produces_no_invented_content_or_score():
    result = prepare_resume({"id": "job"}, {}, {})
    assert result["draftText"] == ""
    assert result["selectedFacts"] == []
    assert {d["code"] for d in result["diagnostics"]} == {"no_resume_text", "no_job_skills"}
    assert "score" not in result
    assert "ats_score" not in result
    assert "atsScore" not in result
    assert "hireme_resume_coverage" in result


def test_diagnostics_reports_structure_and_coverage_label():
    job = {"id": "eng-1", "title": "Senior Engineer", "skills": ["Python", "FastAPI", "Postgres", "Docker"]}
    facts = [
        {"id": "f1", "kind": "project", "title": "API Gateway", "skills": ["FastAPI"], "confirmed": True},
        {"id": "f2", "kind": "certification", "title": "Docker Certified", "skills": ["Docker"], "confirmed": False},
    ]
    profile = {
        "resumeText": "Experienced Developer (dev@example.com). Built high-scale services using Python. Optimized query latency by 40% and scaled backend to 100k users.",
        "resumeSkills": ["Python"],
    }
    result = prepare_resume(job, {"facts": facts}, profile)

    # 1. Coverage metric is labeled hireme_resume_coverage (never ATS score)
    assert "hireme_resume_coverage" in result
    assert "score" not in result
    assert "ats_score" not in result
    assert "atsScore" not in result
    assert result["hireme_resume_coverage"]["percentage"] == 25.0  # 1 of 4 skills present
    assert result["hireme_resume_coverage"]["present_count"] == 1
    assert result["hireme_resume_coverage"]["total_skills"] == 4

    # 2. Check the 3 distinct reports in diagnostics
    diag = result["diagnostics"]
    assert "document_readability" in diag
    assert "requirement_coverage" in diag
    assert "writing_quality" in diag

    # Report 1: document_readability
    readability = diag["document_readability"]
    assert readability["text_extracted"] is True
    assert readability["email_detected"] is True
    assert readability["encoding_clean"] is True
    assert readability["status"] == "pass"
    assert readability["issues"] == []

    # Report 2: requirement_coverage
    req_cov = diag["requirement_coverage"]
    assert "hireme_resume_coverage" in req_cov
    assert req_cov["present"] == ["Python"]
    assert req_cov["omitted"] == ["FastAPI"]
    assert req_cov["unconfirmed"] == ["Docker"]
    assert req_cov["missing"] == ["Postgres"]

    # Report 3: writing_quality
    wq = diag["writing_quality"]
    assert wq["word_count"] > 15
    assert "built" in wq["action_verbs"]
    assert "optimized" in wq["action_verbs"]
    assert "scaled" in wq["action_verbs"]
    assert any("40%" in m for m in wq["quantifiable_metrics"])
    assert any("100k users" in m for m in wq["quantifiable_metrics"])


def test_diagnostics_detects_encoding_issues_and_missing_email():
    job = {"id": "j", "skills": ["Python"]}
    profile = {
        "resumeText": "Broken text \ufffd without any contact address here.",
        "resumeSkills": [],
    }
    result = prepare_resume(job, {"facts": []}, profile)
    diag = result["diagnostics"]
    readability = diag["document_readability"]
    assert readability["email_detected"] is False
    assert readability["encoding_clean"] is False
    assert {i["code"] for i in readability["issues"]} == {"email_not_detected", "unreadable_characters"}



def request(payload, token=None, path="/api/v1/resumes/prepare", method="POST", query=b""):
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
        return {"type": "http.request", "body": json.dumps(payload).encode(), "more_body": False}
    async def send(message):
        messages.append(message)
    asyncio.run(app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
                     "path": path, "raw_path": path.encode(), "query_string": query, "root_path": "",
                     "headers": headers, "server": ("testserver", 80), "client": ("127.0.0.1", 1234)}, receive, send))
    return next(m["status"] for m in messages if m["type"] == "http.response.start"), json.loads(b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body"))


def test_endpoint_requires_authentication():
    assert request({"jobId": "job"})[0] == 401


def test_endpoint_uses_session_owner_and_rejects_owner_injection(monkeypatch):
    import app.api.v1.resume_prep as api
    username = "resume_" + uuid.uuid4().hex
    create_user(username, password_hash="unused", email=username + "@example.com", name=username, role="user")
    token = create_access_token({"sub": username})
    seen = []
    monkeypatch.setattr(api, "get_job_by_id", lambda _: {"id": "job", "skills": []})
    monkeypatch.setattr(api, "get_career_profile", lambda owner: seen.append(owner) or {"facts": []})
    monkeypatch.setattr(api, "get_or_create_user_profile", lambda owner: seen.append(owner) or {"resumeText": "Owner resume"})
    status, result = request({"jobId": "job"}, token)
    assert status == 200
    assert seen == [username, username]
    assert result["originalResumeText"] == "Owner resume"
    assert request({"jobId": "job", "username": "victim"}, token)[0] == 422
    monkeypatch.setattr(api, "get_job_by_id", lambda _: None)
    assert request({"jobId": "missing"}, token)[0] == 404


def test_reviewed_version_endpoint_is_owner_scoped(monkeypatch):
    import app.api.v1.resume_prep as api
    username = "resume_version_" + uuid.uuid4().hex
    other = "resume_version_" + uuid.uuid4().hex
    for owner in (username, other):
        create_user(owner, password_hash="unused", email=owner + "@example.com", name=owner, role="user")
    token = create_access_token({"sub": username})
    other_token = create_access_token({"sub": other})
    monkeypatch.setattr(api, "get_job_by_id", lambda _: {"id": "job", "title": "Engineer", "skills": []})
    monkeypatch.setattr(api, "get_career_profile", lambda _: {"facts": []})
    monkeypatch.setattr(api, "get_or_create_user_profile", lambda _: {"resumeText": "Ada Lovelace"})
    path = "/api/v1/resumes/versions"
    body = {"jobId": "job", "reviewedText": "Ada Lovelace\nEngineer", "template": "classic", "reviewed": True}
    status, version = request(body, token, path)
    assert status == 201
    assert version["reviewedText"] == body["reviewedText"]
    assert request(body | {"reviewed": False}, token, path)[0] == 422
    assert request({}, other_token, f"{path}/{version['id']}", "GET")[0] == 404
    assert request({}, token, f"{path}/{version['id']}", "GET")[0] == 200
