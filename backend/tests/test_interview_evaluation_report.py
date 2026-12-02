"""
Unit tests for AI Interview Evaluation & Coaching Report Engine
==============================================================
Validates:
1. 0-4 anchored rubrics and category dimension structures
2. Strict DSA weights (sum = 100%)
3. Deterministic code overrides (capping correctness when tests fail)
4. Low transcription confidence (<0.55) masking as 'not_scorable'
5. Second validation pass triggers and audit reconciliation
6. Readiness band mapping and anti-hiring-chance guardrail
7. Coaching report generation with evidence quotes, gaps, and DSA results
8. Post-interview LeetCode recommendations & 7-day practice plan
9. Company pattern source badges and limitations disclaimer
10. Question replay comparison deltas
"""
import asyncio
import re
from unittest.mock import MagicMock
import pytest
from backend.interview_evaluator import (
    RUBRIC_ANCHORS,
    DSA_FIXED_WEIGHTS,
    BEHAVIORAL_DIMENSIONS,
    TECHNICAL_KNOWLEDGE_DIMENSIONS,
    SYSTEM_DESIGN_DIMENSIONS,
    TRANSCRIPTION_CONFIDENCE_THRESHOLD,
    get_readiness_band,
    DimensionScore,
    DeterministicCodeResult,
    InterviewEvaluator,
)
from backend.interview_report import (
    InterviewReportGenerator,
    QuestionReplayManager,
    ComprehensiveInterviewReport,
    sanitize_coaching_text,
    COMPANY_PATTERNS,
    LEETCODE_DATABASE,
)


# ── 1. Rubric Anchors & Category Dimension Specifications ─────────────────────

def test_rubric_anchors_spec():
    assert len(RUBRIC_ANCHORS) == 5
    assert RUBRIC_ANCHORS[0] == "No usable evidence or fundamentally incorrect"
    assert RUBRIC_ANCHORS[1] == "Major errors; substantial prompting required"
    assert RUBRIC_ANCHORS[2] == "Partially correct; material gaps"
    assert RUBRIC_ANCHORS[3] == "Correct at expected level with minor gaps"
    assert RUBRIC_ANCHORS[4] == "Strong, precise, independent and well reasoned"


def test_dsa_fixed_weights_sum_to_one():
    expected_weights = {
        "requirement_clarification": 0.05,
        "approach_and_reasoning": 0.20,
        "algorithmic_correctness": 0.30,
        "code_correctness": 0.20,
        "complexity_analysis": 0.10,
        "edge_cases_and_testing": 0.10,
        "communication": 0.05,
    }
    assert DSA_FIXED_WEIGHTS == expected_weights
    total_weight = sum(DSA_FIXED_WEIGHTS.values())
    assert pytest.approx(total_weight, 0.0001) == 1.0


def test_behavioral_dimensions_spec():
    dim_names = [d[0] for d in BEHAVIORAL_DIMENSIONS]
    assert "situation_context" in dim_names
    assert "candidate_responsibility" in dim_names
    assert "specific_actions" in dim_names
    assert "ownership" in dim_names
    assert "measurable_result" in dim_names
    assert "reflection" in dim_names
    assert "relevance_to_competency" in dim_names
    assert len(dim_names) == 7


def test_technical_knowledge_dimensions_spec():
    dim_names = [d[0] for d in TECHNICAL_KNOWLEDGE_DIMENSIONS]
    assert "conceptual_accuracy" in dim_names
    assert "mechanistic_depth" in dim_names
    assert "practical_example" in dim_names
    assert "failure_modes" in dim_names
    assert "trade_offs" in dim_names
    assert "terminology" in dim_names
    assert len(dim_names) == 6


def test_system_design_dimensions_spec():
    dim_names = [d[0] for d in SYSTEM_DESIGN_DIMENSIONS]
    expected = [
        "requirement_clarification",
        "capacity_assumptions",
        "api_and_data_model",
        "component_design",
        "scalability",
        "reliability",
        "consistency",
        "security_privacy",
        "observability",
        "cost",
        "trade_offs",
    ]
    for exp in expected:
        assert exp in dim_names
    assert len(dim_names) == 11


