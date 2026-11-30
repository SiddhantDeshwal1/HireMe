"""
HireMe Copilot Chat Pydantic v2 Data Models.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="ignore")

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class ChatJobContext(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str | None = None
    title: str = Field(..., min_length=1, max_length=300)
    companyName: str = Field(..., min_length=1, max_length=200)
    companyDomain: str = ""
    location: str = ""
    workSetup: str = "unknown"
    jobType: str = "full-time"
    experienceLevel: str = "mid"
    minExperience: float | None = None
    maxExperience: float | None = None
    salaryMin: float | None = None
    salaryMax: float | None = None
    salaryCurrency: str = "USD"
    salaryInterval: str = "yearly"
    isPayDisclosed: bool = False
    skills: list[str] = Field(default_factory=list)
    matchScore: int | None = None
    descriptionExcerpt: str = ""


class ChatCandidateContext(BaseModel):
    """Strictly non-PII / non-EEO candidate profile fields only."""

    model_config = ConfigDict(extra="ignore")

    skills: list[str] = Field(default_factory=list)
    yearsOfExperience: int | None = None
    targetRoles: list[str] = Field(default_factory=list)
    experienceLevels: list[str] = Field(default_factory=list)
    workSetups: list[str] = Field(default_factory=list)
    preferredLocations: list[str] = Field(default_factory=list)
    minSalary: float | None = None
    currency: str = "USD"


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    messages: list[ChatMessage] = Field(..., min_length=1, max_length=24)
    jobContext: ChatJobContext | None = None
    candidateContext: ChatCandidateContext | None = None
    includeJobContext: bool = True


class ChatStatusResponse(BaseModel):
    configured: bool
    provider: str = "nvidia-nim"
    model: str
    baseUrl: str
    streamingSupported: bool = True


__all__ = [
    "ChatMessage",
    "ChatJobContext",
    "ChatCandidateContext",
    "ChatRequest",
    "ChatStatusResponse",
]
