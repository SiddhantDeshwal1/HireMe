"""
HireMe Saved Searches & Company Watches API Router
================================================
Thin FastAPI router for user-isolated saved search queries, target company
watches, and verified alert destination management.
"""
from __future__ import annotations

import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.auth import require_current_user
from app.core.cache import cache
from app.core.notifications import is_email_configured, is_telegram_configured, send_test_email_alert
from app.db.database import get_or_create_user_profile, update_user_profile
from app.db.saved_searches_repo import (
    confirm_alert_destination,
    create_company_watch,
    create_saved_search,
    delete_alert_destination,
    delete_company_watch,
    delete_saved_search,
    get_verified_alert_destination,
    list_alert_destinations,
    list_company_watches,
    list_saved_searches,
    request_alert_destination_verification,
)

router = APIRouter(prefix="/api/v1/user", tags=["Saved searches & company watches"])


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
        "providerStatus": {
            "emailConfigured": is_email_configured(),
            "telegramConfigured": is_telegram_configured(),
        },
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


@router.post("/alert-destinations/test")
async def send_user_alert_test_email(current_user: dict = Depends(require_current_user)):
    """Send a test email to the user's verified email alert destination."""
    if not is_email_configured():
        raise HTTPException(
            status_code=503,
            detail="Email SMTP is not configured in .env (set ALERT_SMTP_HOST and ALERT_SMTP_FROM).",
        )
    destination = get_verified_alert_destination(current_user["username"], "email")
    if not destination:
        raise HTTPException(
            status_code=400,
            detail="Verify your email address first before sending a test alert.",
        )
    if not send_test_email_alert(destination):
        raise HTTPException(
            status_code=503,
            detail="Could not send the test email. Check your SMTP credentials in .env.",
        )
    return {"success": True, "message": f"Test email sent to {destination}."}
