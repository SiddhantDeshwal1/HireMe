"""Invalid resume input must fail before mutating the authenticated profile."""
import uuid

import pytest

import app.main as main

from app.core.auth import create_access_token
from app.db.database import create_user, get_or_create_user_profile, update_user_profile
from tests.api.test_account_endpoints import request
from tests.services.test_resume_analysis import readable_pdf_bytes


@pytest.fixture
def resume_account():
    username = f"resume_validation_{uuid.uuid4().hex[:12]}"
    create_user(username, "unused-profile-test-hash", name="Resume Owner", email="resume@example.test")
    update_user_profile(username, {
        "resumeFileName": "prior.txt", "resumeSkills": ["Rust"], "yearsOfExperience": 5,
        "preferences": {"primaryTechStack": ["Rust"], "experienceLevels": ["senior"], "targetRoles": ["Backend Engineer"]},
    })
    return {"username": username, "token": create_access_token({"sub": username, "role": "user"})}


def upload_resume(account, filename, content):
    boundary = "hireme-resume-validation"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        'Content-Type: application/octet-stream\r\n\r\n'
    ).encode() + content + f'\r\n--{boundary}--\r\n'.encode()
    return request("POST", "/api/v1/resume/upload", token=account["token"], raw_body=body, content_type=f"multipart/form-data; boundary={boundary}")


@pytest.mark.parametrize("text,status", [
    (" \n\t", 422),
    ("Python\x00developer", 422),
    ("x" * (10 * 1024 * 1024 + 1), 413),
])
def test_invalid_pasted_resume_preserves_profile(resume_account, text, status):
    before = get_or_create_user_profile(resume_account["username"])
    actual_status, body = request("POST", "/api/v1/resume/parse", token=resume_account["token"], payload={"resumeText": text})
    assert actual_status == status
    assert body["detail"]
    assert get_or_create_user_profile(resume_account["username"]) == before


@pytest.mark.parametrize("filename,content,status", [
    ("resume.docx", b"Python developer", 415),
    ("resume.txt", b"", 422),
    ("resume.txt", b"\xff\xfe\x00Python", 422),
    ("resume.txt", b"Python\x00developer", 422),
    ("resume.pdf", b"Python developer", 422),
    ("resume.pdf", b"%PDF-1.7\nPython React AWS 5 years of experience", 422),
    ("resume.txt", b"x" * (64 * 1024 + 1), 413),
])
def test_invalid_uploaded_resume_preserves_profile(resume_account, filename, content, status, monkeypatch):
    if status == 413:
        # Exercise the upload limit before multipart needs a disk-spooled threadpool.
        monkeypatch.setattr(main, "MAX_RESUME_BYTES", 64 * 1024)
    before = get_or_create_user_profile(resume_account["username"])
    actual_status, body = upload_resume(resume_account, filename, content)
    assert actual_status == status
    assert body["detail"]
    assert get_or_create_user_profile(resume_account["username"]) == before


@pytest.mark.parametrize("as_file", [False, True])
def test_readable_resume_without_known_skills_keeps_empty_extraction(resume_account, as_file):
    text = "Managed retail operations and customer accounts."
    if as_file:
        status, body = upload_resume(resume_account, "resume.txt", text.encode())
    else:
        status, body = request("POST", "/api/v1/resume/parse", token=resume_account["token"], payload={"resumeText": text})
    assert status == 200
    assert body["extractedSkills"] == []
    assert body["experienceYears"] is None
    assert body["inferredSeniority"] == ""
    assert body["suggestedRoles"] == []
    assert body["profile"]["resumeSkills"] == []
    # Missing evidence must not overwrite a previously entered duration or preferences.
    assert body["profile"]["yearsOfExperience"] == 5
    assert body["profile"]["preferences"]["experienceLevels"] == ["senior"]
    assert body["profile"]["preferences"]["primaryTechStack"] == ["Rust"]


def test_readable_pdf_upload_extracts_skills(resume_account):
    status, body = upload_resume(resume_account, "resume.PDF", readable_pdf_bytes())
    assert status == 200
    assert "Python" in body["extractedSkills"]
    assert body["experienceYears"] == 5


def test_explicit_zero_years_replaces_prior_experience(resume_account):
    status, body = request("POST", "/api/v1/resume/parse", token=resume_account["token"], payload={"resumeText": "Python developer with 0 years of experience."})
    assert status == 200
    assert body["experienceYears"] == 0
    assert body["profile"]["yearsOfExperience"] == 0
    assert body["profile"]["preferences"]["experienceLevels"] == ["entry"]
