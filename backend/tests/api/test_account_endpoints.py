"""HTTP-level account identity regressions without a third-party HTTP client."""
from __future__ import annotations

import asyncio
import json
import uuid
from urllib.parse import urlsplit

import pytest

import app.main as main
from app.core.auth import create_access_token
from app.db.database import create_user, get_or_create_user_profile, get_user_job_applications, record_job_application


def request(method: str, path: str, *, token: str | None = None, payload=None, raw_body: bytes | None = None, content_type: str | None = None):
    """Exercise FastAPI's ASGI dependency resolution, not endpoint functions directly."""
    url = urlsplit(path)
    body = raw_body if raw_body is not None else json.dumps(payload).encode() if payload is not None else b""
    headers = []
    if payload is not None or content_type:
        headers.append((b"content-type", (content_type or "application/json").encode()))
    if token:
        headers.append((b"authorization", f"Bearer {token}".encode()))
    messages = []
    delivered = False

    async def receive():
        nonlocal delivered
        if not delivered:
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    async def run():
        await main.app({
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": method, "scheme": "http", "path": url.path,
            "raw_path": url.path.encode(), "query_string": url.query.encode(),
            "root_path": "", "headers": headers,
            "server": ("testserver", 80), "client": ("127.0.0.1", 1234),
        }, receive, send)

    asyncio.run(run())
    status = next(message["status"] for message in messages if message["type"] == "http.response.start")
    response_body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
    return status, json.loads(response_body) if response_body else None


@pytest.fixture
def accounts():
    suffix = uuid.uuid4().hex[:10]
    users = {}
    for label, role in [("owner", "user"), ("other", "user"), ("admin", "admin")]:
        username = f"endpoint_{label}_{suffix}"
        create_user(username, password_hash="unused-in-token-tests", email=f"{username}@example.com", name=label.capitalize(), role=role)
        users[label] = {"username": username, "token": create_access_token({"sub": username, "role": role})}
    return users


ACCOUNT_REQUESTS = [
    ("GET", "/api/v1/user/profile", None),
    ("PUT", "/api/v1/user/profile", {"firstName": "Changed"}),
    ("GET", "/api/v1/user/applications", None),
    ("POST", "/api/v1/user/applications", {"jobId": "job", "jobTitle": "Role", "companyName": "Company", "applyUrl": "https://example.com/jobs"}),
    ("DELETE", "/api/v1/user/applications/record", None),
    ("POST", "/api/v1/resume/parse", {"resumeText": "Python developer"}),
    ("POST", "/api/v1/resume/upload", None),
    ("GET", "/api/v1/admin/scraper/status", None),
    ("POST", "/api/v1/admin/scraper/trigger", None),
    ("POST", "/api/v1/admin/scraper/add-link", {"url": "https://example.com/careers"}),
]


@pytest.mark.parametrize("method,path,payload", ACCOUNT_REQUESTS)
def test_account_and_admin_endpoints_reject_guests(method, path, payload):
    status, _ = request(method, path, payload=payload)
    assert status == 401


@pytest.mark.parametrize("method,path,payload", ACCOUNT_REQUESTS[-3:])
def test_scraper_admin_endpoints_reject_normal_accounts(accounts, method, path, payload):
    status, _ = request(method, path, token=accounts["owner"]["token"], payload=payload)
    assert status == 403


def test_profile_read_and_update_ignore_other_username(accounts):
    owner, other = accounts["owner"], accounts["other"]
    other_before = get_or_create_user_profile(other["username"])
    url = f'/api/v1/user/profile?username={other["username"]}'
    status, profile = request("GET", url, token=owner["token"])
    assert status == 200
    assert profile["username"] == owner["username"]
    status, profile = request("PUT", url, token=owner["token"], payload={"firstName": "Owner Changed", "resumeSkills": ["Python"]})
    assert status == 200
    assert profile["username"] == owner["username"]
    assert profile["firstName"] == "Owner Changed"
    assert get_or_create_user_profile(other["username"]) == other_before


def test_resume_parse_updates_only_authenticated_account(accounts):
    owner, other = accounts["owner"], accounts["other"]
    other_before = get_or_create_user_profile(other["username"])
    status, body = request("POST", "/api/v1/resume/parse", token=owner["token"], payload={"username": other["username"], "resumeText": "Python and React developer", "fileName": "owner.txt"})
    assert status == 200
    assert body["profile"]["username"] == owner["username"]
    assert "Python" in body["extractedSkills"]
    assert get_or_create_user_profile(other["username"]) == other_before


