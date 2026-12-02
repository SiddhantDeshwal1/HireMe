"""
HireMe Saved Searches & Company Watches Engine
=============================================
Manages user-isolated saved search queries, match criteria, target company
monitoring, and notification alert channel preferences.
"""
from __future__ import annotations

import json
import logging
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from auth import require_current_user
from cache import cache
from database import get_connection, get_or_create_user_profile, update_user_profile

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/user", tags=["Saved searches & company watches"])
ALERT_CHANNELS = {"none", "email", "telegram"}


def _validate_alert_channel(channel: str) -> str:
    clean = channel.strip().lower()
    if clean not in ALERT_CHANNELS:
        raise ValueError("Alert channel must be email, telegram, or none")
    return clean


# ── Database Initialization ───────────────────────────────────────────────────

def init_saved_searches_db() -> None:
    """Ensure saved search and company watch tables exist."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_saved_searches (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                name TEXT NOT NULL,
                search_query_json TEXT NOT NULL DEFAULT '{}',
                alert_channel TEXT DEFAULT 'webhook',
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_saved_searches_user ON user_saved_searches(username, is_active);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_company_watches (
                id TEXT PRIMARY KEY,
                username TEXT NOT NULL,
                company_name TEXT NOT NULL,
                company_domain TEXT DEFAULT '',
                is_active INTEGER DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE(username, company_name)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_company_watches_user ON user_company_watches(username, is_active);")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_alert_destinations (
                username TEXT NOT NULL,
                channel TEXT NOT NULL,
                destination TEXT NOT NULL,
                verification_hash TEXT,
                verification_expires_at TEXT,
                verified_at TEXT,
                requested_at TEXT,
                PRIMARY KEY (username, channel)
            );
        """)


# ── Saved Searches CRUD ───────────────────────────────────────────────────────

def _row_to_saved_search(row: Any) -> dict[str, Any]:
    raw_query = row["search_query_json"]
    try:
        query_dict = json.loads(raw_query) if isinstance(raw_query, str) else dict(raw_query)
    except Exception:
        query_dict = {}

    return {
        "id": row["id"],
        "username": row["username"],
        "name": row["name"],
        "search_query": query_dict,
        "search_query_json": raw_query if isinstance(raw_query, str) else json.dumps(raw_query),
        "alert_channel": row["alert_channel"] if row["alert_channel"] in ALERT_CHANNELS else "none",
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def create_saved_search(
    username: str,
    name: str,
    search_query: dict[str, Any] | str,
    alert_channel: str = "none",
    is_active: bool = True,
) -> dict[str, Any]:
    """Create a new saved search for a user."""
    init_saved_searches_db()
    alert_channel = _validate_alert_channel(alert_channel)
    search_id = str(uuid.uuid4())
    now = datetime.now(timezone.utc).isoformat()

    if isinstance(search_query, str):
        query_json = search_query
    else:
        query_json = json.dumps(search_query)

    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO user_saved_searches (id, username, name, search_query_json, alert_channel, is_active, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (search_id, username, name.strip(), query_json, alert_channel.strip(), 1 if is_active else 0, now),
        )

    return get_saved_search(search_id, username=username) or {
        "id": search_id,
        "username": username,
        "name": name.strip(),
        "search_query": json.loads(query_json) if isinstance(query_json, str) else query_json,
        "search_query_json": query_json,
        "alert_channel": alert_channel.strip(),
        "is_active": is_active,
        "created_at": now,
    }


def get_saved_search(search_id: str, username: str | None = None) -> dict[str, Any] | None:
    """Fetch a saved search by ID, optionally verifying ownership."""
    init_saved_searches_db()
    with get_connection() as conn:
        if username:
            row = conn.execute(
                "SELECT * FROM user_saved_searches WHERE id = ? AND username = ?",
                (search_id, username),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM user_saved_searches WHERE id = ?",
                (search_id,),
            ).fetchone()

        if not row:
            return None
        return _row_to_saved_search(row)


def list_saved_searches(username: str, active_only: bool = False) -> list[dict[str, Any]]:
    """List saved searches for a given user."""
    init_saved_searches_db()
    with get_connection() as conn:
        if active_only:
            rows = conn.execute(
                "SELECT * FROM user_saved_searches WHERE username = ? AND is_active = 1 ORDER BY created_at DESC",
                (username,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM user_saved_searches WHERE username = ? ORDER BY created_at DESC",
                (username,),
            ).fetchall()
        return [_row_to_saved_search(r) for r in rows]


def update_saved_search(
    search_id: str,
    username: str,
    name: str | None = None,
    search_query: dict[str, Any] | str | None = None,
    alert_channel: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any] | None:
    """Update fields of an existing user-owned saved search."""
    init_saved_searches_db()
    existing = get_saved_search(search_id, username=username)
    if not existing:
        return None

    updates = []
    params = []

    if name is not None:
        updates.append("name = ?")
        params.append(name.strip())
    if search_query is not None:
        updates.append("search_query_json = ?")
        params.append(json.dumps(search_query) if isinstance(search_query, dict) else str(search_query))
    if alert_channel is not None:
        updates.append("alert_channel = ?")
        params.append(_validate_alert_channel(alert_channel))
    if is_active is not None:
        updates.append("is_active = ?")
        params.append(1 if is_active else 0)

    if not updates:
        return existing

    params.extend([search_id, username])
    sql = f"UPDATE user_saved_searches SET {', '.join(updates)} WHERE id = ? AND username = ?"

    with get_connection() as conn:
        conn.execute(sql, params)

    return get_saved_search(search_id, username=username)


def delete_saved_search(search_id: str, username: str) -> bool:
    """Delete a user-owned saved search."""
    init_saved_searches_db()
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM user_saved_searches WHERE id = ? AND username = ?",
            (search_id, username),
        )
        return cursor.rowcount > 0


def get_active_saved_searches() -> list[dict[str, Any]]:
    """Retrieve all active saved searches across all users for ingestion matching."""
    init_saved_searches_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM user_saved_searches WHERE is_active = 1 ORDER BY created_at DESC"
        ).fetchall()
        return [_row_to_saved_search(r) for r in rows]


