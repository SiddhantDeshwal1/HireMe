import pytest
import sys
import uuid
from pathlib import Path
from unittest.mock import patch, MagicMock

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import (
    init_db,
    create_webhook,
    list_webhooks,
    delete_webhook,
    get_active_webhooks,
)
from notifications import (
    format_discord_payload,
    format_telegram_payload,
    format_generic_payload,
    send_webhook_alert,
    dispatch_job_alerts,
)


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


def test_telegram_payload_formatting():
    job = {
        "title": "Senior Frontend Engineer",
        "company_name": "Figma",
        "work_setup": "hybrid",
        "apply_url": "https://figma.com/careers/987",
        "skills": ["TypeScript", "React"],
    }

    payload = format_telegram_payload(job, score=89)
    assert payload["parse_mode"] == "Markdown"
    assert "Figma" in payload["text"]
    assert "89%" in payload["text"]
    assert "Senior Frontend Engineer" in payload["text"]


def test_generic_payload_formatting():
    job = {"title": "Full Stack Dev"}
    payload = format_generic_payload(job, score=86)
    assert payload["event"] == "job.matched"
    assert payload["matchScore"] == 86


def test_webhook_crud_lifecycle():
    wh_name = f"test_discord_{uuid.uuid4().hex[:6]}"
    wh_url = f"https://discord.com/api/webhooks/{uuid.uuid4().hex}"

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
    wh_url = "https://mock.webhook.local/test"
    created = create_webhook(name=wh_name, platform="generic", url=wh_url, min_score=85)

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
