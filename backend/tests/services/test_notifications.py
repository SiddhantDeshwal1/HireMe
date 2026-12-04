import asyncio
import json
import logging
import smtplib
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import pytest
import sys
import uuid
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.main as main
from app.core.auth import create_access_token
from app.db.database import (
    init_db,
    create_webhook,
    list_webhooks,
    delete_webhook,
    get_active_webhooks,
    create_user,
)
from app.core.notifications import (
    _send_email,
    format_discord_payload,
    format_generic_payload,
    is_email_configured,
    send_webhook_alert,
    dispatch_job_alerts,
    is_within_quiet_hours,
    format_daily_digest,
    is_alert_duplicate,
    record_alert_sent,
    clear_alert_sent_log,
    matches_saved_search,
    matches_company_watch,
)
from app.db.saved_searches_repo import (
    init_saved_searches_db,
    create_saved_search,
    get_saved_search,
    list_saved_searches,
    update_saved_search,
    delete_saved_search,
    get_active_saved_searches,
    create_company_watch,
    get_company_watch,
    list_company_watches,
    update_company_watch,
    delete_company_watch,
    get_active_company_watches,
    request_alert_destination_verification,
    confirm_alert_destination,
    get_verified_alert_destination,
)
from app.models.job import NormalizedJob


@pytest.fixture(autouse=True)
def setup_database():
    init_db()


def test_discord_payload_formatting():
    job = {
        "title": "Principal Distributed Systems Engineer",
        "company_name": "Stripe",
        "work_setup": "remote",
        "apply_url": "https://stripe.com/jobs/12345",
        "location": {"city": "Seattle", "country": "USA"},
        "skills": ["Go", "Distributed Systems", "Kubernetes"],
        "salary": {"min": 220000, "max": 280000, "interval": "yearly"},
    }

    payload = format_discord_payload(job, score=94)
    assert payload["username"] == "HireMe Job Bot"
    assert len(payload["embeds"]) == 1

    embed = payload["embeds"][0]
    assert "Principal Distributed Systems Engineer" in embed["title"]
    assert "94% Match" in embed["description"]
    assert embed["url"] == "https://stripe.com/jobs/12345"


def test_generic_payload_formatting():
    job = {"title": "Full Stack Dev"}
    payload = format_generic_payload(job, score=86)
    assert payload["event"] == "job.matched"
    assert payload["matchScore"] == 86


def test_webhook_crud_lifecycle():
    wh_name = f"test_discord_{uuid.uuid4().hex[:6]}"
    wh_url = f"https://discord.com/api/webhooks/{uuid.uuid4().hex}/testtoken"

    created = create_webhook(name=wh_name, platform="discord", url=wh_url, min_score=90)
    assert created["name"] == wh_name
    assert created["platform"] == "discord"
    assert created["min_score"] == 90

    # List
    all_wh = list_webhooks()
    assert any(w["id"] == created["id"] for w in all_wh)

    # Active
    active_wh = get_active_webhooks()
    assert any(w["id"] == created["id"] for w in active_wh)

    # Delete
    del_ok = delete_webhook(created["id"])
    assert del_ok is True
    assert not any(w["id"] == created["id"] for w in list_webhooks())


def test_dispatch_job_alerts_mocked():
    wh_name = f"mock_wh_{uuid.uuid4().hex[:6]}"
    wh_url = f"https://discord.com/api/webhooks/{uuid.uuid4().hex}/testtoken"
    created = create_webhook(name=wh_name, platform="discord", url=wh_url, min_score=85)

    mock_job = {
        "title": "Machine Learning Engineer",
        "company_name": "Anthropic",
        "apply_url": "https://example.com/ml-job",
        "matchScore": 92,
    }

    mock_resp = MagicMock()
    mock_resp.status_code = 200

    with patch("curl_cffi.requests.Session.post", return_value=mock_resp):
        sent = dispatch_job_alerts([mock_job])
        assert sent >= 1

    # Clean up
    delete_webhook(created["id"])


