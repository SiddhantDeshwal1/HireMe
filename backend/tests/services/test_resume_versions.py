"""Reviewed resume versions are account-owned and their exports retain text."""
from io import BytesIO
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import ZipFile

import pytest
from pypdf import PdfReader

from app.services.applications import link_resume_version, record_application, update_submission_evidence
from app.services.resume_preparation import (
    get_resume_version, list_resume_versions, render_resume_docx,
    render_resume_pdf, save_resume_version,
)


def test_exported_files_retain_reviewed_text():
    text = "Ada Lovelace\nEngineer\nBuilt a reliable service."
    for template in ("classic", "compact"):
        pdf = render_resume_pdf(text, template)
        assert pdf.startswith(b"%PDF")
        assert PdfReader(BytesIO(pdf)).pages[0].extract_text().strip() == text
        docx = render_resume_docx(text, template)
        with ZipFile(BytesIO(docx)) as archive:
            xml = ElementTree.fromstring(archive.read("word/document.xml"))
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        lines = [node.text or "" for node in xml.findall(".//w:p/w:r/w:t", ns)]
        assert "\n".join(lines) == text


def test_versions_are_immutable_and_owned_and_applications_match_job():
    owner = "version_owner_" + uuid4().hex
    other = "version_other_" + uuid4().hex
    job = {"id": "job-" + uuid4().hex, "title": "Engineer"}
    saved = save_resume_version(owner, job, "Ada Lovelace\nEngineer", "classic", ["fact-1"])
    assert saved["reviewedText"] == "Ada Lovelace\nEngineer"
    assert saved["suggestedFactIds"] == ["fact-1"]
    assert get_resume_version(owner, saved["id"]) == saved
    assert get_resume_version(other, saved["id"]) is None
    assert list_resume_versions(owner, job["id"])[0]["id"] == saved["id"]
    assert list_resume_versions(other) == []

    application = record_application(owner, {
        "jobId": job["id"], "jobTitle": job["title"], "companyName": "Example",
        "applyUrl": "https://example.com/apply", "resumeVersionId": saved["id"],
    })
    assert application["resume_version_id"] == saved["id"]
    assert link_resume_version(owner, application["id"], "")["resume_version_id"] == "default"
    assert link_resume_version(owner, application["id"], saved["id"])["resume_version_id"] == saved["id"]
    assert link_resume_version(other, application["id"], saved["id"]) is None
    with pytest.raises(ValueError, match="Confirmation details"):
        update_submission_evidence(owner, application["id"], "confirmation_verified")
    evidence = update_submission_evidence(owner, application["id"], "confirmation_verified", "Receipt ABC123")
    assert evidence["confirmation_text"] == "Receipt ABC123"
    with pytest.raises(ValueError, match="match this job"):
        record_application(owner, {"jobId": "different", "resumeVersionId": saved["id"]})
    with pytest.raises(ValueError, match="belong to this account"):
        record_application(other, {"jobId": job["id"], "resumeVersionId": saved["id"]})


def test_version_rejects_unreviewed_worksheet_and_pdf_glyph_limits():
    owner = "version_owner_" + uuid4().hex
    with pytest.raises(ValueError, match="review heading"):
        save_resume_version(owner, {"id": "job"}, "CANDIDATE-CONFIRMED CONTENT TO REVIEW", "classic", [])
    with pytest.raises(ValueError, match="DOCX"):
        render_resume_pdf("हिन्दी", "classic")
    # DOCX keeps international characters intact.
    assert "हिन्दी".encode() in ZipFile(BytesIO(render_resume_docx("हिन्दी", "classic"))).read("word/document.xml")


def test_library_resume_can_link_applications_prepare_and_build_interview_context():
    from app.ai.interview.context import build_interview_context
    from app.db.database import delete_user_resume, save_user_resume
    from app.services.resume_preparation import prepare_resume

    owner = "lib_owner_" + uuid4().hex
    saved_lib = save_user_resume(
        username=owner,
        name="Primary Resume",
        file_name="primary_resume.pdf",
        resume_text="Ada Lovelace\nBuilt distributed Python and FastAPI services.",
        resume_skills=["Python", "FastAPI"],
        is_primary=True,
    )
    try:
        prepared = prepare_resume(
            {"id": "job-lib-1", "title": "Backend Engineer", "skills": ["Python", "FastAPI"]},
            {"facts": []},
            {"username": owner, "resumeText": "", "resumeSkills": []},
        )
        assert "Built distributed Python and FastAPI services." in prepared["originalResumeText"]

        ctx = build_interview_context(
            username=owner,
            job_id="custom_role",
            resume_version_id=saved_lib["id"],
        )
        assert "Built distributed Python and FastAPI services." in ctx.candidate.resume_excerpt

        app_record = record_application(owner, {
            "jobId": "job-lib-1",
            "jobTitle": "Backend Engineer",
            "companyName": "Example",
            "applyUrl": "https://example.com/apply",
            "resumeVersionId": saved_lib["id"],
        })
        assert app_record["resume_version_id"] == saved_lib["id"]
    finally:
        delete_user_resume(owner, saved_lib["id"])
