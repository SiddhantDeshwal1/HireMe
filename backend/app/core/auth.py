"""
HireMe Authentication & Security Engine
=======================================
Implements bcrypt password hashing, JWT bearer token issuance, validation,
and FastAPI security dependencies.
"""
from __future__ import annotations

import logging
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import app.core.config  # noqa: F401  # Ensure root .env is loaded before reading JWT_SECRET

log = logging.getLogger(__name__)

_configured_secret = os.getenv("JWT_SECRET", "")
if os.getenv("APP_ENV", "development").lower() == "production" and len(_configured_secret) < 32:
    raise RuntimeError("Production requires a unique JWT_SECRET of at least 32 characters")
# A process-local key keeps development usable without a reusable public secret.
JWT_SECRET = _configured_secret or secrets.token_urlsafe(48)
JWT_ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 7

bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt with salt."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    if not password or not hashed:
        return False
    try:
        # Standard bcrypt
        if hashed.startswith("$2b$") or hashed.startswith("$2a$"):
            return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
        return False
    except Exception as exc:
        log.warning("Password verification error: %s", exc)
        return False


def create_access_token(data: dict[str, Any], expires_delta: timedelta | None = None) -> str:
    """Create a signed JWT access token."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)

    to_encode.update({
        "exp": expire,
        "iat": now,
        "iss": "hireme-auth",
    })
    return jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decode and validate a JWT access token. Returns payload or None."""
    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGORITHM],
            issuer="hireme-auth",
        )
        return payload
    except jwt.PyJWTError as exc:
        log.debug("JWT decode failed: %s", exc)
        return None


async def get_current_user_optional(
    auth: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict[str, Any] | None:
    """
    Extract the current user from the Authorization header if provided.
    Does not raise 401 if unauthenticated (useful for public/optional routes).
    """
    from app.db.database import get_user_by_username

    if auth is None or not auth.credentials:
        return None

    payload = decode_access_token(auth.credentials)
    if payload is None:
        return None

    username = payload.get("sub")
    if not username:
        return None

    user = get_user_by_username(username)
    return user


async def require_current_user(
    user: dict[str, Any] | None = Depends(get_current_user_optional),
) -> dict[str, Any]:
    """Dependency that strictly requires an authenticated user."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please provide a valid Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def require_admin_user(
    user: dict[str, Any] = Depends(require_current_user),
) -> dict[str, Any]:
    """Dependency that strictly requires an admin user."""
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges required to perform this action.",
        )
    return user