@pytest.mark.parametrize("score", [None, False, "92", -1, 101, float("nan")])
def test_dispatch_does_not_invent_match_scores(score):
    with patch("app.db.database.get_active_webhooks", return_value=[{"min_score": 85}]), patch("app.core.notifications.send_webhook_alert") as send:
        assert dispatch_job_alerts([{"title": "Engineer", "matchScore": score}]) == 0
        send.assert_not_called()


# ── Quiet Hours Engine Tests ──────────────────────────────────────────────────

def test_quiet_hours_overnight_window():
    # 22:00 -> 08:00 overnight quiet hours
    # 23:30 is quiet
    dt_night = datetime(2026, 11, 28, 23, 30, tzinfo=timezone.utc)
    assert is_within_quiet_hours(candidate_timezone="UTC", now_dt=dt_night) is True

    # 03:15 is quiet
    dt_early = datetime(2026, 11, 28, 3, 15, tzinfo=timezone.utc)
    assert is_within_quiet_hours(candidate_timezone="UTC", now_dt=dt_early) is True

    # 07:59 is quiet
    dt_before_8 = datetime(2026, 11, 28, 7, 59, tzinfo=timezone.utc)
    assert is_within_quiet_hours(candidate_timezone="UTC", now_dt=dt_before_8) is True

    # 08:00 is not quiet
    dt_at_8 = datetime(2026, 11, 28, 8, 0, tzinfo=timezone.utc)
    assert is_within_quiet_hours(candidate_timezone="UTC", now_dt=dt_at_8) is False

    # 14:00 is daytime (not quiet)
    dt_day = datetime(2026, 11, 28, 14, 0, tzinfo=timezone.utc)
    assert is_within_quiet_hours(candidate_timezone="UTC", now_dt=dt_day) is False


def test_quiet_hours_candidate_timezones():
    # UTC 03:00 -> America/New_York (UTC-5) is 22:00 (quiet!)
    dt_utc_3 = datetime(2026, 11, 28, 3, 0, tzinfo=timezone.utc)
    assert is_within_quiet_hours(candidate_timezone="America/New_York", now_dt=dt_utc_3) is True

    # UTC 03:00 -> Asia/Tokyo (UTC+9) is 12:00 noon (daytime, not quiet!)
    assert is_within_quiet_hours(candidate_timezone="Asia/Tokyo", now_dt=dt_utc_3) is False

    # Invalid timezone string defaults to UTC safely without crashing
    assert is_within_quiet_hours(candidate_timezone="Unknown/Invalid_Tz", now_dt=dt_utc_3) is True


# ── Daily Digest Formatting Tests ─────────────────────────────────────────────

def test_daily_digest_formatting_discord():
    jobs = [
        {
            "id": "job-1",
            "title": "Senior Distributed Engineer",
            "company_name": "Stripe",
            "matchScore": 95,
            "apply_url": "https://stripe.com/jobs/1",
            "salary": {"min": 200000, "max": 250000, "interval": "yearly"},
        },
        {
            "id": "job-2",
            "title": "Staff Backend Engineer",
            "company_name": "Figma",
            "matchScore": 91,
            "apply_url": "https://figma.com/jobs/2",
            "salary": {"min": 190000, "max": 230000, "interval": "yearly"},
        },
    ]

    payload = format_daily_digest("alice", jobs, channel="discord")
    assert payload["username"] == "HireMe Job Bot"
    assert len(payload["embeds"]) == 1
    embed = payload["embeds"][0]
    assert "@alice" in embed["title"]
    assert "2" in embed["description"]
    assert len(embed["fields"]) == 2
    assert "Stripe" in embed["fields"][0]["name"]
    assert "95% Match" in embed["fields"][0]["name"]
    assert "$200k - $250k / yr" in embed["fields"][0]["value"]


def test_daily_digest_formatting_generic():
    jobs = [{"title": "Software Engineer", "matchScore": 88}]
    payload = format_daily_digest("charlie", jobs, channel="generic")
    assert payload["event"] == "daily_digest"
    assert payload["username"] == "charlie"
    assert payload["job_count"] == 1
    assert payload["jobs"][0]["title"] == "Software Engineer"


# ── Cross-Channel Deduplication Tests ─────────────────────────────────────────