# ── 2. Readiness Bands & Anti-Hiring Chance Guardrail ──────────────────────────

def test_readiness_bands_mapping():
    assert get_readiness_band(0.0) == "Needs foundations"
    assert get_readiness_band(1.2) == "Needs foundations"
    assert get_readiness_band(1.49) == "Needs foundations"
    assert get_readiness_band(1.5) == "Developing"
    assert get_readiness_band(2.0) == "Developing"
    assert get_readiness_band(2.49) == "Developing"
    assert get_readiness_band(2.5) == "Interview-capable"
    assert get_readiness_band(3.0) == "Interview-capable"
    assert get_readiness_band(3.39) == "Interview-capable"
    assert get_readiness_band(3.4) == "Strong for expected level"
    assert get_readiness_band(4.0) == "Strong for expected level"


def test_anti_hiring_percentage_guardrail():
    raw_text = "You scored well and have an 85% chance of getting hired at Google!"
    sanitized = sanitize_coaching_text(raw_text)
    assert "85% chance of getting hired" not in sanitized
    assert "[Readiness Band Assessment]" in sanitized

    raw_text_2 = "Candidate has high probability of hire."
    sanitized_2 = sanitize_coaching_text(raw_text_2)
    assert "probability of hire" not in sanitized_2.lower()


# ── 3. Deterministic Overrides on Failed Code Tests ───────────────────────────

def test_deterministic_overrides_when_hidden_tests_fail():
    evaluator = InterviewEvaluator()

    # Create dummy dimensions where LLM/heuristics initially gave high scores
    dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code correctness",
            score=4.0,
            status="scored",
            weight=0.20,
            rubric_anchor=4,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic correctness",
            score=3.5,
            status="scored",
            weight=0.30,
            rubric_anchor=4,
        ),
    }

    # Code failed hidden tests
    code_result = DeterministicCodeResult(
        tests_passed=5,
        tests_total=5,
        hidden_tests_passed=2,
        hidden_tests_total=5,  # 3 hidden tests failed!
        all_passed=False,
        syntax_valid=True,
    )

    capped_dims, applied, reasons = evaluator.apply_deterministic_overrides(dims, code_result)

    assert applied is True
    assert len(reasons) > 0
    # Code correctness and algorithmic correctness must be capped at 2.0
    assert capped_dims["code_correctness"].score <= 2.0
    assert capped_dims["code_correctness"].rubric_anchor <= 2
    assert capped_dims["algorithmic_correctness"].score <= 2.0
    assert capped_dims["algorithmic_correctness"].rubric_anchor <= 2


def test_deterministic_overrides_when_zero_hidden_tests_pass():
    evaluator = InterviewEvaluator()

    dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code correctness",
            score=3.0,
            status="scored",
            weight=0.20,
            rubric_anchor=3,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic correctness",
            score=3.0,
            status="scored",
            weight=0.30,
            rubric_anchor=3,
        ),
    }

    code_result = DeterministicCodeResult(
        tests_passed=1,
        tests_total=1,
        hidden_tests_passed=0,
        hidden_tests_total=4,
        all_passed=False,
        syntax_valid=True,
    )

    capped_dims, applied, reasons = evaluator.apply_deterministic_overrides(dims, code_result)

    assert applied is True
    # Zero hidden tests passed caps both at 1.0
    assert capped_dims["code_correctness"].score <= 1.0
    assert capped_dims["algorithmic_correctness"].score <= 1.0


def test_deterministic_overrides_on_syntax_runtime_error():
    evaluator = InterviewEvaluator()

    dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code correctness",
            score=4.0,
            status="scored",
            weight=0.20,
            rubric_anchor=4,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic correctness",
            score=4.0,
            status="scored",
            weight=0.30,
            rubric_anchor=4,
        ),
    }

    code_result = DeterministicCodeResult(
        tests_passed=0,
        tests_total=3,
        hidden_tests_passed=0,
        hidden_tests_total=0,
        all_passed=False,
        syntax_valid=False,
        runtime_error="SyntaxError: invalid syntax on line 12",
    )

    capped_dims, applied, reasons = evaluator.apply_deterministic_overrides(dims, code_result)

    assert applied is True
    assert capped_dims["code_correctness"].score <= 1.0
    assert capped_dims["algorithmic_correctness"].score <= 2.0


