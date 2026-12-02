"""
Unit & Integration Tests for Interview Evaluator
================================================
Tests 0-4 rubric scoring, authoritative test overrides (compiler error,
syntax error, timeout, or hidden test failures strictly capping scores),
low transcription confidence masking ("not_scorable"), and second-pass
validation triggers.
"""
from __future__ import annotations

import pytest

from app.ai.interview.evaluator import (
    InterviewEvaluator,
    DimensionScore,
    DeterministicCodeResult,
    RUBRIC_ANCHORS,
    DSA_FIXED_WEIGHTS,
    TRANSCRIPTION_CONFIDENCE_THRESHOLD,
    get_readiness_band,
)


@pytest.fixture
def evaluator():
    return InterviewEvaluator()


def test_rubric_anchors_and_readiness_bands():
    """Verify 0-4 rubric anchors and strict readiness coaching bands."""
    assert len(RUBRIC_ANCHORS) == 5
    assert 0 in RUBRIC_ANCHORS and "No usable evidence" in RUBRIC_ANCHORS[0]
    assert 4 in RUBRIC_ANCHORS and "Strong" in RUBRIC_ANCHORS[4]

    # Coaching bands mapping
    assert get_readiness_band(0.0) == "Needs foundations"
    assert get_readiness_band(1.0) == "Needs foundations"
    assert get_readiness_band(1.49) == "Needs foundations"
    assert get_readiness_band(1.5) == "Developing"
    assert get_readiness_band(2.49) == "Developing"
    assert get_readiness_band(2.5) == "Interview-capable"
    assert get_readiness_band(3.39) == "Interview-capable"
    assert get_readiness_band(3.4) == "Strong for expected level"
    assert get_readiness_band(4.0) == "Strong for expected level"


def test_dsa_fixed_weights_sum_to_one(evaluator):
    """DSA dimensions must have immutable exact weights summing to 1.0."""
    total_weight = sum(DSA_FIXED_WEIGHTS.values())
    assert abs(total_weight - 1.0) < 1e-6
    assert DSA_FIXED_WEIGHTS["algorithmic_correctness"] == 0.30
    assert DSA_FIXED_WEIGHTS["code_correctness"] == 0.20
    assert DSA_FIXED_WEIGHTS["approach_and_reasoning"] == 0.20
    assert DSA_FIXED_WEIGHTS["complexity_analysis"] == 0.10
    assert DSA_FIXED_WEIGHTS["edge_cases_and_testing"] == 0.10
    assert DSA_FIXED_WEIGHTS["requirement_clarification"] == 0.05
    assert DSA_FIXED_WEIGHTS["communication"] == 0.05


def test_authoritative_override_on_syntax_and_runtime_error(evaluator):
    """
    If code execution fails (syntax error, compile error, runtime error, or timeout),
    code correctness is strictly capped at 1.0 and algorithmic correctness at 2.0,
    regardless of how high the LLM scored them.
    """
    dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code Correctness",
            score=4.0,  # Optimistic LLM score
            weight=0.20,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic Correctness",
            score=3.8,  # Optimistic LLM score
            weight=0.30,
        ),
    }

    # Case 1: Syntax / compilation error
    code_res_syntax = DeterministicCodeResult(
        syntax_valid=False,
        runtime_error="SyntaxError: invalid syntax on line 4",
    )
    updated, applied, reasons = evaluator.apply_deterministic_overrides(dims, code_res_syntax)
    assert applied is True
    assert updated["code_correctness"].score == 1.0
    assert updated["algorithmic_correctness"].score == 2.0
    assert len(reasons) >= 1

    # Case 2: Timeout
    dims["code_correctness"].score = 3.5
    dims["algorithmic_correctness"].score = 3.5
    code_res_timeout = DeterministicCodeResult(
        syntax_valid=True,
        timeout=True,
    )
    updated2, applied2, reasons2 = evaluator.apply_deterministic_overrides(dims, code_res_timeout)
    assert applied2 is True
    assert updated2["code_correctness"].score == 1.0
    assert updated2["algorithmic_correctness"].score == 2.0


def test_authoritative_override_on_hidden_test_failure(evaluator):
    """
    Hidden test failure strictly caps code and algorithmic correctness.
    Zero hidden tests passed -> capped at 1.0.
    Partial hidden tests passed -> capped at 2.0.
    """
    # 0/5 hidden tests passed
    dims_zero = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code Correctness",
            score=4.0,
            weight=0.20,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic Correctness",
            score=4.0,
            weight=0.30,
        ),
    }
    code_res_zero = DeterministicCodeResult(
        syntax_valid=True,
        tests_passed=2,
        tests_total=2,
        hidden_tests_passed=0,
        hidden_tests_total=5,
    )
    up_zero, applied_zero, reasons_zero = evaluator.apply_deterministic_overrides(dims_zero, code_res_zero)
    assert applied_zero is True
    assert up_zero["code_correctness"].score == 1.0
    assert up_zero["algorithmic_correctness"].score == 1.0

    # 3/5 hidden tests passed (partial failure)
    dims_partial = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code Correctness",
            score=4.0,
            weight=0.20,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic Correctness",
            score=3.5,
            weight=0.30,
        ),
    }
    code_res_partial = DeterministicCodeResult(
        syntax_valid=True,
        tests_passed=2,
        tests_total=2,
        hidden_tests_passed=3,
        hidden_tests_total=5,
    )
    up_part, applied_part, reasons_part = evaluator.apply_deterministic_overrides(dims_partial, code_res_partial)
    assert applied_part is True
    assert up_part["code_correctness"].score == 2.0
    assert up_part["algorithmic_correctness"].score == 2.0