def test_cross_channel_deduplication():
    clear_alert_sent_log()
    username = f"user_{uuid.uuid4().hex[:6]}"
    job_id = f"job_{uuid.uuid4().hex[:6]}"

    # Initially not duplicate
    assert is_alert_duplicate(username, job_id, within_hours=24.0) is False

    # Record send on Discord channel
    record_alert_sent(username, job_id, channel="discord")

    # Now duplicate across any channel
    assert is_alert_duplicate(username, job_id, within_hours=24.0) is True

    # User isolation: another user has not received this job
    other_user = f"user_{uuid.uuid4().hex[:6]}"
    assert is_alert_duplicate(other_user, job_id, within_hours=24.0) is False

    # Different job for same user is not duplicate
    other_job = f"job_{uuid.uuid4().hex[:6]}"
    assert is_alert_duplicate(username, other_job, within_hours=24.0) is False

    # An alert older than 24 hours expires
    old_job = f"job_old_{uuid.uuid4().hex[:6]}"
    past_timestamp = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat()
    record_alert_sent(username, old_job, channel="email", sent_at=past_timestamp)
    assert is_alert_duplicate(username, old_job, within_hours=24.0) is False


# ── Match Criteria Tests ──────────────────────────────────────────────────────

def test_matches_saved_search_criteria():
    job = {
        "title": "Principal Distributed Systems Architect",
        "company_name": "Uber",
        "city": "San Francisco",
        "state": "CA",
        "country": "USA",
        "work_setup": "remote",
        "matchScore": 94,
    }

    # 1. Matching search: title + location + score
    ss_match = {
        "search_query": {
            "title": "Distributed Systems",
            "location": "San Francisco",
            "min_score": 90,
        }
    }
    matched, score = matches_saved_search(job, ss_match)
    assert matched is True
    assert score == 94

    # 2. Non-matching title
    ss_wrong_title = {
        "search_query": {
            "title": "Frontend React",
            "min_score": 90,
        }
    }
    matched, score = matches_saved_search(job, ss_wrong_title)
    assert matched is False

    # 3. Non-matching location
    ss_wrong_loc = {
        "search_query": {
            "title": "Distributed Systems",
            "location": "Berlin",
            "min_score": 90,
        }
    }
    matched, score = matches_saved_search(job, ss_wrong_loc)
    assert matched is False

    # 4. Remote setup matching
    ss_remote = {
        "search_query": {
            "location": "remote",
            "min_score": 90,
        }
    }
    matched, score = matches_saved_search(job, ss_remote)
    assert matched is True

    # 5. Score below threshold
    ss_high_threshold = {
        "search_query": {
            "min_score": 98,
        }
    }
    matched, score = matches_saved_search(job, ss_high_threshold)
    assert matched is False


def test_matches_company_watch():
    job = {
        "company_name": "Anthropic AI",
        "company_domain": "anthropic.com",
    }

    assert matches_company_watch(job, {"company_name": "Anthropic"}) is True
    assert matches_company_watch(job, {"company_domain": "anthropic.com"}) is True
    assert matches_company_watch(job, {"company_name": "Google"}) is False


# ── Saved Searches CRUD & Isolation Tests ─────────────────────────────────────

def test_saved_searches_crud_and_isolation():
    user_1 = f"candidate_1_{uuid.uuid4().hex[:6]}"
    user_2 = f"candidate_2_{uuid.uuid4().hex[:6]}"

    # Create saved search for user 1
    query_1 = {"title": "Full Stack", "location": "Remote", "min_score": 85}
    created_1 = create_saved_search(
        username=user_1,
        name="Remote Full Stack",
        search_query=query_1,
        alert_channel="none",
    )
    assert created_1["name"] == "Remote Full Stack"
    assert created_1["username"] == user_1
    assert created_1["search_query"]["min_score"] == 85
    assert created_1["is_active"] is True

    # Create saved search for user 2
    query_2 = {"title": "DevOps", "min_score": 90}
    created_2 = create_saved_search(
        username=user_2,
        name="DevOps Alerts",
        search_query=query_2,
    )

    # List user 1's searches (isolated from user 2)
    searches_1 = list_saved_searches(user_1)
    assert len(searches_1) == 1
    assert searches_1[0]["id"] == created_1["id"]

    # Active searches query includes both
    active_all = get_active_saved_searches()
    ids_active = [s["id"] for s in active_all]
    assert created_1["id"] in ids_active
    assert created_2["id"] in ids_active

    # Update search
    updated = update_saved_search(
        search_id=created_1["id"],
        username=user_1,
        name="Updated Remote Roles",
        is_active=False,
    )
    assert updated["name"] == "Updated Remote Roles"
    assert updated["is_active"] is False

    # User 2 cannot delete User 1's saved search
    assert delete_saved_search(created_1["id"], username=user_2) is False

    # User 1 deletes own saved search
    assert delete_saved_search(created_1["id"], username=user_1) is True
    assert get_saved_search(created_1["id"]) is None