# ── 4. Low Transcription Confidence Masking ───────────────────────────────────

def test_transcription_confidence_masking_dsa():
    evaluator = InterviewEvaluator()

    candidate_resp = (
        "I will use a hash map to store seen elements and their indices. "
        "Iterating through the array, if complement exists in the map, return indices. "
        "Time complexity is O(N) and space complexity is O(N)."
    )

    # Low audio confidence < 0.55
    res = evaluator.evaluate_question_answer(
        question_id="q_two_sum",
        question_text="Given an array of integers, return indices of the two numbers such that they add up to target.",
        candidate_response=candidate_resp,
        category="dsa",
        transcript_confidence=0.48,  # Below 0.55 threshold!
    )

    assert res.transcript_issue_flag is True
    assert "communication" in res.unscored_dimensions
    assert res.dimension_scores["communication"].status == "not_scorable"
    assert res.dimension_scores["communication"].score is None

    # Candidate should not receive a zero! The remaining scorable dimensions are renormalized
    assert res.weighted_score > 0.0


def test_user_flagged_transcript_masking():
    evaluator = InterviewEvaluator()

    res = evaluator.evaluate_question_answer(
        question_id="q_behavioral_1",
        question_text="Tell me about a time you resolved a major production outage.",
        candidate_response="I investigated logs, identified a database deadlock, and rolled back the release.",
        category="behavioral",
        transcript_confidence=0.85,
        user_flagged_transcript=True,  # User flagged microphone glitch
    )

    assert res.transcript_issue_flag is True
    assert len(res.unscored_dimensions) > 0


# ── 5. Second Validation Pass Triggers & Audit Reconciliation ──────────────────

def test_second_validation_pass_trigger_on_extreme_score():
    evaluator = InterviewEvaluator()

    # Empty response leads to weighted score = 0.0 (< 1.0)
    res = evaluator.evaluate_question_answer(
        question_id="q_empty",
        question_text="Explain eventual consistency.",
        candidate_response="",
        category="technical_knowledge",
    )

    assert res.weighted_score == 0.0
    assert res.validation_pass_executed is True
    assert any("Score extreme low" in r for r in res.validation_reasons)


def test_second_validation_pass_trigger_on_contradiction():
    evaluator = InterviewEvaluator()

    # Test trigger detection directly
    dims = {
        "approach_and_reasoning": DimensionScore(
            dimension="approach_and_reasoning",
            dimension_name="Approach and reasoning",
            score=4.0,
            status="scored",
            weight=0.20,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic correctness",
            score=0.5,
            status="scored",
            weight=0.30,
        ),
    }

    triggered, reasons = evaluator.check_second_validation_triggers(
        weighted_score=2.2,
        confidence_score=0.85,
        dimension_scores=dims,
        code_result=None,
        category="dsa",
    )

    assert triggered is True
    assert any("Contradiction" in r for r in reasons)


# ── 6. Full Interview Evaluation Aggregation ──────────────────────────────────

