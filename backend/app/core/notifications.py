"""
HireMe Notification & Webhook Alert Engine
==========================================
Dispatches personalized role alerts to verified email destinations.
Includes delivery records, quiet hours suppression, and daily digest formatting.
"""
from __future__ import annotations

import json
import logging
import os
import re
import smtplib
import socket
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from curl_cffi import requests

import app.core.config  # noqa: F401  # ensure root .env is loaded for CLI/service calls

log = logging.getLogger(__name__)


# ── Database Initialization (Alert Deduplication Log) ─────────────────────────

def init_notifications_db() -> None:
    """Ensure notification tracking log table exists for cross-channel deduplication."""
    from app.db.database import get_connection
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notification_sent_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL,
                job_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                sent_at TEXT NOT NULL
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_notification_sent_dedup ON notification_sent_log(username, job_id, sent_at);")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notification_deliveries (
                username TEXT NOT NULL,
                job_id TEXT NOT NULL,
                channel TEXT NOT NULL,
                status TEXT NOT NULL,
                attempted_at TEXT NOT NULL,
                sent_at TEXT,
                failure_reason TEXT,
                PRIMARY KEY (username, job_id)
            );
        """)


# ── Quiet Hours Engine ─────────────────────────────────────────────────────────

def is_within_quiet_hours(
    candidate_timezone: str | None = None,
    now_dt: datetime | None = None,
    start_hour: int = 22,
    end_hour: int = 8,
) -> bool:
    """
    Check if the current time in candidate_timezone falls within quiet hours (e.g. 22:00 to 08:00).
    Falls back to UTC if timezone is None or unparseable.
    """
    if now_dt is None:
        now_dt = datetime.now(timezone.utc)
    elif now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=timezone.utc)

    target_tz = timezone.utc
    if candidate_timezone:
        try:
            target_tz = ZoneInfo(candidate_timezone.strip())
        except Exception:
            target_tz = timezone.utc

    local_dt = now_dt.astimezone(target_tz)
    current_hour = local_dt.hour

    if start_hour > end_hour:
        # Overnight quiet window (e.g. 22:00 -> 08:00)
        return current_hour >= start_hour or current_hour < end_hour
    elif start_hour < end_hour:
        return start_hour <= current_hour < end_hour
    else:
        return False


# ── Cross-Channel Deduplication Tracking ──────────────────────────────────────

def is_alert_duplicate(username: str, job_id: str, within_hours: float = 24.0) -> bool:
    """
    Check if an alert has already been sent to this user for this job within within_hours.
    Prevents cross-channel duplicate notifications.
    """
    if not username or not job_id:
        return False

    from app.db.database import get_connection
    init_notifications_db()
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=within_hours)).isoformat()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT id FROM notification_sent_log
            WHERE username = ? AND job_id = ? AND sent_at >= ?
            LIMIT 1
            """,
            (username, str(job_id), cutoff),
        ).fetchone()
        return row is not None


