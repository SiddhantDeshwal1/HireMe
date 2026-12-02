"""
HireMe FastAPI Backend
======================
High-performance REST API powered by SQLite database, in-memory query cache,
and periodic multi-site scraping worker.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal


def _load_project_env() -> None:
    """Load root .env into os.environ without overriding existing env vars or pytest runs."""
    if "pytest" in sys.modules or os.getenv("PYTEST_CURRENT_TEST"):
        return
    env_path = Path(__file__).resolve().parent.parent / ".env"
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


_load_project_env()

from fastapi import FastAPI, HTTPException, Query, Request, status, UploadFile, File, Form, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict

from database import (
    init_db,
    get_job_by_id,
    search_jobs_from_db,
    report_job_dead_in_db,
    get_db_stats,
    get_available_companies,
    get_or_create_user_profile,
    update_user_profile,
    list_user_resumes,
    save_user_resume,
    set_user_onboarding_completed,
    preload_hot_data_into_cache,
    extract_skills_from_text,
    record_job_application,
    get_user_job_applications,
    delete_job_application,
    update_job_application_status,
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
from matching_engine import calculate_match_score
from worker import periodic_worker, worker_telemetry, scrape_all_sites, add_career_link, read_links
from urllib.parse import urlparse
from career_api import router as career_router
from history_api import router as history_router
from interview_api import router as interview_router
from research_api import router as research_router
from resume_preparation_api import router as resume_preparation_router
from resume_studio_api import router as resume_studio_router
from saved_searches import router as saved_searches_router, init_saved_searches_db
from career import init_career_tables
from job_history import init_history_db
from interview_db import init_interview_tables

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
    init_career_tables()
    init_history_db()
    init_saved_searches_db()
    init_interview_tables()
    try:
        import inspect
        from interview_dsa_catalog import seed_dsa_catalog
        seed_res = seed_dsa_catalog()
        if inspect.isawaitable(seed_res):
            await seed_res
    except Exception as exc:
        log.warning("DSA catalog seeding skipped or failed: %s", exc)
    cache.invalidate_all()
    try:
        preload_hot_data_into_cache()
    except Exception as exc:
        log.warning("Hot cache preload skipped or failed: %s", exc)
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
app.include_router(career_router)
app.include_router(history_router)
app.include_router(interview_router)
app.include_router(research_router)
app.include_router(resume_preparation_router)
app.include_router(resume_studio_router)
app.include_router(saved_searches_router)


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


@app.post("/api/cache/clear")
async def clear_cache(admin_user: dict = Depends(require_admin_user)):
    """Clear query cache."""
    cache.invalidate_all()
    return {"success": True, "message": "Cache invalidated"}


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
    target_roles: str | None = Query(None, description="Comma-separated candidate target roles"),
    candidate_title: str | None = Query(None, description="Candidate title"),
    candidate_seniority: str | None = Query(None, description="Candidate seniority level"),
    candidate_work_setup: str | None = Query(None, description="Candidate preferred work setup"),
    candidate_salary_min: float | None = Query(None, description="Candidate minimum required salary"),
    candidate_salary_max: float | None = Query(None, description="Candidate maximum desired salary"),
    current_user: dict | None = Depends(get_current_user_optional),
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
    loc_list = []
    if locations and isinstance(locations, str):
        if "|" in locations:
            loc_list = [l.strip() for l in locations.split("|") if l.strip()]
        elif ";" in locations:
            loc_list = [l.strip() for l in locations.split(";") if l.strip()]
        elif "," in locations and not any(locations.lower().endswith(s) for s in (", india", ", us", ", usa", ", ca", ", uk", ", de", ", fr", ", au")):
            loc_list = [l.strip() for l in locations.split(",") if l.strip()]
        else:
            loc_list = [locations.strip()]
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

    # Collect candidate profile from user or explicit query params for matching engine
    candidate_profile: dict[str, Any] = {}
    if current_user and isinstance(current_user, dict) and "username" in current_user:
        try:
            profile = get_or_create_user_profile(current_user["username"])
            prefs = profile.get("preferences") or {}
            candidate_profile = {
                "skills": profile.get("resumeSkills") or prefs.get("primaryTechStack") or [],
                "targetRoles": prefs.get("targetRoles") or ([profile.get("currentTitle")] if profile.get("currentTitle") else []),
                "experienceLevels": prefs.get("experienceLevels") or [],
                "workSetups": prefs.get("workSetups") or [],
                "minSalary": prefs.get("minSalary"),
            }
        except Exception as e:
            log.warning("Could not load user profile for candidate matching: %s", e)

    if parsed_resume_skills:
        existing_s = list(candidate_profile.get("skills") or [])
        candidate_profile["skills"] = list(dict.fromkeys(existing_s + parsed_resume_skills))
    elif skill_list and not candidate_profile.get("skills"):
        candidate_profile["skills"] = skill_list

    raw_roles = (target_roles if isinstance(target_roles, str) else "") or (candidate_title if isinstance(candidate_title, str) else "")
    explicit_roles = [r.strip() for r in raw_roles.split(",") if r.strip()]
    if explicit_roles:
        candidate_profile["targetRoles"] = explicit_roles

    if isinstance(candidate_seniority, str) and candidate_seniority.strip():
        candidate_profile["experienceLevels"] = [s.strip() for s in candidate_seniority.split(",") if s.strip()]

    if isinstance(candidate_work_setup, str) and candidate_work_setup.strip():
        candidate_profile["workSetups"] = [s.strip() for s in candidate_work_setup.split(",") if s.strip()]

    if isinstance(candidate_salary_min, (int, float)):
        candidate_profile["minSalary"] = float(candidate_salary_min)
    if isinstance(candidate_salary_max, (int, float)):
        candidate_profile["maxSalary"] = float(candidate_salary_max)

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
    if candidate_profile:
        cache_params["cand_skills"] = sorted(candidate_profile.get("skills") or [])
        cache_params["cand_roles"] = sorted(candidate_profile.get("targetRoles") or [])
        cache_params["cand_levels"] = sorted(candidate_profile.get("experienceLevels") or [])
        cache_params["cand_setup"] = sorted(candidate_profile.get("workSetups") or [])
        cache_params["cand_sal"] = candidate_profile.get("minSalary")
    if current_user and isinstance(current_user, dict) and "username" in current_user:
        cache_params["current_user"] = current_user.get("username", "")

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
        candidate_profile=candidate_profile,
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
async def get_job(
    job_id: str,
    current_user: dict | None = Depends(get_current_user_optional),
):
    """
    Get full details for a single job opening by its unique ID.
    Used when opening a dedicated job view page.
    """
    user_key = current_user["username"] if (current_user and isinstance(current_user, dict) and "username" in current_user) else "anon"
    cache_key = f"job:{job_id}:{user_key}"
    cached_job = cache.get(cache_key)
    if cached_job is not None:
        return cached_job

    job = get_job_by_id(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job opening not found.")

    if current_user and isinstance(current_user, dict) and "username" in current_user:
        try:
            profile = get_or_create_user_profile(current_user["username"])
            prefs = profile.get("preferences") or {}
            cand_profile = {
                "skills": profile.get("resumeSkills") or prefs.get("primaryTechStack") or [],
                "targetRoles": prefs.get("targetRoles") or ([profile.get("currentTitle")] if profile.get("currentTitle") else []),
                "experienceLevels": prefs.get("experienceLevels") or [],
                "workSetups": prefs.get("workSetups") or [],
                "minSalary": prefs.get("minSalary"),
            }
            if any(cand_profile.values()):
                score_info = calculate_match_score(cand_profile, job)
                job["matchScore"] = score_info["compositeScore"]
                job["compositeScore"] = score_info["compositeScore"]
                job["matchLevel"] = score_info["matchLevel"]
                job["matchedSkills"] = score_info["matchedSkills"]
                job["missingSkills"] = score_info["missingSkills"]
                job["matchedResumeSkills"] = score_info["matchedSkills"]
                job["resumeMatchScore"] = score_info["compositeScore"]
                job["resumeMatchLevel"] = score_info["matchLevel"]
                job["matchBreakdown"] = score_info["breakdown"]
                job["matchReasons"] = score_info.get("matchReasons", [])
        except Exception as e:
            log.warning("Could not calculate match score for job %s: %s", job_id, e)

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
        email=req.email or "",
        name=req.name or "",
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
    New accounts must be created through the registration endpoint.
    """
    u = credentials.username.strip().lower()
    p = credentials.password

    user = authenticate_user(u, p)
    if not user:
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
    current_user: dict = Depends(require_current_user),
):
    """Retrieve bookmarked jobs for the user."""
    target_user = current_user["username"]
    saved = get_saved_jobs_for_user(target_user)
    saved_ids = get_saved_job_ids_for_user(target_user)
    return {"data": saved, "savedJobIds": saved_ids, "count": len(saved)}


