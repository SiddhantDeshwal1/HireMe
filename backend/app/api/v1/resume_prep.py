"""Private resume preparation and reviewed-version endpoints."""
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.auth import require_current_user
from app.services.career import get_career_profile
from app.db.database import get_job_by_id, get_or_create_user_profile
from app.services.resume_preparation import (
    get_resume_version, list_resume_versions, prepare_resume,
    render_resume_docx, render_resume_pdf, save_resume_version,
)
from app.services.applications import link_resume_version, update_submission_evidence

router = APIRouter(prefix="/api/v1/resumes", tags=["Resume preparation"])


class PreparationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    jobId: str = Field(min_length=1, max_length=200)


@router.post("/prepare")
async def prepare(body: PreparationRequest, user: dict = Depends(require_current_user)):
    job = get_job_by_id(body.jobId)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return prepare_resume(job, get_career_profile(user["username"]), get_or_create_user_profile(user["username"]))


class VersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    jobId: str = Field(min_length=1, max_length=200)
    reviewedText: str = Field(min_length=1, max_length=40000)
    template: str = "classic"
    reviewed: bool


@router.post("/versions", status_code=201)
async def create_version(body: VersionRequest, user: dict = Depends(require_current_user)):
    if not body.reviewed:
        raise HTTPException(status_code=422, detail="Confirm that you reviewed the resume content")
    job = get_job_by_id(body.jobId)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    prepared = prepare_resume(job, get_career_profile(user["username"]), get_or_create_user_profile(user["username"]))
    try:
        return save_resume_version(user["username"], job, body.reviewedText, body.template,
                                   [fact["factId"] for fact in prepared["selectedFacts"]])
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/versions")
async def versions(jobId: str | None = Query(default=None, max_length=200), user: dict = Depends(require_current_user)):
    return {"versions": list_resume_versions(user["username"], jobId)}


@router.get("/versions/{version_id}")
async def version(version_id: str, user: dict = Depends(require_current_user)):
    item = get_resume_version(user["username"], version_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Resume version not found")
    return item


@router.get("/versions/{version_id}/export")
async def export_version(version_id: str, format: str = "pdf", user: dict = Depends(require_current_user)):
    item = get_resume_version(user["username"], version_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Resume version not found")
    try:
        if format == "pdf":
            content = render_resume_pdf(item["reviewedText"], item["template"])
            mime = "application/pdf"
        elif format == "docx":
            content = render_resume_docx(item["reviewedText"], item["template"])
            mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        else:
            raise ValueError("Format must be pdf or docx")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content, media_type=mime, headers={"Content-Disposition": f'attachment; filename="hireme-{version_id}.{format}"', "Cache-Control": "private, no-store"})


class EvidenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    tier: str
    confirmationText: str = Field(default="", max_length=2000)
    confirmationNotes: str = Field(default="", max_length=2000)


@router.patch("/applications/{app_id}/evidence")
async def update_evidence(app_id: str, body: EvidenceRequest, user: dict = Depends(require_current_user)):
    try:
        item = update_submission_evidence(user["username"], app_id, body.tier, body.confirmationText, body.confirmationNotes)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return {"application": item}


class LinkedResumeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    versionId: str = Field(default="", max_length=100)


@router.patch("/applications/{app_id}/resume")
async def update_linked_resume(app_id: str, body: LinkedResumeRequest, user: dict = Depends(require_current_user)):
    try:
        item = link_resume_version(user["username"], app_id, body.versionId)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if item is None:
        raise HTTPException(status_code=404, detail="Application not found")
    return {"application": item}