def record_alert_sent(
    username: str,
    job_id: str,
    channel: str = "webhook",
    sent_at: str | None = None,
) -> None:
    """Record a dispatched alert to maintain cross-channel deduplication history."""
    if not username or not job_id:
        return

    from app.db.database import get_connection
    init_notifications_db()
    timestamp = sent_at or datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO notification_sent_log (username, job_id, channel, sent_at)
            VALUES (?, ?, ?, ?)
            """,
            (username, str(job_id), str(channel), timestamp),
        )


def clear_alert_sent_log(username: str | None = None) -> None:
    """Clear notification log entries (used for testing and maintenance)."""
    from app.db.database import get_connection
    init_notifications_db()
    with get_connection() as conn:
        if username:
            conn.execute("DELETE FROM notification_sent_log WHERE username = ?", (username,))
            conn.execute("DELETE FROM notification_deliveries WHERE username = ?", (username,))
        else:
            conn.execute("DELETE FROM notification_sent_log")
            conn.execute("DELETE FROM notification_deliveries")


def _reserve_delivery(username: str, job_id: str, channel: str) -> bool:
    """Claim a user/job pair atomically; sent jobs stay deduplicated forever."""
    from app.db.database import get_connection
    now = datetime.now(timezone.utc)
    stale = (now - timedelta(minutes=10)).isoformat()
    with get_connection() as conn:
        result = conn.execute("""
            INSERT INTO notification_deliveries (username, job_id, channel, status, attempted_at)
            VALUES (?, ?, ?, 'pending', ?)
            ON CONFLICT(username, job_id) DO UPDATE SET
                channel = excluded.channel, status = 'pending', attempted_at = excluded.attempted_at,
                sent_at = NULL, failure_reason = NULL
            WHERE notification_deliveries.status = 'failed'
               OR (notification_deliveries.status = 'pending' AND notification_deliveries.attempted_at < ?)
        """, (username, job_id, channel, now.isoformat(), stale))
    return result.rowcount > 0


def _finish_delivery(username: str, job_id: str, success: bool, reason: str = "") -> None:
    from app.db.database import get_connection
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("""
            UPDATE notification_deliveries SET status = ?, sent_at = ?, failure_reason = ?
            WHERE username = ? AND job_id = ? AND status = 'pending'
        """, ("sent" if success else "failed", now if success else None,
              None if success else reason[:200], username, job_id))


# ── Match Criteria Evaluator ──────────────────────────────────────────────────

def matches_saved_search(job: dict[str, Any], saved_search: dict[str, Any]) -> tuple[bool, int]:
    """
    Evaluate if an ingested job matches a user's saved search criteria.
    Honors title/query, location/remote, and an optional personalized score.
    Returns (is_match, score).
    """
    score = job.get("matchScore")
    has_score = isinstance(score, (int, float)) and not isinstance(score, bool) and 0 <= score <= 100
    score_val = int(score) if has_score else 0

    query = saved_search.get("search_query")
    if query is None or not isinstance(query, dict):
        raw_json = saved_search.get("search_query_json", "{}")
        try:
            query = json.loads(raw_json) if isinstance(raw_json, str) else dict(raw_json)
        except Exception:
            query = {}

    if not any(query.get(key) for key in ("title", "query", "keywords", "location", "city", "country", "company", "company_name", "work_setup", "workSetup")):
        return False, score_val

    # Match Score Threshold
    threshold = query.get("min_score") or query.get("match_score") or query.get("threshold") or query.get("minScore")
    if threshold is not None:
        try:
            if has_score and score_val < int(threshold):
                return False, score_val
        except (ValueError, TypeError):
            pass

    # Title / Keywords
    title_query = query.get("title") or query.get("query") or query.get("keywords")
    if title_query:
        title_str = str(title_query).strip().lower()
        job_title = str(job.get("title") or "").lower()
        if title_str not in job_title:
            return False, score_val

    # Location / Remote
    loc_query = query.get("location") or query.get("city") or query.get("country")
    if loc_query:
        search_loc = str(loc_query).strip().lower()
        location_obj = job.get("location") if isinstance(job.get("location"), dict) else {}
        job_city = str(job.get("city") or location_obj.get("city") or "").lower()
        job_state = str(job.get("state") or location_obj.get("state") or "").lower()
        job_country = str(job.get("country") or location_obj.get("country") or "").lower()
        job_setup = str(job.get("work_setup") or job.get("workSetup") or "").lower()

        candidates = [job_city, job_state, job_country, job_setup]
        raw_loc = job.get("location")
        if isinstance(raw_loc, dict):
            candidates.extend(str(v).lower() for v in raw_loc.values() if v)
        elif isinstance(raw_loc, str):
            candidates.append(raw_loc.lower())

        raw_locs = job.get("locations")
        if isinstance(raw_locs, list):
            candidates.extend(str(v).lower() for v in raw_locs if v)

        if search_loc in ("remote", "wfh", "work from home"):
            if job_setup != "remote" and not any("remote" in c for c in candidates):
                return False, score_val
        else:
            if not any(search_loc in c for c in candidates):
                return False, score_val

    # Target Company (if restricted in search query)
    comp_query = query.get("company") or query.get("company_name")
    if comp_query:
        comp_str = str(comp_query).strip().lower()
        company_obj = job.get("company") if isinstance(job.get("company"), dict) else {}
        job_comp = str(job.get("company_name") or company_obj.get("name") or "").lower()
        if comp_str not in job_comp:
            return False, score_val

    # Work setup constraint (e.g. 'hybrid', 'onsite')
    setup_query = query.get("work_setup") or query.get("workSetup")
    if setup_query:
        expected_setup = str(setup_query).strip().lower()
        actual_setup = str(job.get("work_setup") or job.get("workSetup") or "").lower()
        if expected_setup != actual_setup:
            return False, score_val

    return True, score_val


def matches_company_watch(job: dict[str, Any], watch: dict[str, Any]) -> bool:
    """Evaluate if a job originates from a company target being watched by a candidate."""
    watch_name = str(watch.get("company_name") or "").strip().lower()
    watch_domain = str(watch.get("company_domain") or "").strip().lower()
    if not watch_name and not watch_domain:
        return False

    company_obj = job.get("company") if isinstance(job.get("company"), dict) else {}
    job_company = str(job.get("company_name") or company_obj.get("name") or "").strip().lower()
    job_domain = str(job.get("company_domain") or company_obj.get("domain") or "").strip().lower()

    if watch_name and job_company and watch_name in job_company:
        return True
    if watch_domain and watch_domain == job_domain:
        return True
    return False


# ── Payload Formatters ────────────────────────────────────────────────────────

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
                "description": f"**Match Score:** `{score}% Match`\nReview the employer listing for current availability and requirements.",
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


def format_generic_payload(job: dict[str, Any], score: int) -> dict[str, Any]:
    """Format a standard JSON webhook payload."""
    return {
        "event": "job.matched",
        "matchScore": score,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "job": job,
    }


def format_daily_digest(
    username: str,
    jobs: list[dict[str, Any]],
    channel: str = "generic",
    candidate_timezone: str | None = None,
) -> dict[str, Any]:
    """
    Format a summarized daily digest of matched jobs for a user.
    Supports 'discord' and 'generic' (or 'email') channel formats.
    """
    date_str = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    total_jobs = len(jobs)

    if channel.lower() == "discord":
        fields = []
        for j in jobs[:10]:
            title = j.get("title", "Software Engineer")
            company = j.get("company_name") or j.get("company", {}).get("name", "Company")
            url = j.get("apply_url") or j.get("applyUrl", "https://hireme.dev")
            score = j.get("matchScore")
            score_label = f" ({score}% Match)" if isinstance(score, (int, float)) and not isinstance(score, bool) and 0 <= score <= 100 else ""
            salary = j.get("salary") or {}
            sal_str = format_salary_string(salary) if isinstance(salary, dict) else "Competitive"
            fields.append({
                "name": f"🎯 {title} — {company}{score_label}",
                "value": f"💰 {sal_str} · [Apply Listing]({url})",
                "inline": False,
            })
        return {
            "username": "HireMe Job Bot",
            "avatar_url": "https://img.logo.dev/hireme.dev?token=pk_test_hireme",
            "embeds": [
                {
                    "title": f"📋 Daily Job Digest for @{username} — {date_str}",
                    "description": f"Here are **{total_jobs}** newly discovered positions matched to your saved searches today.",
                    "color": 0x7C3AED,
                    "fields": fields,
                    "footer": {"text": "HireMe Anti-Spam Job Aggregator · Daily Digest"},
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                }
            ],
        }

    else:
        return {
            "event": "daily_digest",
            "username": username,
            "job_count": total_jobs,
            "date": date_str,
            "jobs": jobs,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }


# ── Delivery Dispatcher ───────────────────────────────────────────────────────

def send_webhook_alert(webhook: dict[str, Any], job: dict[str, Any], score: int) -> bool:
    """Send legacy admin Discord webhook, rejecting all untrusted destinations."""
    platform = webhook.get("platform", "generic").lower()
    url = webhook.get("url", "").strip()
    try:
        parsed = urlsplit(url)
        valid = (platform == "discord" and parsed.scheme == "https" and parsed.hostname == "discord.com"
                 and parsed.port in (None, 443) and not parsed.username and not parsed.password
                 and bool(re.fullmatch(r"/api/webhooks/[A-Za-z0-9_-]+/[A-Za-z0-9_-]+", parsed.path))
                 and not parsed.query and not parsed.fragment)
    except ValueError:
        valid = False
    if not valid:
        log.warning("Rejected unsupported webhook destination")
        return False
    payload = format_discord_payload(job, score)

    try:
        session = requests.Session(impersonate="chrome120")
        resp = session.post(url, json=payload, timeout=6, allow_redirects=False)
        return resp.status_code in (200, 201, 204)
    except Exception as exc:
        log.warning("Webhook alert failed for %s (%s): %s", webhook.get("name"), url, exc)
        return False


def _redact_secret(value: Any, secret: str = "") -> str:
    """Return a string representation with any sensitive credential redacted."""
    text = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
    if secret:
        text = text.replace(secret, "***")
    return text


def _parse_email_address(raw_value: str) -> tuple[str, str]:
    """Parse an email address (optionally with display name) and validate basic syntax."""
    cleaned = raw_value.strip()
    if not cleaned or "\r" in cleaned or "\n" in cleaned:
        return "", ""
    display_name, addr = parseaddr(cleaned)
    addr = addr.strip()
    if not addr or "@" not in addr or any(ch.isspace() for ch in addr):
        return "", ""
    local_part, _, domain = addr.partition("@")
    if not local_part or not domain or "." not in domain:
        return "", ""
    return display_name.strip(), addr


def _build_email_message(
    destination: str,
    subject: str,
    body: str,
    sender: str,
    html_body: str | None = None,
    reply_to: str | None = None,
) -> tuple[EmailMessage, str, str]:
    """Construct an RFC-compliant EmailMessage with Date, Message-ID, and Reply-To."""
    sender_name, sender_addr = _parse_email_address(sender)
    if not sender_addr:
        raise ValueError("Invalid ALERT_SMTP_FROM address")

    dest_name, dest_addr = _parse_email_address(destination)
    if not dest_addr:
        raise ValueError("Invalid destination email address")

    clean_subject = subject.replace("\r", " ").replace("\n", " ").strip()
    sender_domain = sender_addr.rsplit("@", 1)[1]

    reply_to_addr = sender_addr
    if reply_to:
        reply_name, parsed_reply = _parse_email_address(reply_to)
        if parsed_reply:
            reply_to_addr = formataddr((reply_name, parsed_reply)) if reply_name else parsed_reply

    message = EmailMessage()
    message["From"] = formataddr((sender_name, sender_addr)) if sender_name else sender_addr
    message["To"] = formataddr((dest_name, dest_addr)) if dest_name else dest_addr
    message["Subject"] = clean_subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=sender_domain)
    message["Reply-To"] = reply_to_addr
    message.set_content(body)
    if html_body:
        message.add_alternative(html_body, subtype="html")
    return message, sender_addr, dest_addr


def _can_use_resend_https_fallback(host: str, password: str) -> bool:
    return host.strip().lower() == "smtp.resend.com" and password.strip().startswith("re_")


def _send_email_via_resend_api(
    sender: str,
    destination: str,
    subject: str,
    body: str,
    *,
    html_body: str | None = None,
    reply_to: str | None = None,
    api_key: str,
) -> bool:
    """Deliver email via Resend's official HTTPS API when outbound SMTP ports are blocked."""
    clean_key = api_key.strip()
    payload: dict[str, Any] = {
        "from": sender,
        "to": [destination],
        "subject": subject,
        "text": body,
    }
    if html_body:
        payload["html"] = html_body
    if reply_to:
        payload["reply_to"] = reply_to

    try:
        resp = requests.post(
            "https://api.resend.com/emails",
            headers={
                "Authorization": f"Bearer {clean_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=10,
            allow_redirects=False,
        )
        if resp.status_code in (200, 201):
            email_id = ""
            try:
                email_id = str(resp.json().get("id") or "")
            except Exception:
                pass
            log.info(
                "Email alert delivered via Resend HTTPS API fallback to %s (id=%s)",
                destination,
                email_id or "unknown",
            )
            return True
        log.error(
            "Resend HTTPS API fallback failed (status=%s): %s",
            resp.status_code,
            _redact_secret(resp.text[:300], clean_key),
        )
        return False
    except Exception as exc:
        log.error(
            "Resend HTTPS API fallback error (%s): %s",
            type(exc).__name__,
            _redact_secret(exc, clean_key),
        )
        return False


def is_email_configured() -> bool:
    """Return True when SMTP host and a valid sender address are configured."""
    host = os.getenv("ALERT_SMTP_HOST", "").strip()
    _, sender_addr = _parse_email_address(os.getenv("ALERT_SMTP_FROM", ""))
    return bool(host and sender_addr)


def _send_email(destination: str, subject: str, body: str, html_body: str | None = None) -> bool:
    host = os.getenv("ALERT_SMTP_HOST", "").strip()
    sender = os.getenv("ALERT_SMTP_FROM", "").strip()
    if not host or not sender:
        log.warning("Email alert unavailable: ALERT_SMTP_HOST or ALERT_SMTP_FROM is missing")
        return False

    try:
        port = int(os.getenv("ALERT_SMTP_PORT", "587"))
    except ValueError:
        log.warning("Email alert unavailable: invalid ALERT_SMTP_PORT")
        return False

    reply_to = os.getenv("ALERT_SMTP_REPLY_TO", "").strip() or None
    try:
        message, _sender_addr, dest_addr = _build_email_message(
            destination=destination,
            subject=subject,
            body=body,
            sender=sender,
            html_body=html_body,
            reply_to=reply_to,
        )
    except ValueError as exc:
        log.warning("Email alert rejected before send: %s", exc)
        return False

    username = os.getenv("ALERT_SMTP_USERNAME", "").strip()
    password = os.getenv("ALERT_SMTP_PASSWORD", "")
    if host.lower() == "smtp.gmail.com" and password:
        # Google App Passwords are often copied with 4-char space groups.
        password = password.replace(" ", "")

    context = ssl.create_default_context()
    try:
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=10, context=context) as smtp:
                smtp.ehlo()
                if username and password:
                    smtp.login(username, password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=10) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                if username and password:
                    smtp.login(username, password)
                smtp.send_message(message)
        return True
    except smtplib.SMTPAuthenticationError as exc:
        log.error(
            "Email alert SMTP authentication failed for %s:%s (code=%s): %s",
            host,
            port,
            exc.smtp_code,
            _redact_secret(exc.smtp_error, password),
        )
        return False
    except smtplib.SMTPRecipientsRefused as exc:
        log.warning(
            "Email alert recipient refused by %s:%s: %s",
            host,
            port,
            _redact_secret(list(exc.recipients.keys()), password),
        )
        return False
    except smtplib.SMTPDataError as exc:
        log.error(
            "Email alert SMTP data error from %s:%s (code=%s): %s",
            host,
            port,
            exc.smtp_code,
            _redact_secret(exc.smtp_error, password),
        )
        return False
    except smtplib.SMTPException as exc:
        log.error(
            "Email alert SMTP failure via %s:%s (%s): %s",
            host,
            port,
            type(exc).__name__,
            _redact_secret(exc, password),
        )
        return False
    except (TimeoutError, socket.timeout, OSError) as exc:
        log.warning(
            "Email alert SMTP network failure for %s:%s (%s): %s",
            host,
            port,
            type(exc).__name__,
            _redact_secret(exc, password),
        )
        if _can_use_resend_https_fallback(host, password):
            return _send_email_via_resend_api(
                sender=message["From"],
                destination=dest_addr,
                subject=message["Subject"],
                body=body,
                html_body=html_body,
                reply_to=message["Reply-To"],
                api_key=password,
            )
        return False