def test_full_interview_evaluation_aggregation():
    evaluator = InterviewEvaluator()

    q1 = evaluator.evaluate_question_answer(
        question_id="q1",
        question_text="How do you optimize a read-heavy system?",
        candidate_response=(
            "We clarify read vs write RPS. We implement a Redis caching layer in front of PostgreSQL, "
            "use read replicas with asynchronous replication, and front with Cloudflare CDN. "
            "Trade-off is eventual consistency on cache invalidation."
        ),
        category="system_design",
    )

    q2 = evaluator.evaluate_question_answer(
        question_id="q2",
        question_text="Describe a time you handled disagreement on architecture.",
        candidate_response=(
            "In my previous company, my team debated GraphQL vs REST. As tech lead, I owned the evaluation. "
            "I built a proof of concept, benchmarked mobile payload reduction by 40%, and achieved consensus. "
            "Looking back, involving product managers earlier would have accelerated adoption."
        ),
        category="behavioral",
    )

    full_eval = evaluator.evaluate_full_interview(
        session_id="sess_12345",
        question_evaluations=[q1, q2],
    )

    assert full_eval.session_id == "sess_12345"
    assert 0.0 <= full_eval.overall_score <= 4.0
    assert full_eval.overall_readiness_band in [
        "Needs foundations",
        "Developing",
        "Interview-capable",
        "Strong for expected level",
    ]
    assert "system_design" in full_eval.section_scores
    assert "behavioral" in full_eval.section_scores
    assert len(full_eval.summary_strengths) > 0


# ── 7. Comprehensive Coaching Report Generation ───────────────────────────────

def test_coaching_report_generation_and_markdown():
    evaluator = InterviewEvaluator()
    generator = InterviewReportGenerator()

    # Code result with complexity and test counts
    code_res = DeterministicCodeResult(
        tests_passed=10,
        tests_total=10,
        hidden_tests_passed=10,
        hidden_tests_total=10,
        all_passed=True,
        syntax_valid=True,
        candidate_time_complexity="O(N)",
        expected_time_complexity="O(N)",
        candidate_space_complexity="O(N)",
        expected_space_complexity="O(N)",
    )

    q_dsa = evaluator.evaluate_question_answer(
        question_id="q_dsa_1",
        question_text="Find length of longest substring without repeating characters.",
        candidate_response=(
            "First, I clarify constraints: ASCII or UTF-8 characters. "
            "I use a sliding window with a hash map of character to index. "
            "Whenever we see a duplicate within window, advance left pointer. "
            "Time complexity is O(N) because each character is visited at most twice. "
            "Space complexity is O(min(M, N)) for the character set hash map. "
            "Edge cases: empty string returns 0, single character returns 1."
        ),
        category="dsa",
        code_result=code_res,
        hints_requested=0,
    )

    full_eval = evaluator.evaluate_full_interview("session_test_99", [q_dsa])
    report = generator.generate_report(
        full_evaluation=full_eval,
        role_title="Senior Backend Engineer",
        company_name="Google",
    )

    assert isinstance(report, ComprehensiveInterviewReport)
    assert report.session_id == "session_test_99"
    assert report.company_name == "Google"
    assert "Verified 2025/2026 Engineering Loop" not in report.company_pattern.confidence_badge
    assert report.company_pattern.confidence_badge == "General Engineering Loop (unverified offline baseline)"

    # Check that LeetCode recommendations are present, LeetCode-only, and post-interview only
    assert len(report.leetcode_recommendations) > 0
    assert all(r.surfaced_post_interview_only is True for r in report.leetcode_recommendations)
    assert all(re.match(r"^https://leetcode\.com/problems/[a-z0-9-]+/$", r.url) for r in report.leetcode_recommendations)
    assert all(bool(r.why_recommended) and bool(r.source_basis) for r in report.leetcode_recommendations)
    assert any(r.problem_number is not None for r in report.leetcode_recommendations)

    # Check 7-day practice plan and valid LeetCode URLs on coding days
    assert len(report.practice_plan_7day) == 7
    days = [d.day for d in report.practice_plan_7day]
    assert days == [1, 2, 3, 4, 5, 6, 7]
    coded_days = [d for d in report.practice_plan_7day if d.leetcode_url]
    assert len(coded_days) >= 3
    for d in coded_days:
        assert d.leetcode_slug
        assert d.leetcode_url == f"https://leetcode.com/problems/{d.leetcode_slug}/"

    # Check resume suggestions
    assert len(report.resume_suggestions) > 0

    # Check disclaimer
    assert "Educational Coaching Disclaimer" in report.limitations_and_disclaimer

    # Check markdown rendering
    md = report.to_markdown()
    assert "# HireMe AI Mock Interview Coaching Report" in md
    assert "## Overall Assessment" in md
    assert "## Actionable 7-Day Practice Plan" in md
    assert "Educational Coaching Disclaimer" in md

    # Check database export dictionary
    db_data = report.to_db_dict()
    assert db_data["readiness_band"] == report.overall_readiness_band
    assert db_data["overall_score"] == report.overall_score
    assert len(db_data["seven_day_plan"]) == 7
    assert len(db_data["leetcode_practice_links"]) > 0
    assert all("why_recommended" in item and "source_basis" in item for item in db_data["leetcode_practice_links"])


