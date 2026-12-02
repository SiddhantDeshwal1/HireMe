"""Explicit one-time administrator setup.

Set HIREME_BOOTSTRAP_ADMIN_USERNAME and HIREME_BOOTSTRAP_ADMIN_PASSWORD in the
process environment, then run this module from backend/. Passwords are never
accepted as command-line arguments.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.auth import hash_password
from app.db.database import create_user, get_connection, get_user_by_username, init_db


def bootstrap() -> str:
    username = os.getenv("HIREME_BOOTSTRAP_ADMIN_USERNAME", "").strip().lower()
    password = os.getenv("HIREME_BOOTSTRAP_ADMIN_PASSWORD", "")
    if not username or len(password) < 16 or password.lower() == "admin":
        raise ValueError("Set an administrator username and a unique password of at least 16 characters")
    init_db()
    existing = get_user_by_username(username)
    password_hash = hash_password(password)
    if existing:
        with get_connection() as conn:
            conn.execute("UPDATE users SET password_hash = ?, role = 'admin' WHERE username = ?", (password_hash, username))
            conn.commit()
    else:
        create_user(username, password_hash, role="admin", onboarding_completed=True)
    return username


if __name__ == "__main__":
    print(f"Administrator {bootstrap()} configured")
