"""
HireMe FastAPI Backend
======================
High-performance REST API powered by SQLite database, in-memory query cache,
and periodic multi-site scraping worker.
"""
from __future__ import annotations

import asyncio
import logging
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, status, UploadFile, File, Form, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from database import (
    init_db,
    get_job_by_id,
    search_jobs_from_db,
    report_job_dead_in_db,
    get_db_stats,
    get_available_companies,
    get_or_create_user_profile,
    update_user_profile,
    extract_skills_from_text,
    record_job_application,
    get_user_job_applications,
    delete_job_application,
    create_user,
    get_user_by_username,
    authenticate_user,
    save_job_for_user,
    remove_saved_job_for_user,
    get_saved_job_ids_for_user,
    get_saved_jobs_for_user,
    create_webhook,
    list_webhooks,
    delete_webhook,
    get_similar_jobs_fts,
)
from auth import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
    get_current_user_optional,
    require_current_user,
    require_admin_user,
)
from models.user import (
    UserRegisterRequest,
    UserLoginRequest,
    WebhookCreateRequest,
    ProfileUpdateRequest,
)
from models.chat import ChatRequest, ChatStatusResponse
from chat_guardrails import check_rate_limit
from chat_agent import get_chat_status, stream_nvidia_chat, complete_nvidia_chat
from notifications import send_test_webhook_alert
from cache import cache
from resume_analyzer import analyze_resume_text, extract_text_from_pdf
from worker import periodic_worker, worker_telemetry, scrape_all_sites, add_career_link, read_links
from urllib.parse import urlparse

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

MEDIA_DIR = Path(__file__).parent / "media" / "logos"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info("HireMe backend initializing...")
    init_db()
    # Launch background worker
    worker_task = asyncio.create_task(periodic_worker())
    yield
    log.info("HireMe backend shutting down...")
    worker_task.cancel()


