"""
Unit & Integration Tests for Interview Orchestrator & State Machine
===================================================================
Tests finite state machine transitions, invalid action rejection,
follow-up capping (<=2 follow-ups), monotonic hint progression,
low-confidence transcription handling, timeout enforcement, and pause/resume.
"""
from __future__ import annotations

import time
import pytest

from app.models.interview import (
    InterviewMode,
    InterviewState,
    ModelActionProposal,
    ModelActionType,
)
from app.ai.interview.orchestrator import InterviewOrchestrator, OrchestratorError, VALID_TRANSITIONS
from app.db.interview_store import InterviewSessionStore


@pytest.fixture
def store():
    """Isolated in-memory session store fixture."""
    s = InterviewSessionStore()
    s._redis = None  # Ensure isolated memory mode
    return s


@pytest.fixture
def orchestrator(store):
    return InterviewOrchestrator(store=store)


def test_fsm_session_creation_and_ready(orchestrator):
    """Test initial session creation and transition to ready."""
    session = orchestrator.create_session(
        role_title="Backend Engineer",
        company_name="Acme Inc",
        mode=InterviewMode.FULL_MOCK,
    )
    assert session.session_id.startswith("intv_")
    assert session.state == InterviewState.CREATED.value
    assert session.plan is not None
    assert len(session.plan.sections) >= 3

    # Mark ready
    ready_sess = orchestrator.mark_ready(session.session_id)
    assert ready_sess.state == InterviewState.READY.value


def test_fsm_start_session_opens_first_turn(orchestrator):
    """Starting an interview enters the first section and creates the first turn."""
    session = orchestrator.create_session(
        role_title="Senior Python Developer",
        company_name="Cloud Corp",
        mode=InterviewMode.FULL_MOCK,
    )
    orchestrator.mark_ready(session.session_id)
    started = orchestrator.start_session(session.session_id)

    assert started.state == InterviewState.INTRODUCTION.value
    assert started.current_turn is not None
    assert started.current_turn.turn_index == 1
    assert started.current_turn.action == ModelActionType.ASK_QUESTION.value
    assert len(started.current_turn.interviewer_prompt) > 0


def test_invalid_state_transition_rejection(orchestrator):
    """Orchestrator rejects illegal state transitions."""
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)

    # Trying to start without mark_ready from CREATED is allowed as shortcut,
    # but jumping directly to report_ready or completed raises OrchestratorError
    with pytest.raises(OrchestratorError):
        orchestrator._transition_state(session, InterviewState.REPORT_READY.value)

    # Terminal state cannot transition to anything
    session.state = InterviewState.FAILED.value
    with pytest.raises(OrchestratorError):
        orchestrator._transition_state(session, InterviewState.INTRODUCTION.value)

    session.state = InterviewState.CANCELLED.value
    with pytest.raises(OrchestratorError):
        orchestrator._transition_state(session, InterviewState.READY.value)


def test_follow_up_capping_at_max(orchestrator):
    """
    Follow-up limit invariant: Server strictly caps follow-ups at max_follow_ups (default 2).
    When the model requests a 3rd follow-up, the orchestrator overrides it to advance.
    """
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)
    orchestrator.mark_ready(session.session_id)
    orchestrator.start_session(session.session_id)

    # Turn 1, Follow-up 1
    prop1 = ModelActionProposal(
        action=ModelActionType.ASK_FOLLOW_UP,
        content="Could you elaborate on the architecture choices?",
    )
    res1, sess1 = orchestrator.process_model_action(session.session_id, prop1)
    assert res1.action == ModelActionType.ASK_FOLLOW_UP
    assert sess1.current_turn.follow_up_count == 1
    assert res1.metadata.get("was_overridden") is False

    # Turn 1, Follow-up 2
    prop2 = ModelActionProposal(
        action=ModelActionType.ASK_FOLLOW_UP,
        content="What trade-offs did you consider with that approach?",
    )
    res2, sess2 = orchestrator.process_model_action(session.session_id, prop2)
    assert res2.action == ModelActionType.ASK_FOLLOW_UP
    assert sess2.current_turn.follow_up_count == 2
    assert res2.metadata.get("was_overridden") is False

    # Turn 1, Follow-up 3 (Exceeds default cap of 2 -> OVERRIDDEN)
    prop3 = ModelActionProposal(
        action=ModelActionType.ASK_FOLLOW_UP,
        content="Can you explain one more detail about the caching layer?",
    )
    res3, sess3 = orchestrator.process_model_action(session.session_id, prop3)

    # Verify override
    assert res3.metadata.get("was_overridden") is True
    assert res3.metadata.get("original_action") == ModelActionType.ASK_FOLLOW_UP.value
    # Overriding to advance moves to next question, so action becomes ASK_QUESTION or END
    assert res3.action in (ModelActionType.ASK_QUESTION, ModelActionType.ADVANCE, ModelActionType.END)
    # Turn index advanced
    assert sess3.current_turn.turn_index == 2
    assert sess3.current_turn.follow_up_count == 0


