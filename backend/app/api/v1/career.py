"""Authenticated career facts and job-assessment HTTP interface."""
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.auth import require_current_user
from app.services.career import assess_job, generate_confirmation_question, get_career_profile, save_career_profile
from app.db.database import get_job_by_id, get_or_create_user_profile

router = APIRouter(prefix="/api/v1", tags=["Career profile"])


class CareerFact(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(min_length=1, max_length=100)
    kind: Literal["skill", "project", "experience", "education", "certification"]
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    skills: list[str] = Field(default_factory=list, max_length=100)
    confirmed: bool = False
    company_name: str | None = Field(default=None, max_length=200)
    role_title: str | None = Field(default=None, max_length=200)
    start_date: str | None = Field(default=None, max_length=100)
    end_date: str | None = Field(default=None, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def normalize_employment_fields(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            mappings = [
                ("companyName", "company_name"),
                ("roleTitle", "role_title"),
                ("startDate", "start_date"),
                ("endDate", "end_date"),
            ]
            for camel, snake in mappings:
                if camel in data:
                    val = data.pop(camel)
                    if snake not in data:
                        data[snake] = val
        return data

    @property
    def companyName(self) -> str | None:
        return self.company_name

    @property
    def roleTitle(self) -> str | None:
        return self.role_title

    @property
    def startDate(self) -> str | None:
        return self.start_date

    @property
    def endDate(self) -> str | None:
        return self.end_date

    def model_dump(self, *args, **kwargs):
        res = super().model_dump(*args, **kwargs)
        if isinstance(res, dict):
            res["companyName"] = res.get("company_name")
            res["roleTitle"] = res.get("role_title")
            res["startDate"] = res.get("start_date")
            res["endDate"] = res.get("end_date")
        return res

    @field_validator("skills")
    @classmethod
    def clean_skills(cls, values):
        cleaned = []
        seen = set()
        for value in values:
            value = value.strip()
            if not value or len(value) > 100:
                raise ValueError("Skills must contain between 1 and 100 characters")
            if value.casefold() not in seen:
                cleaned.append(value)
                seen.add(value.casefold())
        return cleaned


class CareerConstraints(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    country: str | None = Field(default=None, max_length=100)
    requiresSponsorship: bool | None = None
    maxExperience: float | None = Field(default=None, ge=0, le=60, allow_inf_nan=False)


class CareerProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    facts: list[CareerFact] = Field(default_factory=list, max_length=200)
    constraints: CareerConstraints = Field(default_factory=CareerConstraints)

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [fact.id for fact in self.facts]
        if len(ids) != len(set(ids)):
            raise ValueError("Career fact IDs must be unique")
        return self


@router.get("/career-profile")
async def read_profile(user: dict = Depends(require_current_user)):
    return get_career_profile(user["username"])


@router.put("/career-profile")
async def replace_profile(body: CareerProfileUpdate, user: dict = Depends(require_current_user)):
    return save_career_profile(user["username"], [fact.model_dump() for fact in body.facts], body.constraints.model_dump())


@router.get("/career-profile/confirmation-question")
async def confirmation_question(skill: str, user: dict = Depends(require_current_user)):
    career = get_career_profile(user["username"])
    return {
        "skill": skill,
        "question": generate_confirmation_question(skill, career.get("facts", [])),
    }


@router.get("/jobs/{job_id}/assessment")
async def assessment(job_id: str, user: dict = Depends(require_current_user)):
    job = get_job_by_id(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    profile = get_or_create_user_profile(user["username"])
    return assess_job(job, get_career_profile(user["username"]), profile.get("resumeSkills", []))