# ── 8. Question Replay Support & Delta Comparison ─────────────────────────────

def test_question_replay_comparison():
    evaluator = InterviewEvaluator()
    replay_mgr = QuestionReplayManager()

    # Attempt 1: Weak, no metrics, vague
    att1 = evaluator.evaluate_question_answer(
        question_id="q_replay_test",
        question_text="Tell me about a time you led a challenging engineering project.",
        candidate_response="We worked on migrating some microservices. It was hard but we finished it.",
        category="behavioral",
    )

    # Attempt 2: Improved with STAR structure, active verbs, and quantified metric
    att2 = evaluator.evaluate_question_answer(
        question_id="q_replay_test",
        question_text="Tell me about a time you led a challenging engineering project.",
        candidate_response=(
            "At my previous company, our billing pipeline faced severe latency issues. "
            "My responsibility was leading the technical migration of the payment processing tier. "
            "I designed and implemented an asynchronous worker pool, refactored database indexes, "
            "and resolved deadlocks. I took ownership end-to-end. "
            "As a result, we reduced checkout latency by 45% and handled $12M in peak holiday volume. "
            "Looking back, instituting automated integration tests earlier would have accelerated verification."
        ),
        category="behavioral",
    )

    delta = replay_mgr.compare_attempts(att1, att2)

    assert delta.question_id == "q_replay_test"
    assert delta.score_delta > 0.0
    assert delta.attempt_2_score > delta.attempt_1_score
    assert len(delta.improved_dimensions) > 0
    assert "Attempt 1 scored" in delta.comparison_summary


# ── 9. Public Unit Test Capping & Conflict Detection ──────────────────────────

def test_deterministic_overrides_public_tests():
    evaluator = InterviewEvaluator()

    dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code correctness",
            score=4.0,
            status="scored",
            weight=0.20,
        )
    }

    # Zero public tests passed
    code_res_zero = DeterministicCodeResult(
        tests_passed=0,
        tests_total=5,
        all_passed=False,
    )
    capped, applied, reasons = evaluator.apply_deterministic_overrides(dims, code_res_zero)
    assert applied is True
    assert capped["code_correctness"].score == 0.0
    assert capped["code_correctness"].rubric_anchor == 0

    # Partial public tests passed
    dims["code_correctness"].score = 4.0
    code_res_partial = DeterministicCodeResult(
        tests_passed=3,
        tests_total=5,
        all_passed=False,
    )
    capped, applied, reasons = evaluator.apply_deterministic_overrides(dims, code_res_partial)
    assert applied is True
    assert capped["code_correctness"].score <= 2.0


def test_second_validation_pass_reconciles_behavioral_contradiction():
    evaluator = InterviewEvaluator()

    dims = {
        "measurable_result": DimensionScore(
            dimension="measurable_result",
            dimension_name="Measurable result",
            score=4.0,
            status="scored",
            weight=0.15,
        ),
        "specific_actions": DimensionScore(
            dimension="specific_actions",
            dimension_name="Specific actions",
            score=0.5,
            status="scored",
            weight=0.20,
        ),
    }

    triggered, reasons = evaluator.check_second_validation_triggers(
        weighted_score=2.0,
        confidence_score=0.85,
        dimension_scores=dims,
        code_result=None,
        category="behavioral",
    )
    assert triggered is True

    resolved_dims, notes = evaluator.execute_second_validation_pass(
        dimension_scores=dims,
        triggers=reasons,
        code_result=None,
        category="behavioral",
    )

    # measurable_result adjusted down because candidate claimed high result without actions
    assert resolved_dims["measurable_result"].score <= 2.0
    assert "measurable_result" in notes