# ── Company Watches CRUD & Isolation Tests ────────────────────────────────────

def test_company_watches_crud_and_isolation():
    user_1 = f"watcher_1_{uuid.uuid4().hex[:6]}"
    user_2 = f"watcher_2_{uuid.uuid4().hex[:6]}"

    # Create company watch
    watch_1 = create_company_watch(
        username=user_1,
        company_name="Stripe",
        company_domain="stripe.com",
    )
    assert watch_1["company_name"] == "Stripe"
    assert watch_1["company_domain"] == "stripe.com"
    assert watch_1["is_active"] is True

    # Duplicate create updates / reactivates without error
    watch_1_dup = create_company_watch(
        username=user_1,
        company_name="Stripe",
        company_domain="stripe.com",
    )
    assert watch_1_dup["id"] == watch_1["id"]

    # List user 1's company watches
    watches_1 = list_company_watches(user_1)
    assert len(watches_1) == 1
    assert watches_1[0]["id"] == watch_1["id"]

    # User 2 cannot delete user 1's watch
    assert delete_company_watch(watch_1["id"], username=user_2) is False

    # User 1 deletes own watch
    assert delete_company_watch(watch_1["id"], username=user_1) is True
    assert get_company_watch(watch_1["id"]) is None


# ── Dispatching with Saved Searches and Quiet Hours ───────────────────────────

def test_dispatch_job_alerts_with_saved_searches_and_deduplication():
    clear_alert_sent_log()
    user = f"alert_user_{uuid.uuid4().hex[:6]}"
    created = create_saved_search(
        username=user,
        name="Platform Eng",
        search_query={"title": "Platform", "min_score": 85},
        alert_channel="email",
    )

    matching_job = {
        "id": f"job_p_{uuid.uuid4().hex[:6]}",
        "title": "Senior Platform Engineer",
        "company_name": "Vercel",
        "matchScore": 92,
        "apply_url": "https://vercel.com/jobs/plat",
    }
    non_matching_job = {
        "id": f"job_s_{uuid.uuid4().hex[:6]}",
        "title": "Sales Account Executive",
        "company_name": "Vercel",
        "matchScore": 92,
        "apply_url": "https://vercel.com/jobs/sales",
    }

    # Initial dispatch
    with patch("app.core.notifications.send_alert_to_channel", return_value=True) as send_mock, patch("app.db.saved_searches_repo.get_verified_alert_destination", return_value="user@example.com"):
        dispatched_count = dispatch_job_alerts([matching_job, non_matching_job], respect_quiet_hours=False)
        assert dispatched_count == 1
        assert send_mock.call_count == 1

    # Second dispatch with identical job: deduplicated (0 sent!)
    with patch("app.core.notifications.send_alert_to_channel", return_value=True) as send_mock, patch("app.db.saved_searches_repo.get_verified_alert_destination", return_value="user@example.com"):
        dispatched_count_2 = dispatch_job_alerts([matching_job], respect_quiet_hours=False)
        assert dispatched_count_2 == 0
        send_mock.assert_not_called()

    # Clean up
    delete_saved_search(created["id"], username=user)


