"""Account-scoped job research endpoint with evidence-only answers."""
import asyncio
import os
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import require_current_user
from app.services.career import assess_job, get_career_profile
from app.db.database import get_job_by_id, get_or_create_user_profile
from app.services.job_history import get_job_history
from app.services.research import add_web_evidence, answer_from_evidence, get_user_quota_summary, optional_ai_answer

router = APIRouter(prefix="/api/v1", tags=["Research"])


class ResearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=3, max_length=2000)
    jobId: str = Field(min_length=1, max_length=200)


@router.post("/research")
async def research(body: ResearchRequest, user: dict = Depends(require_current_user)):
    job = get_job_by_id(body.jobId)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found. Choose an available listing.")
    profile = get_or_create_user_profile(user["username"])
    career = get_career_profile(user["username"])
    assessment = assess_job(job, career, profile.get("resumeSkills", []))
    evidence = answer_from_evidence(body.question, job, get_job_history(body.jobId), assessment, career=career)
    if os.getenv("BRAVE_SEARCH_API_KEY"):
        evidence = await asyncio.to_thread(add_web_evidence, body.question, job, evidence, user["username"])
    if all(os.getenv(name) for name in ("AI_BASE_URL", "AI_API_KEY", "AI_MODEL")):
        return await asyncio.to_thread(optional_ai_answer, body.question, evidence, user["username"])
    return evidence


@router.get("/research/quota")
async def quota(user: dict = Depends(require_current_user)):
    return get_user_quota_summary(user["username"])