def test_second_validation_pass_trigger_on_high_score():
    evaluator = InterviewEvaluator()

    candidate_resp = (
        "In my previous company, as tech lead my responsibility was redesigning the core auth service. "
        "I implemented distributed tracing, built a zero-trust OAuth service, and refactored the caching tier. "
        "I took complete end-to-end ownership. As a result, we reduced auth latency by 65% and cut costs by $500k. "
        "Looking back, earlier alignment with security would have streamlined the rollout."
    )

    res = evaluator.evaluate_question_answer(
        question_id="q_high_score",
        question_text="Tell me about leading an impactful technical project.",
        candidate_response=candidate_resp,
        category="behavioral",
    )

    # When candidate is very strong, score may be > 3.7 which triggers validation audit
    if res.weighted_score > 3.7:
        assert res.validation_pass_executed is True
        assert any("Score extreme high" in r for r in res.validation_reasons)


def test_integration_with_interview_session_turn_model():
    """Verify evaluator can evaluate turns created from TurnState and QuestionCard models."""
    from backend.models.interview import TurnState, QuestionCard

    card = QuestionCard(
        id="q_sys_design_1",
        section="system_design",
        title="Design a Distributed Rate Limiter",
        question_text="How would you design a distributed rate limiter for a multi-tenant API gateway?",
        expected_key_points=["Token bucket or sliding window log", "Redis cluster", "Latency overhead"],
    )

    turn = TurnState(
        turn_id="turn_sd_001",
        section="system_design",
        question_id=card.id,
        interviewer_prompt=card.question_text,
        candidate_response=(
            "First, I clarify requirements: 100k requests per second across 1,000 tenants. "
            "We can use a Redis cluster using sliding window counter with Redis Lua scripts for atomicity. "
            "API Gateway checks rate limits with a local in-memory token bucket for fast-path 1ms latency. "
            "Trade-off: In-memory cache is slightly loose during cluster scaling, but prevents Redis bottleneck."
        ),
        transcript_confidence=0.92,
        follow_up_count=1,
        hint_level=0,
    )

    evaluator = InterviewEvaluator()
    res = evaluator.evaluate_question_answer(
        question_id=turn.question_id,
        question_text=turn.interviewer_prompt,
        candidate_response=turn.candidate_response or "",
        category="system_design",
        transcript_confidence=turn.transcript_confidence,
    )

    assert res.question_id == "q_sys_design_1"
    assert res.category == "system_design"
    assert res.weighted_score >= 2.5
    assert res.readiness_band in ["Interview-capable", "Strong for expected level"]

    # Verify report generation with this result
    generator = InterviewReportGenerator()
    full_eval = evaluator.evaluate_full_interview("session_integrated_01", [res])
    report = generator.generate_report(full_eval, "Principal Architect", "Stripe")

    assert report.company_name == "Stripe"
    assert "Stripe" in report.company_pattern.company_name
    assert report.overall_score >= 2.5


# ── 10. Dynamic Company Pattern & Gap+Company LeetCode Pipeline ───────────────