# ── Company Watches CRUD ──────────────────────────────────────────────────────

def _row_to_company_watch(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "username": row["username"],
        "company_name": row["company_name"],
        "company_domain": row["company_domain"] or "",
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


def create_company_watch(
    username: str,
    company_name: str,
    company_domain: str = "",
    is_active: bool = True,
) -> dict[str, Any]:
    """Create or update a company watch for a user."""
    init_saved_searches_db()
    now = datetime.now(timezone.utc).isoformat()
    clean_name = company_name.strip()
    clean_domain = company_domain.strip().lower()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM user_company_watches WHERE username = ? AND company_name = ?",
            (username, clean_name),
        ).fetchone()

        if existing:
            watch_id = existing["id"]
            conn.execute(
                """
                UPDATE user_company_watches
                SET company_domain = ?, is_active = ?, created_at = ?
                WHERE id = ?
                """,
                (clean_domain or "", 1 if is_active else 0, now, watch_id),
            )
        else:
            watch_id = str(uuid.uuid4())
            conn.execute(
                """
                INSERT INTO user_company_watches (id, username, company_name, company_domain, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (watch_id, username, clean_name, clean_domain, 1 if is_active else 0, now),
            )

    return get_company_watch(watch_id, username=username) or {
        "id": watch_id,
        "username": username,
        "company_name": clean_name,
        "company_domain": clean_domain,
        "is_active": is_active,
        "created_at": now,
    }


def get_company_watch(watch_id: str, username: str | None = None) -> dict[str, Any] | None:
    """Fetch a company watch by ID."""
    init_saved_searches_db()
    with get_connection() as conn:
        if username:
            row = conn.execute(
                "SELECT * FROM user_company_watches WHERE id = ? AND username = ?",
                (watch_id, username),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM user_company_watches WHERE id = ?",
                (watch_id,),
            ).fetchone()

        if not row:
            return None
        return _row_to_company_watch(row)


def list_company_watches(username: str, active_only: bool = False) -> list[dict[str, Any]]:
    """List company watches for a user."""
    init_saved_searches_db()
    with get_connection() as conn:
        if active_only:
            rows = conn.execute(
                "SELECT * FROM user_company_watches WHERE username = ? AND is_active = 1 ORDER BY created_at DESC",
                (username,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM user_company_watches WHERE username = ? ORDER BY created_at DESC",
                (username,),
            ).fetchall()
        return [_row_to_company_watch(r) for r in rows]


def update_company_watch(
    watch_id: str,
    username: str,
    is_active: bool | None = None,
    company_domain: str | None = None,
) -> dict[str, Any] | None:
    """Update active state or domain of an existing company watch."""
    init_saved_searches_db()
    existing = get_company_watch(watch_id, username=username)
    if not existing:
        return None

    updates = []
    params = []

    if is_active is not None:
        updates.append("is_active = ?")
        params.append(1 if is_active else 0)
    if company_domain is not None:
        updates.append("company_domain = ?")
        params.append(company_domain.strip().lower())

    if not updates:
        return existing

    params.extend([watch_id, username])
    sql = f"UPDATE user_company_watches SET {', '.join(updates)} WHERE id = ? AND username = ?"

    with get_connection() as conn:
        conn.execute(sql, params)

    return get_company_watch(watch_id, username=username)


def delete_company_watch(watch_id: str, username: str) -> bool:
    """Delete a user-owned company watch."""
    init_saved_searches_db()
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM user_company_watches WHERE id = ? AND username = ?",
            (watch_id, username),
        )
        return cursor.rowcount > 0


def get_active_company_watches() -> list[dict[str, Any]]:
    """Retrieve all active company watches across all users."""
    init_saved_searches_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM user_company_watches WHERE is_active = 1 ORDER BY created_at DESC"
        ).fetchall()
        return [_row_to_company_watch(r) for r in rows]


# ── Verified alert destinations ──────────────────────────────────────────────

def _normalise_destination(channel: str, destination: str) -> str:
    channel = _validate_alert_channel(channel)
    value = destination.strip()
    if channel == "email" and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("Enter a valid email address")
    if channel == "telegram" and not re.fullmatch(r"-?[1-9][0-9]{0,19}", value):
        raise ValueError("Enter a numeric Telegram chat ID")
    if channel == "none":
        raise ValueError("None does not need a destination")
    return value


def list_alert_destinations(username: str) -> list[dict[str, Any]]:
    init_saved_searches_db()
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT channel, destination, verified_at FROM user_alert_destinations WHERE username = ? ORDER BY channel",
            (username,),
        ).fetchall()
    return [
        {"channel": row["channel"], "destination": row["destination"], "verified": bool(row["verified_at"])}
        for row in rows
    ]


def get_verified_alert_destination(username: str, channel: str) -> str | None:
    if channel not in {"email", "telegram"}:
        return None
    init_saved_searches_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT destination FROM user_alert_destinations WHERE username = ? AND channel = ? AND verified_at IS NOT NULL",
            (username, channel),
        ).fetchone()
    return str(row["destination"]) if row else None


def request_alert_destination_verification(username: str, channel: str, destination: str) -> bool:
    """Send a challenge through a fixed channel adapter. Never trust a URL from the request."""
    channel = _validate_alert_channel(channel)
    destination = _normalise_destination(channel, destination)
    init_saved_searches_db()
    now = datetime.now(timezone.utc)
    with get_connection() as conn:
        previous = conn.execute(
            "SELECT requested_at FROM user_alert_destinations WHERE username = ? AND channel = ?",
            (username, channel),
        ).fetchone()
        if previous and previous["requested_at"]:
            try:
                requested = datetime.fromisoformat(previous["requested_at"])
                if requested > now - timedelta(minutes=1):
                    raise ValueError("Wait a minute before requesting another verification code")
            except ValueError as exc:
                if "Wait a minute" in str(exc):
                    raise
    code = secrets.token_urlsafe(9)
    from notifications import send_verification_code
    if not send_verification_code(channel, destination, code):
        return False
    challenge_hash = hashlib.sha256(f"{username}:{channel}:{destination}:{code}".encode()).hexdigest()
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO user_alert_destinations
                (username, channel, destination, verification_hash, verification_expires_at, verified_at, requested_at)
            VALUES (?, ?, ?, ?, ?, NULL, ?)
            ON CONFLICT(username, channel) DO UPDATE SET
                destination = excluded.destination,
                verification_hash = excluded.verification_hash,
                verification_expires_at = excluded.verification_expires_at,
                verified_at = NULL,
                requested_at = excluded.requested_at
        """, (username, channel, destination, challenge_hash, (now + timedelta(minutes=15)).isoformat(), now.isoformat()))
    return True


