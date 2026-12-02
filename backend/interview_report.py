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
        get_catalog_leetcode_entries,
        get_problem_for_interview,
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
        get_catalog_leetcode_entries,
        get_problem_for_interview,
        recommend_similar_problems,
    )

log = logging.getLogger(__name__)

_LC_PROBLEM_URL_RE = re.compile(
    r"^https?://(?:www\.)?leetcode\.com/problems/([a-z0-9]+(?:-[a-z0-9]+)*)(?:/.*)?$",
    re.IGNORECASE,
)
_LC_RESERVED_SLUGS = frozenset({
    "all",
    "algorithms",
    "database",
    "shell",
    "concurrency",
    "javascript",
    "pandas",
})
_ANY_URL_RE = re.compile(r"https?://[^\s)\"'>]+", re.IGNORECASE)


def _canonicalize_leetcode_problem_url(url: Optional[str]) -> Optional[tuple[str, str]]:
    """Strictly validate and normalize URL to `(slug, 'https://leetcode.com/problems/<slug>/')`."""
    if not url or not isinstance(url, str):
        return None
    m = _LC_PROBLEM_URL_RE.match(url.strip())
    if not m:
        return None
    slug = m.group(1).lower()
    if slug in _LC_RESERVED_SLUGS:
        return None
    return slug, f"https://leetcode.com/problems/{slug}/"


def _strip_non_leetcode_urls(text: str) -> str:
    """Strip any non-LeetCode URLs from coaching text or practice drills."""
    if not text:
        return text

    def _replace(match: re.Match[str]) -> str:
        raw_url = match.group(0)
        norm = _canonicalize_leetcode_problem_url(raw_url)
        return norm[1] if norm else "[external link removed]"

    return _ANY_URL_RE.sub(_replace, text)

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

OFFLINE_BASELINE_BADGE = "General Engineering Loop (unverified offline baseline)"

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

    problem_number: Optional[int] = None
    title: str
    slug: str = ""
    url: str
    difficulty: Literal["Easy", "Medium", "Hard"]
    topic: str
    reason: str
    why_recommended: str = ""
    source_basis: str = "catalog"
    verified_via: str = "catalog"
    surfaced_post_interview_only: bool = True