@app.post("/api/v1/user/saved-jobs/{job_id}", status_code=status.HTTP_201_CREATED)
async def save_job(
    job_id: str,
    username: str | None = None,
    current_user: dict = Depends(require_current_user),
):
    """Bookmark a job for the user."""
    target_user = current_user["username"]
    save_job_for_user(target_user, job_id)
    saved_ids = get_saved_job_ids_for_user(target_user)
    return {"success": True, "savedJobIds": saved_ids}


@app.delete("/api/v1/user/saved-jobs/{job_id}")
async def unsave_job(
    job_id: str,
    username: str | None = None,
    current_user: dict = Depends(require_current_user),
):
    """Remove a bookmarked job for the user."""
    target_user = current_user["username"]
    remove_saved_job_for_user(target_user, job_id)
    saved_ids = get_saved_job_ids_for_user(target_user)
    return {"success": True, "savedJobIds": saved_ids}


# ── Notification Webhooks Management (Phase 9) ────────────────────────────────

@app.get("/api/v1/admin/webhooks")
async def get_webhooks(admin_user: dict = Depends(require_admin_user)):
    """List all registered notification webhooks."""
    return {"data": list_webhooks()}


@app.post("/api/v1/admin/webhooks", status_code=status.HTTP_201_CREATED)
async def add_webhook(req: WebhookCreateRequest, admin_user: dict = Depends(require_admin_user)):
    """Register a new Discord, Telegram, or generic alert webhook."""
    created = create_webhook(
        name=req.name,
        platform=req.platform,
        url=req.url,
        min_score=req.min_score,
    )
    return {"success": True, "webhook": created}