def confirm_alert_destination(username: str, channel: str, code: str) -> bool:
    channel = _validate_alert_channel(channel)
    init_saved_searches_db()
    with get_connection() as conn:
        row = conn.execute(
            "SELECT destination, verification_hash, verification_expires_at FROM user_alert_destinations WHERE username = ? AND channel = ?",
            (username, channel),
        ).fetchone()
        if not row or not row["verification_hash"] or not row["verification_expires_at"]:
            return False
        if datetime.fromisoformat(row["verification_expires_at"]) < datetime.now(timezone.utc):
            return False
        expected = hashlib.sha256(f"{username}:{channel}:{row['destination']}:{code}".encode()).hexdigest()
        if not hmac.compare_digest(expected, row["verification_hash"]):
            return False
        conn.execute("""
            UPDATE user_alert_destinations SET verified_at = ?, verification_hash = NULL,
                verification_expires_at = NULL WHERE username = ? AND channel = ?
        """, (datetime.now(timezone.utc).isoformat(), username, channel))
    return True


def delete_alert_destination(username: str, channel: str) -> bool:
    channel = _validate_alert_channel(channel)
    init_saved_searches_db()
    with get_connection() as conn:
        result = conn.execute(
            "DELETE FROM user_alert_destinations WHERE username = ? AND channel = ?",
            (username, channel),
        )
    return result.rowcount > 0


