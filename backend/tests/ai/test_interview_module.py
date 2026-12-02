"""
Comprehensive Test Suite for AI Interview Orchestration & Fallback Engine
========================================================================
Tests:
  - Redis/In-Memory Session Store with locks, turns, and SSE PubSub
  - Instant Deterministic Fallbacks across all 8 interview types & DSA catalog
  - Server-Authoritative State Machine, transitions, and action validations
  - Follow-up limits & server override
  - Low transcript confidence handling
  - Progressive hint policy
  - Exceptional states (paused, disconnected, model_degraded, cancelled, failed)
  - Timing budget & progress tracking
"""
from __future__ import annotations

import asyncio
import time
import pytest

from app.models.interview import (
    InterviewMode,
    InterviewPlan,
    InterviewSection,
    InterviewSession,
    InterviewState,
    ModelActionProposal,
    ModelActionType,
    QuestionCard,
    SessionEvent,
    TurnState,
)
from app.db.interview_store import (
    InterviewSessionStore,
    SessionLockError,
    interview_store,
)
from app.ai.interview.fallbacks import (
    FALLBACK_DSA_CATALOG,
    generate_fallback_plan,
    is_non_technical_role,
)
from app.ai.interview.orchestrator import (
    InterviewOrchestrator,
    OrchestratorError,
    interview_orchestrator,
)


# =============================================================================
# 1. Interview Session Store Tests
# =============================================================================

class TestInterviewStore:

    def test_session_crud_and_listing(self):
        store = InterviewSessionStore(default_ttl_secs=300)
        session_id = "test_crud_sess_1"

        session = InterviewSession(
            session_id=session_id,
            role_title="Backend Engineer",
            company_name="Stripe",
            mode=InterviewMode.FULL_MOCK.value,
        )

        # Save & Retrieve
        store.save_session(session)
        loaded = store.get_session(session_id)
        assert loaded is not None
        assert loaded.session_id == session_id
        assert loaded.role_title == "Backend Engineer"

        # List active
        active = store.list_active_sessions()
        assert session_id in active

        # Delete
        deleted = store.delete_session(session_id)
        assert deleted is True
        assert store.get_session(session_id) is None
        assert session_id not in store.list_active_sessions()

    def test_session_lock_sync_and_reentrancy(self):
        store = InterviewSessionStore()
        session_id = "test_lock_sess_1"
        session = InterviewSession(session_id=session_id)
        store.save_session(session)

        # Acquire lock
        with store.acquire_session_lock(session_id, timeout_secs=1.0) as lock:
            assert lock._acquired is True
            # Reentrant check
            with store.acquire_session_lock(session_id, timeout_secs=1.0) as reentrant_lock:
                assert reentrant_lock._acquired is True

        store.delete_session(session_id)

    @pytest.mark.anyio
    async def test_session_lock_async(self):
        store = InterviewSessionStore()
        session_id = "test_lock_async_sess"
        session = InterviewSession(session_id=session_id)
        store.save_session(session)

        async with store.acquire_session_lock(session_id, timeout_secs=1.0) as lock:
            assert lock._acquired is True

        store.delete_session(session_id)

    def test_turn_state_management(self):
        store = InterviewSessionStore()
        session_id = "test_turn_sess"
        session = InterviewSession(session_id=session_id)
        store.save_session(session)

        turn1 = TurnState(
            turn_index=1,
            section="introduction",
            question_id="q1",
            interviewer_prompt="Tell me about yourself.",
        )
        store.save_turn(session_id, turn1)

        curr = store.get_current_turn(session_id)
        assert curr is not None
        assert curr.turn_index == 1
        assert curr.interviewer_prompt == "Tell me about yourself."

        # Update existing turn
        turn1.candidate_response = "I am a distributed systems engineer."
        store.save_turn(session_id, turn1)

        updated_curr = store.get_current_turn(session_id)
        assert updated_curr.candidate_response == "I am a distributed systems engineer."
        store.delete_session(session_id)

    @pytest.mark.anyio
    async def test_sse_event_pubsub_and_buffer_replay(self):
        store = InterviewSessionStore()
        session_id = "test_sse_sess"

        # 1. Publish 2 events before subscription
        e1 = store.publish_event(session_id, {"event_type": "event_one", "data": {"step": 1}})
        e2 = store.publish_event(session_id, {"event_type": "event_two", "data": {"step": 2}})

        # Verify buffer replay
        history = store.get_event_history(session_id)
        assert len(history) == 2
        assert history[0].event_type == "event_one"
        assert history[1].event_type == "event_two"

        # 2. Subscribe and verify receiving buffered + live events
        received = []

        async def sub_worker():
            async for evt in store.subscribe_events(session_id, heartbeat_interval=0.3):
                received.append(evt)
                if len(received) >= 3:
                    break

        sub_task = asyncio.create_task(sub_worker())
        await asyncio.sleep(0.05)

        # 3. Publish live event
        store.publish_event(session_id, {"event_type": "event_three", "data": {"step": 3}})
        await asyncio.wait_for(sub_task, timeout=2.0)

        assert len(received) == 3
        assert received[0].event_type == "event_one"
        assert received[1].event_type == "event_two"
        assert received[2].event_type == "event_three"

        store.delete_session(session_id)


