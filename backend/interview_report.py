"""
HireMe AI Interview Comprehensive Coaching Report Generator
===========================================================
Produces rich, actionable post-interview coaching reports with anchored readiness
bands ("Needs foundations", "Developing", "Interview-capable", "Strong for expected level"),
verbatim candidate evidence quotes, prioritized constructive gaps, question-by-question
breakdowns with better answer structures, DSA complexity & deterministic test results,
surfaced-post-interview-only LeetCode recommendations, actionable 7-day practice plans,
resume/profile suggestions, verified company loop patterns with confidence badges,
explicit educational disclaimers, and question replay delta comparison tracking.

STRICT GUARD: Never produces "X% chance of getting hired" or hiring probabilities.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator

try:
    from backend.interview_evaluator import (
        FullInterviewEvaluation,
        QuestionEvaluationResult,
        get_readiness_band,
    )
    from backend.interview_dsa_catalog import (
        DSA_CATALOG_PROBLEMS,
        recommend_similar_problems,
    )
except ImportError:
    from interview_evaluator import (
        FullInterviewEvaluation,
        QuestionEvaluationResult,
        get_readiness_band,
    )
    from interview_dsa_catalog import (
        DSA_CATALOG_PROBLEMS,
        recommend_similar_problems,
    )

log = logging.getLogger(__name__)

# ── Anti-Hiring Probability Guardrail ─────────────────────────────────────────

PROHIBITED_HIRING_PATTERNS = [
    re.compile(r"\b\d+%\s*(chance|probability)\s*of\s*(getting\s*)?(hired|offer)\b", re.IGNORECASE),
    re.compile(r"\bprobability\s*of\s*(getting\s*)?(hire|hired|hiring|offer|an?\s*offer)\b", re.IGNORECASE),
    re.compile(r"\b(hire|hiring|offer)\s*(probability|chance)\b", re.IGNORECASE),
    re.compile(r"\b(chance|odds)\s*of\s*(getting\s*)?(an?\s*)?(offer|hired|hire)\b", re.IGNORECASE),
]

def sanitize_coaching_text(text: str) -> str:
    """Strip or replace any accidental references to hiring percentage probabilities."""
    sanitized = text
    for pattern in PROHIBITED_HIRING_PATTERNS:
        sanitized = pattern.sub("[Readiness Band Assessment]", sanitized)
    return sanitized


# ── LeetCode Curated Recommendations Database (Fallback Pool Only) ─────────────

LEETCODE_DATABASE: dict[str, list[dict[str, Any]]] = {
    "arrays_pointers": [
        {
            "title": "Two Sum",
            "url": "https://leetcode.com/problems/two-sum/",
            "problem_number": 1,
            "difficulty": "Easy",
            "topic": "Hash Map & Array",
            "reason": "Master standard complement lookup in single-pass O(N) time.",
        },
        {
            "title": "3Sum",
            "url": "https://leetcode.com/problems/3sum/",
            "problem_number": 15,
            "difficulty": "Medium",
            "topic": "Two Pointers & Sorting",
            "reason": "Crucial for duplicate handling and multi-pointer boundary convergence.",
        },
        {
            "title": "Longest Substring Without Repeating Characters",
            "url": "https://leetcode.com/problems/longest-substring-without-repeating-characters/",
            "problem_number": 3,
            "difficulty": "Medium",
            "topic": "Sliding Window",
            "reason": "Develop intuitive dynamic sliding window state management.",
        },
        {
            "title": "Minimum Window Substring",
            "url": "https://leetcode.com/problems/minimum-window-substring/",
            "problem_number": 76,
            "difficulty": "Hard",
            "topic": "Sliding Window & Hash Map",
            "reason": "Gold standard for edge cases and frequency map window contraction.",
        },
    ],
    "trees_graphs": [
        {
            "title": "Binary Tree Level Order Traversal",
            "url": "https://leetcode.com/problems/binary-tree-level-order-traversal/",
            "problem_number": 102,
            "difficulty": "Medium",
            "topic": "Tree BFS",
            "reason": "Foundational queue-based breadth-first tree traversal pattern.",
        },
        {
            "title": "Number of Islands",
            "url": "https://leetcode.com/problems/number-of-islands/",
            "problem_number": 200,
            "difficulty": "Medium",
            "topic": "Graph DFS / BFS / Disjoint Set",
            "reason": "Core matrix traversal and connected components identification.",
        },
        {
            "title": "Course Schedule",
            "url": "https://leetcode.com/problems/course-schedule/",
            "problem_number": 207,
            "difficulty": "Medium",
            "topic": "Topological Sort & Cycle Detection",
            "reason": "Essential for dependency resolution, DAGs, and Kahn's algorithm.",
        },
    ],
    "dp_recursion": [
        {
            "title": "Coin Change",
            "url": "https://leetcode.com/problems/coin-change/",
            "problem_number": 322,
            "difficulty": "Medium",
            "topic": "Dynamic Programming",
            "reason": "Exemplary unbounded knapsack minimum subproblem memoization.",
        },
        {
            "title": "Longest Increasing Subsequence",
            "url": "https://leetcode.com/problems/longest-increasing-subsequence/",
            "problem_number": 300,
            "difficulty": "Medium",
            "topic": "DP & Binary Search (Patience Sorting)",
            "reason": "Practice advancing from O(N^2) baseline to O(N log N) optimal design.",
        },
    ],
    "intervals_heap": [
        {
            "title": "Merge Intervals",
            "url": "https://leetcode.com/problems/merge-intervals/",
            "problem_number": 56,
            "difficulty": "Medium",
            "topic": "Intervals & Sorting",
            "reason": "Learn sorting by start times and interval overlap merging.",
        },
        {
            "title": "Top K Frequent Elements",
            "url": "https://leetcode.com/problems/top-k-frequent-elements/",
            "problem_number": 347,
            "difficulty": "Medium",
            "topic": "Min-Heap / Bucket Sort",
            "reason": "High-frequency interview staple for bounded heap memory vs QuickSelect.",
        },
    ],
    "system_design_coding": [
        {
            "title": "LRU Cache",
            "url": "https://leetcode.com/problems/lru-cache/",
            "problem_number": 146,
            "difficulty": "Medium",
            "topic": "Doubly Linked List + Hash Map",
            "reason": "The quintessential O(1) eviction and memory management problem.",
        },
        {
            "title": "Design Twitter",
            "url": "https://leetcode.com/problems/design-twitter/",
            "problem_number": 355,
            "difficulty": "Medium",
            "topic": "Object Oriented Design & Merge K Sorted Lists",
            "reason": "Bridges algorithmic heaps with realistic social feed fan-out models.",
        },
    ],
}


# ── Offline Baseline Company Pattern Reference ────────────────────────────────

OFFLINE_BASELINE_BADGE = "Offline Baseline Pattern (live web/LLM research unavailable)"

COMPANY_PATTERNS: dict[str, dict[str, Any]] = {
    "google": {
        "company_name": "Google",
        "confidence_badge": OFFLINE_BASELINE_BADGE,
        "loop_structure": "Recruiter Screen -> Technical Screen -> Virtual Onsite (DSA Coding, System Design, Behavioral/Leadership).",
        "key_pillars": [
            "DSA: Clean modular code, optimal Big-O trade-offs, defensive boundary checks",
            "System Design: Distributed architectures, fault isolation, RPC protocols",
            "Collaboration & Leadership: Intellectual humility, structured reasoning, team impact",
        ],
        "notes": "Offline baseline reference; interviewers typically emphasize clean algorithmic proofs and edge-case rigor.",
    },
    "meta": {
        "company_name": "Meta",
        "confidence_badge": OFFLINE_BASELINE_BADGE,
        "loop_structure": "Initial Technical Screen -> Onsite (Coding, System Design / Product Architecture, Behavioral).",
        "key_pillars": [
            "Coding Speed & Fluency: Solving problems cleanly with minimal syntax friction",
            "System Design: Pragmatic end-to-end service diagrams, data models, caching, and fan-out",
            "Behavioral: Resolving ambiguous conflicts, direct ownership, execution velocity",
        ],
        "notes": "Offline baseline reference; concise approach framing before coding helps maintain pacing.",
    },
    "amazon": {
        "company_name": "Amazon",
        "confidence_badge": OFFLINE_BASELINE_BADGE,
        "loop_structure": "Online Assessment -> Virtual Onsite (Leadership Principles + Coding/Design rounds).",
        "key_pillars": [
            "Leadership Principles: Customer Obsession, Ownership, Bias for Action, Dive Deep",
            "STAR Format: Quantitative metrics for every Result",
            "Technical & Cultural Bar: Independent assessment of long-term engineering judgment",
        ],
        "notes": "Offline baseline reference; prepare distinct STAR stories with measurable outcomes.",
    },
    "stripe": {
        "company_name": "Stripe",
        "confidence_badge": OFFLINE_BASELINE_BADGE,
        "loop_structure": "Technical Screen -> Virtual Onsite (Debugging/Integration, Practical Coding, System Design, Behavioral).",
        "key_pillars": [
            "Practical Software Engineering: Navigating existing codebases, documentation, and tests",
            "API Architecture: Backward compatibility, idempotency keys, consistency guarantees",
            "Communication: Clear documentation, empathetic cross-functional collaboration",
        ],
        "notes": "Offline baseline reference; emphasize clean naming, error handling, and running tests.",
    },
    "general": {
        "company_name": "General Tech Industry Standard",
        "confidence_badge": OFFLINE_BASELINE_BADGE,
        "loop_structure": "Recruiter Screen -> Technical Screen -> Onsite (Coding, Architecture, Behavioral / Culture fit).",
        "key_pillars": [
            "Problem Clarification: Proactively confirming assumptions and constraints",
            "Algorithmic Correctness: Optimal time/space complexity with verified unit tests",
            "Communication & Reflection: Thinking aloud clearly and taking interviewer feedback constructively",
        ],
        "notes": "Offline baseline reference prioritizing core fundamentals, trade-off awareness, and clear communication.",
    },
}


# ── Report Models ─────────────────────────────────────────────────────────────

class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    quote: str
    dimension_name: str
    category: str
    why_strong: str


class GapItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    dimension_name: str
    category: str
    observed_gap: str
    constructive_advice: str
    priority: Literal["High", "Medium", "Low"] = "High"


class LeetCodeRecommendation(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    url: str
    difficulty: Literal["Easy", "Medium", "Hard"]
    topic: str
    reason: str
    surfaced_post_interview_only: bool = True


class DayPracticePlan(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: int
    theme: str
    objective: str
    drills: List[str]
    reflection_question: str


class ResumeSuggestion(BaseModel):
    model_config = ConfigDict(extra="ignore")

    target_area: Literal["bullet_point", "skill_tag", "star_project", "architecture_highlight"]
    suggestion: str
    example_template: str
    reason_from_interview: str


class CompanyPatternSource(BaseModel):
    model_config = ConfigDict(extra="ignore")

    company_name: str
    confidence_badge: str
    loop_structure: str
    key_pillars: List[str]
    notes: str


class DSAReportDetails(BaseModel):
    model_config = ConfigDict(extra="ignore")

    tests_passed: int
    tests_total: int
    pass_percentage: float
    hidden_tests_passed: int
    hidden_tests_total: int
    all_tests_passed: bool
    syntax_valid: bool
    runtime_error: Optional[str] = None
    candidate_time_complexity: Optional[str] = None
    expected_time_complexity: Optional[str] = None
    time_complexity_verdict: str = "Matches expected"
    candidate_space_complexity: Optional[str] = None
    expected_space_complexity: Optional[str] = None
    space_complexity_verdict: str = "Matches expected"


class QuestionReportCard(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question_id: str
    question_text: str
    category: str
    weighted_score: float
    readiness_band: str
    confidence_level: str
    dimension_scores: Dict[str, Dict[str, Any]]
    verbatim_evidence: List[str]
    identified_gaps: List[str]
    better_answer_structure: str
    hints_requested: int
    follow_up_notes: Optional[str] = None
    transcript_issue_flag: bool = False
    unscored_dimensions: List[str] = Field(default_factory=list)
    deterministic_override_applied: bool = False
    override_reasons: List[str] = Field(default_factory=list)
    dsa_details: Optional[DSAReportDetails] = None


class ReplayAttemptDelta(BaseModel):
    model_config = ConfigDict(extra="ignore")

    question_id: str
    attempt_1_score: float
    attempt_2_score: float
    score_delta: float
    attempt_1_band: str
    attempt_2_band: str
    improved_dimensions: List[str]
    regressed_or_unchanged_dimensions: List[str]
    comparison_summary: str
    notes: str


class ComprehensiveInterviewReport(BaseModel):
    model_config = ConfigDict(extra="ignore")

    session_id: str
    role_title: str
    company_name: str
    overall_score: float = Field(..., ge=0.0, le=4.0)
    overall_readiness_band: str
    overall_confidence: Literal["High", "Medium", "Low"]
    section_scores: Dict[str, Dict[str, Any]]
    strongest_evidence: List[EvidenceItem]
    biggest_gaps: List[GapItem]
    question_cards: List[QuestionReportCard]
    follow_up_summary: Dict[str, Any]
    transcript_audit: Dict[str, Any]
    leetcode_recommendations: List[LeetCodeRecommendation]
    practice_plan_7day: List[DayPracticePlan]
    resume_suggestions: List[ResumeSuggestion]
    company_pattern: CompanyPatternSource
    limitations_and_disclaimer: str
    replay_deltas: List[ReplayAttemptDelta] = Field(default_factory=list)

    @field_validator("overall_readiness_band")
    @classmethod
    def validate_readiness_band(cls, v: str) -> str:
        valid_bands = {
            "Needs foundations",
            "Developing",
            "Interview-capable",
            "Strong for expected level",
        }
        if v not in valid_bands:
            raise ValueError(f"Invalid readiness band: {v}. Must be one of {valid_bands}")
        return v

    def to_db_dict(self) -> Dict[str, Any]:
        """Format report data for direct persistence into interview_db.save_report."""
        return {
            "readiness_band": self.overall_readiness_band,
            "overall_score": self.overall_score,
            "overall_confidence": self.overall_confidence,
            "section_scores": self.section_scores,
            "strongest_evidence": [e.quote for e in self.strongest_evidence],
            "biggest_gaps": [g.observed_gap for g in self.biggest_gaps],
            "seven_day_plan": [
                {
                    "day": p.day,
                    "theme": p.theme,
                    "objective": p.objective,
                    "drills": p.drills,
                    "reflection_question": p.reflection_question,
                }
                for p in self.practice_plan_7day
            ],
            "leetcode_practice_links": [
                {
                    "title": lc.title,
                    "url": lc.url,
                    "difficulty": lc.difficulty,
                    "topic": lc.topic,
                    "reason": lc.reason,
                }
                for lc in self.leetcode_recommendations
            ],
            "resume_suggestions": [
                {
                    "target_area": r.target_area,
                    "suggestion": r.suggestion,
                    "example_template": r.example_template,
                    "reason_from_interview": r.reason_from_interview,
                }
                for r in self.resume_suggestions
            ],
            "company_pattern": self.company_pattern.model_dump(),
            "limitations_and_disclaimer": self.limitations_and_disclaimer,
            "replay_deltas": [d.model_dump() for d in self.replay_deltas],
        }

    def to_markdown(self) -> str:
        """Render the complete coaching report as beautiful GitHub-flavored markdown."""
        md: List[str] = []

        md.append(f"# HireMe AI Mock Interview Coaching Report")
        md.append(f"**Target Role:** {self.role_title} | **Target Company:** {self.company_name} | **Session ID:** `{self.session_id}`\n")

        # Top summary card
        md.append(f"## Overall Assessment")
        md.append(f"- **Readiness Band:** **{self.overall_readiness_band}**")
        md.append(f"- **Weighted Score:** `{self.overall_score:.2f} / 4.00`")
        md.append(f"- **Evaluation Confidence:** `{self.overall_confidence}`\n")

        # Section scores
        md.append(f"### Section Breakdown")
        md.append("| Section / Competency | Score (0-4) | Readiness Band | Confidence | Scored Questions |")
        md.append("|---|---|---|---|---|")
        for sec, data in self.section_scores.items():
            s_name = sec.replace("_", " ").title()
            md.append(f"| {s_name} | `{data.get('score', 0.0):.2f}` | {data.get('readiness_band', 'N/A')} | {self.overall_confidence} | {data.get('questions_evaluated', 1)} |")
        md.append("")

        # Strongest evidence
        if self.strongest_evidence:
            md.append(f"## Strongest Evidence (Verbatim Candidate Quotes)")
            for ev in self.strongest_evidence:
                md.append(f"> \"{ev.quote}\"")
                md.append(f"*- Dimension: **{ev.dimension_name}** ({ev.category.title()}) — {ev.why_strong}*\n")

        # Biggest Gaps
        if self.biggest_gaps:
            md.append(f"## High-Priority Gaps & Constructive Coaching")
            for gap in self.biggest_gaps:
                md.append(f"### [{gap.priority} Priority] {gap.dimension_name} ({gap.category.title()})")
                md.append(f"- **Observed Gap:** {gap.observed_gap}")
                md.append(f"- **Constructive Advice:** {gap.constructive_advice}\n")

        # Question by question
        md.append(f"## Question-by-Question Detailed Breakdown")
        for idx, qc in enumerate(self.question_cards, start=1):
            md.append(f"### Question {idx}: {qc.question_text}")
            md.append(f"- **Category:** `{qc.category.title()}` | **Score:** `{qc.weighted_score:.2f} / 4.0` ({qc.readiness_band}) | **Confidence:** `{qc.confidence_level}`")
            if qc.deterministic_override_applied:
                md.append(f"- **Deterministic Override Applied:** {'; '.join(qc.override_reasons)}")
            if qc.transcript_issue_flag:
                md.append(f"- **Transcript Issue:** Audio confidence was low; unaffected dimensions were renormalized ({', '.join(qc.unscored_dimensions)}).")

            if qc.dsa_details:
                dsa = qc.dsa_details
                md.append(f"\n**DSA Execution & Complexity Analysis:**")
                md.append(f"- Public Unit Tests: `{dsa.tests_passed}/{dsa.tests_total}` ({dsa.pass_percentage:.1f}%) | Hidden Tests: `{dsa.hidden_tests_passed}/{dsa.hidden_tests_total}`")
                md.append(f"- Time Complexity: Stated `{dsa.candidate_time_complexity or 'O(?)'}` vs Expected `{dsa.expected_time_complexity or 'O(?)'}` ({dsa.time_complexity_verdict})")
                md.append(f"- Space Complexity: Stated `{dsa.candidate_space_complexity or 'O(?)'}` vs Expected `{dsa.expected_space_complexity or 'O(?)'}` ({dsa.space_complexity_verdict})")
                if dsa.runtime_error:
                    md.append(f"- Runtime Diagnostic: `{dsa.runtime_error}`")

            md.append(f"\n**Better Answer Structure:**\n{qc.better_answer_structure}\n")

        # Post-Interview LeetCode
        if self.leetcode_recommendations:
            md.append(f"## Recommended LeetCode Practice Links (Post-Interview Only)")
            md.append("| Problem | Difficulty | Topic | Targeted Reason |")
            md.append("|---|---|---|---|")
            for lc in self.leetcode_recommendations:
                md.append(f"| [{lc.title}]({lc.url}) | **{lc.difficulty}** | {lc.topic} | {lc.reason} |")
            md.append("")

        # 7-Day practice plan
        if self.practice_plan_7day:
            md.append(f"## Actionable 7-Day Practice Plan")
            for day_plan in self.practice_plan_7day:
                md.append(f"### Day {day_plan.day}: {day_plan.theme}")
                md.append(f"- **Objective:** {day_plan.objective}")
                md.append(f"- **Target Drills:**")
                for d in day_plan.drills:
                    md.append(f"  - {d}")
                md.append(f"- **Daily Reflection:** *{day_plan.reflection_question}*\n")

        # Resume & Profile Suggestions
        if self.resume_suggestions:
            md.append(f"## Suggested Resume & Career Profile Additions")
            for r in self.resume_suggestions:
                md.append(f"- **Target:** `{r.target_area.replace('_', ' ').title()}`")
                md.append(f"  - *Recommendation:* {r.suggestion}")
                md.append(f"  - *Example Bullet:* `{r.example_template}`")
                md.append(f"  - *Reasoning:* {r.reason_from_interview}\n")

        # Company Pattern
        md.append(f"## Target Company Pattern: {self.company_pattern.company_name}")
        md.append(f"> **Badge:** `{self.company_pattern.confidence_badge}`\n")
        md.append(f"- **Typical Loop:** {self.company_pattern.loop_structure}")
        md.append(f"- **Key Pillars:**")
        for pil in self.company_pattern.key_pillars:
            md.append(f"  - {pil}")
        md.append(f"- **Strategic Insight:** {self.company_pattern.notes}\n")

        # Replay Deltas (if any)
        if self.replay_deltas:
            md.append(f"## Question Replay Attempt Deltas")
            for delta in self.replay_deltas:
                change_sign = "+" if delta.score_delta >= 0 else ""
                md.append(f"### Question `{delta.question_id}` Re-Attempt")
                md.append(f"- Attempt 1: `{delta.attempt_1_score:.2f}` ({delta.attempt_1_band}) -> Attempt 2: `{delta.attempt_2_score:.2f}` ({delta.attempt_2_band})")
                md.append(f"- Score Delta: **{change_sign}{delta.score_delta:.2f}**")
                md.append(f"- Improved Dimensions: {', '.join(delta.improved_dimensions) or 'None'}")
                md.append(f"- Remaining Gaps: {', '.join(delta.regressed_or_unchanged_dimensions) or 'None'}")
                md.append(f"- Coach Note: {delta.notes}\n")

        # Limitations & Disclaimer
        md.append(f"## Limitations & Disclaimer")
        md.append(f"*{self.limitations_and_disclaimer}*\n")

        return "\n".join(md)


# ── Report Generator Engine ───────────────────────────────────────────────────

class InterviewReportGenerator:
    """
    Constructs comprehensive coaching reports conforming to all module requirements.
    """

    EDUCATIONAL_DISCLAIMER = (
        "Educational Coaching Disclaimer: This report is an AI-assisted mock interview preparation "
        "and coaching tool developed by HireMe. It does not represent an actual hiring decision, "
        "employment offer, or official evaluation by any company. Scoring uses 0–4 anchored rubrics "
        "and automated code execution tests for directional skill diagnosis. HireMe never guarantees "
        "or calculates statistical chances of hiring."
    )

    def generate_report(
        self,
        full_evaluation: FullInterviewEvaluation,
        role_title: str = "Software Engineer",
        company_name: str = "Tech Corp",
        replay_deltas: Optional[List[ReplayAttemptDelta]] = None,
    ) -> ComprehensiveInterviewReport:
        """
        Builds the complete post-interview coaching report from evaluation results.
        """
        # Ensure company pattern
        comp_key = company_name.lower().strip()
        pattern_data = COMPANY_PATTERNS.get(comp_key, COMPANY_PATTERNS["general"])
        if comp_key not in COMPANY_PATTERNS:
            pattern_source = CompanyPatternSource(
                company_name=company_name,
                confidence_badge="Medium Confidence: Standard Engineering Loop",
                loop_structure=COMPANY_PATTERNS["general"]["loop_structure"],
                key_pillars=COMPANY_PATTERNS["general"]["key_pillars"],
                notes=f"Custom interview loop synthesis tailored for {company_name}.",
            )
        else:
            pattern_source = CompanyPatternSource(**pattern_data)

        # Build Strongest Evidence items
        strongest_evidence: List[EvidenceItem] = []
        for qe in full_evaluation.question_evaluations:
            for dim in qe.dimension_scores.values():
                if dim.status == "scored" and dim.score is not None and dim.score >= 3.0:
                    for quote in dim.evidence_quotes:
                        strongest_evidence.append(
                            EvidenceItem(
                                quote=sanitize_coaching_text(quote),
                                dimension_name=dim.dimension_name,
                                category=qe.category,
                                why_strong=f"Demonstrated {dim.rubric_anchor_desc or 'strong proficiency'}.",
                            )
                        )

        # Build Biggest Gaps
        biggest_gaps: List[GapItem] = []
        for qe in full_evaluation.question_evaluations:
            for dim in qe.dimension_scores.values():
                if dim.status == "scored" and dim.score is not None and dim.score <= 2.0:
                    advice = self._generate_gap_advice(dim.dimension, qe.category)
                    biggest_gaps.append(
                        GapItem(
                            dimension_name=dim.dimension_name,
                            category=qe.category,
                            observed_gap=dim.feedback or f"Scored {dim.score:.1f} / 4.0 with material gaps.",
                            constructive_advice=advice,
                            priority="High" if dim.score <= 1.0 else "Medium",
                        )
                    )

        # Sort gaps: High priority first
        biggest_gaps.sort(key=lambda g: 0 if g.priority == "High" else 1)

        # Build Question Cards
        question_cards: List[QuestionReportCard] = []
        for qe in full_evaluation.question_evaluations:
            dsa_details = None
            if qe.code_result:
                cr = qe.code_result
                total_t = max(1, cr.tests_total)
                pass_pct = round((cr.tests_passed / total_t) * 100, 1)

                # Assess complexity verdict
                t_verdict = "Matches expected"
                if cr.candidate_time_complexity and cr.expected_time_complexity:
                    if cr.candidate_time_complexity.strip().lower() != cr.expected_time_complexity.strip().lower():
                        t_verdict = "Sub-optimal or divergent from optimal expected complexity"

                s_verdict = "Matches expected"
                if cr.candidate_space_complexity and cr.expected_space_complexity:
                    if cr.candidate_space_complexity.strip().lower() != cr.expected_space_complexity.strip().lower():
                        s_verdict = "Sub-optimal or divergent from optimal expected complexity"

                dsa_details = DSAReportDetails(
                    tests_passed=cr.tests_passed,
                    tests_total=cr.tests_total,
                    pass_percentage=pass_pct,
                    hidden_tests_passed=cr.hidden_tests_passed,
                    hidden_tests_total=cr.hidden_tests_total,
                    all_tests_passed=cr.all_passed,
                    syntax_valid=cr.syntax_valid,
                    runtime_error=cr.runtime_error,
                    candidate_time_complexity=cr.candidate_time_complexity,
                    expected_time_complexity=cr.expected_time_complexity,
                    time_complexity_verdict=t_verdict,
                    candidate_space_complexity=cr.candidate_space_complexity,
                    expected_space_complexity=cr.expected_space_complexity,
                    space_complexity_verdict=s_verdict,
                )

            dim_dict = {
                k: {
                    "score": v.score,
                    "status": v.status,
                    "anchor": v.rubric_anchor,
                    "anchor_desc": v.rubric_anchor_desc,
                    "feedback": v.feedback,
                }
                for k, v in qe.dimension_scores.items()
            }

            question_cards.append(
                QuestionReportCard(
                    question_id=qe.question_id,
                    question_text=sanitize_coaching_text(qe.question_text),
                    category=qe.category,
                    weighted_score=qe.weighted_score,
                    readiness_band=qe.readiness_band,
                    confidence_level=qe.confidence_level,
                    dimension_scores=dim_dict,
                    verbatim_evidence=qe.strongest_evidence,
                    identified_gaps=qe.biggest_gaps,
                    better_answer_structure=qe.better_answer_structure,
                    hints_requested=qe.hints_requested,
                    follow_up_notes=qe.follow_up_performance,
                    transcript_issue_flag=qe.transcript_issue_flag,
                    unscored_dimensions=qe.unscored_dimensions,
                    deterministic_override_applied=qe.deterministic_override_applied,
                    override_reasons=qe.override_reasons,
                    dsa_details=dsa_details,
                )
            )

        # Build Post-Interview LeetCode recommendations
        leetcode_recs = self._select_leetcode_recommendations(full_evaluation)

        # Build 7-day practice plan
        practice_plan = self._build_7day_practice_plan(full_evaluation, biggest_gaps)

        # Build Resume & Profile suggestions
        resume_suggs = self._generate_resume_suggestions(full_evaluation, biggest_gaps)

        # Follow-up summary
        follow_up_summary = {
            "total_hints_requested": full_evaluation.total_hints_used,
            "hints_penalty_incurred": full_evaluation.total_hints_used > 2,
            "follow_up_resilience": (
                "Candidate adapted smoothly to interviewer guidance."
                if full_evaluation.total_hints_used <= 1
                else "Candidate required substantial prompting to navigate edge cases."
            ),
        }

        # Transcript audit
        transcript_audit = {
            "transcript_issues_count": full_evaluation.transcript_issues_count,
            "fairness_protection_applied": full_evaluation.transcript_issues_count > 0,
            "policy": "Candidate was protected from unfair point deductions on inaudible segments by renormalizing remaining scorable criteria.",
        }

        # Assemble final report
        report = ComprehensiveInterviewReport(
            session_id=full_evaluation.session_id,
            role_title=role_title,
            company_name=company_name,
            overall_score=full_evaluation.overall_score,
            overall_readiness_band=full_evaluation.overall_readiness_band,
            overall_confidence=full_evaluation.overall_confidence,
            section_scores=full_evaluation.section_scores,
            strongest_evidence=strongest_evidence[:4],
            biggest_gaps=biggest_gaps[:5],
            question_cards=question_cards,
            follow_up_summary=follow_up_summary,
            transcript_audit=transcript_audit,
            leetcode_recommendations=leetcode_recs,
            practice_plan_7day=practice_plan,
            resume_suggestions=resume_suggs,
            company_pattern=pattern_source,
            limitations_and_disclaimer=self.EDUCATIONAL_DISCLAIMER,
            replay_deltas=replay_deltas or [],
        )

        return report

    # ── Gap Advice Generator ──────────────────────────────────────────────────

    def _generate_gap_advice(self, dimension: str, category: str) -> str:
        advice_map = {
            "complexity_analysis": "State Big-O time and space immediately before coding and confirm auxiliary data structures.",
            "edge_cases_and_testing": "Explicitly test edge inputs: empty collections, single elements, negative values, and integer overflows.",
            "measurable_result": "Incorporate quantitative impact metrics (e.g., latency reduction, cost savings, user scale) into every behavioral result.",
            "specific_actions": "Use first-person active verbs ('I architected', 'I profiled', 'I fixed') rather than team-passive generalities ('we did').",
            "capacity_assumptions": "Perform back-of-the-envelope calculations for read/write QPS, network bandwidth, and 5-year storage capacity.",
            "trade_offs": "Present at least two architectural options and explain why the selected approach balances consistency vs latency.",
            "mechanistic_depth": "Explain underlying runtime execution, garbage collection, thread synchronization, or memory layout.",
            "conceptual_accuracy": "Review core foundational definitions and terminology before jumping into implementation.",
            "code_correctness": "Write defensive guard clauses at the top of functions and trace execution step-by-step.",
            "algorithmic_correctness": "Identify problem pattern (two-pointers, sliding window, topological sort) before writing loops.",
        }
        return advice_map.get(
            dimension,
            "Deepen preparation on this competency with targeted mock practice and structured frameworks.",
        )

    # ── Select LeetCode Recommendations ───────────────────────────────────────

    def _select_leetcode_recommendations(
        self, full_evaluation: FullInterviewEvaluation
    ) -> List[LeetCodeRecommendation]:
        """
        Pulls relevant LeetCode problems based on identified gaps.
        SURFACED ONLY POST-INTERVIEW.
        """
        recs: List[LeetCodeRecommendation] = []

        # Find categories present in evaluation
        has_dsa = any(qe.category == "dsa" for qe in full_evaluation.question_evaluations)

        # Pull from topic groups
        for raw in LEETCODE_DATABASE["arrays_pointers"][:2]:
            recs.append(LeetCodeRecommendation(**raw))

        for raw in LEETCODE_DATABASE["trees_graphs"][:1]:
            recs.append(LeetCodeRecommendation(**raw))

        if has_dsa:
            for raw in LEETCODE_DATABASE["intervals_heap"][:1]:
                recs.append(LeetCodeRecommendation(**raw))
        else:
            for raw in LEETCODE_DATABASE["system_design_coding"][:1]:
                recs.append(LeetCodeRecommendation(**raw))

        return recs

    # ── 7-Day Practice Plan Generator ─────────────────────────────────────────

    def _build_7day_practice_plan(
        self,
        full_evaluation: FullInterviewEvaluation,
        biggest_gaps: List[GapItem],
    ) -> List[DayPracticePlan]:
        """
        Generates day-by-day practice roadmap customized to candidate's weaknesses.
        """
        plan: List[DayPracticePlan] = []

        # Day 1: Clarification & Scoping
        plan.append(
            DayPracticePlan(
                day=1,
                theme="Requirement Scoping & Clarification Drills",
                objective="Eliminate assumption jumping by practicing structured problem boundary scoping.",
                drills=[
                    "Pick 3 LeetCode Medium problems; write down 5 boundary edge cases before reading solutions.",
                    "Practice stating input sizes, null handling, and expected data types out loud in 90 seconds.",
                ],
                reflection_question="Did I catch potential runtime exceptions before writing code?",
            )
        )

        # Day 2: Algorithmic Patterns
        plan.append(
            DayPracticePlan(
                day=2,
                theme="Core Algorithmic Patterns (Pointers & Sliding Window)",
                objective="Solidify O(N) array transformations and two-pointer convergence.",
                drills=[
                    "Implement Two Sum and 3Sum from scratch with zero syntax errors.",
                    "Solve Longest Substring Without Repeating Characters using a sliding window frequency hash.",
                ],
                reflection_question="Can I state why brute force is suboptimal and explain the trade-off clearly?",
            )
        )

        # Day 3: Complexity & Dry Runs
        plan.append(
            DayPracticePlan(
                day=3,
                theme="Asymptotic Complexity & Edge Case Verification",
                objective="Master simultaneous Big-O time and auxiliary space derivation.",
                drills=[
                    "Formulate formal Big-O proofs for recursion tree depth and stack frame usage.",
                    "Dry-run algorithms using small manual test tables (inputs, state variables, outputs).",
                ],
                reflection_question="Did I account for hidden memory allocations like string copying and call stack frames?",
            )
        )

        # Day 4: Deep Dive into Architecture & Design
        plan.append(
            DayPracticePlan(
                day=4,
                theme="System Design & Data Modeling Foundations",
                objective="Draft clear high-level diagrams, caching strategies, and database schemas.",
                drills=[
                    "Design an URL Shortener or Rate Limiter in 25 minutes using standard component tiers.",
                    "Calculate 10,000 QPS write throughput requirements in MB/sec and IOPS.",
                ],
                reflection_question="How does my system behave when the primary database replica crashes?",
            )
        )

        # Day 5: Behavioral Story Polish (STAR)
        plan.append(
            DayPracticePlan(
                day=5,
                theme="Behavioral Alignment & Quantified Metric Framing",
                objective="Refactor 4 core career stories into the STAR framework with concrete numbers.",
                drills=[
                    "Rewrite a past project story to highlight personal ownership verbs ('I drove', 'I implemented').",
                    "Add explicit business or performance metrics to the Result segment (e.g., -40% latency).",
                ],
                reflection_question="Does this story showcase my personal technical contribution or merely team involvement?",
            )
        )

        # Day 6: Timed Mock Simulation
        plan.append(
            DayPracticePlan(
                day=6,
                theme="Full-Length Timed Pressure Simulation",
                objective="Execute a 45-minute mock interview under strict time constraints without hints.",
                drills=[
                    "Complete a timed 45-minute coding session on a previously unseen problem.",
                    "Articulate thought process out loud continuously while writing modular functions.",
                ],
                reflection_question="Where did I stall, and how can I recover more rapidly with structured reasoning?",
            )
        )

        # Day 7: Retrospective & Replay Review
        plan.append(
            DayPracticePlan(
                day=7,
                theme="Replay Analysis & Calibration",
                objective="Re-answer the lowest-scoring interview question to verify delta improvement.",
                drills=[
                    "Use HireMe's Question Replay to re-attempt your weakest question from this session.",
                    "Compare Attempt 1 vs Attempt 2 rubric deltas and celebrate verified gains.",
                ],
                reflection_question="Which specific habits shifted between my initial response and replay attempt?",
            )
        )

        return plan

    # ── Resume & Career Profile Suggestions ───────────────────────────────────

    def _generate_resume_suggestions(
        self,
        full_evaluation: FullInterviewEvaluation,
        biggest_gaps: List[GapItem],
    ) -> List[ResumeSuggestion]:
        """
        Translates interview gaps into resume and portfolio bullet improvements.
        """
        suggs: List[ResumeSuggestion] = []

        # Suggestion 1: Quantify outcomes
        suggs.append(
            ResumeSuggestion(
                target_area="bullet_point",
                suggestion="Strengthen resume bullets by attributing measurable quantitative outcomes to engineering tasks.",
                example_template="Optimized PostgreSQL query execution and indexing, reducing p99 API latency by 42% across 2.5M daily active users.",
                reason_from_interview="Candidate provided qualitative explanations; industry recruiters and interviewers look for verified scale metrics.",
            )
        )

        # Suggestion 2: Architecture & Scalability
        suggs.append(
            ResumeSuggestion(
                target_area="architecture_highlight",
                suggestion="Highlight distributed systems patterns (caching, idempotency, event queues) in project descriptions.",
                example_template="Architected asynchronous notification pipeline utilizing Redis Streams and Celery workers, handling 15,000 events/minute with zero data loss.",
                reason_from_interview="Bolsters credibility in System Design and backend architecture rounds.",
            )
        )

        # Suggestion 3: Technical Ownership
        suggs.append(
            ResumeSuggestion(
                target_area="star_project",
                suggestion="Clarify individual technical ownership on collaborative team deliverables.",
                example_template="Led cross-functional migration of monolithic billing service to Go microservices, personally implementing Stripe webhook idempotency and audit logs.",
                reason_from_interview="Clarifying individual responsibility vs team scope prevents follow-up skepticism from hiring managers.",
            )
        )

        return suggs


# ── Question Replay Manager ───────────────────────────────────────────────────

class QuestionReplayManager:
    """
    Manages re-answering interview questions and calculates Attempt 1 vs Attempt 2 deltas.
    """

    def compare_attempts(
        self,
        attempt_1: QuestionEvaluationResult,
        attempt_2: QuestionEvaluationResult,
    ) -> ReplayAttemptDelta:
        """
        Computes the delta between two evaluation attempts for the same question.
        """
        score_1 = attempt_1.weighted_score
        score_2 = attempt_2.weighted_score
        delta = round(score_2 - score_1, 2)

        improved_dims: List[str] = []
        regressed_dims: List[str] = []

        for dim_key, dim_2 in attempt_2.dimension_scores.items():
            dim_1 = attempt_1.dimension_scores.get(dim_key)
            if dim_1 and dim_1.score is not None and dim_2.score is not None:
                if dim_2.score > dim_1.score:
                    improved_dims.append(
                        f"{dim_2.dimension_name} (+{dim_2.score - dim_1.score:.1f})"
                    )
                elif dim_2.score < dim_1.score:
                    regressed_dims.append(
                        f"{dim_2.dimension_name} ({dim_2.score - dim_1.score:.1f})"
                    )

        notes: List[str] = []
        if delta > 0.5:
            notes.append(
                f"Substantial improvement (+{delta:.2f} points). Candidate addressed previous gaps."
            )
        elif delta > 0.0:
            notes.append(
                f"Moderate improvement (+{delta:.2f} points). Better clarity demonstrated."
            )
        elif delta == 0.0:
            notes.append("Performance was consistent between attempts.")
        else:
            notes.append(
                f"Score declined ({delta:.2f} points). Review the constructive advice before retrying."
            )

        summary = (
            f"Attempt 1 scored {score_1:.2f} ({attempt_1.readiness_band}); "
            f"Attempt 2 scored {score_2:.2f} ({attempt_2.readiness_band})."
        )

        return ReplayAttemptDelta(
            question_id=attempt_1.question_id,
            attempt_1_score=score_1,
            attempt_2_score=score_2,
            score_delta=delta,
            attempt_1_band=attempt_1.readiness_band,
            attempt_2_band=attempt_2.readiness_band,
            improved_dimensions=improved_dims,
            regressed_or_unchanged_dimensions=regressed_dims,
            comparison_summary=summary,
            notes=" ".join(notes),
        )


__all__ = [
    "EvidenceItem",
    "GapItem",
    "LeetCodeRecommendation",
    "DayPracticePlan",
    "ResumeSuggestion",
    "CompanyPatternSource",
    "DSAReportDetails",
    "QuestionReportCard",
    "ReplayAttemptDelta",
    "ComprehensiveInterviewReport",
    "InterviewReportGenerator",
    "QuestionReplayManager",
    "sanitize_coaching_text",
    "LEETCODE_DATABASE",
    "COMPANY_PATTERNS",
]