def test_hint_tracking_monotonic_progression(orchestrator):
    """
    Hints must monotonically progress (Level 1 -> 2 -> 3) and never regress.
    """
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)
    orchestrator.mark_ready(session.session_id)
    session = orchestrator.start_session(session.session_id)

    # For testing full 3 levels, ensure the question has 3 hints or use coding section
    active_q = orchestrator._get_active_question(session)
    active_q.hints = ["Nudge 1", "Structure 2", "Solution 3"]
    orchestrator.store.save_session(session)

    # Level 1 hint
    hint1, s1 = orchestrator.request_hint(session.session_id)
    assert hint1 == "Nudge 1"
    assert s1.current_turn.hint_level == 1

    # Level 2 hint
    hint2, s2 = orchestrator.request_hint(session.session_id)
    assert hint2 == "Structure 2"
    assert s2.current_turn.hint_level == 2

    # Level 3 hint
    hint3, s3 = orchestrator.request_hint(session.session_id)
    assert hint3 == "Solution 3"
    assert s3.current_turn.hint_level == 3

    # Subsequent request caps at level 3
    hint4, s4 = orchestrator.request_hint(session.session_id)
    assert hint4 == "Solution 3"
    assert s4.current_turn.hint_level == 3


def test_low_confidence_transcription_handling(orchestrator):
    """
    Low transcription confidence (< 0.55) returns a clarification request
    and flags low confidence, but does not advance or penalize the candidate.
    """
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)
    orchestrator.mark_ready(session.session_id)
    session = orchestrator.start_session(session.session_id)

    initial_turn_idx = session.current_turn.turn_index

    # Low confidence input (0.42 < 0.55)
    clarification, sess = orchestrator.submit_candidate_turn(
        session_id=session.session_id,
        response_text="...muffled words...",
        transcript_confidence=0.42,
    )

    assert clarification is not None
    assert "trouble catching" in clarification.lower() or "repeat" in clarification.lower()
    assert sess.current_turn.low_confidence_flag is True
    assert sess.current_turn.transcript_confidence == 0.42
    # Turn has not advanced
    assert sess.current_turn.turn_index == initial_turn_idx

    # Good confidence input (0.92 >= 0.55)
    clarification2, sess2 = orchestrator.submit_candidate_turn(
        session_id=session.session_id,
        response_text="I led the migration of our monolith to microservices using FastAPI and Kafka.",
        transcript_confidence=0.92,
    )

    assert clarification2 is None
    assert sess2.current_turn.candidate_response.startswith("I led the migration")
    assert sess2.current_turn.transcript_confidence == 0.92


def test_pause_and_resume_timing(orchestrator):
    """Pausing stops active timer accumulation and resuming restores the prior state."""
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)
    orchestrator.mark_ready(session.session_id)
    session = orchestrator.start_session(session.session_id)

    prior_state = session.state

    # Pause
    paused = orchestrator.pause_session(session.session_id, reason="bathroom_break")
    assert paused.state == InterviewState.PAUSED.value
    assert paused.paused_at is not None
    assert paused.previous_state == prior_state

    # Wait a small instant
    time.sleep(0.05)

    # Resume
    resumed = orchestrator.resume_session(session.session_id)
    assert resumed.state == prior_state
    assert resumed.paused_at is None
    assert resumed.total_paused_duration_seconds > 0.04


def test_disconnect_and_reconnect(orchestrator):
    """Disconnect moves state to DISCONNECTED, reconnect restores prior state."""
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)
    orchestrator.mark_ready(session.session_id)
    session = orchestrator.start_session(session.session_id)

    prior_state = session.state

    disconnected = orchestrator.handle_disconnect(session.session_id)
    assert disconnected.state == InterviewState.DISCONNECTED.value

    reconnected = orchestrator.handle_reconnect(session.session_id)
    assert reconnected.state == prior_state


def test_session_timer_and_expiration(orchestrator):
    """Calculates remaining budget and auto-completes when time budget expires."""
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)
    orchestrator.mark_ready(session.session_id)
    orchestrator.start_session(session.session_id)

    timing = orchestrator.get_session_timing(session.session_id)
    assert timing["total_budget_seconds"] > 0
    assert timing["remaining_seconds"] > 0
    assert timing["is_expired"] is False

    # Simulate expiration by manipulating created_at back into the past
    with orchestrator.store.acquire_session_lock(session.session_id):
        sess = orchestrator.store.get_session(session.session_id)
        sess.created_at = time.time() - (timing["total_budget_seconds"] + 100)
        orchestrator.store.save_session(sess)

    timing_expired = orchestrator.get_session_timing(session.session_id)
    assert timing_expired["is_expired"] is True

    # State auto-transitioned to completed
    check_sess = orchestrator.store.get_session(session.session_id)
    assert check_sess.state == InterviewState.COMPLETED.value


def test_model_degraded_flag_propagation(orchestrator):
    """Marking model degraded sets is_degraded on session."""
    session = orchestrator.create_session(mode=InterviewMode.FULL_MOCK)
    assert session.is_degraded is False

    degraded_sess = orchestrator.mark_model_degraded(session.session_id, True)
    assert degraded_sess.is_degraded is True

    recovered_sess = orchestrator.mark_model_degraded(session.session_id, False)
    assert recovered_sess.is_degraded is False


def test_mode_specific_section_flows(orchestrator):
    """Verify DSA mode generates coding-focused sections and sales_case generates case-focused sections."""
    dsa_sess = orchestrator.create_session(mode=InterviewMode.DSA)
    dsa_sections = [s.name for s in dsa_sess.plan.sections]
    assert "coding_or_case" in dsa_sections
    # DSA mode skips behavioral section
    assert "behavioral" not in dsa_sections

    sales_sess = orchestrator.create_session(
        mode=InterviewMode.SALES_CASE,
        role_title="Account Executive",
    )
    sales_sections = [s.name for s in sales_sess.plan.sections]
    assert "coding_or_case" in sales_sections
    # Question title contains Sales or Case
    coding_sec = next(s for s in sales_sess.plan.sections if s.name == "coding_or_case")
    assert "Sales" in coding_sec.questions[0].title or "Case" in coding_sec.questions[0].title
