import pytest
import sys
import uuid
from pathlib import Path

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.db.database import (
    init_db,
    save_job_for_user,
    remove_saved_job_for_user,
    get_saved_job_ids_for_user,
)


@pytest.fixture(autouse=True)
def setup_database():
    init_db()


def test_saved_jobs_user_isolation():
    user_a = f"usera_{uuid.uuid4().hex[:6]}"
    user_b = f"userb_{uuid.uuid4().hex[:6]}"

    job_1 = f"job_{uuid.uuid4().hex[:6]}"
    job_2 = f"job_{uuid.uuid4().hex[:6]}"
    job_3 = f"job_{uuid.uuid4().hex[:6]}"

    # User A saves job 1 and 2
    assert save_job_for_user(user_a, job_1) is True
    assert save_job_for_user(user_a, job_2) is True

    # User B saves job 2 and 3
    assert save_job_for_user(user_b, job_2) is True
    assert save_job_for_user(user_b, job_3) is True

    # Verify User A's bookmarks
    saved_a = get_saved_job_ids_for_user(user_a)
    assert job_1 in saved_a
    assert job_2 in saved_a
    assert job_3 not in saved_a
    assert len(saved_a) == 2

    # Verify User B's bookmarks
    saved_b = get_saved_job_ids_for_user(user_b)
    assert job_2 in saved_b
    assert job_3 in saved_b
    assert job_1 not in saved_b
    assert len(saved_b) == 2

    # User A removes job 1
    assert remove_saved_job_for_user(user_a, job_1) is True
    saved_a_updated = get_saved_job_ids_for_user(user_a)
    assert job_1 not in saved_a_updated
    assert job_2 in saved_a_updated

    # Ensure User B was unaffected
    assert get_saved_job_ids_for_user(user_b) == saved_b