app = FastAPI(
    title="HireMe API",
    version="2.0.0",
    description="Multi-board job aggregator API with SQLite & 5-day TTL caching",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount local company logo assets
app.mount("/logos", StaticFiles(directory=str(MEDIA_DIR)), name="logos")


# ── Schemas ───────────────────────────────────────────────────────────────────

class PaginationMeta(BaseModel):
    page: int
    limit: int
    totalMatching: int
    totalPages: int
    hasNextPage: bool
    hasPrevPage: bool
    nextCursor: str | None = None
    hasMore: bool = False
    duplicatesMergedCount: int = 0


class JobsResponse(BaseModel):
    data: list[dict[str, Any]]
    pagination: PaginationMeta
    fromCache: bool = False


class ReportDeadRequest(BaseModel):
    reason: str = "other"
    notes: str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


# ── Endpoints ──────────────────────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    """Health check, database metrics, and cache statistics."""
    db_stats = get_db_stats()
    cache_stats = cache.stats()
    return {
        "status": "healthy",
        "database": db_stats,
        "cache": cache_stats,
        "worker": {
            "lastSync": worker_telemetry.last_sync.isoformat() if worker_telemetry.last_sync else None,
            "scrapersActive": worker_telemetry.scrapers_active,
            "activeSitesCount": worker_telemetry.active_sites_count,
            "totalScrapedAllTime": worker_telemetry.total_scraped_all_time,
            "lastCycleDurationSecs": worker_telemetry.last_cycle_duration_secs,
        },
    }


@app.get("/api/v1/companies")
async def get_companies():
    """Return live list of tracked companies and active opening counts."""
    cache_key = "companies:list"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    companies = get_available_companies()
    cache.set(cache_key, companies, ttl=60)
    return companies


@app.get("/api/jobs", response_model=JobsResponse)
@app.get("/api/v1/jobs", response_model=JobsResponse)
async def get_jobs(
    q: str | None = Query(None, description="Full-text search keyword"),
    companies: str | None = Query(None, description="Comma-separated company names"),
    organisations: str | None = Query(None, description="Alias for companies"),
    organizations: str | None = Query(None, description="Alias for companies"),
    date_posted: str = Query("all", description="24h|7d|30d|all"),
    work_setup: str | None = Query(None, description="Comma-separated: remote,hybrid,on-site"),
    workplace_type: str | None = Query(None, description="Alias for work_setup"),
    work_arrangement: str | None = Query(None, description="Alias for work_setup"),
    job_type: str | None = Query(None, description="Comma-separated: full-time,contract,internship"),
    employment_type: str | None = Query(None, description="Alias for job_type"),
    experience_level: str | None = Query(None, description="Comma-separated: entry,mid,senior,lead,executive"),
    min_exp: float | None = Query(None, description="Minimum years of required experience"),
    max_exp: float | None = Query(None, description="Maximum years of required experience"),
    include_unmentioned_exp: bool = Query(True, description="Whether to include jobs with unmentioned experience"),
    min_salary: float = Query(0, description="Minimum annual salary"),
    max_salary: float | None = Query(None, description="Maximum annual salary"),
    currency: str = Query("USD", description="Currency code (USD, INR, EUR, GBP, CAD, AUD, SGD)"),
    include_unmentioned_salary: bool = Query(True, description="Whether to include jobs with unmentioned salary"),
    include_no_salary: bool | None = Query(None, description="Alias for include_unmentioned_salary"),
    is_student: bool = Query(False, description="Filter for student / early career eligible roles"),
    graduation_years: str | None = Query(None, description="Comma-separated graduation batch years (e.g. 2024,2025,2026)"),
    degrees: str | None = Query(None, description="Comma-separated accepted degrees (e.g. Bachelors,Masters,Ph.D.)"),
    strict_student_matching: bool = Query(False, description="Strict student and degree matching"),
    locations: str | None = Query(None, description="Comma-separated preferred locations (up to 4)"),
    remote_eligible: bool | None = Query(None, description="Include remote eligible roles"),
    remote_only: bool = Query(False, description="Filter exclusively for remote roles"),
    skills: str | None = Query(None, description="Comma-separated skills/qualifications"),
    sort_by: str = Query("relevant", description="relevant|date|newest|salary|experience"),
    page: int = Query(1, ge=1, description="Page number, 1-indexed"),
    limit: int = Query(10, ge=1, le=100, description="Items per page"),
    match_resume: bool = Query(False, description="Filter/rank by resume skills"),
    resume_skills: str | None = Query(None, description="Comma-separated resume skills"),
):
    """
    Search jobs strictly from SQLite database with in-memory caching.
    Supports company multi-select, continuous experience range overlap,
    multi-currency conversion, student mode, and resume skill matching.
    """
    # Merge company / organisation aliases
    company_raw = companies or organisations or organizations or ""
    company_list = [c.strip() for c in company_raw.split(",") if c.strip()] if isinstance(company_raw, str) else []

    # Merge work setup / workplace type / work arrangement aliases
    work_raw = work_setup or workplace_type or work_arrangement or ""
    work_setups = [s.strip().lower().replace("onsite", "on-site") for s in work_raw.split(",") if s.strip()] if isinstance(work_raw, str) else []

    # Merge job type / employment type aliases
    job_type_raw = job_type or employment_type or ""
    job_types = [s.strip().lower().replace("intern", "internship") for s in job_type_raw.split(",") if s.strip()] if isinstance(job_type_raw, str) else []

    experience_levels = [s.strip().lower() for s in experience_level.split(",") if s.strip()] if isinstance(experience_level, str) else []
    parsed_resume_skills = [s.strip() for s in resume_skills.split(",") if s.strip()] if isinstance(resume_skills, str) else []
    skill_list = [s.strip() for s in skills.split(",") if s.strip()] if isinstance(skills, str) else []
    loc_list = [l.strip() for l in locations.split(",") if l.strip()] if isinstance(locations, str) else []
    degree_list = [d.strip() for d in degrees.split(",") if d.strip()] if isinstance(degrees, str) else []

    grad_year_list: list[int] = []
    if graduation_years:
        for y in str(graduation_years).split(","):
            y_clean = re.sub(r"[^\d]", "", y.strip())
            if y_clean:
                try:
                    grad_year_list.append(int(y_clean))
                except ValueError:
                    pass

    eff_include_unmentioned_salary = include_no_salary if include_no_salary is not None else include_unmentioned_salary

    safe_q = q if isinstance(q, str) else ""
    safe_date_posted = date_posted if isinstance(date_posted, str) else "all"
    safe_min_salary = float(min_salary) if isinstance(min_salary, (int, float)) or (isinstance(min_salary, str) and min_salary.strip().replace(".", "", 1).isdigit()) else 0.0
    safe_max_salary = float(max_salary) if isinstance(max_salary, (int, float)) or (isinstance(max_salary, str) and max_salary.strip().replace(".", "", 1).isdigit()) else None
    safe_currency = currency if isinstance(currency, str) else "USD"
    safe_min_exp = float(min_exp) if isinstance(min_exp, (int, float)) or (isinstance(min_exp, str) and min_exp.strip().replace(".", "", 1).isdigit()) else None
    safe_max_exp = float(max_exp) if isinstance(max_exp, (int, float)) or (isinstance(max_exp, str) and max_exp.strip().replace(".", "", 1).isdigit()) else None
    safe_include_unmentioned_exp = bool(include_unmentioned_exp) if isinstance(include_unmentioned_exp, bool) else True
    safe_is_student = bool(is_student) if isinstance(is_student, bool) else False
    safe_strict_student_matching = bool(strict_student_matching) if isinstance(strict_student_matching, bool) else False
    safe_remote_eligible = bool(remote_eligible) if isinstance(remote_eligible, bool) else None
    safe_remote_only = bool(remote_only) if isinstance(remote_only, bool) else False
    safe_sort_by = sort_by if isinstance(sort_by, str) else "relevant"
    safe_page = page if isinstance(page, int) else 1
    safe_limit = limit if isinstance(limit, int) else 10
    safe_match_resume = bool(match_resume) if isinstance(match_resume, bool) else False

    cache_params = {
        "q": safe_q,
        "companies": sorted(company_list),
        "date_posted": safe_date_posted,
        "work_setup": sorted(work_setups),
        "job_type": sorted(job_types),
        "experience_level": sorted(experience_levels),
        "min_exp": safe_min_exp,
        "max_exp": safe_max_exp,
        "include_unmentioned_exp": safe_include_unmentioned_exp,
        "min_salary": safe_min_salary,
        "max_salary": safe_max_salary,
        "currency": safe_currency.upper().strip(),
        "include_unmentioned_salary": eff_include_unmentioned_salary,
        "is_student": safe_is_student,
        "graduation_years": sorted(grad_year_list),
        "degrees": sorted(degree_list),
        "strict_student_matching": safe_strict_student_matching,
        "locations": sorted(loc_list),
        "remote_eligible": safe_remote_eligible,
        "remote_only": safe_remote_only,
        "skills": sorted(skill_list),
        "sort_by": safe_sort_by,
        "page": safe_page,
        "limit": safe_limit,
        "match_resume": safe_match_resume,
        "resume_skills": sorted(parsed_resume_skills),
    }
    cache_key = cache.make_key("jobs", cache_params)

    # Check query cache
    cached_val = cache.get(cache_key)
    if cached_val is not None:
        cached_val["fromCache"] = True
        return cached_val

    # Query SQLite database
    offset = (safe_page - 1) * safe_limit
    jobs, total_matching = search_jobs_from_db(
        q=safe_q,
        companies=company_list,
        work_setups=work_setups,
        job_types=job_types,
        experience_levels=experience_levels,
        min_exp=safe_min_exp,
        max_exp=safe_max_exp,
        include_unmentioned_exp=safe_include_unmentioned_exp,
        min_salary=safe_min_salary,
        max_salary=safe_max_salary,
        currency=safe_currency,
        include_unmentioned_salary=eff_include_unmentioned_salary,
        is_student=safe_is_student,
        graduation_years=grad_year_list,
        degrees=degree_list,
        strict_student_matching=safe_strict_student_matching,
        locations=loc_list,
        remote_eligible=safe_remote_eligible,
        remote_only=safe_remote_only,
        skills=skill_list,
        date_posted=safe_date_posted,
        sort_by=safe_sort_by,
        limit=safe_limit,
        offset=offset,
        resume_skills=parsed_resume_skills,
        match_resume=safe_match_resume,
    )

    total_pages = max(1, (total_matching + safe_limit - 1) // safe_limit)
    has_next = safe_page < total_pages
    has_prev = safe_page > 1

    response_data = {
        "data": jobs,
        "pagination": {
            "page": safe_page,
            "limit": safe_limit,
            "totalMatching": total_matching,
            "totalPages": total_pages,
            "hasNextPage": has_next,
            "hasPrevPage": has_prev,
            "nextCursor": jobs[-1]["id"] if jobs and has_next else None,
            "hasMore": has_next,
            "duplicatesMergedCount": 0,
        },
        "fromCache": False,
    }

    # Cache for 60 seconds
    cache.set(cache_key, response_data, ttl=60)
    return response_data


@app.get("/api/jobs/{job_id}")
@app.get("/api/v1/jobs/{job_id}")
async def get_job(job_id: str):
    """
    Get full details for a single job opening by its unique ID.
    Used when opening a dedicated job view page.
    """
    cache_key = f"job:{job_id}"
    cached_job = cache.get(cache_key)
    if cached_job is not None:
        return cached_job

    job = get_job_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job opening not found.")

    cache.set(cache_key, job, ttl=300)
    return job


@app.get("/api/v1/jobs/{job_id}/similar")
async def get_similar_jobs_endpoint(
    job_id: str,
    limit: int = Query(5, ge=1, le=20),
):
    """Return similar jobs using FTS5 BM25 ranking on skills + title overlap."""
    cache_key = f"similar:{job_id}:{limit}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    similar = get_similar_jobs_fts(job_id, limit)
    result = {"jobs": similar, "count": len(similar)}
    cache.set(cache_key, result, ttl=120)
    return result


@app.post("/api/v1/jobs/{job_id}/report-dead")
async def report_dead(job_id: str, body: ReportDeadRequest):
    """Report a dead or expired job listing in DB."""
    count = report_job_dead_in_db(job_id)
    cache.invalidate_all()
    return {
        "success": True,
        "message": "Report submitted. Listing will be de-indexed if confirmed unreachable.",
        "reportCount": count,
    }


# ── Authentication & Multi-User Identity (Phase 9) ───────────────────────────

@app.post("/api/v1/auth/register", status_code=status.HTTP_201_CREATED)
async def register(req: UserRegisterRequest):
    """Register a new candidate account with password hashing and JWT token."""
    existing = get_user_by_username(req.username)
    if existing:
        raise HTTPException(status_code=400, detail="Username is already registered.")

    pw_hash = hash_password(req.password)
    user = create_user(
        username=req.username,
        password_hash=pw_hash,
        email=req.email or f"{req.username}@hireme.dev",
        name=req.name or req.username.capitalize(),
    )
    token = create_access_token({"sub": user["username"], "role": user["role"]})
    return {
        "success": True,
        "accessToken": token,
        "tokenType": "bearer",
        "user": user,
        "message": "Account created successfully. Welcome to HireMe!",
    }


@app.post("/api/v1/auth/login")
async def login(credentials: LoginRequest):
    """
    Authenticate user and return signed JWT access token.
    Supports both database users and legacy fallback accounts.
    """
    u = credentials.username.strip().lower()
    p = credentials.password.strip()

    user = authenticate_user(u, p)
    if not user:
        # Auto-create demo candidate user on first login if valid credentials
        if len(u) >= 2 and len(p) >= 2 and not get_user_by_username(u):
            pw_hash = hash_password(p)
            user = create_user(username=u, password_hash=pw_hash)
        else:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password.",
            )

    token = create_access_token({"sub": user["username"], "role": user["role"]})
    return {
        "success": True,
        "accessToken": token,
        "tokenType": "bearer",
        "user": user,
        "message": "Login successful.",
    }


@app.get("/api/v1/auth/me")
async def get_current_user_profile(user: dict = Depends(require_current_user)):
    """Fetch profile of currently authenticated bearer user."""
    safe_user = dict(user)
    safe_user.pop("password_hash", None)
    return {"user": safe_user}


# ── User-Isolated Saved Jobs (Database Persisted) ──────────────────────────────

@app.get("/api/v1/user/saved-jobs")
async def get_saved_jobs(
    username: str | None = None,
    current_user: dict | None = Depends(get_current_user_optional),
):
    """Retrieve bookmarked jobs for the user."""
    target_user = current_user["username"] if current_user else (username or "admin")
    saved = get_saved_jobs_for_user(target_user)
    saved_ids = get_saved_job_ids_for_user(target_user)
    return {"data": saved, "savedJobIds": saved_ids, "count": len(saved)}


@app.post("/api/v1/user/saved-jobs/{job_id}", status_code=status.HTTP_201_CREATED)
async def save_job(
    job_id: str,
    username: str | None = None,
    current_user: dict | None = Depends(get_current_user_optional),
):
    """Bookmark a job for the user."""
    target_user = current_user["username"] if current_user else (username or "admin")
    save_job_for_user(target_user, job_id)
    saved_ids = get_saved_job_ids_for_user(target_user)
    return {"success": True, "savedJobIds": saved_ids}


@app.delete("/api/v1/user/saved-jobs/{job_id}")
async def unsave_job(
    job_id: str,
    username: str | None = None,
    current_user: dict | None = Depends(get_current_user_optional),
):
    """Remove a bookmarked job for the user."""
    target_user = current_user["username"] if current_user else (username or "admin")
    remove_saved_job_for_user(target_user, job_id)
    saved_ids = get_saved_job_ids_for_user(target_user)
    return {"success": True, "savedJobIds": saved_ids}


# ── Notification Webhooks Management (Phase 9) ────────────────────────────────

@app.get("/api/v1/admin/webhooks")
async def get_webhooks():
    """List all registered notification webhooks."""
    return {"data": list_webhooks()}


@app.post("/api/v1/admin/webhooks", status_code=status.HTTP_201_CREATED)
async def add_webhook(req: WebhookCreateRequest):
    """Register a new Discord, Telegram, or generic alert webhook."""
    created = create_webhook(
        name=req.name,
        platform=req.platform,
        url=req.url,
        min_score=req.min_score,
    )
    return {"success": True, "webhook": created}


@app.delete("/api/v1/admin/webhooks/{webhook_id}")
async def remove_webhook(webhook_id: str):
    """Delete a notification webhook."""
    deleted = delete_webhook(webhook_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Webhook not found.")
    return {"success": True, "message": "Webhook removed successfully."}


@app.post("/api/v1/admin/webhooks/test")
async def test_webhook(req: WebhookCreateRequest):
    """Dispatch a test notification payload to verify a webhook URL."""
    wh_dict = req.model_dump()
    ok, msg = send_test_webhook_alert(wh_dict)
    return {"success": ok, "message": msg}


# ── Job Application Tracking & History (Requirement 5) ────────────────────────

class JobApplicationRequest(BaseModel):
    username: str = "admin"
    jobId: str
    jobTitle: str
    companyName: str
    companyLogoUrl: str | None = None
    applyUrl: str
    status: str = "applied"
    notes: str | None = ""


@app.get("/api/v1/user/applications")
async def get_user_applications_endpoint(username: str = Query("admin")):
    """Get all submitted job applications for the given user."""
    applications = get_user_job_applications(username=username)
    return {
        "success": True,
        "data": applications,
        "total": len(applications),
    }


@app.post("/api/v1/user/applications", status_code=status.HTTP_201_CREATED)
async def record_user_application_endpoint(payload: JobApplicationRequest):
    """Record or update a user application status (applied / not_applied)."""
    record = record_job_application(username=payload.username, data=payload.model_dump())
    return {
        "success": True,
        "message": "Application logged in database.",
        "application": record,
    }


@app.delete("/api/v1/user/applications/{app_id}")
async def delete_user_application_endpoint(app_id: str, username: str = Query("admin")):
    """Delete an application record from the history."""
    deleted = delete_job_application(username=username, app_id=app_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Application record not found.")
    return {"success": True, "message": "Application record removed."}


# ── Profile Dashboard & Resume Match Engine (Requirements 2, 5, 8) ───────────


class ResumeParseRequest(BaseModel):
    resumeText: str
    fileName: str | None = "uploaded_resume.txt"
    username: str = "admin"


class AddLinkRequest(BaseModel):
    url: str


@app.get("/api/v1/user/profile")
async def get_user_profile_endpoint(username: str = "admin"):
    """Fetch complete user profile, citizenship, contact, links, and resume skills."""
    return get_or_create_user_profile(username=username)


@app.put("/api/v1/user/profile")
async def update_user_profile_endpoint(body: ProfileUpdateRequest, username: str = "admin"):
    """Update profile information, links, work authorization, or resume skills."""
    data = body.model_dump(exclude_unset=True)
    updated = update_user_profile(username=username, data=data)
    cache.invalidate_all()
    return updated


@app.post("/api/v1/resume/parse")
async def parse_resume_endpoint(payload: ResumeParseRequest):
    """
    Parse resume text to extract technical skills and automatically update the user's profile and onboarding preferences.
    """
    analysis = analyze_resume_text(payload.resumeText)
    current_profile = get_or_create_user_profile(username=payload.username)
    prefs = current_profile.get("preferences", {})

    # Auto-update onboarding criteria based on extracted resume skills
    prefs["primaryTechStack"] = analysis["allSkills"][:8]
    prefs["experienceLevels"] = [analysis["inferredSeniority"]]
    if analysis["suggestedRoles"]:
        prefs["targetRoles"] = analysis["suggestedRoles"]

    update_data = {
        "resumeFileName": payload.fileName or "resume.pdf",
        "resumeText": payload.resumeText,
        "resumeSkills": analysis["allSkills"],
        "yearsOfExperience": analysis["experienceYears"],
        "preferences": prefs,
    }
    updated_profile = update_user_profile(username=payload.username, data=update_data)
    cache.invalidate_all()
    return {
        "success": True,
        "fileName": payload.fileName,
        "extractedSkills": analysis["allSkills"],
        "languages": analysis["languages"],
        "frameworks": analysis["frameworks"],
        "experienceYears": analysis["experienceYears"],
        "inferredSeniority": analysis["inferredSeniority"],
        "suggestedRoles": analysis["suggestedRoles"],
        "profile": updated_profile,
    }


@app.post("/api/v1/resume/upload")
async def upload_resume_file(
    file: UploadFile = File(...),
    username: str = Form("admin"),
):
    """Handle resume file upload (PDF, TXT, DOCX), extract text with pypdf, and auto-update onboarding preferences."""
    content = await file.read()
    filename = file.filename or "resume.pdf"
    text = ""

    if filename.lower().endswith(".pdf"):
        text = extract_text_from_pdf(content)
    else:
        try:
            text = content.decode("utf-8", errors="ignore")
        except Exception:
            text = ""

    analysis = analyze_resume_text(text)
    current_profile = get_or_create_user_profile(username=username)
    prefs = current_profile.get("preferences", {})

    # Auto-update onboarding preferences from resume
    prefs["primaryTechStack"] = analysis["allSkills"][:8]
    prefs["experienceLevels"] = [analysis["inferredSeniority"]]
    if analysis["suggestedRoles"]:
        prefs["targetRoles"] = analysis["suggestedRoles"]

    update_data = {
        "resumeFileName": filename,
        "resumeText": text[:15000],
        "resumeSkills": analysis["allSkills"],
        "yearsOfExperience": analysis["experienceYears"],
        "preferences": prefs,
    }
    updated_profile = update_user_profile(username=username, data=update_data)
    cache.invalidate_all()
    return {
        "success": True,
        "fileName": filename,
        "extractedSkills": analysis["allSkills"],
        "languages": analysis["languages"],
        "frameworks": analysis["frameworks"],
        "experienceYears": analysis["experienceYears"],
        "inferredSeniority": analysis["inferredSeniority"],
        "suggestedRoles": analysis["suggestedRoles"],
        "profile": updated_profile,
    }


# ── Admin Scraper Monitoring & Live Operations (Requirement 1) ────────────────

@app.get("/api/v1/admin/scraper/status")
async def get_admin_scraper_status():
    """Admin live scraper monitor telemetry, schedules, and live logs."""
    active_urls = read_links()
    active_sites_data = []
    available_comps = {c["name"].lower(): c["count"] for c in get_available_companies()}

    for url in active_urls:
        stat = worker_telemetry.site_statuses.get(url, {})
        comp_name = stat.get("company") or urlparse(url).netloc
        active_sites_data.append({
            "url": url,
            "company": comp_name,
            "status": stat.get("status", "idle"),
            "lastScrapedAt": stat.get("lastScrapedAt") or (worker_telemetry.last_sync.isoformat() if worker_telemetry.last_sync else None),
            "lastNewJobs": stat.get("lastNewJobs", 0),
            "totalFound": stat.get("totalFound", 0),
            "durationMs": stat.get("durationMs", 0),
            "totalInDb": available_comps.get(comp_name.lower(), 10),
        })

    return {
        "isScrapingNow": worker_telemetry.is_scraping_now,
        "lastSync": worker_telemetry.last_sync.isoformat() if worker_telemetry.last_sync else None,
        "nextSync": worker_telemetry.next_sync.isoformat() if worker_telemetry.next_sync else None,
        "secondsUntilNextSync": worker_telemetry.seconds_until_next_sync(),
        "totalScrapedAllTime": worker_telemetry.total_scraped_all_time,
        "lastCycleNewJobs": worker_telemetry.last_cycle_new_jobs,
        "activeSitesCount": len(active_urls),
        "activeSites": active_sites_data,
        "recentLogs": worker_telemetry.get_recent_logs(limit=60),
    }


@app.post("/api/v1/admin/scraper/trigger")
async def trigger_admin_scraper():
    """Trigger an immediate live scraping sweep across all career portals."""
    if worker_telemetry.is_scraping_now:
        return {"success": False, "message": "Scrape cycle is currently running in background."}

    # Run scraping and return summary
    result = await scrape_all_sites(is_manual=True)
    return {
        "success": True,
        "message": f"Live scrape complete! +{result['totalNew']} new jobs added to database.",
        "details": result,
        "secondsUntilNextSync": worker_telemetry.seconds_until_next_sync(),
        "nextSync": worker_telemetry.next_sync.isoformat() if worker_telemetry.next_sync else None,
    }


@app.post("/api/v1/admin/scraper/add-link")
async def add_admin_scraper_link(payload: AddLinkRequest):
    """Add a career website URL to the scraping pipeline."""
    res = add_career_link(payload.url)
    if res.get("status") == "active":
        # Kick off a live scrape for the newly recognized portal
        asyncio.create_task(scrape_all_sites(is_manual=True))
    return res


# ── AI Career & Compensation Copilot (NVIDIA NIM) ─────────────────────────────

@app.get("/api/v1/chat/status", response_model=ChatStatusResponse)
async def chat_status_endpoint():
    """Return NVIDIA NIM AI copilot configuration and readiness status."""
    return get_chat_status()


@app.post("/api/v1/chat/stream")
async def chat_stream_endpoint(payload: ChatRequest, request: Request):
    """Stream AI copilot responses over Server-Sent Events (SSE)."""
    client_ip = request.client.host if request.client else "anonymous"
    allowed, retry_after = check_rate_limit(client_ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )
    return StreamingResponse(
        stream_nvidia_chat(payload, client_id=client_ip),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/v1/chat")
async def chat_complete_endpoint(payload: ChatRequest, request: Request):
    """Non-streaming AI copilot completion endpoint."""
    client_ip = request.client.host if request.client else "anonymous"
    allowed, retry_after = check_rate_limit(client_ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )
    return await complete_nvidia_chat(payload, client_id=client_ip)