def test_dispatch_job_alerts_quiet_hours_suppression():
    clear_alert_sent_log()
    user = f"quiet_user_{uuid.uuid4().hex[:6]}"
    created = create_saved_search(
        username=user,
        name="Quiet Hours Search",
        search_query={
            "title": "Rust Engineer",
            "min_score": 80,
            "candidate_timezone": "America/New_York",
        },
        alert_channel="email",
    )

    job = {
        "id": f"job_rust_{uuid.uuid4().hex[:6]}",
        "title": "Senior Rust Engineer",
        "company_name": "1Password",
        "matchScore": 88,
        "apply_url": "https://1password.com/careers/rust",
    }

    # When quiet hours is True, dispatch is suppressed
    with patch("app.core.notifications.is_within_quiet_hours", return_value=True), patch("app.core.notifications.send_alert_to_channel") as send_mock, patch("app.db.saved_searches_repo.get_verified_alert_destination", return_value="user@example.com"):
        dispatched = dispatch_job_alerts([job], respect_quiet_hours=True)
        assert dispatched == 0
        send_mock.assert_not_called()

    # Clean up
    delete_saved_search(created["id"], username=user)


def test_scoreless_ingested_job_delivers_only_to_verified_destination():
    user = f"scoreless_{uuid.uuid4().hex[:8]}"
    clear_alert_sent_log(user)
    saved = create_saved_search(user, "Remote platform", {"title": "Platform", "location": "Remote", "min_score": 90}, "email")
    job = NormalizedJob(
        title="Platform Engineer", company_name="Acme", company_domain="acme.com",
        apply_url=f"https://acme.com/careers/{uuid.uuid4().hex}", work_setup="remote",
    )

    # A matching search without a verified destination never reports success.
    with patch("app.core.notifications._send_email") as send:
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 0
        send.assert_not_called()

    with patch("app.db.saved_searches_repo.secrets.token_urlsafe", return_value="testcode"), patch("app.core.notifications.send_verification_code", return_value=True):
        assert request_alert_destination_verification(user, "email", "candidate@example.com") is True
    assert confirm_alert_destination(user, "email", "wrong") is False
    assert confirm_alert_destination(user, "email", "testcode") is True
    assert get_verified_alert_destination(user, "email") == "candidate@example.com"

    with patch("app.core.notifications._send_email", return_value=True) as send:
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 1
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 0
        send.assert_called_once()
        assert "90%" not in send.call_args.args[2]
    delete_saved_search(saved["id"], user)


def test_failed_channel_is_recorded_and_retried_without_false_success():
    user = f"failing_{uuid.uuid4().hex[:8]}"
    clear_alert_sent_log(user)
    saved = create_saved_search(user, "Sales", {"title": "Sales"}, "email")
    with patch("app.db.saved_searches_repo.secrets.token_urlsafe", return_value="emailcode"), patch("app.core.notifications.send_verification_code", return_value=True):
        assert request_alert_destination_verification(user, "email", "sales@example.com")
    assert confirm_alert_destination(user, "email", "emailcode")
    job = {"id": f"role_{uuid.uuid4().hex}", "title": "Sales Lead", "company_name": "Acme"}
    with patch("app.core.notifications._send_email", return_value=False) as failed:
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 0
        failed.assert_called_once()
    assert not is_alert_duplicate(user, job["id"])
    with patch("app.core.notifications._send_email", return_value=True) as sent:
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 1
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 0
        sent.assert_called_once()
    delete_saved_search(saved["id"], user)


def test_rejects_user_supplied_outbound_urls():
    with pytest.raises(ValueError):
        create_saved_search(f"unsafe_{uuid.uuid4().hex}", "Unsafe", {"title": "Engineer"}, "http://127.0.0.1/admin")
    with pytest.raises(ValueError):
        create_saved_search(f"unsafe_tg_{uuid.uuid4().hex}", "Unsafe TG", {"title": "Engineer"}, "telegram")
    with pytest.raises(ValueError):
        request_alert_destination_verification("user", "telegram", "123456")
    with pytest.raises(ValueError):
        request_alert_destination_verification("user", "email", "https://example.com/hook")
    assert send_webhook_alert({"platform": "generic", "url": "http://127.0.0.1/admin"}, {"title": "Engineer"}, 90) is False