# ── Pydantic Request Models ───────────────────────────────────────────────────

class SavedSearchCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200, description="Friendly title for saved search")
    search_query: dict[str, Any] | None = Field(default=None, description="Search filter criteria dictionary")
    search_query_json: str | None = Field(default=None, description="Raw JSON string of search filter criteria")
    alert_channel: str = Field(default="none", max_length=20, description="Verified email, Telegram, or none")
    is_active: bool = Field(default=True, description="Whether alert dispatching is active")


class CompanyWatchCreateRequest(BaseModel):
    company_name: str = Field(min_length=1, max_length=200, description="Target company name to monitor")
    company_domain: str = Field(default="", max_length=200, description="Optional domain (e.g. stripe.com)")
    is_active: bool = Field(default=True, description="Whether monitoring is active")


class AlertDestinationRequest(BaseModel):
    channel: str = Field(max_length=20)
    destination: str = Field(min_length=1, max_length=254)


class AlertDestinationConfirmRequest(BaseModel):
    channel: str = Field(max_length=20)
    code: str = Field(min_length=1, max_length=100)


class AlertContactSyncRequest(BaseModel):
    email: str | None = Field(default=None, max_length=254)
    telegramChatId: str | None = Field(default=None, max_length=32)


def _extract_contact_settings(profile: dict[str, Any]) -> dict[str, str]:
    prefs = profile.get("preferences") or {}
    email = str(profile.get("email") or "").strip()
    telegram_chat_id = str(
        profile.get("telegramChatId")
        or profile.get("telegram_chat_id")
        or prefs.get("telegramChatId")
        or prefs.get("telegram_chat_id")
        or ""
    ).strip()
    return {
        "email": email,
        "telegramChatId": telegram_chat_id,
    }


# ── HTTP Endpoints (Saved Searches) ───────────────────────────────────────────

@router.get("/saved-searches")
async def get_user_saved_searches(
    current_user: dict = Depends(require_current_user),
):
    """Retrieve all saved search queries configured by the current user."""
    searches = list_saved_searches(current_user["username"])
    return {"data": searches, "count": len(searches)}


@router.post("/saved-searches", status_code=status.HTTP_201_CREATED)
async def create_user_saved_search(
    req: SavedSearchCreateRequest,
    current_user: dict = Depends(require_current_user),
):
    """Create a new saved search query with alert preferences."""
    if not req.name.strip():
        raise HTTPException(status_code=400, detail="Search name cannot be empty")

    if req.search_query is not None:
        query_val = req.search_query
    elif req.search_query_json:
        try:
            query_val = json.loads(req.search_query_json)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid search_query_json syntax")
    else:
        query_val = {}

    try:
        created = create_saved_search(
            username=current_user["username"],
            name=req.name.strip(),
            search_query=query_val,
            alert_channel=req.alert_channel,
            is_active=req.is_active,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"success": True, "data": created}