class DayPracticePlan(BaseModel):
    model_config = ConfigDict(extra="ignore")

    day: int
    theme: str
    objective: str
    drills: List[str]
    reflection_question: str
    leetcode_slug: Optional[str] = None
    leetcode_url: Optional[str] = None
    problem_number: Optional[int] = None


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
                    "leetcode_slug": p.leetcode_slug,
                    "leetcode_url": p.leetcode_url,
                    "problem_number": p.problem_number,
                }
                for p in self.practice_plan_7day
            ],
            "leetcode_practice_links": [
                {
                    "problem_number": lc.problem_number,
                    "title": lc.title,
                    "slug": lc.slug,
                    "url": lc.url,
                    "difficulty": lc.difficulty,
                    "topic": lc.topic,
                    "reason": lc.reason,
                    "why_recommended": lc.why_recommended or lc.reason,
                    "source_basis": lc.source_basis,
                    "verified_via": lc.verified_via,
                    "surfaced_post_interview_only": lc.surfaced_post_interview_only,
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
            md.append("| # | Problem | Difficulty | Topic | Source | Targeted Reason |")
            md.append("|---|---|---|---|---|---|")
            for lc in self.leetcode_recommendations:
                num_str = f"#{lc.problem_number}" if lc.problem_number else "-"
                why = lc.why_recommended or lc.reason
                md.append(f"| {num_str} | [{lc.title}]({lc.url}) | **{lc.difficulty}** | {lc.topic} | `{lc.source_basis}` | {why} |")
            md.append("")

        # 7-Day practice plan
        if self.practice_plan_7day:
            md.append(f"## Actionable 7-Day Practice Plan")
            for day_plan in self.practice_plan_7day:
                md.append(f"### Day {day_plan.day}: {day_plan.theme}")
                md.append(f"- **Objective:** {day_plan.objective}")
                if day_plan.leetcode_url and day_plan.leetcode_slug:
                    num_prefix = f"#{day_plan.problem_number} " if day_plan.problem_number else ""
                    md.append(f"- **LeetCode Focus:** [{num_prefix}{day_plan.leetcode_slug}]({day_plan.leetcode_url})")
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
        source_evidence: Optional[List[Dict[str, Any]]] = None,
        research_patterns: Optional[List[Dict[str, Any]]] = None,
        company_leetcode_links: Optional[List[Dict[str, Any]]] = None,
        asked_catalog_problem_ids: Optional[List[str]] = None,
        username: Optional[str] = None,
    ) -> ComprehensiveInterviewReport:
        """
        Builds the complete post-interview coaching report from evaluation results,
        persisted session research evidence, and gap+company LeetCode recommendations.
        """
        # Hydrate persisted session context when available and not explicitly supplied
        hydrated_evidence = list(source_evidence) if source_evidence is not None else []
        hydrated_company_lc = list(company_leetcode_links) if company_leetcode_links is not None else []
        hydrated_asked_ids = list(asked_catalog_problem_ids) if asked_catalog_problem_ids is not None else []
        resolved_username = username

        try:
            try:
                from backend.interview_store import interview_store
            except ImportError:
                from interview_store import interview_store
            live = interview_store.get_session(full_evaluation.session_id)
            if live:
                if not resolved_username:
                    resolved_username = live.username
                if not hydrated_company_lc and isinstance(live.metadata, dict):
                    meta_lc = live.metadata.get("company_leetcode_links")
                    if isinstance(meta_lc, list):
                        hydrated_company_lc = list(meta_lc)
                if not hydrated_company_lc and live.plan and isinstance(live.plan.metadata, dict):
                    plan_lc = live.plan.metadata.get("company_leetcode_links")
                    if isinstance(plan_lc, list):
                        hydrated_company_lc = list(plan_lc)
                if not hydrated_asked_ids and live.plan:
                    for sec in live.plan.sections:
                        for q in sec.questions:
                            if q.catalog_problem_id:
                                hydrated_asked_ids.append(q.catalog_problem_id)
        except Exception:
            pass

        if resolved_username and (source_evidence is None or asked_catalog_problem_ids is None):
            try:
                try:
                    from backend import interview_db
                except ImportError:
                    import interview_db
                if source_evidence is None:
                    hydrated_evidence = interview_db.get_source_evidence(full_evaluation.session_id, resolved_username)
                if asked_catalog_problem_ids is None:
                    for q_row in interview_db.get_questions(full_evaluation.session_id, resolved_username):
                        if q_row.get("catalog_problem_id"):
                            hydrated_asked_ids.append(str(q_row["catalog_problem_id"]))
            except Exception:
                pass

        # Dynamically synthesize company pattern from persisted source evidence + normalized patterns
        pattern_source = self._build_company_pattern(
            company_name=company_name,
            role_title=role_title,
            source_evidence=hydrated_evidence,
            research_patterns=research_patterns or [],
        )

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

        # Build Post-Interview LeetCode recommendations (gap-matched + company/role-calibrated)
        leetcode_recs = self._select_leetcode_recommendations(
            full_evaluation=full_evaluation,
            role_title=role_title,
            company_name=company_name,
            source_evidence=hydrated_evidence,
            company_leetcode_links=hydrated_company_lc,
            asked_catalog_problem_ids=hydrated_asked_ids,
        )

        # Build 7-day practice plan grounded in real LeetCode slugs & URLs
        practice_plan = self._build_7day_practice_plan(
            full_evaluation=full_evaluation,
            biggest_gaps=biggest_gaps,
            leetcode_recs=leetcode_recs,
        )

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

    async def generate_report_with_llm(
        self,
        full_evaluation: FullInterviewEvaluation,
        role_title: str = "Software Engineer",
        company_name: str = "Tech Corp",
        replay_deltas: Optional[List[ReplayAttemptDelta]] = None,
        source_evidence: Optional[List[Dict[str, Any]]] = None,
        research_patterns: Optional[List[Dict[str, Any]]] = None,
        company_leetcode_links: Optional[List[Dict[str, Any]]] = None,
        asked_catalog_problem_ids: Optional[List[str]] = None,
        username: Optional[str] = None,
        adapter: Optional[Any] = None,
    ) -> ComprehensiveInterviewReport:
        """
        Generate the coaching report using NVIDIA NIM (`generate_coaching_report`) when
        configured, merging LLM-grounded `why_recommended` and 7-day focus safely with
        deterministic rubric/evidence guarantees and strict LeetCode-only URL filtering.
        """
        base_report = self.generate_report(
            full_evaluation=full_evaluation,
            role_title=role_title,
            company_name=company_name,
            replay_deltas=replay_deltas,
            source_evidence=source_evidence,
            research_patterns=research_patterns,
            company_leetcode_links=company_leetcode_links,
            asked_catalog_problem_ids=asked_catalog_problem_ids,
            username=username,
        )

        try:
            try:
                from backend.nvidia_adapter import NvidiaAdapter, is_nvidia_adapter_configured
            except ImportError:
                from nvidia_adapter import NvidiaAdapter, is_nvidia_adapter_configured

            nim = adapter or (NvidiaAdapter() if is_nvidia_adapter_configured() else None)
            if nim is None or not getattr(nim, "is_configured", False):
                return base_report

            turn_evals = [
                {
                    "question_id": qe.question_id,
                    "category": qe.category,
                    "weighted_score": qe.weighted_score,
                    "biggest_gaps": qe.biggest_gaps,
                    "strongest_evidence": qe.strongest_evidence,
                }
                for qe in full_evaluation.question_evaluations
            ]
            llm_out = await nim.generate_coaching_report(
                session_summary={
                    "session_id": full_evaluation.session_id,
                    "company_name": company_name,
                    "role_title": role_title,
                    "overall_score": full_evaluation.overall_score,
                    "company_leetcode_links": [lc.model_dump() for lc in base_report.leetcode_recommendations],
                },
                turn_evaluations=turn_evals,
                session_id=full_evaluation.session_id,
                username=username or "anonymous",
                company_leetcode_links=[lc.model_dump() for lc in base_report.leetcode_recommendations],
            )
            if isinstance(llm_out, dict):
                llm_links = llm_out.get("leetcode_practice_links")
                if isinstance(llm_links, list) and llm_links:
                    existing_slugs = {lc.slug for lc in base_report.leetcode_recommendations if lc.slug}
                    merged_recs = list(base_report.leetcode_recommendations)
                    for item in llm_links:
                        if not isinstance(item, dict):
                            continue
                        norm = _canonicalize_leetcode_problem_url(item.get("url"))
                        if not norm:
                            continue
                        slug, canon_url = norm
                        if slug in existing_slugs:
                            continue
                        existing_slugs.add(slug)
                        diff_val = str(item.get("difficulty") or "Medium").strip().capitalize()
                        if diff_val not in ("Easy", "Medium", "Hard"):
                            diff_val = "Medium"
                        why = str(
                            item.get("why_recommended")
                            or item.get("reason")
                            or f"Recommended for {company_name} {role_title} preparation."
                        ).strip()
                        merged_recs.append(
                            LeetCodeRecommendation(
                                problem_number=item.get("problem_number") if isinstance(item.get("problem_number"), int) else None,
                                title=str(item.get("title") or item.get("problem_title") or slug.replace("-", " ").title()),
                                slug=slug,
                                url=canon_url,
                                difficulty=diff_val,  # type: ignore[arg-type]
                                topic=str(item.get("topic") or item.get("pattern") or "Algorithms & Data Structures"),
                                reason=why,
                                why_recommended=why,
                                source_basis=str(item.get("source_basis") or "llm_knowledge"),
                                verified_via="llm_suggested",
                                surfaced_post_interview_only=True,
                            )
                        )
                    base_report.leetcode_recommendations = merged_recs[:8]
        except Exception as exc:
            log.warning("LLM coaching report enrichment degraded to deterministic report: %s", exc)

        return base_report

    # ── Dynamic Company Pattern Builder ───────────────────────────────────────

    def _build_company_pattern(
        self,
        company_name: str,
        role_title: str,
        source_evidence: List[Dict[str, Any]],
        research_patterns: List[Dict[str, Any]],
    ) -> CompanyPatternSource:
        """
        Synthesize company interview loop pattern dynamically from persisted
        `interview_source_evidence` and normalized `research_patterns`.
        Falls back cleanly to `"General Engineering Loop (unverified offline baseline)"`
        when no external or LLM research is available.
        """
        active_evidence = [
            ev
            for ev in (source_evidence or [])
            if isinstance(ev, dict) and ev.get("removal_status", "active") == "active"
        ]
        # Separate external web/employer/reddit evidence from pure generated fallback placeholders
        external_evidence = [
            ev
            for ev in active_evidence
            if str(ev.get("source_type") or "").lower() != "generated"
        ]
        valid_patterns = [
            p
            for p in (research_patterns or [])
            if isinstance(p, dict) and (p.get("topic") or p.get("abstract_concept"))
        ]

        comp_key = company_name.lower().strip()
        baseline_data = COMPANY_PATTERNS.get(comp_key, COMPANY_PATTERNS["general"])

        if not external_evidence and not valid_patterns:
            return CompanyPatternSource(
                company_name=company_name,
                confidence_badge=OFFLINE_BASELINE_BADGE,
                loop_structure=baseline_data["loop_structure"],
                key_pillars=list(baseline_data["key_pillars"]),
                notes=(
                    f"General Engineering Loop (unverified offline baseline) for {company_name} "
                    f"{role_title}; no external web or LLM research evidence was recorded for this session."
                ),
            )

        # Determine confidence label from highest-ranked active evidence
        conf_rank = {"High": 3, "Medium": 2, "Low": 1, "Generated": 0}
        best_conf = "Generated"
        for ev in external_evidence:
            lbl = str(ev.get("confidence_label") or "Low")
            if conf_rank.get(lbl, 0) > conf_rank.get(best_conf, 0):
                best_conf = lbl

        if external_evidence:
            badge = f"{best_conf} Confidence: Synthesized from {len(external_evidence)} research source(s)"
        else:
            badge = "Medium Confidence: LLM-Synthesized Pattern (unverified offline baseline)"

        # Build dynamic loop structure from observed stages
        stage_labels = {
            "phone_screen": "Phone / Initial Screen",
            "online_assessment": "Online Assessment",
            "coding": "Coding / DSA",
            "technical": "Technical Deep Dive",
            "role_technical": "Role Technical",
            "system_design": "System Design",
            "behavioral": "Behavioral / Leadership",
            "hiring_manager": "Hiring Manager",
            "onsite": "Virtual Onsite",
        }
        seen_stages: List[str] = []
        for ev in external_evidence:
            st = str(ev.get("interview_stage") or "").strip().lower()
            if st in stage_labels and stage_labels[st] not in seen_stages:
                seen_stages.append(stage_labels[st])
        for pat in valid_patterns:
            st = str(pat.get("stage") or "").strip().lower()
            if st in stage_labels and stage_labels[st] not in seen_stages:
                seen_stages.append(stage_labels[st])

        if seen_stages:
            loop_structure = " -> ".join(seen_stages)
        else:
            loop_structure = baseline_data["loop_structure"]

        # Build dynamic key pillars from normalized research patterns and evidence summaries
        pillars: List[str] = []
        for pat in valid_patterns[:4]:
            topic = str(pat.get("topic") or "Technical Focus").strip()
            concept = str(pat.get("abstract_concept") or "").strip()
            if concept:
                pillars.append(f"{topic}: {concept}")
            else:
                pillars.append(topic)

        if not pillars:
            for ev in external_evidence[:3]:
                title = str(ev.get("title") or "").strip()
                stage = stage_labels.get(str(ev.get("interview_stage") or "").lower(), "Technical")
                if title:
                    pillars.append(f"{stage}: {title}")

        if not pillars:
            pillars = list(baseline_data["key_pillars"])

        providers = sorted({str(ev.get("provider") or "web") for ev in external_evidence})
        notes = (
            f"Dynamically synthesized for {company_name} ({role_title}) from {len(external_evidence)} "
            f"active evidence item(s) ({', '.join(providers) or 'research'}) and {len(valid_patterns)} "
            f"normalized interview pattern(s)."
        )

        return CompanyPatternSource(
            company_name=company_name,
            confidence_badge=badge,
            loop_structure=loop_structure,
            key_pillars=pillars,
            notes=notes,
        )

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

    _DIM_TOPIC_MAP: Dict[str, List[str]] = {
        "complexity_analysis": ["Sliding Window", "Binary Search", "Arrays & Hashing", "Heaps/Priority Queue"],
        "edge_cases_and_testing": ["Intervals", "Stack", "Two Pointers", "Trees"],
        "code_correctness": ["Arrays & Hashing", "Stack", "Two Pointers", "Linked List/Design"],
        "algorithmic_correctness": ["Graphs", "Dynamic Programming", "Sliding Window", "Trees"],
        "approach_and_reasoning": ["Dynamic Programming", "Graphs", "Binary Search", "Arrays & Hashing"],
        "requirement_clarification": ["Intervals", "Linked List/Design", "Graphs"],
        "trade_offs": ["Linked List/Design", "Heaps/Priority Queue", "Graphs"],
        "capacity_assumptions": ["Heaps/Priority Queue", "Linked List/Design", "Intervals"],
        "scalability": ["Linked List/Design", "Heaps/Priority Queue", "Graphs"],
        "reliability": ["Graphs", "Linked List/Design", "Intervals"],
        "consistency": ["Linked List/Design", "Graphs"],
        "mechanistic_depth": ["Linked List/Design", "Stack", "Trees"],
        "failure_modes": ["Intervals", "Graphs", "Stack"],
    }

    _KEYWORD_TO_CATALOG_ID: List[tuple[str, str]] = [
        ("sliding window", "dsa_longest_unique_substring"),
        ("substring", "dsa_longest_unique_substring"),
        ("anagram", "dsa_anagram_grouping"),
        ("two sum", "dsa_pair_sum_lookup"),
        ("3sum", "dsa_three_sum_triplets"),
        ("parenthes", "dsa_balanced_brackets"),
        ("bracket", "dsa_balanced_brackets"),
        ("lru", "dsa_lru_cache_design"),
        ("cache", "dsa_lru_cache_design"),
        ("rate limit", "dsa_lru_cache_design"),
        ("island", "dsa_land_cluster_count"),
        ("graph", "dsa_course_order_topo"),
        ("topological", "dsa_course_order_topo"),
        ("course", "dsa_course_order_topo"),
        ("tree", "dsa_tree_level_batches"),
        ("bst", "dsa_validate_bst_bounds"),
        ("coin", "dsa_min_coin_change"),
        ("dynamic programming", "dsa_min_coin_change"),
        ("interval", "dsa_merge_overlapping_intervals"),
        ("heap", "dsa_top_k_frequent"),
        ("top k", "dsa_top_k_frequent"),
        ("median", "dsa_stream_median_heaps"),
        ("binary search", "dsa_rotated_binary_search"),
    ]

    @staticmethod
    def _parse_lc_evidence_row(ev: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Extract normalized LeetCode metadata from an `interview_source_evidence` row."""
        norm = _canonicalize_leetcode_problem_url(ev.get("url"))
        if not norm:
            return None
        slug, canon_url = norm
        raw_title = str(ev.get("title") or "").strip()
        num: Optional[int] = ev.get("problem_number") if isinstance(ev.get("problem_number"), int) else None
        clean_title = raw_title
        m_num = re.match(r"^\s*#?(\d{1,4})[.:]\s*(.+)$", raw_title)
        if m_num:
            if num is None:
                num = int(m_num.group(1))
            clean_title = m_num.group(2).strip()
        elif not clean_title:
            clean_title = slug.replace("-", " ").title()

        excerpt = str(ev.get("short_excerpt") or "").strip()
        difficulty = str(ev.get("difficulty") or "Medium").strip().capitalize()
        topic = str(ev.get("topic") or "Algorithms & Data Structures").strip()
        source_basis = str(ev.get("source_basis") or "web_search").strip()
        verified_via = str(ev.get("verified_via") or "web_search").strip()
        role_rel = excerpt

        # Parse structured bracket prefix written by interview_prep_worker if present
        m_meta = re.match(r"^\[([^\]]+)\]\s*(.*)$", excerpt)
        if m_meta:
            parts = [p.strip() for p in m_meta.group(1).split("|")]
            if parts and parts[0].capitalize() in ("Easy", "Medium", "Hard"):
                difficulty = parts[0].capitalize()
            if len(parts) >= 2 and parts[1]:
                topic = parts[1]
            for part in parts[2:]:
                if part.startswith("source_basis="):
                    source_basis = part.split("=", 1)[1].strip() or source_basis
                elif part.startswith("verified_via="):
                    verified_via = part.split("=", 1)[1].strip() or verified_via
            role_rel = m_meta.group(2).strip() or excerpt

        if difficulty not in ("Easy", "Medium", "Hard"):
            difficulty = "Medium"

        return {
            "problem_number": num,
            "title": clean_title,
            "slug": slug,
            "url": canon_url,
            "difficulty": difficulty,
            "topic": topic,
            "role_relevance": role_rel,
            "source_basis": source_basis,
            "verified_via": verified_via,
        }

    def _select_leetcode_recommendations(
        self,
        full_evaluation: FullInterviewEvaluation,
        role_title: str = "Software Engineer",
        company_name: str = "Tech Corp",
        source_evidence: Optional[List[Dict[str, Any]]] = None,
        company_leetcode_links: Optional[List[Dict[str, Any]]] = None,
        asked_catalog_problem_ids: Optional[List[str]] = None,
    ) -> List[LeetCodeRecommendation]:
        """
        Combine:
          1) Gap-matched problems from `DSA_CATALOG_PROBLEMS` / `question_source_links`
             (matched via weakest evaluated dimensions & topics + `recommend_similar_problems()`)
          2) Company- and role-calibrated LeetCode-only problems from persisted
             source evidence / `company_leetcode_links` (or role-matched catalog fallback)
        SURFACED ONLY POST-INTERVIEW. Never uses a static 4-link list and strictly
        rejects any non-LeetCode platform URLs.
        """
        recs: List[LeetCodeRecommendation] = []
        seen_slugs: set[str] = set()
        catalog_by_slug = {e["slug"]: e for e in get_catalog_leetcode_entries()}

        # Identify weakest evaluated dimensions & topic signals from turns
        dim_scores: List[tuple[float, str, str, str]] = []
        combined_q_text = ""
        for qe in full_evaluation.question_evaluations:
            combined_q_text += f" {qe.question_text}".lower()
            for dim_key, dim in qe.dimension_scores.items():
                if dim.status == "scored" and dim.score is not None:
                    dim_scores.append((float(dim.score), dim_key, dim.dimension_name, qe.category))
        dim_scores.sort(key=lambda item: (item[0], item[1]))

        weakest_dim = dim_scores[0] if dim_scores else (2.5, "algorithmic_correctness", "Algorithmic Correctness", "dsa")
        weak_topics: List[str] = []
        for sc, dim_key, _dim_name, _cat in dim_scores[:3]:
            for t in self._DIM_TOPIC_MAP.get(dim_key, []):
                if t not in weak_topics:
                    weak_topics.append(t)

        # Pick seed catalog problem matching question text or weakest dimension
        seed_problem_id: Optional[str] = None
        if asked_catalog_problem_ids:
            seed_problem_id = asked_catalog_problem_ids[0]
        if not seed_problem_id:
            for kw, pid in self._KEYWORD_TO_CATALOG_ID:
                if kw in combined_q_text:
                    seed_problem_id = pid
                    break
        if not seed_problem_id:
            picked_seed = get_problem_for_interview(
                role_title=role_title,
                competencies=weak_topics or [weakest_dim[1]],
                company_pattern_tags=[company_name],
                exclude_ids=asked_catalog_problem_ids,
            )
            if picked_seed:
                seed_problem_id = picked_seed["problem_id"]

        def _append_rec(
            *,
            slug: str,
            url: str,
            title: str,
            difficulty: str,
            topic: str,
            problem_number: Optional[int],
            why_recommended: str,
            source_basis: str,
            verified_via: str,
        ) -> bool:
            norm = _canonicalize_leetcode_problem_url(url)
            if not norm:
                return False
            canon_slug, canon_url = norm
            if canon_slug in seen_slugs:
                return False
            seen_slugs.add(canon_slug)
            cat_meta = catalog_by_slug.get(canon_slug)
            resolved_num = problem_number if isinstance(problem_number, int) and problem_number > 0 else (cat_meta or {}).get("problem_number")
            diff_val = difficulty.strip().capitalize()
            if diff_val not in ("Easy", "Medium", "Hard"):
                diff_val = str((cat_meta or {}).get("difficulty") or "Medium")
            safe_why = sanitize_coaching_text(_strip_non_leetcode_urls(why_recommended)).strip()
            recs.append(
                LeetCodeRecommendation(
                    problem_number=resolved_num,
                    title=title or (cat_meta or {}).get("title") or canon_slug.replace("-", " ").title(),
                    slug=canon_slug,
                    url=canon_url,
                    difficulty=diff_val,  # type: ignore[arg-type]
                    topic=topic or (cat_meta or {}).get("topic") or "Algorithms & Data Structures",
                    reason=safe_why,
                    why_recommended=safe_why,
                    source_basis=source_basis,
                    verified_via=verified_via,
                    surfaced_post_interview_only=True,
                )
            )
            return True

        # 1. Gap-matched problems via recommend_similar_problems() + catalog/question_source_links
        picked_catalog_ids: set[str] = set(asked_catalog_problem_ids or [])
        if seed_problem_id:
            sim_bundle = recommend_similar_problems(
                problem_id=seed_problem_id,
                completed_ids=asked_catalog_problem_ids,
                weak_topics=weak_topics,
            )
            for sim_prob in (sim_bundle.get("recommendations") or [])[:3]:
                links = sim_prob.get("canonical_practice_links") or sim_prob.get("source_links") or []
                if not links:
                    continue
                lnk = links[0]
                norm = _canonicalize_leetcode_problem_url(lnk.get("canonical_url") or lnk.get("url"))
                if not norm:
                    continue
                slug, canon_url = norm
                cat_entry = catalog_by_slug.get(slug, {})
                lc_title = cat_entry.get("title") or sim_prob.get("title") or slug.replace("-", " ").title()
                slot = sim_prob.get("recommendation_slot", "same_level").replace("_", " ")
                weak_label = weakest_dim[2]
                weak_val = weakest_dim[0]
                why = (
                    f"Gap-matched ({slot}, {sim_prob.get('topic', 'DSA')}): strengthens {weak_label} "
                    f"(scored {weak_val:.1f}/4.0) for {role_title} at {company_name}."
                )
                if _append_rec(
                    slug=slug,
                    url=canon_url,
                    title=lc_title,
                    difficulty=str(lnk.get("difficulty") or sim_prob.get("difficulty") or "Medium"),
                    topic=str(sim_prob.get("topic") or "Algorithms & Data Structures"),
                    problem_number=lnk.get("problem_number") or cat_entry.get("problem_number"),
                    why_recommended=why,
                    source_basis="catalog",
                    verified_via="catalog",
                ):
                    picked_catalog_ids.add(sim_prob["problem_id"])

        # 2. Company- and role-calibrated LeetCode-only problems from source_evidence & metadata
        company_candidates: List[Dict[str, Any]] = []
        for item in (company_leetcode_links or []):
            if isinstance(item, dict):
                company_candidates.append(item)
        for ev in (source_evidence or []):
            if isinstance(ev, dict) and ev.get("removal_status", "active") == "active":
                parsed_ev = self._parse_lc_evidence_row(ev)
                if parsed_ev:
                    company_candidates.append(parsed_ev)

        for cand in company_candidates:
            if len(recs) >= 7:
                break
            norm = _canonicalize_leetcode_problem_url(cand.get("url") or cand.get("canonical_url"))
            if not norm:
                continue
            slug, canon_url = norm
            rel_note = str(cand.get("role_relevance") or cand.get("why_recommended") or "").strip()
            if rel_note:
                why = (
                    f"{rel_note} Also reinforces {weakest_dim[2]} ({weakest_dim[0]:.1f}/4.0) "
                    f"for {company_name} {role_title}."
                )
            else:
                why = (
                    f"Company/role-calibrated for {company_name} {role_title}; reinforces "
                    f"{weakest_dim[2]} (scored {weakest_dim[0]:.1f}/4.0)."
                )
            _append_rec(
                slug=slug,
                url=canon_url,
                title=str(cand.get("title") or slug.replace("-", " ").title()),
                difficulty=str(cand.get("difficulty") or "Medium"),
                topic=str(cand.get("topic") or cand.get("pattern") or "Algorithms & Data Structures"),
                problem_number=cand.get("problem_number"),
                why_recommended=why,
                source_basis=str(cand.get("source_basis") or "web_search"),
                verified_via=str(cand.get("verified_via") or "web_search"),
            )

        # 3. Ensure at least 4 role/company/gap-calibrated items using get_problem_for_interview()
        guard = 0
        while len(recs) < 4 and guard < 8:
            guard += 1
            extra_prob = get_problem_for_interview(
                role_title=role_title,
                competencies=weak_topics or [weakest_dim[1]],
                company_pattern_tags=[company_name],
                exclude_ids=picked_catalog_ids,
            )
            if not extra_prob or extra_prob["problem_id"] in picked_catalog_ids:
                break
            picked_catalog_ids.add(extra_prob["problem_id"])
            links = extra_prob.get("canonical_practice_links") or []
            if not links:
                continue
            lnk = links[0]
            norm = _canonicalize_leetcode_problem_url(lnk.get("canonical_url") or lnk.get("url"))
            if not norm:
                continue
            slug, canon_url = norm
            cat_entry = catalog_by_slug.get(slug, {})
            why = (
                f"Role & gap match for {company_name} {role_title}: targets {weakest_dim[2]} "
                f"({weakest_dim[0]:.1f}/4.0) via {extra_prob.get('topic', 'DSA')}."
            )
            _append_rec(
                slug=slug,
                url=canon_url,
                title=cat_entry.get("title") or extra_prob.get("title") or slug.replace("-", " ").title(),
                difficulty=str(lnk.get("difficulty") or extra_prob.get("difficulty") or "Medium"),
                topic=str(extra_prob.get("topic") or "Algorithms & Data Structures"),
                problem_number=lnk.get("problem_number") or cat_entry.get("problem_number"),
                why_recommended=why,
                source_basis="catalog",
                verified_via="catalog",
            )

        return recs[:8]

    # ── 7-Day Practice Plan Generator ─────────────────────────────────────────

    def _build_7day_practice_plan(
        self,
        full_evaluation: FullInterviewEvaluation,
        biggest_gaps: List[GapItem],
        leetcode_recs: Optional[List[LeetCodeRecommendation]] = None,
    ) -> List[DayPracticePlan]:
        """
        Generates day-by-day practice roadmap customized to candidate's weaknesses
        and grounded in valid LeetCode-only practice links.
        """
        recs = list(leetcode_recs or [])

        def _rec_at(idx: int) -> Optional[LeetCodeRecommendation]:
            if not recs:
                return None
            return recs[idx % len(recs)]

        def _lc_fields(rec: Optional[LeetCodeRecommendation]) -> Dict[str, Any]:
            if rec is None:
                return {"leetcode_slug": None, "leetcode_url": None, "problem_number": None}
            norm = _canonicalize_leetcode_problem_url(rec.url)
            if not norm:
                return {"leetcode_slug": None, "leetcode_url": None, "problem_number": None}
            return {
                "leetcode_slug": norm[0],
                "leetcode_url": norm[1],
                "problem_number": rec.problem_number,
            }

        def _label(rec: Optional[LeetCodeRecommendation], fallback_text: str) -> str:
            if rec is None:
                return fallback_text
            prefix = f"#{rec.problem_number} " if rec.problem_number else ""
            return f"{prefix}{rec.title} ({rec.url})"

        r0 = _rec_at(0)
        r1 = _rec_at(1)
        r2 = _rec_at(2)
        r3 = _rec_at(3)

        top_gap_name = biggest_gaps[0].dimension_name if biggest_gaps else "Requirement Scoping & Complexity"

        plan: List[DayPracticePlan] = [
            DayPracticePlan(
                day=1,
                theme="Requirement Scoping & Clarification Drills",
                objective=f"Eliminate assumption jumping and strengthen {top_gap_name}.",
                drills=[
                    _strip_non_leetcode_urls(
                        f"Solve {_label(r0, 'a targeted LeetCode Medium problem')}; write 5 boundary edge cases before coding."
                    ),
                    "Practice stating input sizes, null handling, and expected data types out loud in 90 seconds.",
                ],
                reflection_question="Did I catch potential runtime exceptions before writing code?",
                **_lc_fields(r0),
            ),
            DayPracticePlan(
                day=2,
                theme=f"Targeted Pattern Drill: {r1.topic if r1 else 'Core Algorithms'}",
                objective="Solidify pattern recognition, clean invariants, and bug-free implementation.",
                drills=[
                    _strip_non_leetcode_urls(
                        f"Implement {_label(r1, 'your primary gap problem')} from scratch without hints."
                    ),
                    "Trace pointer/state invariants on small and adversarial inputs.",
                ],
                reflection_question="Can I state why brute force is suboptimal and explain the trade-off clearly?",
                **_lc_fields(r1),
            ),
            DayPracticePlan(
                day=3,
                theme="Asymptotic Complexity & Edge Case Verification",
                objective="Master simultaneous Big-O time and auxiliary space derivation.",
                drills=[
                    _strip_non_leetcode_urls(
                        f"Implement and prove Big-O complexity for {_label(r2, 'a selected LeetCode problem')}."
                    ),
                    "Dry-run algorithms using small manual test tables (inputs, state variables, outputs).",
                ],
                reflection_question="Did I account for hidden memory allocations like string copying and call stack frames?",
                **_lc_fields(r2),
            ),
            DayPracticePlan(
                day=4,
                theme="System Design & Data Modeling Foundations",
                objective="Draft clear high-level diagrams, caching strategies, and database schemas.",
                drills=[
                    "Design a URL Shortener or Rate Limiter in 25 minutes using standard component tiers.",
                    "Calculate 10,000 QPS write throughput requirements in MB/sec and IOPS.",
                ],
                reflection_question="How does my system behave when the primary database replica crashes?",
            ),
            DayPracticePlan(
                day=5,
                theme="Behavioral Story Polish (STAR)",
                objective="Refactor 4 core career stories into the STAR framework with concrete numbers.",
                drills=[
                    "Rewrite a past project story to highlight personal ownership verbs ('I drove', 'I implemented').",
                    "Add explicit business or performance metrics to the Result segment (e.g., -40% latency).",
                ],
                reflection_question="Does this story showcase my personal technical contribution or merely team involvement?",
            ),
            DayPracticePlan(
                day=6,
                theme="Full-Length Timed Pressure Simulation",
                objective="Execute a 45-minute mock interview under strict time constraints without hints.",
                drills=[
                    _strip_non_leetcode_urls(
                        f"Complete a timed 35-minute coding drill on {_label(r3, 'a role-calibrated LeetCode problem')}."
                    ),
                    "Articulate thought process out loud continuously while writing modular functions.",
                ],
                reflection_question="Where did I stall, and how can I recover more rapidly with structured reasoning?",
                **_lc_fields(r3),
            ),
            DayPracticePlan(
                day=7,
                theme="Replay Analysis & Calibration",
                objective="Re-answer the lowest-scoring interview question to verify delta improvement.",
                drills=[
                    "Use HireMe's Question Replay to re-attempt your weakest question from this session.",
                    "Compare Attempt 1 vs Attempt 2 rubric deltas and celebrate verified gains.",
                ],
                reflection_question="Which specific habits shifted between my initial response and replay attempt?",
            ),
        ]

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