# =============================================================================
# 2. Fallbacks & DSA Catalog Tests
# =============================================================================

class TestInterviewFallbacks:

    ALL_MODES = [
        "full_mock",
        "technical_screening",
        "dsa",
        "system_design",
        "behavioral",
        "hiring_manager",
        "hr_screening",
        "sales_case",
    ]

    def test_instant_execution_all_8_modes(self):
        for mode in self.ALL_MODES:
            t0 = time.perf_counter()
            plan = generate_fallback_plan(
                session_id=f"sess_{mode}",
                mode=mode,
                role_title="Senior Software Engineer",
                company_name="Google",
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000

            # Must execute well within 100ms
            assert elapsed_ms < 50.0
            assert plan is not None
            assert len(plan.sections) >= 3
            assert plan.total_duration_minutes > 0

            # Verify every question has proper rubrics, hints, and time limits
            for sec in plan.sections:
                for q in sec.questions:
                    assert q.id
                    assert q.title
                    assert len(q.question_text) > 10
                    assert q.time_limit_seconds >= 30
                    assert q.max_follow_ups >= 1
                    assert isinstance(q.rubric, dict)
                    assert len(q.rubric) > 0

    def test_dsa_catalog_contents(self):
        assert len(FALLBACK_DSA_CATALOG) >= 4
        for prob in FALLBACK_DSA_CATALOG:
            assert "id" in prob
            assert "title" in prob
            assert "difficulty" in prob
            assert "statement" in prob
            assert "starter_code" in prob
            assert len(prob["hints"]) >= 3
            assert "rubric" in prob
            assert "poor" in prob["rubric"]
            assert "strong" in prob["rubric"]

    def test_non_technical_role_swapping(self):
        assert is_non_technical_role("Enterprise Account Executive") is True
        assert is_non_technical_role("Technical Recruiter") is True
        assert is_non_technical_role("Full Stack Developer") is False

        # Non-technical sales role in full_mock
        plan = generate_fallback_plan(
            session_id="sales_swap_sess",
            mode="full_mock",
            role_title="Sales Director",
            company_name="Datadog",
        )
        case_section = next(s for s in plan.sections if s.name == "coding_or_case")
        question = case_section.questions[0]
        assert "Sales" in question.title or "Discovery" in question.title
        assert question.dsa_problem is None


# =============================================================================
# 3. State Machine & Orchestrator Flow Tests
# =============================================================================

class TestInterviewOrchestrator:

    def test_full_state_progression(self):
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session(
            role_title="Software Engineer",
            company_name="Amazon",
            mode=InterviewMode.TECHNICAL_SCREENING,
        )
        assert session.state == InterviewState.CREATED.value

        # Ready
        orchestrator.mark_ready(session.session_id)
        session = orchestrator.store.get_session(session.session_id)
        assert session.state == InterviewState.READY.value

        # Start (transitions to first section: introduction)
        session = orchestrator.start_session(session.session_id)
        assert session.state == InterviewState.INTRODUCTION.value
        assert session.current_turn is not None

        # Illegal direct transition check
        with pytest.raises(OrchestratorError):
            orchestrator._transition_state(session, InterviewState.REPORT_READY.value)

    def test_dsa_section_sequencing(self):
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session(
            role_title="Software Engineer",
            company_name="Meta",
            mode=InterviewMode.DSA,
        )
        orchestrator.mark_ready(session.session_id)
        session = orchestrator.start_session(session.session_id)

        # DSA starts at introduction
        assert session.state == InterviewState.INTRODUCTION.value

        # Advance moves directly to coding_or_case (skipping resume & behavioral)
        p = ModelActionProposal(action=ModelActionType.ADVANCE, content="Let's move to coding.")
        action, session = orchestrator.process_model_action(session.session_id, p)
        assert session.state == InterviewState.CODING_OR_CASE.value

        # Advance moves to candidate_questions
        action, session = orchestrator.process_model_action(session.session_id, p)
        assert session.state == InterviewState.CANDIDATE_QUESTIONS.value

        # Advance completes the interview
        action, session = orchestrator.process_model_action(session.session_id, p)
        assert session.state == InterviewState.COMPLETED.value

    def test_follow_up_capping_override(self):
        """Model asking for 3rd follow-up must be overridden to ADVANCE."""
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session(
            role_title="Frontend Engineer",
            company_name="Netflix",
            mode=InterviewMode.TECHNICAL_SCREENING,
        )
        orchestrator.mark_ready(session.session_id)
        orchestrator.start_session(session.session_id)

        # 1st follow-up -> Allowed
        p1 = ModelActionProposal(action=ModelActionType.ASK_FOLLOW_UP, content="Can you detail your CSS architecture?")
        action1, session = orchestrator.process_model_action(session.session_id, p1)
        assert action1.action == ModelActionType.ASK_FOLLOW_UP
        assert session.current_turn.follow_up_count == 1

        # 2nd follow-up -> Allowed
        p2 = ModelActionProposal(action=ModelActionType.ASK_FOLLOW_UP, content="What about Tailwind vs CSS Modules?")
        action2, session = orchestrator.process_model_action(session.session_id, p2)
        assert action2.action == ModelActionType.ASK_FOLLOW_UP
        assert session.current_turn.follow_up_count == 2

        # 3rd follow-up -> MUST BE OVERRIDDEN TO ADVANCE
        p3 = ModelActionProposal(action=ModelActionType.ASK_FOLLOW_UP, content="And what about Styled Components?")
        action3, session = orchestrator.process_model_action(session.session_id, p3)
        assert action3.metadata["was_overridden"] is True
        # Overridden to advance / next question
        assert action3.action in (ModelActionType.ADVANCE, ModelActionType.ASK_QUESTION)
        assert session.state != InterviewState.INTRODUCTION.value or session.current_question_index > 0

    def test_low_transcript_confidence_handling(self):
        """Confidence < 0.55 triggers clarify without penalizing candidate score."""
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session(
            role_title="Backend Engineer",
            company_name="Uber",
            mode=InterviewMode.BEHAVIORAL,
        )
        orchestrator.mark_ready(session.session_id)
        orchestrator.start_session(session.session_id)

        # Candidate mumbled / bad audio
        clarify_msg, session = orchestrator.submit_candidate_turn(
            session.session_id,
            response_text="[unintelligible noise]",
            transcript_confidence=0.42,
        )
        assert clarify_msg is not None
        assert "repeat" in clarify_msg.lower() or "type" in clarify_msg.lower()
        assert session.current_turn.low_confidence_flag is True
        assert session.current_turn.ended_at is None  # Turn still open for retry

        # Candidate retries with clear audio
        clarify_msg2, session = orchestrator.submit_candidate_turn(
            session.session_id,
            response_text="I was the lead on our migration from monolithic to microservices.",
            transcript_confidence=0.96,
        )
        assert clarify_msg2 is None
        assert session.current_turn.candidate_response is not None
        assert session.current_turn.ended_at is not None

    def test_monotonic_hints_progression(self):
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session(
            role_title="Software Engineer",
            company_name="Apple",
            mode=InterviewMode.DSA,
        )
        orchestrator.mark_ready(session.session_id)
        orchestrator.start_session(session.session_id)

        # Move to coding question
        p = ModelActionProposal(action=ModelActionType.ADVANCE, content="Begin coding")
        orchestrator.process_model_action(session.session_id, p)

        # Level 1 hint
        h1, session = orchestrator.request_hint(session.session_id)
        assert session.current_turn.hint_level == 1
        assert len(h1) > 0

        # Level 2 hint
        h2, session = orchestrator.request_hint(session.session_id)
        assert session.current_turn.hint_level == 2
        assert h2 != h1

        # Level 3 hint
        h3, session = orchestrator.request_hint(session.session_id)
        assert session.current_turn.hint_level == 3
        assert h3 != h2

        # Capped at level 3
        h4, session = orchestrator.request_hint(session.session_id)
        assert session.current_turn.hint_level == 3

    def test_pause_resume_disconnect_reconnect(self):
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session(
            role_title="DevOps Engineer",
            company_name="GitLab",
            mode=InterviewMode.TECHNICAL_SCREENING,
        )
        orchestrator.mark_ready(session.session_id)
        orchestrator.start_session(session.session_id)

        # Pause
        paused_sess = orchestrator.pause_session(session.session_id, reason="bathroom_break")
        assert paused_sess.state == InterviewState.PAUSED.value
        assert paused_sess.paused_at is not None

        # Resume
        resumed_sess = orchestrator.resume_session(session.session_id)
        assert resumed_sess.state == InterviewState.INTRODUCTION.value
        assert resumed_sess.paused_at is None

        # Disconnect
        disc_sess = orchestrator.handle_disconnect(session.session_id)
        assert disc_sess.state == InterviewState.DISCONNECTED.value

        # Reconnect
        reconn_sess = orchestrator.handle_reconnect(session.session_id)
        assert reconn_sess.state == InterviewState.INTRODUCTION.value

    def test_model_degradation_and_cancellation(self):
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session()
        orchestrator.mark_ready(session.session_id)
        orchestrator.start_session(session.session_id)

        # Degraded
        deg_sess = orchestrator.mark_model_degraded(session.session_id, degraded=True)
        assert deg_sess.is_degraded is True

        # Cancel
        canc_sess = orchestrator.cancel_session(session.session_id, reason="candidate_withdrew")
        assert canc_sess.state == InterviewState.CANCELLED.value

    def test_timing_and_progress_tracking(self):
        orchestrator = InterviewOrchestrator(store=InterviewSessionStore())
        session = orchestrator.create_session(
            role_title="Software Engineer",
            company_name="Microsoft",
            mode=InterviewMode.TECHNICAL_SCREENING,
        )
        orchestrator.mark_ready(session.session_id)
        orchestrator.start_session(session.session_id)

        timing = orchestrator.get_session_timing(session.session_id)
        assert timing["total_budget_seconds"] == 35 * 60
        assert timing["remaining_seconds"] > 0
        assert timing["is_expired"] is False

        progress = orchestrator.get_progress(session.session_id)
        assert progress["state"] == InterviewState.INTRODUCTION.value
        assert progress["total_sections"] == 4
        assert progress["progress_percent"] >= 0.0