@router.delete("/saved-searches/{id}")
async def delete_user_saved_search(
    id: str,
    current_user: dict = Depends(require_current_user),
):
    """Delete a saved search belonging to the authenticated user."""
    deleted = delete_saved_search(id, current_user["username"])
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Saved search not found or not owned by user",
        )
    return {"success": True, "message": "Saved search deleted successfully"}


# ── HTTP Endpoints (Company Watches) ──────────────────────────────────────────

@router.get("/company-watches")
async def get_user_company_watches(
    current_user: dict = Depends(require_current_user),
):
    """Retrieve all company watch targets configured by the current user."""
    watches = list_company_watches(current_user["username"])
    return {"data": watches, "count": len(watches)}


@router.post("/company-watches", status_code=status.HTTP_201_CREATED)
async def create_user_company_watch(
    req: CompanyWatchCreateRequest,
    current_user: dict = Depends(require_current_user),
):
    """Create or re-activate a monitored company watch for the current user."""
    if not req.company_name.strip():
        raise HTTPException(status_code=400, detail="Company name cannot be empty")

    created = create_company_watch(
        username=current_user["username"],
        company_name=req.company_name.strip(),
        company_domain=req.company_domain.strip(),
        is_active=req.is_active,
    )
    return {"success": True, "data": created}


@router.delete("/company-watches/{id}")
async def delete_user_company_watch(
    id: str,
    current_user: dict = Depends(require_current_user),
):
    """Remove a company watch belonging to the authenticated user."""
    deleted = delete_company_watch(id, current_user["username"])
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Company watch not found or not owned by user",
        )
    return {"success": True, "message": "Company watch deleted successfully"}


@router.get("/alert-destinations")
async def get_user_alert_destinations(current_user: dict = Depends(require_current_user)):
    destinations = list_alert_destinations(current_user["username"])
    profile = get_or_create_user_profile(current_user["username"])
    return {
        "data": destinations,
        "count": len(destinations),
        "settings": _extract_contact_settings(profile),
    }


def _sync_alert_contact_settings(username: str, req: AlertContactSyncRequest) -> dict[str, Any]:
    profile = get_or_create_user_profile(username)
    update_data: dict[str, Any] = {}

    if req.email is not None:
        clean_email = req.email.strip()
        if clean_email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", clean_email):
            raise HTTPException(status_code=400, detail="Enter a valid email address")
        update_data["email"] = clean_email

    if req.telegramChatId is not None:
        clean_tg = req.telegramChatId.strip()
        if clean_tg and not re.fullmatch(r"-?[1-9][0-9]{0,19}", clean_tg):
            raise HTTPException(status_code=400, detail="Enter a numeric Telegram chat ID")
        update_data["telegramChatId"] = clean_tg

    if update_data:
        profile = update_user_profile(username, update_data)
        cache.invalidate_all()

    return {"success": True, "settings": _extract_contact_settings(profile)}


@router.post("/alert-destinations/sync-settings")
async def sync_user_alert_settings(
    req: AlertContactSyncRequest,
    current_user: dict = Depends(require_current_user),
):
    return _sync_alert_contact_settings(current_user["username"], req)


@router.put("/alert-destinations/contact")
async def update_user_alert_contact(
    req: AlertContactSyncRequest,
    current_user: dict = Depends(require_current_user),
):
    return _sync_alert_contact_settings(current_user["username"], req)


@router.post("/alert-destinations/verification")
async def start_user_alert_destination_verification(
    req: AlertDestinationRequest,
    current_user: dict = Depends(require_current_user),
):
    try:
        sent = request_alert_destination_verification(current_user["username"], req.channel, req.destination)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not sent:
        raise HTTPException(status_code=503, detail="Delivery is unavailable. Check server email or Telegram configuration.")
    return {"success": True, "message": "A verification code was sent to this destination."}


@router.post("/alert-destinations/confirm")
async def confirm_user_alert_destination(
    req: AlertDestinationConfirmRequest,
    current_user: dict = Depends(require_current_user),
):
    try:
        confirmed = confirm_alert_destination(current_user["username"], req.channel, req.code)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not confirmed:
        raise HTTPException(status_code=400, detail="The verification code is invalid or expired.")
    return {"success": True}


@router.delete("/alert-destinations/{channel}")
async def delete_user_alert_destination(channel: str, current_user: dict = Depends(require_current_user)):
    try:
        deleted = delete_alert_destination(current_user["username"], channel)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Destination not found")
    return {"success": True}