def test_resume_upload_updates_only_authenticated_account(accounts):
    owner, other = accounts["owner"], accounts["other"]
    other_before = get_or_create_user_profile(other["username"])
    boundary = "hireme-test-upload"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="username"\r\n\r\n{other["username"]}\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="owner.txt"\r\nContent-Type: text/plain\r\n\r\nPython and React developer\r\n'
        f'--{boundary}--\r\n'
    ).encode()
    status, response = request("POST", "/api/v1/resume/upload", token=owner["token"], raw_body=body, content_type=f"multipart/form-data; boundary={boundary}")
    assert status == 200
    assert response["profile"]["username"] == owner["username"]
    assert response["fileName"] == "owner.txt"
    assert get_or_create_user_profile(other["username"]) == other_before


def test_application_list_record_and_delete_enforce_owner(accounts):
    owner, other = accounts["owner"], accounts["other"]
    other_record = record_job_application(other["username"], {"jobId": "private_job", "jobTitle": "Private role", "companyName": "Company", "applyUrl": "https://example.com/private"})
    payload = {"username": other["username"], "jobId": "owner_job", "jobTitle": "Own role", "companyName": "Company", "applyUrl": "https://example.com/own"}
    status, body = request("POST", "/api/v1/user/applications", token=owner["token"], payload=payload)
    assert status == 201
    own_record = body["application"]
    assert own_record["username"] == owner["username"]
    status, body = request("GET", f'/api/v1/user/applications?username={other["username"]}', token=owner["token"])
    assert status == 200
    assert [record["id"] for record in body["data"]] == [own_record["id"]]
    status, _ = request("DELETE", f'/api/v1/user/applications/{other_record["id"]}?username={other["username"]}', token=owner["token"])
    assert status == 404
    assert get_user_job_applications(other["username"])[0]["id"] == other_record["id"]
    status, _ = request("DELETE", f'/api/v1/user/applications/{own_record["id"]}?username={other["username"]}', token=owner["token"])
    assert status == 200
    assert not get_user_job_applications(owner["username"])


def test_admin_can_load_scraper_status(accounts, monkeypatch):
    monkeypatch.setattr(main, "read_links", lambda: [])
    status, body = request("GET", "/api/v1/admin/scraper/status", token=accounts["admin"]["token"])
    assert status == 200
    assert body["activeSitesCount"] == 0


def test_admin_mutations_use_authorized_dependency(accounts, monkeypatch):
    async def scrape(*, is_manual):
        assert is_manual is True
        return {"totalNew": 0}

    monkeypatch.setattr(main, "scrape_all_sites", scrape)
    monkeypatch.setattr(main.worker_telemetry, "is_scraping_now", False)
    status, body = request("POST", "/api/v1/admin/scraper/trigger", token=accounts["admin"]["token"])
    assert status == 200
    assert body["success"] is True
    monkeypatch.setattr(main, "add_career_link", lambda url: {"success": True, "status": "pending_onboarding", "message": "Queued"})
    status, body = request("POST", "/api/v1/admin/scraper/add-link", token=accounts["admin"]["token"], payload={"url": "https://example.com/careers"})
    assert status == 200
    assert body["status"] == "pending_onboarding"

def test_login_does_not_create_an_unknown_account():
    from app.db.database import get_user_by_username
    username = f"missing_login_{uuid.uuid4().hex[:10]}"
    status, _ = request("POST", "/api/v1/auth/login", payload={"username": username, "password": "valid-but-unregistered"})
    assert status == 401
    assert get_user_by_username(username) is None


def test_register_then_login_preserves_password_whitespace():
    username = f"spaced_password_{uuid.uuid4().hex[:10]}"
    password = "  correct horse battery staple  "
    status, body = request("POST", "/api/v1/auth/register", payload={"username": username, "password": password})
    assert status == 201
    assert body["accessToken"]
    status, body = request("POST", "/api/v1/auth/login", payload={"username": username, "password": password})
    assert status == 200
    assert body["user"]["username"] == username
    status, _ = request("POST", "/api/v1/auth/login", payload={"username": username, "password": password.strip()})
    assert status == 401


def test_registration_without_contact_details_keeps_profile_fields_empty():
    username = f"blank_contact_{uuid.uuid4().hex[:10]}"
    status, body = request("POST", "/api/v1/auth/register", payload={"username": username, "password": "test-password"})
    assert status == 201
    assert body["user"]["email"] == ""
    assert body["user"]["name"] == ""
    status, profile = request("GET", "/api/v1/user/profile", token=body["accessToken"])
    assert status == 200
    assert profile["email"] == ""
    assert profile["firstName"] == ""
    assert profile["lastName"] == ""
