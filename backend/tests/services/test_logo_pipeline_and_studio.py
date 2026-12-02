"""Tests for logo_pipeline, resume_studio_api, and saved_searches contact sync."""
from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import app.core.auth as auth
import app.db.database as database
import app.services.logo_pipeline as logo_pipeline
import app.api.v1.resume_studio as resume_studio_api
import app.api.v1.saved_searches as saved_searches
from tests.services.test_resume_analysis import readable_pdf_bytes


# ── Logo Pipeline Tests ───────────────────────────────────────────────────────

def test_slugify_and_identity_resolution():
    assert logo_pipeline._slugify("Spotify") == "spotify"
    assert logo_pipeline._slugify("https://www.datadoghq.com/careers") == "datadoghq"
    assert logo_pipeline._slugify("Scale AI") == "scale-ai"

    slug, domain, ats_type, token = logo_pipeline._resolve_company_identity(
        "Spotify", board_url="https://jobs.lever.co/spotify"
    )
    assert (slug, domain, ats_type, token) == ("spotify", "spotify.com", "lever", "spotify")

    slug2, domain2, ats_type2, token2 = logo_pipeline._resolve_company_identity(
        "Acme Robotics", board_url="https://jobs.ashbyhq.com/acmerobotics"
    )
    assert (slug2, domain2, ats_type2, token2) == ("acme-robotics", "acmerobotics.com", "ashby", "acmerobotics")

    slug3, domain3, ats_type3, token3 = logo_pipeline._resolve_company_identity(
        "Stripe", board_url="https://boards.greenhouse.io/stripe"
    )
    assert (slug3, domain3, ats_type3, token3) == ("stripe", "stripe.com", "greenhouse", "stripe")


def test_scrape_logo_mocked_http_real_file_write_and_cache(tmp_path, monkeypatch):
    media_dir = tmp_path / "media" / "logos"
    frontend_dir = tmp_path / "frontend" / "public" / "logos"
    frontend_dir.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = media_dir / "manifest.json"

    monkeypatch.setattr(logo_pipeline, "LOGOS_MEDIA_DIR", media_dir)
    monkeypatch.setattr(logo_pipeline, "FRONTEND_LOGOS_DIR", frontend_dir)
    monkeypatch.setattr(logo_pipeline, "MANIFEST_PATH", manifest_path)

    valid_png = b"\x89PNG\r\n\x1a\n" + (b"\x00\x01\x02\x03" * 40)
    html_error = b"<!DOCTYPE html><html><body>Not Found</body></html>" * 5
    calls: list[str] = []

    def fake_http_get(url: str, *, max_bytes: int = 2000000):
        calls.append(url)
        if url == "https://boards-api.greenhouse.io/v1/boards/acme":
            return 200, json.dumps({"logo": "https://cdn.acme.test/bad-page.png"}).encode(), "application/json"
        if url == "https://cdn.acme.test/bad-page.png":
            return 200, html_error, "text/html"
        if url == "https://boards.greenhouse.io/acme":
            html = '<html><head><link rel="apple-touch-icon" href="/assets/apple-logo.png"></head></html>'
            return 200, html.encode(), "text/html"
        if url == "https://boards.greenhouse.io/assets/apple-logo.png":
            return 200, valid_png, "image/png"
        return 404, b"", ""

    monkeypatch.setattr(logo_pipeline, "_http_get", fake_http_get)

    logo_url = logo_pipeline.scrape_logo_for_company(
        "Acme Corp", domain="acme.io", board_url="https://boards.greenhouse.io/acme"
    )
    assert logo_url == "/logos/acme-corp.png"

    media_file = media_dir / "acme-corp.png"
    frontend_file = frontend_dir / "acme-corp.png"
    assert media_file.is_file() and media_file.read_bytes() == valid_png
    assert frontend_file.is_file() and frontend_file.read_bytes() == valid_png

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["acme-corp"] == "/logos/acme-corp.png"
    assert manifest["acme corp"] == "/logos/acme-corp.png"
    assert manifest["acme.io"] == "/logos/acme-corp.png"

    # Remove frontend copy and ensure cached lookup restores it without any HTTP requests
    frontend_file.unlink()
    calls.clear()
    cached_url = logo_pipeline.scrape_logo_for_company("Acme Corp", domain="acme.io")
    assert cached_url == "/logos/acme-corp.png"
    assert calls == []
    assert frontend_file.is_file()