def test_authoritative_override_on_public_unit_tests(evaluator):
    """
    Failing 0/N public test cases caps code correctness at 0.0.
    Partial failure caps code correctness at 2.0.
    """
    dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code Correctness",
            score=3.0,
            weight=0.20,
        )
    }
    code_res = DeterministicCodeResult(
        syntax_valid=True,
        tests_passed=0,
        tests_total=3,
    )
    up, applied, reasons = evaluator.apply_deterministic_overrides(dims, code_res)
    assert applied is True
    assert up["code_correctness"].score == 0.0


def test_not_scorable_on_low_confidence_and_renormalization(evaluator):
    """
    Low transcription confidence (<0.55) marks affected verbal dimensions
    as 'not_scorable' and dynamically renormalizes remaining dimensions so
    the candidate is not penalized with a 0.
    """
    dim_scores = {
        "communication": DimensionScore(
            dimension="communication",
            dimension_name="Communication",
            score=1.0,
            weight=0.05,
        ),
        "requirement_clarification": DimensionScore(
            dimension="requirement_clarification",
            dimension_name="Requirement clarification",
            score=1.0,
            weight=0.05,
        ),
        "approach_and_reasoning": DimensionScore(
            dimension="approach_and_reasoning",
            dimension_name="Approach and reasoning",
            score=3.0,
            weight=0.20,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algorithmic correctness",
            score=3.0,
            weight=0.30,
        ),
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code correctness",
            score=3.0,
            weight=0.20,
        ),
    }

    # Low audio confidence (0.42 < 0.55)
    masked_dims, is_masked, unscored = evaluator.apply_transcription_masking(
        dimension_scores=dim_scores,
        transcript_confidence=0.42,
        user_flagged_transcript=False,
        category="dsa",
    )

    assert is_masked is True
    assert "communication" in unscored
    assert "requirement_clarification" in unscored
    assert masked_dims["communication"].status == "not_scorable"
    assert masked_dims["communication"].score is None

    # Compute weighted score: should dynamically renormalize over remaining 0.70 weight
    final_score, scorable_weight = evaluator.compute_weighted_score(masked_dims)
    assert scorable_weight == 0.70
    # Because all remaining scored dimensions are 3.0, renormalized score must be 3.0 (not dragged down by missing verbal)
    assert final_score == 3.0


def test_not_scorable_on_user_flagged_transcript(evaluator):
    """Candidate audio flag triggers not_scorable masking without penalty."""
    dim_scores = {
        "communication": DimensionScore(
            dimension="communication",
            dimension_name="Communication",
            score=0.5,
            weight=0.05,
        ),
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code correctness",
            score=3.5,
            weight=0.20,
        ),
    }

    masked, is_masked, unscored = evaluator.apply_transcription_masking(
        dimension_scores=dim_scores,
        transcript_confidence=0.85,
        user_flagged_transcript=True,  # Explicit user flag
        category="dsa",
    )
    assert is_masked is True
    assert masked["communication"].status == "not_scorable"


def test_second_pass_validation_triggers(evaluator):
    """
    Second validation pass must be triggered when:
    1. Score is extreme low (< 1.0) or extreme high (> 3.7)
    2. Evaluation confidence is low (< 0.65)
    3. Judge verdict conflicts with code runner results
    4. Internal dimension contradictions exist
    """
    dummy_dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code",
            score=2.0,
            weight=0.2,
        )
    }

    # Trigger 1: Extreme low score
    t1, r1 = evaluator.check_second_validation_triggers(
        weighted_score=0.8,
        confidence_score=0.9,
        dimension_scores=dummy_dims,
        code_result=None,
        category="dsa",
    )
    assert t1 is True
    assert any("extreme low" in r.lower() for r in r1)

    # Trigger 1: Extreme high score
    t2, r2 = evaluator.check_second_validation_triggers(
        weighted_score=3.85,
        confidence_score=0.9,
        dimension_scores=dummy_dims,
        code_result=None,
        category="dsa",
    )
    assert t2 is True
    assert any("extreme high" in r.lower() for r in r2)

    # Trigger 2: Low confidence
    t3, r3 = evaluator.check_second_validation_triggers(
        weighted_score=2.5,
        confidence_score=0.58,  # < 0.65
        dimension_scores=dummy_dims,
        code_result=None,
        category="dsa",
    )
    assert t3 is True
    assert any("confidence low" in r.lower() for r in r3)

    # Trigger 3: Conflict with code runner (tests failed but LLM scored >= 3.0)
    conflict_dims = {
        "code_correctness": DimensionScore(
            dimension="code_correctness",
            dimension_name="Code",
            score=3.5,
            weight=0.2,
        )
    }
    failed_code = DeterministicCodeResult(all_passed=False, tests_passed=0, tests_total=2)
    t4, r4 = evaluator.check_second_validation_triggers(
        weighted_score=2.5,
        confidence_score=0.9,
        dimension_scores=conflict_dims,
        code_result=failed_code,
        category="dsa",
    )
    assert t4 is True
    assert any("conflict" in r.lower() for r in r4)

    # Trigger 4: Contradiction between approach and algorithmic correctness
    contra_dims = {
        "approach_and_reasoning": DimensionScore(
            dimension="approach_and_reasoning",
            dimension_name="Approach",
            score=3.8,
            weight=0.2,
        ),
        "algorithmic_correctness": DimensionScore(
            dimension="algorithmic_correctness",
            dimension_name="Algo",
            score=0.5,
            weight=0.3,
        ),
    }
    t5, r5 = evaluator.check_second_validation_triggers(
        weighted_score=2.2,
        confidence_score=0.9,
        dimension_scores=contra_dims,
        code_result=None,
        category="dsa",
    )
    assert t5 is True
    assert any("contradiction" in r.lower() for r in r5)