def send_test_email_alert(destination: str) -> bool:
    """Send a test email to confirm inbox delivery is working."""
    subject = "HireMe Job Alerts — Test Email"
    body = (
        "Hi there,\n\n"
        "Your HireMe email alert pipeline is configured and delivering to your inbox.\n"
        "You will receive matching job alerts here whenever new roles match your saved searches or company watches.\n\n"
        "— HireMe"
    )
    return _send_email(destination, subject, body)


def send_verification_code(channel: str, destination: str, code: str) -> bool:
    message = f"Your HireMe alert verification code is: {code}\nIt expires in 15 minutes."
    if channel == "email":
        return _send_email(destination, "Verify your HireMe job alerts", message)
    return False


def send_alert_to_channel(channel: str, job: dict[str, Any], score: int | None, username: str = "") -> bool:
    """Deliver to the user's verified destination through a fixed provider adapter."""
    from app.db.saved_searches_repo import get_verified_alert_destination
    if channel != "email" or not username:
        log.warning("Unsupported alert channel '%s' for %s", channel, username)
        return False
    destination = get_verified_alert_destination(username, channel)
    if not destination:
        log.info("No verified %s destination configured for %s", channel, username)
        return False
    company_obj = job.get("company") if isinstance(job.get("company"), dict) else {}
    company = job.get("company_name") or company_obj.get("name") or "Company"
    title = str(job.get("title") or "Role")
    body = f"{title} at {company}\n\n{job.get('apply_url') or job.get('applyUrl') or ''}\n"
    if score is not None:
        body += f"\nPersonalized match: {score}%\n"
    return _send_email(destination, f"HireMe job alert: {title[:90]}", body)


