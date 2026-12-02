"""
HireMe AI Interview State Orchestrator
======================================
The central Server-Authoritative State Machine for real-time AI interviews.
Enforces:
  - Strict linear state flow & exceptional transitions:
    created -> researching -> ready -> introduction -> resume_discussion ->
    behavioral -> role_technical -> coding_or_case -> candidate_questions ->
    completed -> evaluating -> report_ready
  - Exceptional states: paused, disconnected, model_degraded, cancelled, failed
  - Server validation of all proposed model actions:
    ask_question, ask_follow_up, clarify, wait, advance, pause, end
    (The model NEVER mutates state directly)
  - Mode-based section sequencing (DSA skips to coding; sales/non-tech swaps code for case)
  - Strict follow-up limits: max_follow_ups (default 2); 3rd follow-up overridden to advance
  - Low confidence handling: transcript confidence < 0.55 triggers clarify without score penalty
  - Monotonic progressive hints (Levels 1, 2, 3)
  - Timer budget management and progress tracking
"""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

try:
    from models.interview import (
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
except ImportError:
    from backend.models.interview import (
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

try:
    from interview_store import InterviewSessionStore, interview_store
    from interview_fallbacks import generate_fallback_plan
except ImportError:
    from backend.interview_store import InterviewSessionStore, interview_store
    from backend.interview_fallbacks import generate_fallback_plan

log = logging.getLogger(__name__)

# Low confidence threshold for speech-to-text transcripts
LOW_CONFIDENCE_THRESHOLD = 0.55
DEFAULT_MAX_FOLLOW_UPS = 2

# Allowed direct state transitions map
VALID_TRANSITIONS: Dict[str, Set[str]] = {
    InterviewState.CREATED.value: {
        InterviewState.RESEARCHING.value,
        InterviewState.READY.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.RESEARCHING.value: {
        InterviewState.READY.value,
        InterviewState.FAILED.value,
        InterviewState.CANCELLED.value,
    },
    InterviewState.READY.value: {
        InterviewState.INTRODUCTION.value,
        InterviewState.RESUME_DISCUSSION.value,
        InterviewState.BEHAVIORAL.value,
        InterviewState.ROLE_TECHNICAL.value,
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.CANCELLED.value,
    },
    # In-interview active states can transition forward, pause, disconnect, cancel, or fail
    InterviewState.INTRODUCTION.value: {
        InterviewState.RESUME_DISCUSSION.value,
        InterviewState.BEHAVIORAL.value,
        InterviewState.ROLE_TECHNICAL.value,
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.COMPLETED.value,
        InterviewState.PAUSED.value,
        InterviewState.DISCONNECTED.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.RESUME_DISCUSSION.value: {
        InterviewState.BEHAVIORAL.value,
        InterviewState.ROLE_TECHNICAL.value,
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.COMPLETED.value,
        InterviewState.PAUSED.value,
        InterviewState.DISCONNECTED.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.BEHAVIORAL.value: {
        InterviewState.ROLE_TECHNICAL.value,
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.COMPLETED.value,
        InterviewState.PAUSED.value,
        InterviewState.DISCONNECTED.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.ROLE_TECHNICAL.value: {
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.COMPLETED.value,
        InterviewState.PAUSED.value,
        InterviewState.DISCONNECTED.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.CODING_OR_CASE.value: {
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.COMPLETED.value,
        InterviewState.PAUSED.value,
        InterviewState.DISCONNECTED.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.CANDIDATE_QUESTIONS.value: {
        InterviewState.COMPLETED.value,
        InterviewState.PAUSED.value,
        InterviewState.DISCONNECTED.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.COMPLETED.value: {
        InterviewState.EVALUATING.value,
        InterviewState.REPORT_READY.value,
        InterviewState.FAILED.value,
    },
    InterviewState.EVALUATING.value: {
        InterviewState.REPORT_READY.value,
        InterviewState.FAILED.value,
    },
    InterviewState.REPORT_READY.value: set(),  # Terminal state
    InterviewState.CANCELLED.value: set(),     # Terminal state
    InterviewState.FAILED.value: set(),        # Terminal state
    InterviewState.PAUSED.value: {
        # Can resume back to active states or cancel
        InterviewState.INTRODUCTION.value,
        InterviewState.RESUME_DISCUSSION.value,
        InterviewState.BEHAVIORAL.value,
        InterviewState.ROLE_TECHNICAL.value,
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
    InterviewState.DISCONNECTED.value: {
        InterviewState.INTRODUCTION.value,
        InterviewState.RESUME_DISCUSSION.value,
        InterviewState.BEHAVIORAL.value,
        InterviewState.ROLE_TECHNICAL.value,
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
        InterviewState.CANCELLED.value,
        InterviewState.FAILED.value,
    },
}


class OrchestratorError(Exception):
    """Raised when an invalid state transition or operation occurs."""
    pass


class InterviewOrchestrator:
    """
    Server-authoritative interview coordinator ensuring safety, state progression,
    follow-up capping, model action validation, and timer budget enforcement.
    """

    def __init__(self, store: Optional[InterviewSessionStore] = None):
        self.store = store or interview_store

    # =========================================================================
    # Session Lifecycle & Initialization
    # =========================================================================

    def create_session(
        self,
        role_title: str = "Software Engineer",
        company_name: str = "Tech Corp",
        mode: str | InterviewMode = InterviewMode.FULL_MOCK,
        user_id: Optional[str] = None,
        job_id: Optional[str] = None,
        candidate_skills: Optional[List[str]] = None,
        experience_level: str = "mid",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> InterviewSession:
        """
        Creates a new interview session and initializes a deterministic fallback plan.
        State: created.
        """
        session_id = f"intv_{uuid.uuid4().hex[:12]}"
        mode_val = mode.value if isinstance(mode, InterviewMode) else str(mode)

        # Generate plan deterministically in < 1ms
        plan = generate_fallback_plan(
            session_id=session_id,
            mode=mode_val,
            role_title=role_title,
            company_name=company_name,
            candidate_skills=candidate_skills,
            experience_level=experience_level,
        )

        session = InterviewSession(
            session_id=session_id,
            user_id=user_id,
            job_id=job_id,
            role_title=role_title,
            company_name=company_name,
            mode=mode_val,
            state=InterviewState.CREATED.value,
            plan=plan,
            current_section_index=0,
            current_question_index=0,
            metadata=metadata or {},
        )

        self.store.save_session(session)
        self.store.publish_event(session_id, {
            "event_type": "state_change",
            "data": {
                "from_state": None,
                "to_state": session.state,
                "mode": session.mode,
            }
        })

        return session

    def mark_ready(self, session_id: str) -> InterviewSession:
        """Transitions state from created / researching to ready."""
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            self._transition_state(session, InterviewState.READY.value)
            self.store.save_session(session)
            return session

    def start_session(self, session_id: str) -> InterviewSession:
        """
        Starts the interview by transitioning from ready to the first section.
        Creates the opening turn for the first question.
        """
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)

            if session.state not in (InterviewState.READY.value, InterviewState.CREATED.value):
                raise OrchestratorError(f"Cannot start interview from state: {session.state}")

            if not session.plan or not session.plan.sections:
                raise OrchestratorError("Cannot start interview: session has no plan or sections.")

            first_section = session.plan.sections[0]
            self._transition_state(session, first_section.name)

            session.current_section_index = 0
            session.current_question_index = 0

            # Launch opening question turn
            opening_q = first_section.questions[0] if first_section.questions else None
            prompt_text = opening_q.question_text if opening_q else "Welcome! Let's get started."
            q_id = opening_q.id if opening_q else "q_opening"

            turn = TurnState(
                turn_index=len(session.turns) + 1,
                section=session.state,
                question_id=q_id,
                action=ModelActionType.ASK_QUESTION.value,
                interviewer_prompt=prompt_text,
                follow_up_count=0,
                hint_level=0,
            )
            session.current_turn = turn
            session.turns.append(turn)

            self.store.save_session(session)

            self.store.publish_event(session_id, {
                "event_type": "interviewer_speaking",
                "data": {
                    "section": session.state,
                    "question_id": q_id,
                    "content": prompt_text,
                    "turn_index": turn.turn_index,
                }
            })

            return session

    # =========================================================================
    # Model Action Validation & Processing (Model NEVER mutates state directly)
    # =========================================================================

    def process_model_action(
        self,
        session_id: str,
        proposal: ModelActionProposal,
    ) -> Tuple[ModelActionProposal, InterviewSession]:
        """
        Validates model-proposed actions against authoritative rules:
          - Caps follow-ups at max_follow_ups (default 2); if model asks 3rd, overrides to advance.
          - Validates question belongs to active section.
          - Transitions state safely.
        Returns the sanctioned (possibly overridden) action and updated session.
        """
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            current_turn = session.current_turn

            # Guard against terminated sessions
            if session.state in (InterviewState.COMPLETED.value, InterviewState.CANCELLED.value, InterviewState.FAILED.value):
                raise OrchestratorError(f"Cannot process model actions in terminal state '{session.state}'")

            current_q = self._get_active_question(session)
            max_follow_ups = current_q.max_follow_ups if current_q else DEFAULT_MAX_FOLLOW_UPS
            sanctioned_action = proposal.action
            sanctioned_content = proposal.content

            # -----------------------------------------------------------------
            # 1. Action: ASK_FOLLOW_UP (Rule: Cap strictly at max_follow_ups)
            # -----------------------------------------------------------------
            if proposal.action == ModelActionType.ASK_FOLLOW_UP:
                curr_follow_ups = current_turn.follow_up_count if current_turn else 0

                if curr_follow_ups >= max_follow_ups:
                    # OVERRIDE: Cap reached. Force transition to ADVANCE.
                    log.info(
                        "ORCHESTRATOR OVERRIDE: Session %s follow-up limit (%d) reached. Overriding to ADVANCE.",
                        session_id, max_follow_ups
                    )
                    sanctioned_action = ModelActionType.ADVANCE
                    sanctioned_content = (
                        "Thank you for those details! That gave me a solid understanding. "
                        "Let's move forward to the next topic."
                    )
                else:
                    # Permitted follow-up
                    if current_turn:
                        current_turn.follow_up_count += 1
                        current_turn.action = ModelActionType.ASK_FOLLOW_UP.value

            # -----------------------------------------------------------------
            # 2. Action: ADVANCE
            # -----------------------------------------------------------------
            if sanctioned_action == ModelActionType.ADVANCE:
                self._advance_question_or_section(session)
                next_q = self._get_active_question(session)

                if session.state == InterviewState.COMPLETED.value:
                    sanctioned_action = ModelActionType.END
                    sanctioned_content = (
                        "That wraps up all our questions today! Thank you so much for your time. "
                        "Our system is now synthesizing your performance evaluation."
                    )
                else:
                    sanctioned_action = ModelActionType.ASK_QUESTION
                    if next_q:
                        sanctioned_content = next_q.question_text

                # Create next turn
                turn_idx = len(session.turns) + 1
                q_id = next_q.id if next_q else "q_transition"
                new_turn = TurnState(
                    turn_index=turn_idx,
                    section=session.state,
                    question_id=q_id,
                    action=sanctioned_action.value,
                    interviewer_prompt=sanctioned_content,
                    follow_up_count=0,
                    hint_level=0,
                )
                session.current_turn = new_turn
                session.turns.append(new_turn)

            # -----------------------------------------------------------------
            # 3. Action: CLARIFY
            # -----------------------------------------------------------------
            elif sanctioned_action == ModelActionType.CLARIFY:
                if current_turn:
                    current_turn.action = ModelActionType.CLARIFY.value

            # -----------------------------------------------------------------
            # 4. Action: END
            # -----------------------------------------------------------------
            elif sanctioned_action == ModelActionType.END:
                self._transition_state(session, InterviewState.COMPLETED.value)
                sanctioned_content = (
                    "Thank you for completing this interview session. "
                    "We are preparing your detailed scorecard and feedback report now."
                )

            # -----------------------------------------------------------------
            # 5. Action: PAUSE
            # -----------------------------------------------------------------
            elif sanctioned_action == ModelActionType.PAUSE:
                self._pause_internal(session, reason="model_pause_request")

            # Update event & persistence
            self.store.save_session(session)

            effective_proposal = ModelActionProposal(
                action=sanctioned_action,
                content=sanctioned_content,
                question_id=session.current_turn.question_id if session.current_turn else None,
                target_section=session.state,
                reasoning=proposal.reasoning,
                metadata={
                    "original_action": proposal.action.value,
                    "was_overridden": proposal.action != sanctioned_action,
                }
            )

            self.store.publish_event(session_id, {
                "event_type": "interviewer_speaking",
                "data": {
                    "action": effective_proposal.action.value,
                    "content": effective_proposal.content,
                    "section": session.state,
                    "follow_up_count": session.current_turn.follow_up_count if session.current_turn else 0,
                    "turn_index": session.current_turn.turn_index if session.current_turn else 0,
                }
            })

            return effective_proposal, session

    # =========================================================================
    # Candidate Response & Low Confidence Handling
    # =========================================================================

    def submit_candidate_turn(
        self,
        session_id: str,
        response_text: str,
        transcript_confidence: Optional[float] = None,
    ) -> Tuple[Optional[str], InterviewSession]:
        """
        Processes candidate response text or transcript.
        If transcript confidence < 0.55:
          - Flags low confidence.
          - Does NOT penalize candidate score.
          - Returns a clarification prompt asking candidate to repeat or type.
        Otherwise:
          - Records response in current turn.
          - Returns None (ready for model evaluation/next turn).
        """
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            current_turn = session.current_turn

            if not current_turn:
                raise OrchestratorError("No active turn found for session.")

            # Low confidence check (< 0.55)
            is_low_conf = (
                transcript_confidence is not None
                and transcript_confidence < LOW_CONFIDENCE_THRESHOLD
            )

            if is_low_conf:
                current_turn.low_confidence_flag = True
                current_turn.transcript_confidence = transcript_confidence

                clarification_msg = (
                    "I had a little trouble catching that clearly. Could you please repeat "
                    "your last point, or feel free to type it in the chat box?"
                )

                self.store.save_session(session)
                self.store.publish_event(session_id, {
                    "event_type": "low_confidence_detected",
                    "data": {
                        "confidence": transcript_confidence,
                        "clarification_prompt": clarification_msg,
                    }
                })

                return clarification_msg, session

            # Normal acceptable response
            current_turn.candidate_response = response_text
            current_turn.transcript_confidence = transcript_confidence
            current_turn.ended_at = time.time()

            self.store.save_session(session)
            self.store.publish_event(session_id, {
                "event_type": "candidate_speaking",
                "data": {
                    "turn_index": current_turn.turn_index,
                    "response": response_text,
                    "confidence": transcript_confidence,
                }
            })

            return None, session

    # =========================================================================
    # Hint Policy (Monotonic Progression: Level 1 -> 2 -> 3)
    # =========================================================================

    _ACTIVE_HINT_STATES = {
        InterviewState.INTRODUCTION.value,
        InterviewState.RESUME_DISCUSSION.value,
        InterviewState.BEHAVIORAL.value,
        InterviewState.ROLE_TECHNICAL.value,
        InterviewState.CODING_OR_CASE.value,
        InterviewState.CANDIDATE_QUESTIONS.value,
    }

    def request_hint(self, session_id: str) -> Tuple[Optional[str], InterviewSession]:
        """
        Requests progressive hint for current question:
          Level 1: Conceptual nudge / direction.
          Level 2: Structural approach / data structure.
          Level 3: Pseudocode / solution & edge cases.
        Guards against paused or non-active states and monotonically advances
        hint_level up to 3 without duplicating hint levels in hints_given.
        """
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)

            if session.state not in self._ACTIVE_HINT_STATES:
                raise OrchestratorError(
                    f"Cannot request a hint while session is in non-active state '{session.state}'."
                )

            current_turn = session.current_turn
            current_q = self._get_active_question(session)

            if not current_turn or not current_q:
                raise OrchestratorError("No active question or turn to request a hint for.")

            available_hints = current_q.hints or []
            prev_level = current_turn.hint_level
            next_level = min(prev_level + 1, 3)

            if available_hints and next_level <= len(available_hints):
                hint_text = available_hints[next_level - 1]
            elif available_hints:
                hint_text = available_hints[-1]
            else:
                hint_text = "Think about the problem's inputs, expected outputs, and any natural invariants."

            notes = dict(current_turn.evaluation_notes or {})
            hints_given = list(notes.get("hints_given") or [])
            hint_levels = list(notes.get("hint_levels_given") or [])

            if next_level > prev_level and next_level not in hint_levels:
                current_turn.hint_level = next_level
                hint_levels.append(next_level)
                if hint_text not in hints_given:
                    hints_given.append(hint_text)
                notes["hints_given"] = hints_given
                notes["hint_levels_given"] = hint_levels
                current_turn.evaluation_notes = notes

                self.store.save_session(session)
                self.store.publish_event(session_id, {
                    "event_type": "hint_revealed",
                    "data": {
                        "question_id": current_q.id,
                        "hint_level": next_level,
                        "hint_text": hint_text,
                        "hints_given": hints_given,
                    }
                })

            return hint_text, session

    # =========================================================================
    # Exceptional States: Pause, Resume, Disconnect, Reconnect, Degraded
    # =========================================================================

    def pause_session(self, session_id: str, reason: str = "candidate_paused") -> InterviewSession:
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            self._pause_internal(session, reason=reason)
            self.store.save_session(session)
            return session

    def _pause_internal(self, session: InterviewSession, reason: str) -> None:
        if session.state == InterviewState.PAUSED.value:
            return

        session.previous_state = session.state
        self._transition_state(session, InterviewState.PAUSED.value)
        session.paused_at = time.time()

        self.store.publish_event(session.session_id, {
            "event_type": "session_paused",
            "data": {
                "reason": reason,
                "paused_at": session.paused_at,
            }
        })

    def resume_session(self, session_id: str) -> InterviewSession:
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)

            if session.state != InterviewState.PAUSED.value:
                return session

            now = time.time()
            if session.paused_at is not None:
                pause_duration = now - session.paused_at
                session.total_paused_duration_seconds += pause_duration
                session.paused_at = None

            restore_state = session.previous_state or InterviewState.INTRODUCTION.value
            self._transition_state(session, restore_state)

            self.store.save_session(session)
            self.store.publish_event(session_id, {
                "event_type": "session_resumed",
                "data": {
                    "resumed_state": session.state,
                    "resumed_at": now,
                }
            })

            return session

    def handle_disconnect(self, session_id: str) -> InterviewSession:
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            if session.state in (InterviewState.COMPLETED.value, InterviewState.CANCELLED.value, InterviewState.FAILED.value):
                return session

            session.previous_state = session.state
            self._transition_state(session, InterviewState.DISCONNECTED.value)
            session.paused_at = time.time()

            self.store.save_session(session)
            self.store.publish_event(session_id, {
                "event_type": "candidate_disconnected",
                "data": {
                    "disconnected_at": time.time(),
                }
            })

            return session

    def handle_reconnect(self, session_id: str) -> InterviewSession:
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            if session.state != InterviewState.DISCONNECTED.value:
                return session

            now = time.time()
            if session.paused_at is not None:
                session.total_paused_duration_seconds += (now - session.paused_at)
                session.paused_at = None

            restore_state = session.previous_state or InterviewState.INTRODUCTION.value
            self._transition_state(session, restore_state)

            self.store.save_session(session)
            self.store.publish_event(session_id, {
                "event_type": "candidate_reconnected",
                "data": {
                    "reconnected_state": session.state,
                    "time": now,
                }
            })

            return session

    def mark_model_degraded(self, session_id: str, degraded: bool = True) -> InterviewSession:
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            session.is_degraded = degraded

            self.store.save_session(session)
            self.store.publish_event(session_id, {
                "event_type": "model_degraded_status",
                "data": {
                    "is_degraded": degraded,
                    "message": "Model degraded; falling back to deterministic questions." if degraded else "Model recovered.",
                }
            })

            return session

    def cancel_session(self, session_id: str, reason: str = "user_cancelled") -> InterviewSession:
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            self._transition_state(session, InterviewState.CANCELLED.value)

            self.store.save_session(session)
            self.store.publish_event(session_id, {
                "event_type": "session_cancelled",
                "data": {"reason": reason}
            })

            return session

    def fail_session(self, session_id: str, error_message: str) -> InterviewSession:
        with self.store.acquire_session_lock(session_id):
            session = self._require_session(session_id)
            self._transition_state(session, InterviewState.FAILED.value)
            session.metadata["error"] = error_message

            self.store.save_session(session)
            self.store.publish_event(session_id, {
                "event_type": "session_failed",
                "data": {"error": error_message}
            })

            return session

    # =========================================================================
    # Timer & Budget Management
    # =========================================================================

    def get_session_timing(self, session_id: str) -> Dict[str, Any]:
        """Calculates active elapsed time, remaining seconds, and budget expiration."""
        session = self._require_session(session_id)
        now = time.time()

        paused_adj = session.total_paused_duration_seconds
        if session.paused_at is not None:
            paused_adj += (now - session.paused_at)

        total_budget_seconds = (session.plan.total_duration_minutes * 60) if session.plan else 2700
        elapsed_active = max(0.0, (now - session.created_at) - paused_adj)
        remaining = max(0.0, total_budget_seconds - elapsed_active)
        is_expired = (remaining <= 0.0)

        # Auto-complete if budget exhausted during active interview
        if is_expired and session.state not in (
            InterviewState.COMPLETED.value,
            InterviewState.EVALUATING.value,
            InterviewState.REPORT_READY.value,
            InterviewState.CANCELLED.value,
            InterviewState.FAILED.value
        ):
            with self.store.acquire_session_lock(session_id):
                session = self._require_session(session_id)
                self._transition_state(session, InterviewState.COMPLETED.value)
                self.store.save_session(session)
                self.store.publish_event(session_id, {
                    "event_type": "timer_expired",
                    "data": {"message": "Session time limit reached. Auto-completing interview."}
                })

        return {
            "session_id": session_id,
            "total_budget_seconds": total_budget_seconds,
            "elapsed_active_seconds": round(elapsed_active, 1),
            "remaining_seconds": round(remaining, 1),
            "is_expired": is_expired,
            "is_paused": session.paused_at is not None,
        }

    def get_progress(self, session_id: str) -> Dict[str, Any]:
        """Provides full progress diagnostics for frontend HUD."""
        session = self._require_session(session_id)
        plan = session.plan
        timing = self.get_session_timing(session_id)

        total_sections = len(plan.sections) if plan else 0
        total_questions = sum(len(s.questions) for s in plan.sections) if plan else 0

        # Estimate completed questions
        completed_q = sum(
            len(s.questions) for i, s in enumerate(plan.sections or [])
            if i < session.current_section_index
        ) + session.current_question_index

        pct = (completed_q / total_questions * 100) if total_questions > 0 else 0.0
        if session.state in (InterviewState.COMPLETED.value, InterviewState.EVALUATING.value, InterviewState.REPORT_READY.value):
            pct = 100.0

        current_sec = plan.sections[session.current_section_index] if (plan and session.current_section_index < len(plan.sections)) else None
        current_q = self._get_active_question(session)

        return {
            "session_id": session_id,
            "state": session.state,
            "mode": session.mode,
            "current_section_index": session.current_section_index,
            "total_sections": total_sections,
            "current_section_name": current_sec.name if current_sec else None,
            "current_section_title": current_sec.title if current_sec else None,
            "current_question_index": session.current_question_index,
            "current_question_title": current_q.title if current_q else None,
            "progress_percent": round(pct, 1),
            "turn_count": len(session.turns),
            "timing": timing,
            "is_degraded": session.is_degraded,
        }

    # =========================================================================
    # Internal Helpers
    # =========================================================================

    def _require_session(self, session_id: str) -> InterviewSession:
        session = self.store.get_session(session_id)
        if not session:
            raise OrchestratorError(f"Interview session {session_id} does not exist.")
        return session

    def _get_active_question(self, session: InterviewSession) -> Optional[QuestionCard]:
        if not session.plan or not session.plan.sections:
            return None
        sec_idx = session.current_section_index
        if sec_idx >= len(session.plan.sections):
            return None
        section = session.plan.sections[sec_idx]
        q_idx = session.current_question_index
        if q_idx >= len(section.questions):
            return None
        return section.questions[q_idx]

    def _advance_question_or_section(self, session: InterviewSession) -> None:
        """Marches current_question_index forward, or advances to next section."""
        if not session.plan or not session.plan.sections:
            self._transition_state(session, InterviewState.COMPLETED.value)
            return

        current_sec = session.plan.sections[session.current_section_index]

        # Check if more questions in current section
        if session.current_question_index + 1 < len(current_sec.questions):
            session.current_question_index += 1
            return

        # Mark current section completed
        current_sec.is_completed = True

        # Advance to next section in plan
        if session.current_section_index + 1 < len(session.plan.sections):
            session.current_section_index += 1
            session.current_question_index = 0
            next_sec = session.plan.sections[session.current_section_index]
            self._transition_state(session, next_sec.name)
        else:
            # Reached end of plan
            self._transition_state(session, InterviewState.COMPLETED.value)

    def _transition_state(self, session: InterviewSession, target_state: str) -> None:
        """Validates and applies state transition, emitting state_change event."""
        from_state = session.state
        if from_state == target_state:
            return

        allowed = VALID_TRANSITIONS.get(from_state, set())
        if target_state not in allowed:
            raise OrchestratorError(f"Illegal transition from state '{from_state}' to '{target_state}'")

        session.previous_state = from_state
        session.state = target_state

        self.store.publish_event(session.session_id, {
            "event_type": "state_change",
            "data": {
                "from_state": from_state,
                "to_state": target_state,
            }
        })


# Global singleton orchestrator
interview_orchestrator = InterviewOrchestrator()
