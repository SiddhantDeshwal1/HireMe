"""
User and Notification Webhook Pydantic Data Models.
"""
from __future__ import annotations
from typing import Any
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserRegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=50)
    password: str = Field(..., min_length=4, max_length=100)
    email: str | None = None
    name: str | None = None


class UserLoginRequest(BaseModel):
    username: str
    password: str


class UserResponse(BaseModel):
    id: str
    username: str
    name: str
    email: str
    role: str
    onboardingCompleted: bool = False


class TokenResponse(BaseModel):
    accessToken: str
    tokenType: str = "bearer"
    user: UserResponse


class UserPreferences(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    target_roles: list[str] = Field(default_factory=list, alias="targetRoles")
    experience_levels: list[str] = Field(default_factory=list, alias="experienceLevels")
    work_setups: list[str] = Field(default_factory=list, alias="workSetups")
    job_types: list[str] = Field(default_factory=list, alias="jobTypes")
    preferred_locations: list[str] = Field(default_factory=list, alias="preferredLocations")
    min_salary: float = Field(0.0, alias="minSalary")
    currency: str = "USD"
    primary_tech_stack: list[str] = Field(default_factory=list, alias="primaryTechStack")
    remote_only: bool = Field(False, alias="remoteOnly")
    max_posting_age_days: int = Field(30, alias="maxPostingAgeDays")
    strict_matching: bool = Field(False, alias="strictMatching")

    # Student and degree fields
    is_student: bool = Field(False, alias="isStudent")
    pursuing_degree: bool = Field(False, alias="pursuingDegree")
    degree_level: str | None = Field(None, alias="degreeLevel")
    graduation_year: int | None = Field(None, alias="graduationYear")


class UserProfile(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    id: str = ""
    username: str = ""
    name: str = ""
    first_name: str = Field("", alias="firstName")
    last_name: str = Field("", alias="lastName")
    email: str = ""
    phone: str = ""
    location: str = ""
    citizenship: str = ""
    work_authorization: str = Field("", alias="workAuthorization")
    current_title: str = Field("", alias="currentTitle")
    years_of_experience: int = Field(0, alias="yearsOfExperience")
    linkedin_url: str = Field("", alias="linkedinUrl")
    github_url: str = Field("", alias="githubUrl")
    portfolio_url: str = Field("", alias="portfolioUrl")
    leetcode_url: str = Field("", alias="leetcodeUrl")
    codeforces_url: str = Field("", alias="codeforcesUrl")
    best_projects: list[dict[str, Any]] = Field(default_factory=list, alias="bestProjects")
    visa_sponsorship: str = Field("No", alias="visaSponsorship")
    military_veteran_status: str = Field("I am not a veteran", alias="militaryVeteranStatus")
    government_employee: str = Field("No", alias="governmentEmployee")
    gender: str = "Prefer not to say"
    race_ethnicity: str = Field("Prefer not to say", alias="raceEthnicity")
    disability_status: str = Field("Prefer not to say", alias="disabilityStatus")
    resume_file_name: str = Field("", alias="resumeFileName")
    resume_text: str = Field("", alias="resumeText")
    resume_skills: list[str] = Field(default_factory=list, alias="resumeSkills")
    telegram_chat_id: str = Field("", alias="telegramChatId")
    preferences: UserPreferences = Field(default_factory=UserPreferences)

    # Student and degree fields
    is_student: bool = Field(False, alias="isStudent")
    pursuing_degree: bool = Field(False, alias="pursuingDegree")
    degree_level: str | None = Field(None, alias="degreeLevel")
    graduation_year: int | None = Field(None, alias="graduationYear")

    updated_at: str = Field("", alias="updatedAt")


class ProfileUpdateRequest(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="ignore")

    firstName: str | None = None
    lastName: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    email: str | None = None
    phone: str | None = None
    location: str | None = None
    citizenship: str | None = None
    workAuthorization: str | None = None
    work_authorization: str | None = None
    currentTitle: str | None = None
    current_title: str | None = None
    yearsOfExperience: int | None = None
    years_of_experience: int | None = None
    linkedinUrl: str | None = None
    linkedin_url: str | None = None
    githubUrl: str | None = None
    github_url: str | None = None
    portfolioUrl: str | None = None
    portfolio_url: str | None = None
    leetcodeUrl: str | None = None
    leetcode_url: str | None = None
    codeforcesUrl: str | None = None
    codeforces_url: str | None = None
    bestProjects: list[dict[str, Any]] | None = None
    best_projects: list[dict[str, Any]] | None = None
    visaSponsorship: str | None = None
    visa_sponsorship: str | None = None
    militaryVeteranStatus: str | None = None
    military_veteran_status: str | None = None
    governmentEmployee: str | None = None
    government_employee: str | None = None
    gender: str | None = None
    raceEthnicity: str | None = None
    race_ethnicity: str | None = None
    disabilityStatus: str | None = None
    disability_status: str | None = None
    resumeFileName: str | None = None
    resume_file_name: str | None = None
    resumeText: str | None = None
    resume_text: str | None = None
    resumeSkills: list[str] | None = None
    resume_skills: list[str] | None = None
    telegramChatId: str | None = None
    telegram_chat_id: str | None = None
    onboardingCompleted: bool | None = None
    onboarding_completed: bool | None = None
    preferences: dict[str, Any] | UserPreferences | None = None

    # Student and degree fields
    is_student: bool | None = None
    isStudent: bool | None = None
    pursuing_degree: bool | None = None
    pursuingDegree: bool | None = None
    degree_level: str | None = None
    degreeLevel: str | None = None
    graduation_year: int | None = None
    graduationYear: int | None = None


class WebhookCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    platform: str = Field("discord", description="discord | telegram | generic")
    url: str = Field(..., min_length=10)
    min_score: int = Field(85, ge=0, le=100)


class WebhookResponse(BaseModel):
    id: str
    name: str
    platform: str
    url: str
    min_score: int
    is_active: bool
    created_at: str