def dispatch_job_alerts(jobs: list[Any], respect_quiet_hours: bool = True) -> int:
    """
    Check newly ingested jobs against active user saved searches and company watches.
    Records each user/job delivery and retries failed attempts on later runs.
    Returns confirmed sends only.
    """
    if not jobs:
        return 0

    init_notifications_db()

    from app.db.saved_searches_repo import get_active_saved_searches, get_active_company_watches, get_verified_alert_destination
    from app.db.database import get_active_webhooks

    saved_searches = get_active_saved_searches()
    company_watches = get_active_company_watches()
    webhooks = get_active_webhooks()

    dispatched = 0

    for raw_job in jobs:
        job = raw_job.to_api_dict() if hasattr(raw_job, "to_api_dict") else dict(raw_job)

        raw_score = job.get("matchScore")
        score_val = int(raw_score) if isinstance(raw_score, (int, float)) and not isinstance(raw_score, bool) and 0 <= raw_score <= 100 else None

        job_id = str(job.get("id") or job.get("job_id") or job.get("apply_url") or job.get("applyUrl") or "")
        if not job_id:
            continue

        notified_users_for_job: set[str] = set()

        # 1. Match against active user saved searches
        for ss in saved_searches:
            username = ss.get("username")
            if not username or username in notified_users_for_job:
                continue

            query = ss.get("search_query") or {}
            if isinstance(ss.get("search_query_json"), str):
                try:
                    query = json.loads(ss["search_query_json"])
                except Exception:
                    pass

            candidate_tz = query.get("candidate_timezone") or query.get("timezone")
            if respect_quiet_hours and candidate_tz and is_within_quiet_hours(candidate_tz):
                log.info("Quiet hours active for %s (%s). Suppressing instant alert.", username, candidate_tz)
                continue

            matched, match_score = matches_saved_search(job, ss)
            if matched:
                channel = ss.get("alert_channel") or "none"
                if channel != "email" or not get_verified_alert_destination(username, channel):
                    continue
                if not _reserve_delivery(username, job_id, channel):
                    continue
                success = send_alert_to_channel(channel, job, score_val, username=username)
                _finish_delivery(username, job_id, success, "Provider rejected or unavailable" if not success else "")
                if success:
                    record_alert_sent(username, job_id, channel=channel)
                    notified_users_for_job.add(username)
                    dispatched += 1

        # 2. Match against active company watches
        for cw in company_watches:
            username = cw.get("username")
            if not username or username in notified_users_for_job:
                continue

            if matches_company_watch(job, cw):
                channel = "email" if get_verified_alert_destination(username, "email") else None
                if not channel or not _reserve_delivery(username, job_id, channel):
                    continue
                success = send_alert_to_channel(channel, job, score_val, username=username)
                _finish_delivery(username, job_id, success, "Provider rejected or unavailable" if not success else "")
                if success:
                    record_alert_sent(username, job_id, channel=channel)
                    notified_users_for_job.add(username)
                    dispatched += 1

        # 3. Global webhooks (for backward compatibility / unowned admin endpoints)
        for wh in webhooks:
            min_score = wh.get("min_score", 85)
            if score_val is not None and score_val >= min_score:
                success = send_webhook_alert(wh, job, score_val)
                if success:
                    dispatched += 1

    if dispatched > 0:
        log.info("Dispatched %d notifications for newly discovered positions.", dispatched)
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
