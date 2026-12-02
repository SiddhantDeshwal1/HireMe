"""
Pytest configuration and test isolation fixtures.
Ensures that running pytest tests never modifies db/hireme_jobs.db.
"""
from __future__ import annotations

import logging
import shutil
import sys
import tempfile
from pathlib import Path
import pytest

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.core.config as app_config
import app.db.database as database

log = logging.getLogger(__name__)


@pytest.fixture(scope="session", autouse=True)
def isolated_test_database():
    """
    Session-wide fixture that creates a temporary copy of hireme_jobs.db,
    points database.DB_PATH to the isolated copy, runs init_db(),
    and completely cleans up temporary resources after test session ends.
    """
    original_db_path = database.DB_PATH
    original_config_db_path = app_config.DB_PATH
    temp_dir = tempfile.TemporaryDirectory(prefix="hireme_test_db_")
    temp_db_path = Path(temp_dir.name) / "test_hireme_jobs.db"

    # Close any existing connections before repointing
    if hasattr(database._thread_local, "conn") and database._thread_local.conn is not None:
        try:
            database._thread_local.conn.close()
        except Exception:
            pass
        database._thread_local.conn = None

    if original_db_path.exists():
        shutil.copy2(original_db_path, temp_db_path)

    # Point DB_PATH to isolated test DB
    database.DB_PATH = temp_db_path
    app_config.DB_PATH = temp_db_path

    # If backend.* prefixed modules are also in sys.modules, sync their DB_PATH as well
    if "backend.app.db.database" in sys.modules:
        sys.modules["backend.app.db.database"].DB_PATH = temp_db_path
    if "backend.app.core.config" in sys.modules:
        sys.modules["backend.app.core.config"].DB_PATH = temp_db_path

    # Run database initialization
    database.init_db()

    yield temp_db_path

    # Teardown: close any active connection
    if hasattr(database._thread_local, "conn") and database._thread_local.conn is not None:
        try:
            database._thread_local.conn.close()
        except Exception:
            pass
        database._thread_local.conn = None

    database.DB_PATH = original_db_path
    app_config.DB_PATH = original_config_db_path
    if "backend.app.db.database" in sys.modules:
        sys.modules["backend.app.db.database"].DB_PATH = original_db_path
    if "backend.app.core.config" in sys.modules:
        sys.modules["backend.app.core.config"].DB_PATH = original_config_db_path

    try:
        temp_dir.cleanup()
    except Exception as exc:
        log.warning("Failed to clean up temporary test database directory: %s", exc)
