import pytest
import sys
import os
import subprocess
import uuid
from datetime import timedelta
from pathlib import Path

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.auth import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
)
from scripts.bootstrap_admin import bootstrap
from app.db.database import get_connection
from app.db.database import (
    init_db,
    create_user,
    get_user_by_username,
    authenticate_user,
)


@pytest.fixture(autouse=True)
def setup_database():
    init_db()


def test_password_hashing_and_verification():
    raw_password = "SecretPassword123!"
    hashed = hash_password(raw_password)

    assert hashed != raw_password
    assert verify_password(raw_password, hashed) is True
    assert verify_password("WrongPassword", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password("legacy-password", "legacy-password") is False


def test_no_seeded_admin_credential_survives_initialization():
    init_db()
    with get_connection() as conn:
        row = conn.execute("SELECT role, password_hash FROM users WHERE id = 'usr_sudo_admin'").fetchone()
    assert row is None or (row["role"] != "admin" and not verify_password("admin", row["password_hash"]))


def test_explicit_admin_bootstrap(monkeypatch):
    username = f"bootstrap_{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv("HIREME_BOOTSTRAP_ADMIN_USERNAME", username)
    monkeypatch.setenv("HIREME_BOOTSTRAP_ADMIN_PASSWORD", "unique-secret-123456789")
    assert bootstrap() == username
    assert get_user_by_username(username)["role"] == "admin"
    assert authenticate_user(username, "unique-secret-123456789") is not None


def test_production_rejects_missing_jwt_secret():
    env = os.environ.copy()
    env["APP_ENV"] = "production"
    env.pop("JWT_SECRET", None)
    result = subprocess.run(
        [sys.executable, "-c", "import app.core.auth"],
        cwd=BACKEND_DIR,
        env=env,
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert "Production requires a unique JWT_SECRET" in result.stderr


def test_jwt_token_creation_and_decoding():
    payload = {"sub": "alex_developer", "role": "candidate"}
    token = create_access_token(payload, expires_delta=timedelta(hours=1))

    assert isinstance(token, str)
    assert len(token) > 20

    decoded = decode_access_token(token)
    assert decoded is not None
    assert decoded["sub"] == "alex_developer"
    assert decoded["role"] == "candidate"
    assert decoded["iss"] == "hireme-auth"


def test_jwt_token_expired():
    payload = {"sub": "expired_user"}
    # Token expired 1 minute ago
    token = create_access_token(payload, expires_delta=timedelta(minutes=-1))
    decoded = decode_access_token(token)
    assert decoded is None


def test_user_creation_and_authentication():
    test_username = f"user_{uuid.uuid4().hex[:6]}"
    raw_password = "CandidateSecurePass!"
    pw_hash = hash_password(raw_password)

    user = create_user(
        username=test_username,
        password_hash=pw_hash,
        email=f"{test_username}@example.com",
        name="Test Candidate",
    )

    assert user["username"] == test_username
    assert user["email"] == f"{test_username}@example.com"
    assert user["role"] == "user"

    # Fetch user from DB
    fetched = get_user_by_username(test_username)
    assert fetched is not None
    assert fetched["username"] == test_username

    # Test authentication
    auth_success = authenticate_user(test_username, raw_password)
    assert auth_success is not None
    assert auth_success["username"] == test_username
    assert "password_hash" not in auth_success

    auth_fail = authenticate_user(test_username, "BadPassword")
    assert auth_fail is None
