"""
AI Interview Module Pydantic v2 Data Models & Enums.
===================================================
Provides strict, type-safe schemas (ConfigDict(extra="forbid")) for interview sessions,
plans, questions, evidence, evaluations, code runs, reports, request/response contracts,
and live session coordination.
"""
from __future__ import annotations

import time
import uuid
from enum import Enum
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


# ── Mode, State & Persona Enums ───────────────────────────────────────────────

class InterviewMode(str, Enum):
    FULL_MOCK = "full_mock"
    TECHNICAL_SCREENING = "technical_screening"
    DSA = "dsa"
    SYSTEM_DESIGN = "system_design"
    BEHAVIORAL = "behavioral"
    HIRING_MANAGER = "hiring_manager"
    HR_SCREENING = "hr_screening"
    SALES_CASE = "sales_case"


class InterviewState(str, Enum):
    # Standard linear progression
    CREATED = "created"
    RESEARCHING = "researching"
    READY = "ready"
    INTRODUCTION = "introduction"
    RESUME_DISCUSSION = "resume_discussion"
    BEHAVIORAL = "behavioral"
    ROLE_TECHNICAL = "role_technical"
    CODING_OR_CASE = "coding_or_case"
    CANDIDATE_QUESTIONS = "candidate_questions"
    COMPLETED = "completed"
    EVALUATING = "evaluating"
    REPORT_READY = "report_ready"

    # Exceptional states
    PAUSED = "paused"
    DISCONNECTED = "disconnected"
    SPEECH_FALLBACK = "speech_fallback"
    RESEARCH_DEGRADED = "research_degraded"
    MODEL_DEGRADED = "model_degraded"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ModelActionType(str, Enum):
    ASK_QUESTION = "ask_question"
    ASK_FOLLOW_UP = "ask_follow_up"
    CLARIFY = "clarify"
    WAIT = "wait"
    ADVANCE = "advance"
    PAUSE = "pause"
    END = "end"


InterviewerPersonaType = Literal["supportive", "neutral", "concise_senior", "pressure"]
InterviewDifficultyType = Literal["realistic", "easy", "stretch"]
InputModeType = Literal["voice", "text", "mixed"]
AudioRetentionPolicyType = Literal["none", "7d", "30d"]
TranscriptRetentionPolicyType = Literal["session", "30d", "90d", "forever"]
EvidenceConfidenceLabelType = Literal["High", "Medium", "Low", "Generated"]
EvidenceDateKindType = Literal["publication", "claimed_interview", "search_engine", "unknown"]
ReadinessBandType = Literal["Needs foundations", "Developing", "Interview-capable", "Strong for expected level"]
SpeakerRoleType = Literal["candidate", "interviewer"]


# ── Request Schemas ───────────────────────────────────────────────────────────

class CreateInterviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    job_id: Optional[str] = None
    resume_version_id: Optional[str] = None
    application_id: Optional[str] = None
    interview_mode: Literal[
        "full_mock",
        "technical_screening",
        "dsa",
        "system_design",
        "behavioral",
        "hiring_manager",
        "hr_screening",
        "sales_case",
    ] = "full_mock"
    duration_minutes: Literal[15, 30, 45, 60] = 30
    difficulty: Literal["realistic", "easy", "stretch"] = "realistic"
    input_mode: Literal["voice", "text", "mixed"] = "text"
    programming_language: str = "python"
    persona: Literal["supportive", "neutral", "concise_senior", "pressure"] = "neutral"
    language: str = "en"
    voice_enabled: bool = False
    accessibility_options: Dict[str, Any] = Field(default_factory=dict)


class ConsentUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mic_consent: bool
    recording_consent: bool = False
    audio_retention_policy: Literal["none", "7d", "30d"] = "none"
    transcript_retention_policy: Literal["session", "30d", "90d", "forever"] = "session"


class SubmitAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    transcript_or_text: str = Field(..., min_length=1)
    transcription_confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    flagged_transcription: bool = False
    candidate_code: Optional[str] = None
    candidate_diagram: Optional[str] = None
    is_clarification: bool = False
    request_hint: bool = False


class CodeRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    problem_id: str
    language: str
    source_code: str = Field(..., min_length=1)
    is_submission: bool = False
    custom_tests: Optional[List[Dict[str, Any]]] = None
    stated_time_complexity: Optional[str] = None
    stated_space_complexity: Optional[str] = None
    approach_explanation: Optional[str] = None


class ReplayTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    transcript_or_text: str = Field(..., min_length=1)
    candidate_code: Optional[str] = None


class TranscriptFlagRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str
    corrected_text: Optional[str] = None
    flag_reason: str = "misheard"


# ── Domain & Live Infrastructure Schemas ─────────────────────────────────────

class CompetencyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    weight: float = 1.0
    description: str = ""


