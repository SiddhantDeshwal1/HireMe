"""
HireMe AI Interview Evaluation Engine (Phases 1-3)
=================================================
Implements the 0-4 anchored rubric scoring pipeline, question-specific rubrics
(Behavioral, Technical Knowledge, System Design, and fixed-weight DSA),
deterministic test overrides (capping code correctness when tests fail),
low transcription confidence masking ("not_scorable"), and second validation pass
triggers and reconciliation.
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, ConfigDict, Field

log = logging.getLogger(__name__)

# ── 0–4 Anchored Rubric Definitions ───────────────────────────────────────────

RUBRIC_ANCHORS: dict[int, str] = {
    0: "No usable evidence or fundamentally incorrect",
    1: "Major errors; substantial prompting required",
    2: "Partially correct; material gaps",
    3: "Correct at expected level with minor gaps",
    4: "Strong, precise, independent and well reasoned",
}

READINESS_BANDS: list[tuple[float, float, str]] = [
    (0.0, 1.499, "Needs foundations"),
    (1.5, 2.499, "Developing"),
    (2.5, 3.399, "Interview-capable"),
    (3.4, 4.0, "Strong for expected level"),
]

def get_readiness_band(score: float) -> str:
    """Map a 0-4 score to its strict coaching readiness band."""
    clamped = max(0.0, min(4.0, score))
    for min_val, max_val, band in READINESS_BANDS:
        if min_val <= clamped <= max_val or (clamped >= 3.4 and band == "Strong for expected level"):
            return band
    return "Needs foundations" if clamped < 1.5 else "Strong for expected level"


# ── Question Specific Rubric Dimensions & Weights ─────────────────────────────

# DSA weights are strictly fixed as specified:
# Requirement clarification (5%), Approach and reasoning (20%),
# Algorithmic correctness (30%), Code correctness (20%),
# Complexity analysis (10%), Edge cases & testing (10%), Communication (5%).
DSA_FIXED_WEIGHTS: dict[str, float] = {
    "requirement_clarification": 0.05,
    "approach_and_reasoning": 0.20,
    "algorithmic_correctness": 0.30,
    "code_correctness": 0.20,
    "complexity_analysis": 0.10,
    "edge_cases_and_testing": 0.10,
    "communication": 0.05,
}

BEHAVIORAL_DIMENSIONS: list[tuple[str, str, float]] = [
    ("situation_context", "Situation & context", 0.15),
    ("candidate_responsibility", "Candidate responsibility", 0.15),
    ("specific_actions", "Specific actions", 0.20),
    ("ownership", "Ownership", 0.15),
    ("measurable_result", "Measurable result", 0.15),
    ("reflection", "Reflection", 0.10),
    ("relevance_to_competency", "Relevance to competency", 0.10),
]

TECHNICAL_KNOWLEDGE_DIMENSIONS: list[tuple[str, str, float]] = [
    ("conceptual_accuracy", "Conceptual accuracy", 0.25),
    ("mechanistic_depth", "Mechanistic depth", 0.20),
    ("practical_example", "Practical example", 0.15),
    ("failure_modes", "Failure modes", 0.15),
    ("trade_offs", "Trade-offs", 0.15),
    ("terminology", "Terminology", 0.10),
]

SYSTEM_DESIGN_DIMENSIONS: list[tuple[str, str, float]] = [
    ("requirement_clarification", "Requirement clarification", 0.10),
    ("capacity_assumptions", "Capacity assumptions", 0.08),
    ("api_and_data_model", "API & data model", 0.12),
    ("component_design", "Component design", 0.15),
    ("scalability", "Scalability", 0.12),
    ("reliability", "Reliability", 0.10),
    ("consistency", "Consistency", 0.08),
    ("security_privacy", "Security/privacy", 0.07),
    ("observability", "Observability", 0.06),
    ("cost", "Cost", 0.04),
    ("trade_offs", "Trade-offs", 0.08),
]

# Transcription confidence threshold
TRANSCRIPTION_CONFIDENCE_THRESHOLD = 0.55


# ── Pydantic Data Models ──────────────────────────────────────────────────────

class DimensionScore(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dimension: str
    dimension_name: str
    score: Optional[float] = None  # None if not_scorable
    status: Literal["scored", "not_scorable"] = "scored"
    weight: float
    rubric_anchor: Optional[int] = None
    rubric_anchor_desc: Optional[str] = None
    feedback: str = ""
    evidence_quotes: List[str] = Field(default_factory=list)


class DeterministicCodeResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tests_passed: int = 0
    tests_total: int = 0
    hidden_tests_passed: int = 0
    hidden_tests_total: int = 0
    all_passed: bool = False
    syntax_valid: bool = True
    runtime_error: Optional[str] = None
    timeout: bool = False
    candidate_time_complexity: Optional[str] = None
    expected_time_complexity: Optional[str] = None
    candidate_space_complexity: Optional[str] = None
    expected_space_complexity: Optional[str] = None
    test_stdout: Optional[str] = None


class QuestionEvaluationResult(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question_id: str
    question_text: str
    category: Literal["behavioral", "technical_knowledge", "system_design", "dsa"]
    dimension_scores: Dict[str, DimensionScore]
    weighted_score: float = Field(..., ge=0.0, le=4.0)
    confidence_score: float = Field(default=0.85, ge=0.0, le=1.0)
    confidence_level: Literal["High", "Medium", "Low"] = "High"
    readiness_band: str
    deterministic_override_applied: bool = False
    override_reasons: List[str] = Field(default_factory=list)
    transcript_issue_flag: bool = False
    unscored_dimensions: List[str] = Field(default_factory=list)
    validation_pass_executed: bool = False
    validation_reasons: List[str] = Field(default_factory=list)
    validation_notes: Optional[str] = None
    strongest_evidence: List[str] = Field(default_factory=list)
    biggest_gaps: List[str] = Field(default_factory=list)
    better_answer_structure: str = ""
    hints_requested: int = 0
    hints_offered: int = 0
    follow_up_performance: Optional[str] = None
    code_result: Optional[DeterministicCodeResult] = None


class FullInterviewEvaluation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    session_id: str
    overall_score: float = Field(..., ge=0.0, le=4.0)
    overall_readiness_band: str
    overall_confidence: Literal["High", "Medium", "Low"]
    section_scores: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    question_evaluations: List[QuestionEvaluationResult] = Field(default_factory=list)
    summary_strengths: List[str] = Field(default_factory=list)
    summary_gaps: List[str] = Field(default_factory=list)
    total_hints_used: int = 0
    transcript_issues_count: int = 0
    validation_passes_count: int = 0
    deterministic_overrides_count: int = 0


# ── Evaluator Pipeline ────────────────────────────────────────────────────────

class InterviewEvaluator:
    """
    Core Evaluation Pipeline implementing 0-4 anchored rubrics, deterministic overrides,
    transcription confidence masking, and second validation passes.
    """

    def __init__(
        self,
        nvidia_api_key: Optional[str] = None,
        nvidia_base_url: str = "https://integrate.api.nvidia.com/v1",
        model: str = "nvidia/nemotron-3-ultra-550b-a55b",
    ):
        self.api_key = nvidia_api_key or os.getenv("NVIDIA_API_KEY")
        self.base_url = nvidia_base_url
        self.model = "nvidia/nemotron-3-ultra-550b-a55b"

    # ── Dimension Setup ───────────────────────────────────────────────────────

    def get_dimensions_for_category(
        self, category: str
    ) -> List[Tuple[str, str, float]]:
        cat = category.lower().strip()
        if cat in ("dsa", "coding_or_case", "coding"):
            return [
                (key, key.replace("_", " ").title(), weight)
                for key, weight in DSA_FIXED_WEIGHTS.items()
            ]
        elif cat in ("behavioral", "hr_screening"):
            return BEHAVIORAL_DIMENSIONS
        elif cat in ("system_design", "architecture"):
            return SYSTEM_DESIGN_DIMENSIONS
        elif cat in ("technical_knowledge", "role_technical", "technical"):
            return TECHNICAL_KNOWLEDGE_DIMENSIONS
        else:
            # Default to technical knowledge dimensions
            return TECHNICAL_KNOWLEDGE_DIMENSIONS

    # ── Deterministic Overrides Logic ─────────────────────────────────────────

    def apply_deterministic_overrides(
        self,
        dimension_scores: Dict[str, DimensionScore],
        code_result: Optional[DeterministicCodeResult],
    ) -> Tuple[Dict[str, DimensionScore], bool, List[str]]:
        """
        LLM must NEVER override failed deterministic code tests.
        If hidden tests or unit tests fail, code correctness and algorithmic
        correctness are capped automatically.
        """
        if not code_result:
            return dimension_scores, False, []

        applied = False
        reasons: List[str] = []

        code_dim = dimension_scores.get("code_correctness")
        algo_dim = dimension_scores.get("algorithmic_correctness")

        # Case 1: Syntax error or execution failure
        if not code_result.syntax_valid or code_result.runtime_error or code_result.timeout:
            err_detail = code_result.runtime_error or (
                "Timeout exceeded" if code_result.timeout else "Syntax / compilation error"
            )
            if code_dim and code_dim.score is not None and code_dim.score > 1.0:
                applied = True
                reasons.append(
                    f"Code execution failed ({err_detail}). Deterministic override capped code correctness from {code_dim.score:.1f} to 1.0"
                )
                code_dim.score = 1.0
                code_dim.rubric_anchor = 1
                code_dim.rubric_anchor_desc = RUBRIC_ANCHORS[1]

            if algo_dim and algo_dim.score is not None and algo_dim.score > 2.0:
                applied = True
                reasons.append(
                    f"Code failed to execute; deterministic override capped algorithmic correctness from {algo_dim.score:.1f} to 2.0"
                )
                algo_dim.score = 2.0
                algo_dim.rubric_anchor = 2
                algo_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

        # Case 2: Hidden test failures
        if code_result.hidden_tests_total > 0 and code_result.hidden_tests_passed < code_result.hidden_tests_total:
            if code_result.hidden_tests_passed == 0:
                # 0 hidden tests passed: cap at 1.0
                if code_dim and code_dim.score is not None and code_dim.score > 1.0:
                    applied = True
                    reasons.append(
                        f"0/{code_result.hidden_tests_total} hidden tests passed. Code correctness capped from {code_dim.score:.1f} to 1.0"
                    )
                    code_dim.score = 1.0
                    code_dim.rubric_anchor = 1
                    code_dim.rubric_anchor_desc = RUBRIC_ANCHORS[1]

                if algo_dim and algo_dim.score is not None and algo_dim.score > 1.0:
                    applied = True
                    reasons.append(
                        f"0/{code_result.hidden_tests_total} hidden tests passed. Algorithmic correctness capped from {algo_dim.score:.1f} to 1.0"
                    )
                    algo_dim.score = 1.0
                    algo_dim.rubric_anchor = 1
                    algo_dim.rubric_anchor_desc = RUBRIC_ANCHORS[1]
            else:
                # Partial hidden test failure: cap at 2.0
                if code_dim and code_dim.score is not None and code_dim.score > 2.0:
                    applied = True
                    reasons.append(
                        f"Failed {code_result.hidden_tests_total - code_result.hidden_tests_passed}/{code_result.hidden_tests_total} hidden tests. Code correctness capped from {code_dim.score:.1f} to 2.0"
                    )
                    code_dim.score = 2.0
                    code_dim.rubric_anchor = 2
                    code_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

                if algo_dim and algo_dim.score is not None and algo_dim.score > 2.0:
                    applied = True
                    reasons.append(
                        f"Failed {code_result.hidden_tests_total - code_result.hidden_tests_passed}/{code_result.hidden_tests_total} hidden tests. Algorithmic correctness capped from {algo_dim.score:.1f} to 2.0"
                    )
                    algo_dim.score = 2.0
                    algo_dim.rubric_anchor = 2
                    algo_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

        # Case 3: Public unit test failures
        if code_result.tests_total > 0 and code_result.tests_passed < code_result.tests_total:
            if code_result.tests_passed == 0:
                if code_dim and code_dim.score is not None and code_dim.score > 0.0:
                    applied = True
                    reasons.append(
                        f"Failed 0/{code_result.tests_total} public test cases. Code correctness capped at 0.0"
                    )
                    code_dim.score = 0.0
                    code_dim.rubric_anchor = 0
                    code_dim.rubric_anchor_desc = RUBRIC_ANCHORS[0]
            else:
                if code_dim and code_dim.score is not None and code_dim.score > 2.0:
                    applied = True
                    reasons.append(
                        f"Public test pass rate ({code_result.tests_passed}/{code_result.tests_total}) < 100%. Code correctness capped from {code_dim.score:.1f} to 2.0"
                    )
                    code_dim.score = 2.0
                    code_dim.rubric_anchor = 2
                    code_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

        return dimension_scores, applied, reasons

    # ── Low Transcription Confidence Handling ─────────────────────────────────

    def apply_transcription_masking(
        self,
        dimension_scores: Dict[str, DimensionScore],
        transcript_confidence: Optional[float],
        user_flagged_transcript: bool = False,
        category: str = "dsa",
    ) -> Tuple[Dict[str, DimensionScore], bool, List[str]]:
        """
        If candidate's transcript confidence was low (<0.55) or flagged by user,
        mark affected verbal dimensions as "not_scorable" rather than penalizing candidate.
        """
        is_low = (
            transcript_confidence is not None
            and transcript_confidence < TRANSCRIPTION_CONFIDENCE_THRESHOLD
        )
        if not (is_low or user_flagged_transcript):
            return dimension_scores, False, []

        unscored: List[str] = []
        cat = category.lower().strip()

        # Determine which dimensions depend predominantly on verbal transcription
        verbal_dims: List[str] = []
        if cat in ("dsa", "coding_or_case"):
            # In DSA, candidate writes code, but communication / clarifying are verbal
            verbal_dims = ["communication", "requirement_clarification"]
        elif cat in ("behavioral", "hr_screening"):
            # If transcript is flagged or < 0.55, verbal delivery / specific actions may be unintelligible
            # Mark communication / reflection or affected dimensions as not_scorable
            verbal_dims = ["reflection", "relevance_to_competency"]
            if is_low and transcript_confidence is not None and transcript_confidence < 0.40:
                verbal_dims.extend(["situation_context", "specific_actions"])
        elif cat in ("system_design", "architecture"):
            verbal_dims = ["requirement_clarification", "observability", "cost"]
        else:
            verbal_dims = ["terminology", "practical_example"]

        for dim_key in verbal_dims:
            if dim_key in dimension_scores:
                dim = dimension_scores[dim_key]
                dim.status = "not_scorable"
                dim.score = None
                dim.rubric_anchor = None
                dim.rubric_anchor_desc = None
                dim.feedback = (
                    "Marked 'not_scorable' due to low audio/transcription confidence "
                    f"({transcript_confidence:.2f} < 0.55)"
                    if transcript_confidence is not None
                    else "Marked 'not_scorable' due to candidate audio flag"
                )
                unscored.append(dim_key)

        return dimension_scores, True, unscored

    # ── Weighted Score Calculation with Renormalization ───────────────────────

    def compute_weighted_score(
        self, dimension_scores: Dict[str, DimensionScore]
    ) -> Tuple[float, float]:
        """
        Computes weighted score over scorable dimensions.
        When verbal dimensions are marked 'not_scorable', remaining dimensions
        are dynamically renormalized so the candidate is not penalized with a 0.
        Returns (weighted_score, total_scorable_weight).
        """
        scorable_dims = [
            dim for dim in dimension_scores.values()
            if dim.status == "scored" and dim.score is not None
        ]

        if not scorable_dims:
            return 0.0, 0.0

        total_weight = sum(dim.weight for dim in scorable_dims)
        if total_weight <= 0.0:
            return 0.0, 0.0

        weighted_sum = sum((dim.score or 0.0) * dim.weight for dim in scorable_dims)
        normalized_score = weighted_sum / total_weight
        return round(normalized_score, 2), round(total_weight, 2)

    # ── Second Validation Pass Triggers ───────────────────────────────────────

    def check_second_validation_triggers(
        self,
        weighted_score: float,
        confidence_score: float,
        dimension_scores: Dict[str, DimensionScore],
        code_result: Optional[DeterministicCodeResult],
        category: str,
    ) -> Tuple[bool, List[str]]:
        """
        Triggers:
        1. Weighted score is < 1.0 or > 3.7
        2. Evaluation confidence is low (< 0.65)
        3. Model judgment conflicts with code runner results
        4. Two rubric dimensions contradict each other
        """
        triggers: List[str] = []

        # Trigger 1: Extreme boundary scores
        if weighted_score < 1.0:
            triggers.append(f"Score extreme low ({weighted_score:.2f} < 1.0)")
        elif weighted_score > 3.7:
            triggers.append(f"Score extreme high ({weighted_score:.2f} > 3.7)")

        # Trigger 2: Low confidence
        if confidence_score < 0.65:
            triggers.append(f"Evaluation confidence low ({confidence_score:.2f} < 0.65)")

        # Trigger 3: Conflict with code runner results
        if code_result:
            code_dim = dimension_scores.get("code_correctness")
            algo_dim = dimension_scores.get("algorithmic_correctness")

            if (not code_result.all_passed) or (
                code_result.hidden_tests_total > 0
                and code_result.hidden_tests_passed < code_result.hidden_tests_total
            ):
                if code_dim and code_dim.score is not None and code_dim.score >= 3.0:
                    triggers.append(
                        f"Code test conflict: runner failed tests but code_correctness was {code_dim.score:.1f}"
                    )
                if algo_dim and algo_dim.score is not None and algo_dim.score >= 3.5:
                    triggers.append(
                        f"Algorithm test conflict: runner failed tests but algorithmic_correctness was {algo_dim.score:.1f}"
                    )

            if code_result.all_passed and code_result.tests_total > 0:
                if code_dim and code_dim.score is not None and code_dim.score <= 1.0:
                    triggers.append(
                        f"Code test conflict: runner passed all {code_result.tests_total} tests but code_correctness was {code_dim.score:.1f}"
                    )

        # Trigger 4: Two rubric dimensions contradict
        cat = category.lower().strip()
        if cat in ("dsa", "coding_or_case"):
            approach = dimension_scores.get("approach_and_reasoning")
            algo = dimension_scores.get("algorithmic_correctness")
            if (
                approach
                and algo
                and approach.score is not None
                and algo.score is not None
            ):
                if approach.score >= 3.5 and algo.score <= 1.0 and not (code_result and not code_result.all_passed):
                    triggers.append(
                        f"Contradiction: Approach ({approach.score:.1f}) strong but Algorithmic correctness ({algo.score:.1f}) low without code failure"
                    )
                elif algo.score >= 3.5 and approach.score <= 1.0:
                    triggers.append(
                        f"Contradiction: Algorithmic correctness ({algo.score:.1f}) strong but Approach ({approach.score:.1f}) low"
                    )

        elif cat in ("behavioral", "hr_screening"):
            result_dim = dimension_scores.get("measurable_result")
            action_dim = dimension_scores.get("specific_actions")
            resp_dim = dimension_scores.get("candidate_responsibility")

            if result_dim and action_dim and result_dim.score is not None and action_dim.score is not None:
                if result_dim.score >= 3.5 and action_dim.score <= 1.0:
                    triggers.append(
                        f"Contradiction: Measurable result ({result_dim.score:.1f}) high but Specific actions ({action_dim.score:.1f}) low"
                    )
            if action_dim and resp_dim and action_dim.score is not None and resp_dim.score is not None:
                if action_dim.score >= 3.5 and resp_dim.score == 0.0:
                    triggers.append(
                        f"Contradiction: Specific actions ({action_dim.score:.1f}) high but Candidate responsibility is 0.0"
                    )

        elif cat in ("technical_knowledge", "role_technical"):
            acc_dim = dimension_scores.get("conceptual_accuracy")
            depth_dim = dimension_scores.get("mechanistic_depth")
            if acc_dim and depth_dim and acc_dim.score is not None and depth_dim.score is not None:
                if depth_dim.score >= 3.5 and acc_dim.score <= 1.0:
                    triggers.append(
                        f"Contradiction: Mechanistic depth ({depth_dim.score:.1f}) high but Conceptual accuracy ({acc_dim.score:.1f}) low"
                    )

        elif cat in ("system_design", "architecture"):
            comp_dim = dimension_scores.get("component_design")
            scale_dim = dimension_scores.get("scalability")
            req_dim = dimension_scores.get("requirement_clarification")

            if comp_dim and scale_dim and comp_dim.score is not None and scale_dim.score is not None:
                if scale_dim.score >= 3.5 and comp_dim.score <= 1.0:
                    triggers.append(
                        f"Contradiction: Scalability ({scale_dim.score:.1f}) high but Component design ({comp_dim.score:.1f}) low"
                    )
            if scale_dim and req_dim and scale_dim.score is not None and req_dim.score is not None:
                if scale_dim.score >= 3.5 and req_dim.score == 0.0:
                    triggers.append(
                        f"Contradiction: Scalability ({scale_dim.score:.1f}) high but Requirements not clarified"
                    )

        # General divergence trigger: any pair of closely coupled dimensions with >= 3.0 point spread
        scored_scores = [d.score for d in dimension_scores.values() if d.status == "scored" and d.score is not None]
        if scored_scores and (max(scored_scores) - min(scored_scores) >= 3.5):
            # Check if reason exists
            if not triggers:
                triggers.append(f"High dimension variance across rubric (spread >= 3.5 points)")

        return (len(triggers) > 0), triggers

    # ── Execute Second Validation Pass ────────────────────────────────────────

    def execute_second_validation_pass(
        self,
        dimension_scores: Dict[str, DimensionScore],
        triggers: List[str],
        code_result: Optional[DeterministicCodeResult],
        category: str,
    ) -> Tuple[Dict[str, DimensionScore], str]:
        """
        Second validation pass reconciles contradictions, double-checks evidence against
        rubric anchors, and resolves boundary conflicts.
        """
        notes: List[str] = [
            f"Validation audit triggered by {len(triggers)} condition(s): " + "; ".join(triggers)
        ]

        # Resolution 1: Enforce deterministic code caps if conflict occurred
        if code_result and (not code_result.all_passed or (code_result.hidden_tests_total > 0 and code_result.hidden_tests_passed < code_result.hidden_tests_total)):
            code_dim = dimension_scores.get("code_correctness")
            algo_dim = dimension_scores.get("algorithmic_correctness")
            if code_dim and code_dim.score is not None and code_dim.score > 2.0:
                notes.append(f"Audit reconciled code_correctness from {code_dim.score} to 2.0 due to test failure.")
                code_dim.score = 2.0
                code_dim.rubric_anchor = 2
                code_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]
            if algo_dim and algo_dim.score is not None and algo_dim.score > 2.0:
                notes.append(f"Audit reconciled algorithmic_correctness from {algo_dim.score} to 2.0 due to hidden test failure.")
                algo_dim.score = 2.0
                algo_dim.rubric_anchor = 2
                algo_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

        # Resolution 2: Behavioral contradiction resolution
        if category in ("behavioral", "hr_screening"):
            result_dim = dimension_scores.get("measurable_result")
            action_dim = dimension_scores.get("specific_actions")
            resp_dim = dimension_scores.get("candidate_responsibility")

            if result_dim and action_dim and result_dim.score is not None and action_dim.score is not None:
                if result_dim.score >= 3.5 and action_dim.score <= 1.0:
                    notes.append("Audit adjusted measurable_result: high outcome claimed without specific actions documented.")
                    result_dim.score = 2.0
                    result_dim.rubric_anchor = 2
                    result_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

            if action_dim and resp_dim and action_dim.score is not None and resp_dim.score is not None:
                if action_dim.score >= 3.5 and resp_dim.score == 0.0:
                    notes.append("Audit credited partial candidate responsibility based on explicit action verbs.")
                    resp_dim.score = 2.0
                    resp_dim.rubric_anchor = 2
                    resp_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

        # Resolution 3: System Design contradiction resolution
        if category in ("system_design", "architecture"):
            comp_dim = dimension_scores.get("component_design")
            scale_dim = dimension_scores.get("scalability")
            if comp_dim and scale_dim and comp_dim.score is not None and scale_dim.score is not None:
                if scale_dim.score >= 3.5 and comp_dim.score <= 1.0:
                    notes.append("Audit adjusted scalability: advanced scaling mechanisms require sound base component design.")
                    scale_dim.score = 2.0
                    scale_dim.rubric_anchor = 2
                    scale_dim.rubric_anchor_desc = RUBRIC_ANCHORS[2]

        # Resolution 4: Boundary audit verification
        for dim in dimension_scores.values():
            if dim.status == "scored" and dim.score is not None:
                # Clamp within [0.0, 4.0] and anchor
                clamped = max(0.0, min(4.0, dim.score))
                dim.score = round(clamped, 1)
                anchor_int = int(round(clamped))
                dim.rubric_anchor = anchor_int
                dim.rubric_anchor_desc = RUBRIC_ANCHORS[anchor_int]

        notes.append("Validation audit completed: dimensions verified against 0-4 anchored criteria.")
        return dimension_scores, " | ".join(notes)

    # ── Heuristic Fallback / Deterministic Scorer ──────────────────────────────

    def score_heuristically(
        self,
        question_text: str,
        candidate_response: str,
        category: str,
        code_result: Optional[DeterministicCodeResult] = None,
        hints_requested: int = 0,
        expected_key_points: Optional[List[str]] = None,
    ) -> Dict[str, DimensionScore]:
        """
        Deterministic, robust heuristic scoring fallback that maps candidate responses
        to the 0-4 anchored rubrics with evidence quote extraction.
        Used both offline, in unit tests, and as baseline for LLM verification.
        """
        resp = candidate_response.strip()
        dims_spec = self.get_dimensions_for_category(category)
        dimension_scores: Dict[str, DimensionScore] = {}

        if not resp or len(resp) < 10:
            # 0: No usable evidence or fundamentally incorrect
            for key, name, weight in dims_spec:
                dimension_scores[key] = DimensionScore(
                    dimension=key,
                    dimension_name=name,
                    score=0.0,
                    status="scored",
                    weight=weight,
                    rubric_anchor=0,
                    rubric_anchor_desc=RUBRIC_ANCHORS[0],
                    feedback="No usable evidence provided in response.",
                    evidence_quotes=[],
                )
            return dimension_scores

        word_count = len(resp.split())
        cat = category.lower().strip()

        # Extract sentences for evidence quotes
        sentences = [s.strip() for s in re.split(r"[.!?\n]+", resp) if len(s.strip()) > 15]

        # Check matched expected points
        matched_points = 0
        if expected_key_points:
            resp_lower = resp.lower()
            for kp in expected_key_points:
                if any(word in resp_lower for word in kp.lower().split() if len(word) > 3):
                    matched_points += 1

        for key, name, weight in dims_spec:
            base_score = 2.0
            evidence: List[str] = []
            feedback = ""

            if cat in ("dsa", "coding_or_case"):
                if key == "requirement_clarification":
                    if any(w in resp.lower() for w in ["clarify", "input size", "constraints", "null", "empty", "range", "duplicates"]):
                        base_score = 4.0 if word_count > 60 else 3.0
                        feedback = "Clearly identified input boundaries and constraints."
                    else:
                        base_score = 1.0
                        feedback = "Jumped straight to coding without verifying edge constraints."

                elif key == "approach_and_reasoning":
                    if any(w in resp.lower() for w in ["first thought", "brute force", "optimize", "hash map", "two pointers", "sliding window", "tradeoff", "binary search"]):
                        base_score = 4.0 if word_count > 80 else 3.0
                        feedback = "Thoughtfully walked through problem approach and trade-offs."
                    else:
                        base_score = 2.0
                        feedback = "Basic approach outlined but lacked comparative analysis."

                elif key == "algorithmic_correctness":
                    if code_result and code_result.all_passed:
                        base_score = 4.0
                        feedback = "Algorithm passed all test suites and handles target logic."
                    elif code_result and code_result.tests_passed > 0:
                        base_score = 2.0
                        feedback = "Partially correct algorithm with edge case failures."
                    elif code_result and not code_result.syntax_valid:
                        base_score = 1.0
                        feedback = "Algorithm could not execute due to syntax/runtime errors."
                    else:
                        base_score = 3.0 if word_count > 100 else 2.0
                        feedback = "Algorithmic logic looks sound at expected level."

                elif key == "code_correctness":
                    if code_result:
                        if code_result.all_passed:
                            base_score = 4.0
                            feedback = "Clean, passing code with zero test failures."
                        elif code_result.tests_passed > 0:
                            pass_pct = code_result.tests_passed / max(1, code_result.tests_total)
                            base_score = 2.0 if pass_pct > 0.5 else 1.0
                            feedback = f"Code failed some unit/hidden test suites ({code_result.tests_passed}/{code_result.tests_total})."
                        else:
                            base_score = 0.0
                            feedback = "Code failed all executed unit tests."
                    else:
                        base_score = 3.0 if word_count > 50 else 2.0
                        feedback = "Code structure follows standard conventions."

                elif key == "complexity_analysis":
                    has_time = any(w in resp.lower() for w in ["o(n", "o(1", "o(log", "o(k", "time complexity"])
                    has_space = any(w in resp.lower() for w in ["space complexity", "auxiliary space", "o(1) space", "o(n) space"])
                    if has_time and has_space:
                        base_score = 4.0
                        feedback = "Stated both time and space complexity with clear justification."
                    elif has_time or has_space:
                        base_score = 2.0
                        feedback = "Addressed one complexity dimension but omitted the other."
                    else:
                        base_score = 1.0
                        feedback = "Did not provide rigorous asymptotic Big-O complexity analysis."

                elif key == "edge_cases_and_testing":
                    if any(w in resp.lower() for w in ["edge case", "empty array", "negative", "overflow", "single element", "test case"]):
                        base_score = 4.0 if word_count > 60 else 3.0
                        feedback = "Identified critical boundary edge cases."
                    else:
                        base_score = 1.0
                        feedback = "Testing plan omitted boundary edge cases."

                elif key == "communication":
                    if hints_requested > 2:
                        base_score = 1.0
                        feedback = "Required heavy interviewer guidance and multiple hints."
                    elif hints_requested == 1:
                        base_score = 3.0
                        feedback = "Communicated thoughts well; accepted minor hint constructively."
                    elif word_count > 70:
                        base_score = 4.0
                        feedback = "Proactive, clear, structured communication throughout."
                    else:
                        base_score = 2.0
                        feedback = "Communicated answers with minimal explanation."

            elif cat in ("behavioral", "hr_screening"):
                if key == "situation_context":
                    if any(w in resp.lower() for w in ["at my previous", "in my last role", "when i was", "company", "project", "quarter"]):
                        base_score = 4.0 if word_count > 80 else 3.0
                        feedback = "Clear, concise situational context with scope."
                    else:
                        base_score = 2.0
                        feedback = "Context was vague or lacked background setting."

                elif key == "candidate_responsibility":
                    if any(w in resp.lower() for w in ["my responsibility", "i was tasked", "my role was", "i owned", "responsible for"]):
                        base_score = 4.0
                        feedback = "Unambiguous definition of personal role vs team scope."
                    else:
                        base_score = 2.0
                        feedback = "Role boundaries between candidate and team were ambiguous."

                elif key == "specific_actions":
                    # Check for strong first-person action verbs
                    action_verbs = ["implemented", "built", "designed", "resolved", "led", "debugged", "refactored", "migrated", "negotiated"]
                    matches = sum(1 for v in action_verbs if v in resp.lower())
                    if matches >= 3:
                        base_score = 4.0
                        feedback = "Deep dive into concrete technical and organizational actions taken."
                    elif matches >= 1:
                        base_score = 3.0
                        feedback = "Identified specific actions with moderate detail."
                    else:
                        base_score = 1.0
                        feedback = "Relied on passive statements rather than concrete actions."

                elif key == "ownership":
                    if any(w in resp.lower() for w in ["took ownership", "drove the", "stepped in", "end-to-end", "accountable", "unblocked"]):
                        base_score = 4.0
                        feedback = "Exemplary personal initiative and accountability."
                    else:
                        base_score = 2.0
                        feedback = "Demonstrated standard participation without strong ownership."

                elif key == "measurable_result":
                    # Look for numbers, percentages, metrics
                    has_metrics = bool(re.search(r"\b(\d+[%kKmM]?|\$\d+|\d+x|reduced|increased by \d+)\b", resp))
                    if has_metrics:
                        base_score = 4.0
                        feedback = "Quantified business and technical impact with metrics."
                    else:
                        base_score = 1.0
                        feedback = "Outcome was qualitative; lacked measurable metrics."

                elif key == "reflection":
                    if any(w in resp.lower() for w in ["looking back", "what i learned", "in hindsight", "next time", "takeaway", "key learning"]):
                        base_score = 4.0
                        feedback = "Mature, introspective reflection on lessons learned."
                    else:
                        base_score = 2.0
                        feedback = "Limited retrospective evaluation of the experience."

                elif key == "relevance_to_competency":
                    base_score = 3.0 if word_count > 60 else 2.0
                    feedback = "Directly aligned with core target competency."

            elif cat in ("system_design", "architecture"):
                if key == "requirement_clarification":
                    if any(w in resp.lower() for w in ["functional requirement", "non-functional", "read heavy", "write heavy", "rps", "clarify", "users"]):
                        base_score = 4.0
                        feedback = "Thorough clarification of functional and non-functional requirements."
                    else:
                        base_score = 1.0
                        feedback = "Lacked structured requirement scoping."

                elif key == "capacity_assumptions":
                    has_numbers = bool(re.search(r"\b(\d+\s*(m|million|billion|gb|tb|pb|qps|rps|users))\b", resp.lower()))
                    if has_numbers:
                        base_score = 4.0
                        feedback = "Sound back-of-the-envelope calculations for storage and throughput."
                    else:
                        base_score = 2.0
                        feedback = "Lacked explicit capacity and scale estimation."

                elif key == "api_and_data_model":
                    if any(w in resp.lower() for w in ["rest", "grpc", "endpoint", "schema", "table", "sql", "nosql", "primary key", "index"]):
                        base_score = 4.0
                        feedback = "Detailed interface endpoints and data schema specifications."
                    else:
                        base_score = 2.0
                        feedback = "High-level API sketch without clear payload or schema models."

                elif key == "component_design":
                    if any(w in resp.lower() for w in ["load balancer", "api gateway", "service", "cache", "queue", "database", "worker"]):
                        base_score = 4.0
                        feedback = "Comprehensive end-to-end component decomposition."
                    else:
                        base_score = 2.0
                        feedback = "Coarse-grained architecture missing intermediate tiers."

                elif key == "scalability":
                    if any(w in resp.lower() for w in ["partitioning", "sharding", "horizontal scaling", "cdn", "replication", "read replica"]):
                        base_score = 4.0
                        feedback = "Well-reasoned horizontal scaling and caching tiers."
                    else:
                        base_score = 2.0
                        feedback = "Addressed basic scale without sharding or replication specifics."

                elif key == "reliability":
                    if any(w in resp.lower() for w in ["failover", "redundancy", "circuit breaker", "retry", "fallback", "disaster recovery"]):
                        base_score = 4.0
                        feedback = "Resilient fault tolerance and redundancy mechanisms."
                    else:
                        base_score = 2.0
                        feedback = "Did not fully explore single points of failure."

                elif key == "consistency":
                    if any(w in resp.lower() for w in ["eventual consistency", "strong consistency", "acid", "cap theorem", "consensus", "raft", "idempotency"]):
                        base_score = 4.0
                        feedback = "Explicitly analyzed consistency trade-offs."
                    else:
                        base_score = 2.0
                        feedback = "Did not deeply examine data synchronization consistency models."

                elif key == "security_privacy":
                    if any(w in resp.lower() for w in ["jwt", "tls", "oauth", "encryption", "rate limiting", "sanitize", "rbac"]):
                        base_score = 4.0
                        feedback = "Addressed authentication, encryption, and DDoS mitigation."
                    else:
                        base_score = 2.0
                        feedback = "Basic security considerations; omitted fine-grained authorization."

                elif key == "observability":
                    if any(w in resp.lower() for w in ["metrics", "logging", "tracing", "prometheus", "opentelemetry", "alerting", "slo"]):
                        base_score = 4.0
                        feedback = "Incorporated distributed tracing and telemetry."
                    else:
                        base_score = 1.0
                        feedback = "Omitted monitoring, alerting, and observability stack."

                elif key == "cost":
                    if any(w in resp.lower() for w in ["cost", "bandwidth", "storage tier", "serverless vs ec2", "instance pricing"]):
                        base_score = 4.0
                        feedback = "Evaluated operational cost and resource efficiency."
                    else:
                        base_score = 2.0
                        feedback = "Did not optimize infrastructure cost footprint."

                elif key == "trade_offs":
                    if any(w in resp.lower() for w in ["trade-off", "tradeoff", "versus", "pros and cons", "alternative", "latency vs consistency"]):
                        base_score = 4.0
                        feedback = "Thoroughly justified architectural trade-offs."
                    else:
                        base_score = 2.0
                        feedback = "Presented a single static design without discussing alternatives."

            else:  # Technical Knowledge
                if key == "conceptual_accuracy":
                    base_score = 4.0 if (word_count > 80 and matched_points > 0) else (3.0 if word_count > 40 else 2.0)
                    feedback = "Accurate conceptual grasp of fundamentals."

                elif key == "mechanistic_depth":
                    if any(w in resp.lower() for w in ["under the hood", "internally", "memory layout", "pointer", "bytecode", "kernel", "thread pool", "garbage collection"]):
                        base_score = 4.0
                        feedback = "Strong mechanistic understanding of internal execution."
                    else:
                        base_score = 2.0
                        feedback = "Explained superficial behavior without underlying mechanics."

                elif key == "practical_example":
                    if any(w in resp.lower() for w in ["for instance", "for example", "in production", "in practice", "when building"]):
                        base_score = 4.0
                        feedback = "Grounded concepts in concrete production examples."
                    else:
                        base_score = 2.0
                        feedback = "Lacked realistic practical code or system examples."

                elif key == "failure_modes":
                    if any(w in resp.lower() for w in ["failure mode", "pitfall", "memory leak", "deadlock", "race condition", "gotcha"]):
                        base_score = 4.0
                        feedback = "Proactively warned of common edge failure modes."
                    else:
                        base_score = 2.0
                        feedback = "Did not identify key operational failure modes."

                elif key == "trade_offs":
                    if any(w in resp.lower() for w in ["tradeoff", "trade-off", "overhead", "benchmark", "pros and cons", "instead of"]):
                        base_score = 4.0
                        feedback = "Analyzed performance and complexity trade-offs."
                    else:
                        base_score = 2.0
                        feedback = "Did not contrast with alternative patterns."

                elif key == "terminology":
                    base_score = 4.0 if word_count > 50 else 3.0
                    feedback = "Employed precise industry-standard terminology."

            # Find matching evidence quotes
            for s in sentences:
                s_lower = s.lower()
                key_words = key.split("_")
                if any(kw in s_lower for kw in key_words if len(kw) > 3):
                    evidence.append(s)
                    if len(evidence) >= 2:
                        break

            if not evidence and sentences:
                evidence.append(sentences[min(len(dimension_scores), len(sentences) - 1)])

            anchor_int = int(round(base_score))
            dimension_scores[key] = DimensionScore(
                dimension=key,
                dimension_name=name,
                score=base_score,
                status="scored",
                weight=weight,
                rubric_anchor=anchor_int,
                rubric_anchor_desc=RUBRIC_ANCHORS[anchor_int],
                feedback=feedback,
                evidence_quotes=evidence[:2],
            )

        return dimension_scores

    # ── Evaluate Single Question Turn ─────────────────────────────────────────

    def evaluate_question_answer(
        self,
        question_id: str,
        question_text: str,
        candidate_response: str,
        category: Literal["behavioral", "technical_knowledge", "system_design", "dsa"],
        transcript_confidence: Optional[float] = None,
        user_flagged_transcript: bool = False,
        code_result: Optional[DeterministicCodeResult] = None,
        hints_requested: int = 0,
        hints_offered: int = 0,
        expected_key_points: Optional[List[str]] = None,
        follow_up_performance: Optional[str] = None,
    ) -> QuestionEvaluationResult:
        """
        Complete question scoring pipeline:
        1. 0-4 anchored scoring baseline
        2. Transcription confidence masking ("not_scorable")
        3. Deterministic code overrides (strictly capping test failures)
        4. Second validation pass triggers & audit reconciliation
        5. Normalized weighted score calculation
        6. Better answer structure & gap synthesis
        """
        # Step 1: Initial anchored scoring
        dimension_scores = self.score_heuristically(
            question_text=question_text,
            candidate_response=candidate_response,
            category=category,
            code_result=code_result,
            hints_requested=hints_requested,
            expected_key_points=expected_key_points,
        )

        # Step 2: Audio / transcription confidence check
        dimension_scores, transcript_issue_flag, unscored_dims = self.apply_transcription_masking(
            dimension_scores=dimension_scores,
            transcript_confidence=transcript_confidence,
            user_flagged_transcript=user_flagged_transcript,
            category=category,
        )

        # Step 3: Deterministic code test overrides
        dimension_scores, override_applied, override_reasons = self.apply_deterministic_overrides(
            dimension_scores=dimension_scores,
            code_result=code_result,
        )

        # Compute initial score
        weighted_score, _ = self.compute_weighted_score(dimension_scores)

        # Base confidence estimate
        conf = 0.90
        if transcript_issue_flag:
            conf -= 0.15
        if hints_requested > 2:
            conf -= 0.10
        if len(candidate_response.split()) < 30:
            conf -= 0.15
        conf = max(0.40, min(1.0, round(conf, 2)))

        # Step 4: Second validation pass trigger check
        second_pass_triggered, trigger_reasons = self.check_second_validation_triggers(
            weighted_score=weighted_score,
            confidence_score=conf,
            dimension_scores=dimension_scores,
            code_result=code_result,
            category=category,
        )

        val_notes: Optional[str] = None
        if second_pass_triggered:
            dimension_scores, val_notes = self.execute_second_validation_pass(
                dimension_scores=dimension_scores,
                triggers=trigger_reasons,
                code_result=code_result,
                category=category,
            )
            # Recompute weighted score post-validation
            weighted_score, _ = self.compute_weighted_score(dimension_scores)
            # Validation boosts confidence because contradictions were resolved
            conf = min(0.95, round(conf + 0.10, 2))

        # Overall deterministic test ceiling: failed required tests must never earn "Interview-capable" (>= 2.5)
        if code_result is not None:
            has_exec_failure = (
                not code_result.syntax_valid
                or bool(code_result.runtime_error)
                or code_result.timeout
            )
            zero_public = code_result.tests_total > 0 and code_result.tests_passed == 0
            zero_hidden = code_result.hidden_tests_total > 0 and code_result.hidden_tests_passed == 0
            partial_failure = (
                not code_result.all_passed
                or (code_result.tests_total > 0 and code_result.tests_passed < code_result.tests_total)
                or (code_result.hidden_tests_total > 0 and code_result.hidden_tests_passed < code_result.hidden_tests_total)
            )
            if (has_exec_failure or zero_public or zero_hidden) and weighted_score >= 2.2:
                weighted_score = 2.2
                override_applied = True
                override_reasons.append(
                    "Overall weighted score capped at 2.2 (< Interview-capable) because required deterministic coding tests failed."
                )
            elif partial_failure and weighted_score >= 2.4:
                weighted_score = 2.4
                override_applied = True
                override_reasons.append(
                    "Overall weighted score capped at 2.4 (< Interview-capable) due to partial deterministic coding test failures."
                )

        # Assign confidence level
        conf_level: Literal["High", "Medium", "Low"] = (
            "High" if conf >= 0.80 else ("Medium" if conf >= 0.65 else "Low")
        )

        # Readiness band
        band = get_readiness_band(weighted_score)

        # Collect evidence & gaps
        strongest_evidence: List[str] = []
        biggest_gaps: List[str] = []

        for dim in dimension_scores.values():
            if dim.status == "scored" and dim.score is not None:
                if dim.score >= 3.0 and dim.evidence_quotes:
                    strongest_evidence.extend(dim.evidence_quotes)
                elif dim.score <= 1.5:
                    gap_msg = f"{dim.dimension_name}: {dim.feedback or 'Needs greater depth and precision.'}"
                    biggest_gaps.append(gap_msg)

        # Deduplicate evidence
        seen_ev = set()
        dedup_evidence = []
        for ev in strongest_evidence:
            if ev not in seen_ev:
                seen_ev.add(ev)
                dedup_evidence.append(ev)

        # Generate Better Answer Structure
        better_structure = self._generate_better_structure(category, question_text, biggest_gaps)

        return QuestionEvaluationResult(
            question_id=question_id,
            question_text=question_text,
            category=category,
            dimension_scores=dimension_scores,
            weighted_score=weighted_score,
            confidence_score=conf,
            confidence_level=conf_level,
            readiness_band=band,
            deterministic_override_applied=override_applied,
            override_reasons=override_reasons,
            transcript_issue_flag=transcript_issue_flag,
            unscored_dimensions=unscored_dims,
            validation_pass_executed=second_pass_triggered,
            validation_reasons=trigger_reasons,
            validation_notes=val_notes,
            strongest_evidence=dedup_evidence[:3],
            biggest_gaps=biggest_gaps[:3],
            better_answer_structure=better_structure,
            hints_requested=hints_requested,
            hints_offered=hints_offered,
            follow_up_performance=follow_up_performance,
            code_result=code_result,
        )

    # ── Answer Structure Formulations ─────────────────────────────────────────

    def _generate_better_structure(
        self, category: str, question_text: str, gaps: List[str]
    ) -> str:
        cat = category.lower().strip()
        if cat in ("behavioral", "hr_screening"):
            return (
                "**STAR Framework Answer Structure:**\n"
                "1. **Situation (15%)**: Outline company, scope, and stakes in 1-2 sharp sentences.\n"
                "2. **Task (15%)**: Clarify candidate responsibility and personal ownership.\n"
                "3. **Action (50%)**: Detail 2-3 specific technical or strategic actions with first-person verbs.\n"
                "4. **Result (20%)**: Conclude with quantified metrics (e.g., -35% latency, +$2M ARR) and key retrospective learnings."
            )
        elif cat in ("dsa", "coding_or_case"):
            return (
                "**DSA High-Performance Progression:**\n"
                "1. **Clarify (5%)**: State input limits, null/empty cases, and expected return types.\n"
                "2. **Brute Force vs Optimal (20%)**: Pitch baseline approach, then identify bottleneck and propose optimal data structure.\n"
                "3. **Complexity First (10%)**: State target Time and Space Big-O before typing.\n"
                "4. **Modular Implementation (35%)**: Clean variable naming, boundary guards, helper modularization.\n"
                "5. **Dry Run on Edge Cases (30%)**: Walk through single-element, duplicates, and empty array."
            )
        elif cat in ("system_design", "architecture"):
            return (
                "**System Design Framework:**\n"
                "1. **Scope & Scale**: Document DAU, read/write ratio, and throughput (QPS).\n"
                "2. **APIs & Data Model**: Define REST/gRPC contracts and SQL vs NoSQL schema.\n"
                "3. **High-Level Diagram**: Client -> DNS/CDN -> Load Balancer -> Microservices -> Cache -> DB.\n"
                "4. **Deep Dive Bottlenecks**: Partitioning, replication lag, idempotency, and failover.\n"
                "5. **Trade-offs & Observability**: Cost vs availability, latency vs consistency, and SLIs/SLOs."
            )
        else:
            return (
                "**Technical Knowledge Articulation Structure:**\n"
                "1. **Precise Definition**: Ground the concept in 1 sentence using industry terminology.\n"
                "2. **Mechanistic Depth**: Explain internal runtime behavior, memory layout, or protocol handshake.\n"
                "3. **Production Use Case**: Provide a concrete engineering scenario where it is applied.\n"
                "4. **Failure Modes & Trade-offs**: Discuss common pitfalls, memory/CPU overhead, and alternatives."
            )

    # ── Evaluate Full Interview Session ───────────────────────────────────────

    def evaluate_full_interview(
        self,
        session_id: str,
        question_evaluations: List[QuestionEvaluationResult],
    ) -> FullInterviewEvaluation:
        """
        Aggregates individual question evaluations into a comprehensive interview evaluation.
        Calculates category scores, overall readiness band, confidence, and cross-cutting insights.
        """
        if not question_evaluations:
            return FullInterviewEvaluation(
                session_id=session_id,
                overall_score=0.0,
                overall_readiness_band="Needs foundations",
                overall_confidence="Low",
                section_scores={},
                question_evaluations=[],
                summary_strengths=[],
                summary_gaps=["No completed questions available for evaluation."],
            )

        # Group by category
        cat_scores: Dict[str, List[float]] = {}
        for qe in question_evaluations:
            cat_scores.setdefault(qe.category, []).append(qe.weighted_score)

        section_scores: Dict[str, Dict[str, Any]] = {}
        for cat, scores in cat_scores.items():
            avg_score = round(sum(scores) / len(scores), 2)
            section_scores[cat] = {
                "score": avg_score,
                "readiness_band": get_readiness_band(avg_score),
                "questions_evaluated": len(scores),
            }

        overall_score = round(
            sum(qe.weighted_score for qe in question_evaluations) / len(question_evaluations),
            2,
        )
        overall_band = get_readiness_band(overall_score)

        # Compute overall confidence
        avg_conf = sum(qe.confidence_score for qe in question_evaluations) / len(question_evaluations)
        overall_conf: Literal["High", "Medium", "Low"] = (
            "High" if avg_conf >= 0.80 else ("Medium" if avg_conf >= 0.65 else "Low")
        )

        # Aggregate strengths & gaps
        all_strengths: List[str] = []
        all_gaps: List[str] = []
        total_hints = 0
        transcript_issues = 0
        val_passes = 0
        overrides = 0

        for qe in question_evaluations:
            all_strengths.extend(qe.strongest_evidence)
            all_gaps.extend(qe.biggest_gaps)
            total_hints += qe.hints_requested
            if qe.transcript_issue_flag:
                transcript_issues += 1
            if qe.validation_pass_executed:
                val_passes += 1
            if qe.deterministic_override_applied:
                overrides += 1

        return FullInterviewEvaluation(
            session_id=session_id,
            overall_score=overall_score,
            overall_readiness_band=overall_band,
            overall_confidence=overall_conf,
            section_scores=section_scores,
            question_evaluations=question_evaluations,
            summary_strengths=all_strengths[:5],
            summary_gaps=all_gaps[:5],
            total_hints_used=total_hints,
            transcript_issues_count=transcript_issues,
            validation_passes_count=val_passes,
            deterministic_overrides_count=overrides,
        )


__all__ = [
    "RUBRIC_ANCHORS",
    "READINESS_BANDS",
    "DSA_FIXED_WEIGHTS",
    "BEHAVIORAL_DIMENSIONS",
    "TECHNICAL_KNOWLEDGE_DIMENSIONS",
    "SYSTEM_DESIGN_DIMENSIONS",
    "TRANSCRIPTION_CONFIDENCE_THRESHOLD",
    "get_readiness_band",
    "DimensionScore",
    "DeterministicCodeResult",
    "QuestionEvaluationResult",
    "FullInterviewEvaluation",
    "InterviewEvaluator",
]