def test_dynamic_company_pattern_from_persisted_evidence_and_no_fake_strings():
    # Ensure no fake "Verified 2025/2026 Engineering Loop" badges remain anywhere in COMPANY_PATTERNS
    for key, pat in COMPANY_PATTERNS.items():
        assert "Verified 2025/2026" not in pat["confidence_badge"], f"Fake badge in COMPANY_PATTERNS[{key}]"
        assert "unverified offline baseline" in pat["confidence_badge"].lower()

    evaluator = InterviewEvaluator()
    generator = InterviewReportGenerator()
    q1 = evaluator.evaluate_question_answer(
        question_id="q_dyn_1",
        question_text="Design a distributed rate limiter.",
        candidate_response="Use Redis with sliding window counters and API gateway local burst caches.",
        category="system_design",
    )
    full_eval = evaluator.evaluate_full_interview("sess_dyn_pattern", [q1])

    # Offline fallback for unknown company
    offline_report = generator.generate_report(
        full_evaluation=full_eval,
        role_title="Staff Infrastructure Engineer",
        company_name="Cloudflare",
    )
    assert offline_report.company_pattern.confidence_badge == "General Engineering Loop (unverified offline baseline)"

    # With persisted source_evidence + normalized research patterns -> dynamically synthesized
    evidence = [
        {
            "source_id": "src_cf_1",
            "provider": "employer_careers",
            "source_type": "employer_careers",
            "url": "https://cloudflare.com/careers/engineering-interview",
            "title": "Cloudflare Engineering Interview Guide",
            "interview_stage": "coding",
            "confidence_label": "High",
            "confidence_score": 0.9,
            "removal_status": "active",
        },
        {
            "source_id": "src_cf_2",
            "provider": "brave_search",
            "source_type": "web",
            "url": "https://blog.example.com/cloudflare-systems",
            "title": "Cloudflare Distributed Systems Onsite",
            "interview_stage": "system_design",
            "confidence_label": "Medium",
            "confidence_score": 0.65,
            "removal_status": "active",
        },
    ]
    patterns = [
        {
            "topic": "Edge Networking & Rate Limiting",
            "stage": "system_design",
            "abstract_concept": "Anycast routing, token-bucket rate limiting, and failure isolation.",
        },
        {
            "topic": "Concurrency & Caching",
            "stage": "coding",
            "abstract_concept": "Thread-safe LRU eviction and interval scheduling.",
        },
    ]

    dynamic_report = generator.generate_report(
        full_evaluation=full_eval,
        role_title="Staff Infrastructure Engineer",
        company_name="Cloudflare",
        source_evidence=evidence,
        research_patterns=patterns,
    )
    assert "High Confidence: Synthesized from 2 research source(s)" == dynamic_report.company_pattern.confidence_badge
    assert "Coding / DSA" in dynamic_report.company_pattern.loop_structure
    assert "System Design" in dynamic_report.company_pattern.loop_structure
    assert any("Edge Networking & Rate Limiting" in p for p in dynamic_report.company_pattern.key_pillars)


