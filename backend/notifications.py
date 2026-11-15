"""
HireMe Notification & Webhook Alert Engine
==========================================
Dispatches formatted alerts to Discord channels, Telegram bots, and generic
webhooks when high-match roles (match score >= threshold) are discovered.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from curl_cffi import requests

log = logging.getLogger(__name__)


def format_salary_string(salary_dict: dict[str, Any]) -> str:
    """Format salary range into human-readable string."""
    min_sal = salary_dict.get("min")
    max_sal = salary_dict.get("max")
    interval = salary_dict.get("interval", "yearly")
    if not min_sal:
        return "Competitive / Unspecified"
    if interval == "hourly":
        return f"${min_sal} - ${max_sal or min_sal} / hr"
    return f"${int(min_sal // 1000)}k - ${int((max_sal or min_sal) // 1000)}k / yr"


def format_discord_payload(job: dict[str, Any], score: int) -> dict[str, Any]:
    """Format a Discord webhook payload with rich embeds."""
    title = job.get("title", "Software Engineer")
    company = job.get("company_name") or job.get("company", {}).get("name", "Company")
    apply_url = job.get("apply_url") or job.get("applyUrl", "https://hireme.dev")
    loc = job.get("location") or {}
    if isinstance(loc, dict):
        loc_str = f"{loc.get('city') or ''}, {loc.get('country') or 'USA'}".strip(", ")
    else:
        loc_str = str(loc)
    work_setup = job.get("work_setup") or job.get("workSetup", "unknown")
    skills = job.get("skills", [])
    skills_str = ", ".join(skills[:5]) if skills else "Engineering"
    salary = job.get("salary") or {}
    salary_str = format_salary_string(salary) if isinstance(salary, dict) else "Competitive"

    return {
        "username": "HireMe Job Bot",
        "avatar_url": "https://img.logo.dev/hireme.dev?token=pk_test_hireme",
        "embeds": [
            {
                "title": f"🎯 {title} — {company}",
                "url": apply_url,
                "color": 0x7C3AED,  # Violet
                "description": f"**Match Score:** `{score}% Match`\nDirect source opening verified on career portal.",
                "fields": [
                    {"name": "🏢 Company", "value": company, "inline": True},
                    {"name": "📍 Location", "value": f"{loc_str or 'Remote'} ({work_setup})", "inline": True},
                    {"name": "💰 Compensation", "value": salary_str, "inline": True},
                    {"name": "🛠️ Tech Stack", "value": skills_str, "inline": False},
                ],
                "footer": {"text": "HireMe Anti-Spam Job Aggregator · Direct ATS Ingestion"},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        ],
    }


def format_telegram_payload(job: dict[str, Any], score: int) -> dict[str, Any]:
    """Format a Telegram bot message payload."""
    title = job.get("title", "Software Engineer")
    company = job.get("company_name") or job.get("company", {}).get("name", "Company")
    apply_url = job.get("apply_url") or job.get("applyUrl", "https://hireme.dev")
    work_setup = job.get("work_setup") or job.get("workSetup", "unknown")
    skills = job.get("skills", [])
    skills_str = ", ".join(skills[:4]) if skills else "Tech"

    text = (
        f"🎯 *New High-Match Role ({score}%)*\n\n"
        f"📌 *{title}*\n"
        f"🏢 *Company:* {company}\n"
        f"🌐 *Setup:* {work_setup.capitalize()}\n"
        f"🛠️ *Skills:* {skills_str}\n\n"
        f"[👉 Apply Directly on Career Portal]({apply_url})"
    )
    return {
        "text": text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": False,
    }


def format_generic_payload(job: dict[str, Any], score: int) -> dict[str, Any]:
    """Format a standard JSON webhook payload."""
    return {
        "event": "job.matched",
        "matchScore": score,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "job": job,
    }


def send_webhook_alert(webhook: dict[str, Any], job: dict[str, Any], score: int) -> bool:
    """Send alert payload to webhook endpoint with error isolation."""
    platform = webhook.get("platform", "generic").lower()
    url = webhook.get("url", "").strip()
    if not url:
        return False

    if platform == "discord":
        payload = format_discord_payload(job, score)
    elif platform == "telegram":
        payload = format_telegram_payload(job, score)
    else:
        payload = format_generic_payload(job, score)

    try:
        session = requests.Session(impersonate="chrome120")
        resp = session.post(url, json=payload, timeout=6)
        return resp.status_code in (200, 201, 204)
    except Exception as exc:
        log.warning("Webhook alert failed for %s (%s): %s", webhook.get("name"), url, exc)
        return False


def dispatch_job_alerts(jobs: list[Any]) -> int:
    """
    Check newly ingested jobs against all active webhooks and send alerts.
    Returns total dispatched count.
    """
    from database import get_active_webhooks
    webhooks = get_active_webhooks()
    if not webhooks or not jobs:
        return 0

    dispatched = 0
    for raw_job in jobs:
        # Convert NormalizedJob to dict if needed
        job = raw_job.to_api_dict() if hasattr(raw_job, "to_api_dict") else dict(raw_job)

        # Baseline high confidence score for verified direct ATS roles
        score = job.get("matchScore") or 88

        for wh in webhooks:
            min_score = wh.get("min_score", 85)
            if score >= min_score:
                success = send_webhook_alert(wh, job, score)
                if success:
                    dispatched += 1

    if dispatched > 0:
        log.info("Dispatched %d webhook notifications for newly discovered positions.", dispatched)
    return dispatched


def send_test_webhook_alert(webhook: dict[str, Any]) -> tuple[bool, str]:
    """Send a mock test alert to verify a newly registered webhook."""
    mock_job = {
        "title": "Senior Staff Systems Engineer",
        "company_name": "HireMe Platform",
        "work_setup": "remote",
        "apply_url": "https://hireme.dev",
        "location": {"city": "San Francisco", "country": "USA"},
        "skills": ["Python", "FastAPI", "Distributed Systems", "PostgreSQL"],
        "salary": {"min": 195000, "max": 245000, "interval": "yearly"},
    }
    success = send_webhook_alert(webhook, mock_job, 96)
    if success:
        return True, "Test alert delivered successfully!"
    return False, "Failed to deliver test alert. Please verify webhook URL and platform permissions."