@app.delete("/api/v1/admin/webhooks/{webhook_id}")
async def remove_webhook(webhook_id: str, admin_user: dict = Depends(require_admin_user)):
    """Delete a notification webhook."""
    deleted = delete_webhook(webhook_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Webhook not found.")
    return {"success": True, "message": "Webhook removed successfully."}


@app.post("/api/v1/admin/webhooks/test")
async def test_webhook(req: WebhookCreateRequest, admin_user: dict = Depends(require_admin_user)):
    """Dispatch a test notification payload to verify a webhook URL."""
    wh_dict = req.model_dump()
    ok, msg = send_test_webhook_alert(wh_dict)
    return {"success": ok, "message": msg}


# ── Job Application Tracking & History (Requirement 5) ────────────────────────

ApplicationStatus = Literal["preparing", "applied", "screening", "interviewing", "offer", "offered", "accepted", "rejected", "withdrawn", "closed"]


class JobApplicationRequest(BaseModel):
    username: str = ""
    jobId: str
    jobTitle: str
    companyName: str
    companyLogoUrl: str | None = None
    applyUrl: str
    status: ApplicationStatus = "applied"
    notes: str | None = ""
    submission_evidence: str | None = "user_reported"
    screening_answers_json: str | None = "[]"
    resume_version_id: str | None = ""
    confirmation_text: str | None = ""
    confirmation_notes: str | None = ""
    role_family: str | None = ""
    source_portal: str | None = ""
    description_snapshot: str | None = None
    descriptionSnapshot: str | None = None


@app.get("/api/v1/user/applications/outcomes")
async def get_user_application_outcomes_endpoint(
    current_user: dict = Depends(require_current_user),
):
    """Aggregate application outcomes and response rates with sample-size safeguards."""
    from applications import calculate_application_outcomes
    return {
        "success": True,
        "outcomes": calculate_application_outcomes(username=current_user["username"]),
    }


@app.get("/api/v1/user/applications")
async def get_user_applications_endpoint(
    username: str | None = None,
    current_user: dict = Depends(require_current_user),
):
    """Get submitted applications for the authenticated account."""
    applications = get_user_job_applications(username=current_user["username"])
    return {
        "success": True,
        "data": applications,
        "total": len(applications),
    }


@app.post("/api/v1/user/applications", status_code=status.HTTP_201_CREATED)
async def record_user_application_endpoint(
    payload: JobApplicationRequest,
    current_user: dict = Depends(require_current_user),
):
    """Record an application for the authenticated account."""
    data = payload.model_dump()
    data["username"] = current_user["username"]
    if data["status"] == "offered":
        data["status"] = "offer"
    try:
        record = record_job_application(username=current_user["username"], data=data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {
        "success": True,
        "message": "Application logged in database.",
        "application": record,
    }


class ApplicationStatusUpdate(BaseModel):
    status: ApplicationStatus


@app.patch("/api/v1/user/applications/{app_id}")
async def update_user_application_endpoint(
    app_id: str,
    payload: ApplicationStatusUpdate,
    current_user: dict = Depends(require_current_user),
):
    application = update_job_application_status(current_user["username"], app_id, payload.status)
    if application is None:
        raise HTTPException(status_code=404, detail="Application record not found.")
    return {"success": True, "application": application}


@app.delete("/api/v1/user/applications/{app_id}")
async def delete_user_application_endpoint(
    app_id: str,
    username: str | None = None,
    current_user: dict = Depends(require_current_user),
):
    """Delete a record owned by the authenticated account."""
    deleted = delete_job_application(username=current_user["username"], app_id=app_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Application record not found.")
    return {"success": True, "message": "Application record removed."}


# ── Profile Dashboard & Resume Match Engine (Requirements 2, 5, 8) ───────────


MAX_RESUME_BYTES = 10 * 1024 * 1024


class ResumeParseRequest(BaseModel):
    resumeText: str
    fileName: str | None = "uploaded_resume.txt"
    username: str = ""


class AddLinkRequest(BaseModel):
    url: str


class OnboardingCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="allow")
    preferences: dict[str, Any] | None = None
    profile: dict[str, Any] | None = None


_RESUME_AUTOFILL_SCALAR_FIELDS = (
    "firstName",
    "lastName",
    "email",
    "phone",
    "location",
    "currentTitle",
    "linkedinUrl",
    "githubUrl",
    "portfolioUrl",
    "leetcodeUrl",
    "codeforcesUrl",
)


def _apply_resume_analysis_to_profile(
    username: str,
    stored_file_name: str,
    response_file_name: str | None,
    stored_resume_text: str,
    full_resume_text: str,
    analysis: dict[str, Any],
) -> dict[str, Any]:
    """Update user profile, auto-populate blank fields, and upsert into user_resumes."""
    current_profile = get_or_create_user_profile(username=username)
    prefs = dict(current_profile.get("preferences") or {})

    # Auto-update onboarding criteria based on extracted resume skills
    if analysis["allSkills"]:
        prefs["primaryTechStack"] = analysis["allSkills"][:8]
    if analysis["inferredSeniority"]:
        prefs["experienceLevels"] = [analysis["inferredSeniority"]]
    if analysis["suggestedRoles"]:
        prefs["targetRoles"] = analysis["suggestedRoles"]

    update_data: dict[str, Any] = {
        "resumeFileName": stored_file_name,
        "resumeText": stored_resume_text,
        "resumeSkills": analysis["allSkills"],
        "preferences": prefs,
    }
    if analysis["experienceYears"] is not None:
        update_data["yearsOfExperience"] = analysis["experienceYears"]

    extracted = analysis.get("extractedProfile") or {}
    for field in _RESUME_AUTOFILL_SCALAR_FIELDS:
        extracted_val = str(extracted.get(field) or "").strip()
        existing_val = str(current_profile.get(field) or "").strip()
        if not existing_val and extracted_val:
            update_data[field] = extracted_val

    if not current_profile.get("bestProjects") and extracted.get("bestProjects"):
        update_data["bestProjects"] = extracted["bestProjects"]

    updated_profile = update_user_profile(username=username, data=update_data)

    existing_resumes = list_user_resumes(username)
    matched_resume = next(
        (r for r in existing_resumes if stored_file_name and r.get("fileName") == stored_file_name),
        None,
    )
    display_name = (
        Path(stored_file_name).stem.replace("_", " ").replace("-", " ").strip()
        or stored_file_name
        or "Uploaded Resume"
    )
    save_user_resume(
        username=username,
        name=display_name,
        file_name=stored_file_name,
        resume_text=full_resume_text,
        resume_skills=analysis["allSkills"],
        is_primary=True,
        resume_id=matched_resume["id"] if matched_resume else None,
    )

    cache.invalidate_all()
    return {
        "success": True,
        "fileName": response_file_name,
        "extractedSkills": analysis["allSkills"],
        "languages": analysis["languages"],
        "frameworks": analysis["frameworks"],
        "experienceYears": analysis["experienceYears"],
        "inferredSeniority": analysis["inferredSeniority"],
        "suggestedRoles": analysis["suggestedRoles"],
        "extractedProfile": extracted,
        "profile": updated_profile,
    }


@app.get("/api/v1/user/profile")
async def get_user_profile_endpoint(
    username: str | None = None,
    current_user: dict = Depends(require_current_user),
):
    """Fetch the authenticated account's profile."""
    return get_or_create_user_profile(username=current_user["username"])


@app.put("/api/v1/user/profile")
async def update_user_profile_endpoint(
    body: ProfileUpdateRequest,
    username: str | None = None,
    current_user: dict = Depends(require_current_user),
):
    """Update the authenticated account's profile."""
    data = body.model_dump(exclude_unset=True)
    onboarding_flag = data.pop("onboardingCompleted", None)
    if onboarding_flag is None:
        onboarding_flag = data.pop("onboarding_completed", None)
    else:
        data.pop("onboarding_completed", None)
    updated = update_user_profile(username=current_user["username"], data=data)
    if onboarding_flag is True:
        set_user_onboarding_completed(current_user["username"], True)
    cache.invalidate_all()
    return updated


@app.post("/api/v1/user/onboarding/complete")
async def complete_onboarding_endpoint(
    body: OnboardingCompleteRequest | None = None,
    current_user: dict = Depends(require_current_user),
):
    """Persist onboarding preferences/profile and mark onboardingCompleted=True."""
    username = current_user["username"]
    current_profile = get_or_create_user_profile(username=username)
    merged_prefs = dict(current_profile.get("preferences") or {})
    update_data: dict[str, Any] = {}

    raw_body = body.model_dump(exclude_unset=True) if body is not None else {}
    pref_keys = {
        "targetRoles", "experienceLevels", "workSetups", "jobTypes",
        "preferredLocations", "minSalary", "currency", "primaryTechStack",
        "remoteOnly", "maxPostingAgeDays", "strictMatching", "isStudent",
        "pursuingDegree", "degreeLevel", "graduationYear",
    }

    if body and isinstance(body.profile, dict):
        profile_data = ProfileUpdateRequest(**body.profile).model_dump(exclude_unset=True)
        profile_data.pop("onboardingCompleted", None)
        profile_data.pop("onboarding_completed", None)
        profile_prefs = profile_data.pop("preferences", None)
        if isinstance(profile_prefs, dict):
            merged_prefs.update(profile_prefs)
        update_data.update(profile_data)

    top_prefs = {k: v for k, v in raw_body.items() if k in pref_keys and v is not None}
    if top_prefs:
        merged_prefs.update(top_prefs)
    if body and isinstance(body.preferences, dict):
        merged_prefs.update(body.preferences)

    if merged_prefs or (body and (body.preferences is not None or top_prefs)):
        update_data["preferences"] = merged_prefs

    effective_title = str(
        update_data.get("currentTitle")
        or update_data.get("current_title")
        or current_profile.get("currentTitle")
        or ""
    ).strip()
    target_roles = merged_prefs.get("targetRoles") or []
    if not effective_title and isinstance(target_roles, list) and target_roles and str(target_roles[0]).strip():
        update_data["currentTitle"] = str(target_roles[0]).strip()

    effective_location = str(
        update_data.get("location")
        or current_profile.get("location")
        or ""
    ).strip()
    pref_locs = merged_prefs.get("preferredLocations") or []
    if not effective_location and isinstance(pref_locs, list) and pref_locs and str(pref_locs[0]).strip():
        update_data["location"] = str(pref_locs[0]).strip()

    updated_profile = (
        update_user_profile(username=username, data=update_data)
        if update_data
        else current_profile
    )
    set_user_onboarding_completed(username, True)
    cache.invalidate_all()
    return {
        "success": True,
        "onboardingCompleted": True,
        "profile": updated_profile,
        "preferences": updated_profile.get("preferences", {}),
    }


def _validate_resume_text(text: str) -> str:
    try:
        byte_length = len(text.encode("utf-8"))
    except UnicodeEncodeError:
        raise HTTPException(status_code=422, detail="The resume contains unreadable characters. Paste plain text or upload a UTF-8 TXT file.")
    if byte_length > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="The resume exceeds 10 MB. Choose a smaller PDF or TXT file.")
    if not text.strip() or not any(char.isalnum() for char in text):
        raise HTTPException(status_code=422, detail="No readable resume text was found. Paste your resume text or upload a PDF with selectable text.")
    if any((ord(char) < 32 and char not in "\t\n\r\f") or ord(char) == 127 for char in text):
        raise HTTPException(status_code=422, detail="The resume is not readable plain text. Upload a PDF or save the text as UTF-8 TXT.")
    return text


@app.post("/api/v1/resume/parse")
async def parse_resume_endpoint(
    payload: ResumeParseRequest,
    current_user: dict = Depends(require_current_user),
):
    """
    Parse resume text to extract technical skills and automatically update the user's profile and onboarding preferences.
    """
    text = _validate_resume_text(payload.resumeText)
    analysis = analyze_resume_text(text)
    return _apply_resume_analysis_to_profile(
        username=current_user["username"],
        stored_file_name=payload.fileName or "pasted_resume.txt",
        response_file_name=payload.fileName,
        stored_resume_text=text,
        full_resume_text=text,
        analysis=analysis,
    )


@app.post("/api/v1/resume/upload")
async def upload_resume_file(
    file: UploadFile = File(...),
    username: str | None = Form(None),
    current_user: dict = Depends(require_current_user),
):
    """Extract readable PDF/TXT resumes without treating binary data as text."""
    filename = file.filename or ""
    extension = Path(filename).suffix.lower()
    if extension not in {".pdf", ".txt"}:
        raise HTTPException(status_code=415, detail="Unsupported file type. Upload a PDF or UTF-8 TXT resume.")
    content = await file.read(MAX_RESUME_BYTES + 1)
    if len(content) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="The resume exceeds 10 MB. Choose a smaller PDF or TXT file.")
    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise HTTPException(status_code=422, detail="This file could not be read as a PDF. Upload a valid PDF with selectable text, or paste your resume text.")
        text = extract_text_from_pdf(content)
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(status_code=422, detail="This TXT file could not be decoded. Save it as UTF-8 TXT, or upload a PDF with selectable text.")
    text = _validate_resume_text(text)

    analysis = analyze_resume_text(text)
    return _apply_resume_analysis_to_profile(
        username=current_user["username"],
        stored_file_name=filename,
        response_file_name=filename,
        stored_resume_text=text[:15000],
        full_resume_text=text,
        analysis=analysis,
    )