class SectionAllocation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    section_name: str
    time_allocated_minutes: int
    target_questions: int = 1


class QuestionCard(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: f"q_{uuid.uuid4().hex[:8]}")
    section: str = Field(..., description="Target section machine name")
    title: str = Field(..., min_length=1, max_length=300)
    question_text: str = Field(..., min_length=1)
    context: str = Field(default="", description="Context or scenario setup")
    expected_key_points: List[str] = Field(default_factory=list)
    rubric: Dict[str, str] = Field(default_factory=dict)
    time_limit_seconds: int = Field(default=180, ge=30, le=3600)
    max_follow_ups: int = Field(default=2, ge=0, le=5)
    hints: List[str] = Field(default_factory=list)
    follow_up_rules: List[str] = Field(default_factory=list)
    dsa_problem: Optional[Dict[str, Any]] = None
    expected_answer_elements: List[str] = Field(default_factory=list)
    common_errors: List[str] = Field(default_factory=list)
    source_confidence: EvidenceConfidenceLabelType = "Generated"
    catalog_problem_id: Optional[str] = None
    answer_key_visibility: str = "hidden"


class InterviewSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=lambda: f"sec_{uuid.uuid4().hex[:6]}")
    name: str = Field(..., description="Machine name corresponding to InterviewState")
    title: str = Field(..., description="User-facing title")
    duration_minutes: int = Field(default=10, ge=1, le=120)
    questions: List[QuestionCard] = Field(default_factory=list)
    is_completed: bool = False


class InterviewPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_id: str = Field(default_factory=lambda: f"plan_{uuid.uuid4().hex[:8]}")
    session_id: str
    mode: str = InterviewMode.FULL_MOCK.value
    role_title: str = "Software Engineer"
    company_name: str = "Tech Corp"
    total_duration_minutes: int = 45
    sections: List[InterviewSection] = Field(default_factory=list)
    competency_matrix: List[CompetencyItem] = Field(default_factory=list)
    section_allocations: List[SectionAllocation] = Field(default_factory=list)
    plan_version: str = "v1.0.0"
    prompt_version: str = "v1.0.0"
    model_id: str = ""
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TurnState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: str = Field(default_factory=lambda: f"turn_{uuid.uuid4().hex[:8]}")
    turn_index: int = 0
    section: str
    question_id: str
    action: str = ModelActionType.ASK_QUESTION.value
    interviewer_prompt: str
    candidate_response: Optional[str] = None
    candidate_code: Optional[str] = None
    transcript_confidence: Optional[float] = None
    low_confidence_flag: bool = False
    follow_up_count: int = 0
    hint_level: int = 0
    started_at: float = Field(default_factory=time.time)
    ended_at: Optional[float] = None
    evaluation_notes: Optional[Dict[str, Any]] = None


class ModelActionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: ModelActionType
    content: str = Field(..., description="Speech text or displayed prompt")
    question_id: Optional[str] = None
    target_section: Optional[str] = None
    reasoning: Optional[str] = None
    follow_up_topic: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class SessionEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:10]}")
    session_id: str
    event_type: str
    timestamp: float = Field(default_factory=time.time)
    data: Dict[str, Any] = Field(default_factory=dict)


class InterviewSession(BaseModel):
    """In-memory and short-lived Redis session model."""
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(default_factory=lambda: f"intv_{uuid.uuid4().hex[:12]}")
    user_id: Optional[str] = None
    username: Optional[str] = None
    job_id: Optional[str] = None
    role_title: str = "Software Engineer"
    company_name: str = "Tech Corp"
    mode: str = InterviewMode.FULL_MOCK.value
    state: str = InterviewState.CREATED.value
    previous_state: Optional[str] = None
    plan: Optional[InterviewPlan] = None
    current_section_index: int = 0
    current_question_index: int = 0
    current_turn: Optional[TurnState] = None
    turns: List[TurnState] = Field(default_factory=list)
    created_at: float = Field(default_factory=time.time)
    updated_at: float = Field(default_factory=time.time)
    expires_at: float = Field(default_factory=lambda: time.time() + 7200)
    paused_at: Optional[float] = None
    total_paused_duration_seconds: float = 0.0
    elapsed_active_seconds: float = 0.0
    is_degraded: bool = False
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ── Domain Table Representation Schemas ──────────────────────────────────────

class SourceEvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    source_id: str
    provider: str
    source_type: str
    url: Optional[str] = None
    title: Optional[str] = None
    author_or_community: Optional[str] = None
    published_at: Optional[str] = None
    claimed_interview_at: Optional[str] = None
    date_kind: EvidenceDateKindType = "unknown"
    company: Optional[str] = None
    role: Optional[str] = None
    location: Optional[str] = None
    interview_stage: Optional[str] = None
    short_excerpt: Optional[str] = None
    content_hash: Optional[str] = None
    confidence_score: float = 0.5
    confidence_label: EvidenceConfidenceLabelType = "Generated"
    retrieved_at: str
    retention_expiry: Optional[str] = None
    usage_permission: str = "discovery_only"
    removal_status: str = "active"


class AnswerSegmentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    turn_id: str
    segment_index: int
    speaker: SpeakerRoleType
    raw_text: str
    confidence: float = 1.0
    start_ms: int = 0
    end_ms: int = 0
    is_final: bool = True
    created_at: str


class RubricScoreItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimension: str
    score: float
    weight: float = 1.0
    feedback: str = ""
    not_scorable: bool = False


class InterviewEvaluationItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    turn_id: str
    question_id: str
    rubric_scores: List[RubricScoreItem] = Field(default_factory=list)
    weighted_score: float = 0.0
    strengths: List[str] = Field(default_factory=list)
    gaps: List[str] = Field(default_factory=list)
    contradictions: List[str] = Field(default_factory=list)
    recommended_follow_up: Optional[str] = None
    evaluation_confidence: str = "high"
    second_pass_triggered: bool = False
    second_pass_reason: Optional[str] = None
    not_scorable_dimensions: List[str] = Field(default_factory=list)
    prompt_version: str = "v1.0.0"
    rubric_version: str = "v1.0.0"
    evaluator_version: str = "v1.0.0"
    model_id: str = ""
    created_at: str


class InterviewReportItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    readiness_band: ReadinessBandType
    overall_score: Optional[float] = None
    section_scores: Dict[str, float] = Field(default_factory=dict)
    strongest_evidence: List[str] = Field(default_factory=list)
    biggest_gaps: List[str] = Field(default_factory=list)
    question_feedback: List[Dict[str, Any]] = Field(default_factory=list)
    seven_day_plan: List[Dict[str, Any]] = Field(default_factory=list)
    resume_profile_suggestions: List[Dict[str, Any]] = Field(default_factory=list)
    leetcode_practice_links: List[Dict[str, Any]] = Field(default_factory=list)
    source_summary: List[Dict[str, Any]] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    report_version: str = "v1.0.0"
    prompt_version: str = "v1.0.0"
    rubric_version: str = "v1.0.0"
    evaluator_version: str = "v1.0.0"
    generated_at: str


class InterviewConsentItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    mic_consent: bool
    recording_consent: bool
    audio_retention_policy: AudioRetentionPolicyType
    transcript_retention_policy: TranscriptRetentionPolicyType
    consented_at: str
    revoked_at: Optional[str] = None


class InterviewModelCallItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    task_name: str
    idempotency_key: str
    model_id: str
    prompt_version: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: int = 0
    status: str = "success"
    repair_attempted: bool = False
    error_code: Optional[str] = None
    created_at: str


class QuestionCatalogItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    problem_id: str
    owned_prompt: str
    title: str
    topic: str
    subtopics: List[str] = Field(default_factory=list)
    difficulty: str
    expected_time_minutes: int = 20
    constraints: List[str] = Field(default_factory=list)
    examples: List[Dict[str, Any]] = Field(default_factory=list)
    solution_outline: str = ""
    complexity_targets: Dict[str, str] = Field(default_factory=dict)
    edge_cases: List[str] = Field(default_factory=list)
    hidden_tests: List[Dict[str, Any]] = Field(default_factory=list)
    starter_code: Dict[str, str] = Field(default_factory=dict)
    embedding: Optional[List[float]] = None
    company_pattern_tags: List[str] = Field(default_factory=list)
    role_tags: List[str] = Field(default_factory=list)
    is_verified: bool = True
    created_at: Optional[str] = None


class QuestionSourceLinkItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    problem_id: str
    destination_name: str = "LeetCode"
    canonical_url: str
    difficulty: str
    attribution_label: str
    curator_approved: bool = True
    created_at: Optional[str] = None


# ── Output / Response Schemas ────────────────────────────────────────────────

class InterviewSessionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    username: str
    job_id: Optional[str] = None
    resume_version_id: Optional[str] = None
    application_id: Optional[str] = None
    interview_mode: str
    duration_minutes: int
    difficulty: str
    input_mode: str
    voice_enabled: bool = False
    programming_language: str = "python"
    persona: str = "neutral"
    language: str = "en"
    accessibility: Dict[str, Any] = Field(default_factory=dict)
    state: str
    prior_state: Optional[str] = None
    degraded_flags: List[str] = Field(default_factory=list)
    current_section: Optional[str] = None
    current_turn_index: int = 0
    token_budget_used: int = 0
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    created_at: str
    updated_at: str


class InterviewTurnResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    username: Optional[str] = None
    question_id: str
    turn_index: int
    section_name: str
    spoken_text: str
    displayed_text: str
    question_type: str
    time_limit_seconds: int = 300
    candidate_transcript: Optional[str] = None
    transcript_confidence: float = 1.0
    transcription_flagged_by_user: bool = False
    candidate_code: Optional[str] = None
    candidate_diagram_text: Optional[str] = None
    clarification_requests: List[str] = Field(default_factory=list)
    hints_given: List[str] = Field(default_factory=list)
    follow_up_questions: List[str] = Field(default_factory=list)
    evaluation_status: str = "pending"
    source_references: List[Dict[str, Any]] = Field(default_factory=list)
    started_at: str
    submitted_at: Optional[str] = None


class CodeRunResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    turn_id: Optional[str] = None
    username: Optional[str] = None
    problem_id: str
    language: str
    source_code: str
    is_submission: bool
    compile_ok: bool
    compile_output: str = ""
    visible_passed: int = 0
    visible_total: int = 0
    hidden_passed: int = 0
    hidden_total: int = 0
    runtime_ms: int = 0
    memory_kb: int = 0
    stated_time_complexity: Optional[str] = None
    stated_space_complexity: Optional[str] = None
    approach_explanation: Optional[str] = None
    error_summary: Optional[str] = None
    sandbox_backend: str = "auto"
    created_at: str


class InterviewEvaluationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    turn_id: str
    question_id: str
    username: Optional[str] = None
    rubric_scores: List[RubricScoreItem] = Field(default_factory=list)
    weighted_score: float = 0.0
    strengths: List[str] = Field(default_factory=list)
    gaps: List[str] = Field(default_factory=list)
    contradictions: List[str] = Field(default_factory=list)
    recommended_follow_up: Optional[str] = None
    evaluation_confidence: str = "high"
    second_pass_triggered: bool = False
    second_pass_reason: Optional[str] = None
    not_scorable_dimensions: List[str] = Field(default_factory=list)
    prompt_version: str = "v1.0.0"
    rubric_version: str = "v1.0.0"
    evaluator_version: str = "v1.0.0"
    model_id: str = ""
    created_at: str


class InterviewReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    session_id: str
    username: Optional[str] = None
    readiness_band: ReadinessBandType
    overall_score: Optional[float] = None
    section_scores: Dict[str, float] = Field(default_factory=dict)
    strongest_evidence: List[str] = Field(default_factory=list)
    biggest_gaps: List[str] = Field(default_factory=list)
    question_feedback: List[Dict[str, Any]] = Field(default_factory=list)
    seven_day_plan: List[Dict[str, Any]] = Field(default_factory=list)
    resume_profile_suggestions: List[Dict[str, Any]] = Field(default_factory=list)
    leetcode_practice_links: List[Dict[str, Any]] = Field(default_factory=list)
    source_summary: List[Dict[str, Any]] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    report_version: str = "v1.0.0"
    prompt_version: str = "v1.0.0"
    rubric_version: str = "v1.0.0"
    evaluator_version: str = "v1.0.0"
    generated_at: str


class InterviewHistoryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    username: Optional[str] = None
    job_id: Optional[str] = None
    job_title: Optional[str] = None
    company_name: Optional[str] = None
    resume_version_id: Optional[str] = None
    application_id: Optional[str] = None
    interview_mode: str
    duration_minutes: int
    difficulty: str
    input_mode: Optional[str] = None
    voice_enabled: Optional[bool] = None
    state: str
    current_section: Optional[str] = None
    current_turn_index: Optional[int] = None
    readiness_band: Optional[str] = None
    overall_score: Optional[float] = None
    started_at: Optional[str] = None
    created_at: str
    ended_at: Optional[str] = None


__all__ = [
    "InterviewMode",
    "InterviewState",
    "ModelActionType",
    "CreateInterviewRequest",
    "ConsentUpdateRequest",
    "SubmitAnswerRequest",
    "CodeRunRequest",
    "ReplayTurnRequest",
    "TranscriptFlagRequest",
    "CompetencyItem",
    "SectionAllocation",
    "QuestionCard",
    "InterviewSection",
    "InterviewPlan",
    "TurnState",
    "ModelActionProposal",
    "SessionEvent",
    "InterviewSession",
    "SourceEvidenceItem",
    "AnswerSegmentItem",
    "RubricScoreItem",
    "InterviewEvaluationItem",
    "InterviewReportItem",
    "InterviewConsentItem",
    "InterviewModelCallItem",
    "QuestionCatalogItem",
    "QuestionSourceLinkItem",
    "InterviewSessionResponse",
    "InterviewTurnResponse",
    "CodeRunResponse",
    "InterviewEvaluationResponse",
    "InterviewReportResponse",
    "InterviewHistoryItem",
]