def test_sync_board_logos_concurrency(tmp_path, monkeypatch):
    media_dir = tmp_path / "media" / "logos"
    frontend_dir = tmp_path / "frontend" / "public" / "logos"
    frontend_dir.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(logo_pipeline, "LOGOS_MEDIA_DIR", media_dir)
    monkeypatch.setattr(logo_pipeline, "FRONTEND_LOGOS_DIR", frontend_dir)
    monkeypatch.setattr(logo_pipeline, "MANIFEST_PATH", media_dir / "manifest.json")

    valid_svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64">' + (b" " * 80) + b"</svg>"

    def fake_http_get(url: str, *, max_bytes: int = 2000000):
        if "google.com/s2/favicons" in url:
            return 200, valid_svg, "image/svg+xml"
        return 404, b"", ""

    monkeypatch.setattr(logo_pipeline, "_http_get", fake_http_get)

    boards = [
        {"employer_name": "Spotify", "source_url": "https://jobs.lever.co/spotify"},
        {"employer_name": "Postman", "source_url": "https://boards.greenhouse.io/postman"},
    ]
    count = asyncio.run(logo_pipeline.sync_board_logos(boards=boards, max_items=10))
    assert count == 2
    assert (media_dir / "spotify.svg").is_file()
    assert (media_dir / "postman.svg").is_file()


# ── Saved Searches Contact Sync Tests ─────────────────────────────────────────