# ── Admin Scraper Monitoring & Live Operations (Requirement 1) ────────────────

@app.get("/api/v1/admin/scraper/status")
async def get_admin_scraper_status(admin_user: dict = Depends(require_admin_user)):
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
            "totalInDb": available_comps.get(comp_name.lower(), 0),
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
async def trigger_admin_scraper(admin_user: dict = Depends(require_admin_user)):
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
async def add_admin_scraper_link(
    payload: AddLinkRequest,
    admin_user: dict = Depends(require_admin_user),
):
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


def _derive_chat_client_id(request: Request, current_user: dict[str, Any] | None) -> str:
    """Derive chat rate-limit key from authenticated username, falling back to forwarded/client IP."""
    if current_user and isinstance(current_user, dict):
        username = str(current_user.get("username") or "").strip().lower()
        if username:
            return f"user:{username}"

    forwarded_for = (request.headers.get("x-forwarded-for") or "").strip()
    if forwarded_for:
        leftmost_ip = forwarded_for.split(",", 1)[0].strip()
        if leftmost_ip:
            return f"ip:{leftmost_ip}"

    if request.client and request.client.host:
        return f"ip:{request.client.host}"

    return "anonymous"


@app.post("/api/v1/chat/stream")
async def chat_stream_endpoint(
    payload: ChatRequest,
    request: Request,
    current_user: dict | None = Depends(get_current_user_optional),
):
    """Stream AI copilot responses over Server-Sent Events (SSE)."""
    client_id = _derive_chat_client_id(request, current_user)
    allowed, retry_after = check_rate_limit(client_id)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )
    return StreamingResponse(
        stream_nvidia_chat(payload, client_id=client_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/v1/chat")
async def chat_complete_endpoint(
    payload: ChatRequest,
    request: Request,
    current_user: dict | None = Depends(get_current_user_optional),
):
    """Non-streaming AI copilot completion endpoint."""
    client_id = _derive_chat_client_id(request, current_user)
    allowed, retry_after = check_rate_limit(client_id)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Rate limit exceeded. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )
    return await complete_nvidia_chat(payload, client_id=client_id)