def test_scoreless_company_watch_uses_verified_destination():
    user = f"watchscore_{uuid.uuid4().hex[:8]}"
    watch = create_company_watch(user, "Acme")
    with patch("app.db.saved_searches_repo.secrets.token_urlsafe", return_value="watchcode"), patch("app.core.notifications.send_verification_code", return_value=True):
        assert request_alert_destination_verification(user, "email", "watcher@example.com")
    assert confirm_alert_destination(user, "email", "watchcode")
    job = NormalizedJob(
        title="Finance Manager", company_name="Acme", company_domain="acme.com",
        apply_url=f"https://acme.com/jobs/{uuid.uuid4().hex}",
    )
    with patch("app.core.notifications._send_email", return_value=True) as send:
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 1
        assert dispatch_job_alerts([job], respect_quiet_hours=False) == 0
        send.assert_called_once()
    delete_company_watch(watch["id"], user)


# ── ASGI Endpoint Integration Tests ───────────────────────────────────────────

def _run_asgi_request(method: str, path: str, *, token: str | None = None, payload=None):
    """Run an ASGI request through FastAPI application."""
    url = urlsplit(path)
    body = json.dumps(payload).encode() if payload is not None else b""
    headers = []
    if payload is not None:
        headers.append((b"content-type", b"application/json"))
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
    resp_status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    response_body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    return resp_status, json.loads(response_body) if response_body else None


def test_saved_searches_api_endpoints():
    username = f"api_user_{uuid.uuid4().hex[:8]}"
    create_user(username, password_hash="dummy", role="user")
    token = create_access_token({"sub": username, "role": "user"})

    # 1. Unauthenticated request rejected with 401
    status_code, _ = _run_asgi_request("GET", "/api/v1/user/saved-searches")
    assert status_code == 401

    # 2. Create saved search via POST
    post_payload = {
        "name": "Cloud Infra Roles",
        "search_query": {"title": "Infrastructure", "min_score": 85},
        "alert_channel": "none",
    }
    status_code, body = _run_asgi_request("POST", "/api/v1/user/saved-searches", token=token, payload=post_payload)
    assert status_code == 201
    assert body["success"] is True
    created_id = body["data"]["id"]
    assert body["data"]["name"] == "Cloud Infra Roles"

    # 3. Retrieve list via GET
    status_code, body = _run_asgi_request("GET", "/api/v1/user/saved-searches", token=token)
    assert status_code == 200
    assert body["count"] == 1
    assert body["data"][0]["id"] == created_id

    # 4. Delete saved search via DELETE
    status_code, body = _run_asgi_request("DELETE", f"/api/v1/user/saved-searches/{created_id}", token=token)
    assert status_code == 200
    assert body["success"] is True

    # 5. Delete already-deleted returns 404
    status_code, _ = _run_asgi_request("DELETE", f"/api/v1/user/saved-searches/{created_id}", token=token)
    assert status_code == 404


def test_alert_destination_api_requires_login_and_verification():
    username = f"api_destination_{uuid.uuid4().hex[:8]}"
    create_user(username, password_hash="dummy", role="user")
    token = create_access_token({"sub": username, "role": "user"})
    status_code, _ = _run_asgi_request("GET", "/api/v1/user/alert-destinations")
    assert status_code == 401
    status_code, _ = _run_asgi_request("POST", "/api/v1/user/alert-destinations/verification", token=token,
                                       payload={"channel": "webhook", "destination": "http://127.0.0.1"})
    assert status_code == 400
    status_code, _ = _run_asgi_request("POST", "/api/v1/user/alert-destinations/verification", token=token,
                                       payload={"channel": "telegram", "destination": "123456"})
    assert status_code == 400
    status_code, _ = _run_asgi_request("POST", "/api/v1/user/saved-searches", token=token,
                                       payload={"name": "TG", "search_query": {"title": "Eng"}, "alert_channel": "telegram"})
    assert status_code == 400
    with patch("app.db.saved_searches_repo.secrets.token_urlsafe", return_value="apicode"), patch("app.core.notifications.send_verification_code", return_value=True):
        status_code, _ = _run_asgi_request("POST", "/api/v1/user/alert-destinations/verification", token=token,
                                           payload={"channel": "email", "destination": "candidate@example.com"})
    assert status_code == 200
    status_code, body = _run_asgi_request("GET", "/api/v1/user/alert-destinations", token=token)
    assert status_code == 200
    assert body["data"][0]["verified"] is False
    status_code, _ = _run_asgi_request("POST", "/api/v1/user/alert-destinations/confirm", token=token,
                                       payload={"channel": "email", "code": "apicode"})
    assert status_code == 200
    status_code, body = _run_asgi_request("GET", "/api/v1/user/alert-destinations", token=token)
    assert body["data"][0]["verified"] is True