def test_gap_and_company_leetcode_recommendations_no_hardcoded_4_link_stub():
    evaluator = InterviewEvaluator()
    generator = InterviewReportGenerator()

    # Case A: Candidate struggled with Graphs / Topological Sort & edge cases at Stripe
    q_graph = evaluator.evaluate_question_answer(
        question_id="q_graph_weak",
        question_text="Given course prerequisites, determine a valid topological ordering.",
        candidate_response="Maybe loop over edges.",
        category="dsa",
        code_result=DeterministicCodeResult(
            tests_passed=1,
            tests_total=5,
            hidden_tests_passed=0,
            hidden_tests_total=5,
            all_passed=False,
            syntax_valid=True,
        ),
    )
    eval_graph = evaluator.evaluate_full_interview("sess_gap_graph", [q_graph])
    report_graph = generator.generate_report(
        full_evaluation=eval_graph,
        role_title="Backend Engineer",
        company_name="Stripe",
        company_leetcode_links=[
            {
                "problem_number": 588,
                "title": "Design In-Memory File System",
                "slug": "design-in-memory-file-system",
                "url": "https://leetcode.com/problems/design-in-memory-file-system/",
                "difficulty": "Hard",
                "topic": "Trie / Design",
                "role_relevance": "Filesystem hierarchy design common in Stripe practical rounds.",
                "source_basis": "web_search",
                "verified_via": "web_search",
            },
            {
                # Non-LeetCode URL MUST be stripped/rejected!
                "problem_number": 999,
                "title": "Bad GFG Link",
                "slug": "bad-gfg-link",
                "url": "https://www.geeksforgeeks.org/design-file-system/",
                "difficulty": "Medium",
                "topic": "Design",
                "source_basis": "web_search",
                "verified_via": "web_search",
            },
        ],
    )

    urls_graph = [r.url for r in report_graph.leetcode_recommendations]
    # Must NOT return the old hardcoded 4-link stub [two-sum, 3sum, binary-tree-level-order-traversal, merge-intervals]
    assert urls_graph != [
        "https://leetcode.com/problems/two-sum/",
        "https://leetcode.com/problems/3sum/",
        "https://leetcode.com/problems/binary-tree-level-order-traversal/",
        "https://leetcode.com/problems/merge-intervals/",
    ]
    assert "https://leetcode.com/problems/design-in-memory-file-system/" in urls_graph
    assert all(re.match(r"^https://leetcode\.com/problems/[a-z0-9-]+/$", u) for u in urls_graph)
    assert all("geeksforgeeks" not in u for u in urls_graph)

    fs_rec = next(r for r in report_graph.leetcode_recommendations if r.slug == "design-in-memory-file-system")
    assert fs_rec.problem_number == 588
    assert fs_rec.source_basis == "web_search"
    assert "Stripe" in fs_rec.why_recommended

    # Case B: System Design focus with trade_offs / capacity gaps -> different recommendations
    q_sd = evaluator.evaluate_question_answer(
        question_id="q_sd_weak",
        question_text="Design a distributed LRU cache and streaming analytics pipeline.",
        candidate_response="We can put a server in front of a database.",
        category="system_design",
    )
    eval_sd = evaluator.evaluate_full_interview("sess_gap_sd", [q_sd])
    report_sd = generator.generate_report(
        full_evaluation=eval_sd,
        role_title="ML Platform Engineer",
        company_name="Databricks",
    )
    urls_sd = [r.url for r in report_sd.leetcode_recommendations]
    assert urls_sd != urls_graph
    assert all(re.match(r"^https://leetcode\.com/problems/[a-z0-9-]+/$", u) for u in urls_sd)
    assert all(r.problem_number is not None and r.why_recommended and r.source_basis for r in report_sd.leetcode_recommendations)


def test_report_generator_with_llm_filters_non_leetcode_links():
    evaluator = InterviewEvaluator()
    generator = InterviewReportGenerator()
    q1 = evaluator.evaluate_question_answer(
        question_id="q_llm_rep",
        question_text="Implement an LRU Cache.",
        candidate_response="I use a doubly linked list and hash map for O(1) get and put.",
        category="dsa",
    )
    full_eval = evaluator.evaluate_full_interview("sess_llm_rep", [q1])

    fake_nim = MagicMock()
    fake_nim.is_configured = True

    async def fake_gen_report(**kwargs):
        return {
            "leetcode_practice_links": [
                {
                    "problem_number": 460,
                    "title": "LFU Cache",
                    "slug": "lfu-cache",
                    "url": "https://leetcode.com/problems/lfu-cache/",
                    "difficulty": "Hard",
                    "topic": "Linked List/Design",
                    "why_recommended": "Extends LRU Cache eviction to frequency-bucket O(1) tracking.",
                    "source_basis": "llm_knowledge",
                },
                {
                    "problem_number": 100,
                    "title": "Non-LeetCode",
                    "slug": "bad-link",
                    "url": "https://www.interviewbit.com/problems/lru-cache/",
                    "difficulty": "Medium",
                    "topic": "Design",
                    "why_recommended": "Should be filtered out.",
                    "source_basis": "llm_knowledge",
                },
            ]
        }

    fake_nim.generate_coaching_report = fake_gen_report

    report = asyncio.run(
        generator.generate_report_with_llm(
            full_evaluation=full_eval,
            role_title="Backend Engineer",
            company_name="Uber",
            adapter=fake_nim,
        )
    )

    slugs = [r.slug for r in report.leetcode_recommendations]
    assert "lfu-cache" in slugs
    assert "bad-link" not in slugs
    assert all(re.match(r"^https://leetcode\.com/problems/[a-z0-9-]+/$", r.url) for r in report.leetcode_recommendations)

