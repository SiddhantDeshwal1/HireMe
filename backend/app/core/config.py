"""
HireMe Core Configuration & Environment Loader
==============================================
Centralizes filesystem paths and loads the root `.env` configuration once at startup.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent


def load_project_env() -> None:
    """Load root .env into os.environ without overriding existing env vars or pytest runs."""
    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        return
    env_path = REPO_ROOT / ".env"
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[7:].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        if key:
            os.environ.setdefault(key, value)


load_project_env()

LEGACY_REPO_DB_PATH = REPO_ROOT / "db" / "hireme_jobs.db"
DEFAULT_DB_PATH = (
    Path(os.getenv("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    / "hireme"
    / "hireme_jobs.db"
)
DB_PATH = Path(os.getenv("HIREME_DB_PATH") or DEFAULT_DB_PATH)
MEDIA_DIR = BACKEND_DIR / "media"
LOGOS_MEDIA_DIR = MEDIA_DIR / "logos"
AUDIO_MEDIA_DIR = MEDIA_DIR / "interview_audio"
SITES_DIR = BACKEND_DIR / "sites"
FRONTEND_LOGOS_DIR = REPO_ROOT / "frontend" / "public" / "logos"