def test_company_watches_api_endpoints():
    username = f"api_watcher_{uuid.uuid4().hex[:8]}"
    create_user(username, password_hash="dummy", role="user")
    token = create_access_token({"sub": username, "role": "user"})

    # 1. Unauthenticated request rejected with 401
    status_code, _ = _run_asgi_request("GET", "/api/v1/user/company-watches")
    assert status_code == 401

    # 2. Create company watch via POST
    post_payload = {
        "company_name": "Supabase",
        "company_domain": "supabase.com",
    }
    status_code, body = _run_asgi_request("POST", "/api/v1/user/company-watches", token=token, payload=post_payload)
    assert status_code == 201
    assert body["success"] is True
    watch_id = body["data"]["id"]
    assert body["data"]["company_name"] == "Supabase"

    # 3. Retrieve list via GET
    status_code, body = _run_asgi_request("GET", "/api/v1/user/company-watches", token=token)
    assert status_code == 200
    assert body["count"] == 1
    assert body["data"][0]["id"] == watch_id

    # 4. Delete company watch via DELETE
    status_code, body = _run_asgi_request("DELETE", f"/api/v1/user/company-watches/{watch_id}", token=token)
    assert status_code == 200
    assert body["success"] is True

    # 5. Delete again returns 404
    status_code, _ = _run_asgi_request("DELETE", f"/api/v1/user/company-watches/{watch_id}", token=token)
    assert status_code == 404


# ── Email Transport & Header Hardening Tests ──────────────────────────────────


def _set_resend_env(monkeypatch, *, port: str = "465", password: str = "re_test_secret_123"):
    monkeypatch.setenv("ALERT_SMTP_HOST", "smtp.resend.com")
    monkeypatch.setenv("ALERT_SMTP_PORT", port)
    monkeypatch.setenv("ALERT_SMTP_USERNAME", "resend")
    monkeypatch.setenv("ALERT_SMTP_PASSWORD", password)
    monkeypatch.setenv("ALERT_SMTP_FROM", "HireMe <no-reply@wikime.dev>")
    monkeypatch.delenv("ALERT_SMTP_REPLY_TO", raising=False)


def test_send_email_ssl_port_465_with_display_name_headers(monkeypatch):
    _set_resend_env(monkeypatch, port="465", password="re_test_secret_123")
    assert is_email_configured() is True

    mock_context = MagicMock()
    mock_smtp = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp
    mock_smtp_cm.__exit__.return_value = False

    with patch("app.core.notifications.ssl.create_default_context", return_value=mock_context), patch(
        "app.core.notifications.smtplib.SMTP_SSL", return_value=mock_smtp_cm
    ) as smtp_ssl:
        ok = _send_email(
            "candidate@example.com",
            "HireMe Job Alerts — Test Email",
            "Plain text body",
            html_body="<p>HTML body</p>",
        )

    assert ok is True
    smtp_ssl.assert_called_once_with("smtp.resend.com", 465, timeout=10, context=mock_context)
    mock_smtp.ehlo.assert_called_once()
    mock_smtp.login.assert_called_once_with("resend", "re_test_secret_123")
    mock_smtp.send_message.assert_called_once()

    sent_msg = mock_smtp.send_message.call_args.args[0]
    assert sent_msg["From"] == "HireMe <no-reply@wikime.dev>"
    assert sent_msg["To"] == "candidate@example.com"
    assert sent_msg["Subject"] == "HireMe Job Alerts — Test Email"
    assert sent_msg["Reply-To"] == "no-reply@wikime.dev"
    assert sent_msg["Message-ID"].startswith("<") and sent_msg["Message-ID"].endswith("@wikime.dev>")
    assert parsedate_to_datetime(sent_msg["Date"]) is not None