def test_alert_destinations_settings_sync_and_validation():
    username = f"alerts_sync_{uuid.uuid4().hex[:8]}"
    database.create_user(username, password_hash="dummy", email="initial@example.com", role="user")
    token = auth.create_access_token({"sub": username, "role": "user"})
    headers = {"Authorization": f"Bearer {token}"}

    app = FastAPI()
    app.include_router(saved_searches.router)
    client = TestClient(app)

    # Initial GET includes settings from profile
    res = client.get("/api/v1/user/alert-destinations", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["settings"]["email"] == "initial@example.com"
    assert body["settings"]["telegramChatId"] == ""

    # Reject invalid email / telegram chat id
    bad_email = client.post(
        "/api/v1/user/alert-destinations/sync-settings",
        headers=headers,
        json={"email": "not-an-email"},
    )
    assert bad_email.status_code == 400

    bad_tg = client.put(
        "/api/v1/user/alert-destinations/contact",
        headers=headers,
        json={"telegramChatId": "@not_numeric"},
    )
    assert bad_tg.status_code == 400

    # Save valid email + telegramChatId
    sync_res = client.post(
        "/api/v1/user/alert-destinations/sync-settings",
        headers=headers,
        json={"email": "updated@example.com", "telegramChatId": "987654321"},
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["settings"] == {
        "email": "updated@example.com",
        "telegramChatId": "987654321",
    }

    # GET reflects updated settings
    res2 = client.get("/api/v1/user/alert-destinations", headers=headers)
    assert res2.status_code == 200
    assert res2.json()["settings"] == {
        "email": "updated@example.com",
        "telegramChatId": "987654321",
    }


# ── Resume Studio & ResumeLens AI Tests ───────────────────────────────────────

def test_resume_studio_library_and_analyzer_chat(monkeypatch):
    username = f"studio_{uuid.uuid4().hex[:8]}"
    database.create_user(username, password_hash="dummy", email="dev@example.com", role="user")
    token = auth.create_access_token({"sub": username, "role": "user"})
    headers = {"Authorization": f"Bearer {token}"}

    monkeypatch.setattr(resume_studio_api.chat_agent, "is_nvidia_configured", lambda: False)

    app = FastAPI()
    app.include_router(resume_studio_api.router)
    client = TestClient(app)

    # 1. Paste resume (real SQLite user_resumes persistence)
    resume_text = (
        "Jane Doe\njane@example.com | +1 415 555 0199 | https://github.com/janedoe\n"
        "- Built distributed Python and FastAPI microservices handling 12000 rps.\n"
        "- Responsible for Docker deployments and PostgreSQL query tuning.\n"
        "- Reduced API p95 latency by 35% across 4 core endpoints."
    )
    paste_res = client.post(
        "/api/v1/resumes/library/paste",
        headers=headers,
        json={"name": "Backend Resume", "resumeText": resume_text, "setAsPrimary": True},
    )
    assert paste_res.status_code == 200
    pasted = paste_res.json()["resume"]
    assert pasted["isPrimary"] is True
    assert "Python" in pasted["resumeSkills"]

    # 2. Upload PDF resume & reject invalid extension
    bad_upload = client.post(
        "/api/v1/resumes/library/upload",
        headers=headers,
        files={"file": ("resume.docx", b"binary", "application/octet-stream")},
    )
    assert bad_upload.status_code == 415

    pdf_upload = client.post(
        "/api/v1/resumes/library/upload",
        headers=headers,
        files={"file": ("uploaded.pdf", readable_pdf_bytes(), "application/pdf")},
        data={"name": "PDF Resume"},
    )
    assert pdf_upload.status_code == 200
    assert pdf_upload.json()["resume"]["name"] == "PDF Resume"

    # 3. Library lists saved resumes + versions
    lib_res = client.get("/api/v1/resumes/library", headers=headers)
    assert lib_res.status_code == 200
    assert len(lib_res.json()["resumes"]) == 2
    assert isinstance(lib_res.json()["versions"], list)

    # 4. ResumeLens AI deterministic audit + gap analysis
    chat_res = client.post(
        "/api/v1/resumes/analyzer/chat",
        headers=headers,
        json={
            "resumeId": pasted["id"],
            "targetRoleOrJd": "Senior Backend Engineer requiring Python, FastAPI, Kubernetes, Terraform, Redis",
            "messages": [{"role": "user", "content": "Audit my resume for this role."}],
        },
    )
    assert chat_res.status_code == 200
    data = chat_res.json()
    assert data["aiPowered"] is False
    assert data["resumeUsed"]["id"] == pasted["id"]
    audit = data["audit"]
    assert audit["readability"]["hasEmail"] is True
    assert audit["readability"]["hasGithub"] is True
    assert audit["writingQuality"]["weakPhraseCount"] >= 1
    assert audit["writingQuality"]["metricsCount"] >= 2
    assert "Python" in audit["gapAnalysis"]["matchedSkills"]
    assert "Kubernetes" in audit["gapAnalysis"]["missingSkills"]
    assert "ResumeLens AI Audit" in data["reply"]

    # 5. Mocked NVIDIA NIM chat completion path
    async def fake_nim(system_prompt: str, messages):
        assert "Backend Resume" in system_prompt
        return "### ResumeLens AI Coaching\n- Replace 'Responsible for Docker deployments' with an ownership verb."

    monkeypatch.setattr(resume_studio_api, "_call_nvidia_resumelens", fake_nim)
    ai_res = client.post(
        "/api/v1/resumes/analyzer/chat",
        headers=headers,
        json={
            "resumeId": pasted["id"],
            "messages": [{"role": "user", "content": "How can I tighten my Docker bullet?"}],
        },
    )
    assert ai_res.status_code == 200
    assert ai_res.json()["aiPowered"] is True
    assert "ResumeLens AI Coaching" in ai_res.json()["reply"]

    # 6. Delete resume
    del_res = client.delete(f"/api/v1/resumes/library/{pasted['id']}", headers=headers)
    assert del_res.status_code == 200
    assert client.delete(f"/api/v1/resumes/library/{pasted['id']}", headers=headers).status_code == 404