def test_send_email_starttls_port_587_uses_ssl_context(monkeypatch):
    _set_resend_env(monkeypatch, port="587", password="re_test_secret_123")

    mock_context = MagicMock()
    mock_smtp = MagicMock()
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp
    mock_smtp_cm.__exit__.return_value = False

    with patch("app.core.notifications.ssl.create_default_context", return_value=mock_context), patch(
        "app.core.notifications.smtplib.SMTP", return_value=mock_smtp_cm
    ) as smtp_plain:
        ok = _send_email("candidate@example.com", "Verify alerts", "Code: 123456")

    assert ok is True
    smtp_plain.assert_called_once_with("smtp.resend.com", 587, timeout=10)
    assert mock_smtp.ehlo.call_count == 2
    mock_smtp.starttls.assert_called_once_with(context=mock_context)
    mock_smtp.login.assert_called_once_with("resend", "re_test_secret_123")
    mock_smtp.send_message.assert_called_once()


@pytest.mark.parametrize(
    "exc",
    [
        smtplib.SMTPAuthenticationError(535, b"Invalid credentials re_super_secret_password"),
        smtplib.SMTPRecipientsRefused({"bad@example.com": (550, b"User unknown re_super_secret_password")}),
        smtplib.SMTPDataError(554, b"Message rejected re_super_secret_password"),
        smtplib.SMTPException("SMTP failure re_super_secret_password"),
    ],
)
def test_send_email_error_handling_never_leaks_credentials(monkeypatch, caplog, exc):
    secret = "re_super_secret_password"
    _set_resend_env(monkeypatch, port="465", password=secret)
    caplog.set_level(logging.INFO, logger="app.core.notifications")

    mock_smtp = MagicMock()
    mock_smtp.send_message.side_effect = exc
    mock_smtp_cm = MagicMock()
    mock_smtp_cm.__enter__.return_value = mock_smtp
    mock_smtp_cm.__exit__.return_value = False

    with patch("app.core.notifications.smtplib.SMTP_SSL", return_value=mock_smtp_cm):
        ok = _send_email("candidate@example.com", "Subject", "Body")

    assert ok is False
    assert secret not in caplog.text


def test_send_email_resend_https_fallback_on_timeout_without_leaking_key(monkeypatch, caplog):
    secret = "re_live_secret_key"
    _set_resend_env(monkeypatch, port="465", password=secret)
    caplog.set_level(logging.INFO, logger="app.core.notifications")

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"id": "email_123"}

    with patch("app.core.notifications.smtplib.SMTP_SSL", side_effect=TimeoutError("timed out")), patch(
        "app.core.notifications.requests.post", return_value=mock_resp
    ) as mock_post:
        ok = _send_email("candidate@example.com", "Test Alert", "Body")

    assert ok is True
    mock_post.assert_called_once()
    call_kwargs = mock_post.call_args.kwargs
    assert mock_post.call_args.args[0] == "https://api.resend.com/emails"
    assert call_kwargs["headers"]["Authorization"] == f"Bearer {secret}"
    assert call_kwargs["json"]["from"] == "HireMe <no-reply@wikime.dev>"
    assert call_kwargs["json"]["to"] == ["candidate@example.com"]
    assert call_kwargs["json"]["reply_to"] == "no-reply@wikime.dev"
    assert secret not in caplog.text

    # Fallback error responses must also never leak the API key
    caplog.clear()
    fail_resp = MagicMock()
    fail_resp.status_code = 401
    fail_resp.text = f"Unauthorized key {secret}"
    with patch("app.core.notifications.smtplib.SMTP_SSL", side_effect=TimeoutError("timed out")), patch(
        "app.core.notifications.requests.post", return_value=fail_resp
    ):
        assert _send_email("candidate@example.com", "Test Alert", "Body") is False
    assert secret not in caplog.text

    # Non-Resend hosts do not trigger Resend HTTPS fallback
    monkeypatch.setenv("ALERT_SMTP_HOST", "smtp.gmail.com")
    with patch("app.core.notifications.smtplib.SMTP_SSL", side_effect=TimeoutError("timed out")), patch(
        "app.core.notifications.requests.post"
    ) as gmail_post:
        assert _send_email("candidate@example.com", "Test Alert", "Body") is False
        gmail_post.assert_not_called()
