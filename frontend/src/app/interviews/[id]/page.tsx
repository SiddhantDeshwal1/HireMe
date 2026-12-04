'use client';

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import {
  Clock,
  Pause,
  Play,
  Square,
  MessageSquare,
  HelpCircle,
  Send,
  Volume2,
  VolumeX,
  Mic,
  MicOff,
  CheckCircle2,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  ShieldAlert,
  Lightbulb,
  FileText,
  User,
  Bot,
  ChevronRight,
  Loader2,
  Award,
  RotateCcw,
  Flag,
  Subtitles,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button, buttonVariants } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { PrepWindowPanel } from '@/components/interview/PrepWindowPanel';
import { InterviewCodingWorkspace } from '@/components/interview/InterviewCodingWorkspace';
import {
  asNumber,
  asOptionalNumber,
  asOptionalString,
  asStringArray,
  endInterviewEarly,
  fetchInterviewSession,
  fetchSpeechToken,
  isRecord,
  normalizeInterviewTurn,
  pauseInterview,
  requestClarification,
  requestQuestionHint,
  resumeInterview,
  skipPreparation,
  submitAnswer,
  submitTurnAnswer,
  subscribeInterviewEvents,
  uploadEncryptedAudio,
} from '@/lib/interviewApi';
import {
  InterviewSpeechClient,
  type SpeechConnectionState,
} from '@/lib/interviewSpeech';
import type {
  CodeExecutionResult,
  ConsentSettings,
  InterviewSession,
  QuestionCard,
  SpeechPlaybackSpeed,
} from '@/types/interview';

const SECTION_FLOW = [
  { key: 'introduction', label: '1. Introduction', short: 'Intro' },
  { key: 'resume_discussion', label: '2. Resume Discussion', short: 'Resume' },
  { key: 'behavioral', label: '3. Behavioral', short: 'Behavioral' },
  { key: 'role_technical', label: '4. Role Technical', short: 'Technical' },
  { key: 'coding_or_case', label: '5. Coding & Case', short: 'Coding' },
  { key: 'candidate_questions', label: '6. Candidate Q&A', short: 'Q&A' },
];

const PREP_STATES = new Set(['created', 'researching', 'ready', 'research_degraded']);
const TERMINAL_STATES = new Set(['evaluating', 'completed', 'report_ready', 'cancelled', 'failed']);
const PLAYBACK_SPEEDS: readonly SpeechPlaybackSpeed[] = [0.75, 1.0, 1.25, 1.5];

function parsePlaybackSpeed(val: unknown): SpeechPlaybackSpeed {
  if (val === 0.75 || val === 1.0 || val === 1.25 || val === 1.5) {
    return val;
  }
  return 1.0;
}

function extractTurnHintState(
  turn: unknown,
  fallbackHints?: string[]
): { hintLevel: number; hints: string[] } {
  if (!isRecord(turn)) {
    return { hintLevel: 0, hints: [] };
  }
  const notes = isRecord(turn.evaluation_notes) ? turn.evaluation_notes : null;
  const directHints = asStringArray(turn.hints_given);
  const noteHints = notes ? asStringArray(notes.hints_given) : [];
  const rawHints = directHints.length > 0 ? directHints : noteHints;
  const rawLevel = asNumber(turn.hint_level, rawHints.length);
  const hintLevel = Math.max(0, rawLevel);
  if (rawHints.length > 0) {
    return { hintLevel: Math.max(hintLevel, rawHints.length), hints: rawHints };
  }
  if (hintLevel > 0 && fallbackHints && fallbackHints.length > 0) {
    return { hintLevel, hints: fallbackHints.slice(0, hintLevel) };
  }
  return { hintLevel, hints: [] };
}

export default function InterviewLivePage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const interviewId = params?.id || 'session-default';

  // Session state
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Active timers (remaining seconds for total interview)
  const [totalRemainingSeconds, setTotalRemainingSeconds] = useState(45 * 60);
  const [isPaused, setIsPaused] = useState(false);

  // Candidate Composer & Turn ASR Metadata
  const [candidateInput, setCandidateInput] = useState('');
  const [isSubmittingAnswer, setIsSubmittingAnswer] = useState(false);
  const [warmupDraft, setWarmupDraft] = useState('');

  // Accessibility & Consent state (honored from session creation)
  const [captionsEnabled, setCaptionsEnabled] = useState(true);
  const [playbackSpeed, setPlaybackSpeed] = useState<SpeechPlaybackSpeed>(1.0);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [extendedTimers, setExtendedTimers] = useState(false);
  const [activeConsent, setActiveConsent] = useState<ConsentSettings | undefined>(undefined);

  // Real-time Voice, ASR, TTS & Fallback state
  const [isVoiceMode, setIsVoiceMode] = useState(false);
  const [speechConnectionState, setSpeechConnectionState] =
    useState<SpeechConnectionState>('idle');
  const [speechFallbackActive, setSpeechFallbackActive] = useState(false);
  const [speechFallbackReason, setSpeechFallbackReason] = useState<string | null>(null);
  const [isMicRecording, setIsMicRecording] = useState(false);
  const [isPushToTalkHeld, setIsPushToTalkHeld] = useState(false);
  const [micRmsLevel, setMicRmsLevel] = useState(0);
  const [isTtsPlaying, setIsTtsPlaying] = useState(false);
  const [canReplayQuestion, setCanReplayQuestion] = useState(true);

  // Captions & Low-confidence / Flagging state
  const [interimCaption, setInterimCaption] = useState('');
  const [finalCaption, setFinalCaption] = useState('');
  const [turnConfidence, setTurnConfidence] = useState<number>(1.0);
  const [isLowConfidence, setIsLowConfidence] = useState(false);
  const [lowConfidenceMessage, setLowConfidenceMessage] = useState<string | null>(null);
  const [flaggedTranscription, setFlaggedTranscription] = useState(false);

  // Clarification modal
  const [isClarifyOpen, setIsClarifyOpen] = useState(false);
  const [clarifyQuery, setClarifyQuery] = useState('');
  const [isClarifying, setIsClarifying] = useState(false);
  const [clarificationHistory, setClarificationHistory] = useState<
    Array<{ q: string; a: string }>
  >([]);

  // End early confirmation modal
  const [isEndEarlyConfirmOpen, setIsEndEarlyConfirmOpen] = useState(false);

  // Hints (server-authoritative via POST /hint and session.current_turn / SSE)
  const [currentHintLevel, setCurrentHintLevel] = useState(0);
  const [revealedHints, setRevealedHints] = useState<string[]>([]);
  const [isRequestingHint, setIsRequestingHint] = useState(false);
  const [hintError, setHintError] = useState<string | null>(null);

  // Evaluating state countdown / step animation
  const [evaluatingStep, setEvaluatingStep] = useState(1);
  const [isEndingInterview, setIsEndingInterview] = useState(false);

  // Refs for WebSocket speech client, barge-in, recorded audio, and chat scrolling
  const turnsEndRef = useRef<HTMLDivElement>(null);
  const speechClientRef = useRef<InterviewSpeechClient | null>(null);
  const isTtsPlayingRef = useRef(false);
  const playbackSpeedRef = useRef<SpeechPlaybackSpeed>(1.0);
  const lastTtsAudioRef = useRef<{
    audio_url?: string;
    audio_base64?: string;
    mime_type?: string;
  } | null>(null);
  const pendingAudioRef = useRef<{ blob: Blob; durationMs: number } | null>(null);
  const currentQuestionHintsRef = useRef<string[] | undefined>(undefined);
  const currentTurnIdRef = useRef<string | null>(null);

  // Sync ref helpers
  useEffect(() => {
    isTtsPlayingRef.current = isTtsPlaying;
  }, [isTtsPlaying]);

  useEffect(() => {
    playbackSpeedRef.current = playbackSpeed;
  }, [playbackSpeed]);

  const syncHintsFromSession = useCallback((nextSession: InterviewSession) => {
    const sec = nextSession.plan?.sections?.[nextSession.current_section_index];
    const q = sec?.questions?.[nextSession.current_question_index];
    const { hintLevel, hints } = extractTurnHintState(nextSession.current_turn, q?.hints);
    setCurrentHintLevel(hintLevel);
    setRevealedHints(hints);
    setHintError(null);
  }, []);

  // Load session initially and hydrate consent / accessibility / inputMode / hints
  useEffect(() => {
    let alive = true;
    fetchInterviewSession(interviewId)
      .then((data) => {
        if (!alive) return;
        setSession(data);
        setIsPaused(data.state === 'paused');
        syncHintsFromSession(data);

        const totalMins = data.duration_minutes ?? data.plan?.total_duration_minutes ?? 45;
        const elapsed = data.elapsed_active_seconds ?? 0;
        setTotalRemainingSeconds(Math.max(0, Math.round(totalMins * 60 - elapsed)));

        const acc = data.accessibility;
        setCaptionsEnabled(acc?.captions_enabled !== false);
        setPlaybackSpeed(parsePlaybackSpeed(acc?.playback_speed));
        setReducedMotion(Boolean(acc?.reduce_motion));
        setExtendedTimers(Boolean(acc?.extended_timers));
        setActiveConsent(data.consent);

        const wantsVoice =
          data.input_mode === 'voice' ||
          data.input_mode === 'mixed' ||
          Boolean(data.voice_enabled);
        const hasMicConsent = data.consent ? data.consent.mic_consent : wantsVoice;

        if (data.state === 'speech_fallback') {
          setSpeechFallbackActive(true);
          setSpeechFallbackReason(
            'Session entered text fallback mode. All typed answers remain preserved.'
          );
          setIsVoiceMode(false);
        } else {
          setIsVoiceMode(wantsVoice && hasMicConsent);
        }

        setIsLoading(false);
      })
      .catch((err) => {
        if (!alive) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : 'Failed to load interview session. Please check your network connection.'
        );
        setIsLoading(false);
      });

    return () => {
      alive = false;
    };
  }, [interviewId, syncHintsFromSession]);

  const sessionId = session?.session_id ?? null;
  const isSessionInPrep = Boolean(session && PREP_STATES.has(session.state));
  const isSessionTerminal = Boolean(session && TERMINAL_STATES.has(session.state));
  const sessionInputMode = session?.input_mode ?? 'text';
  const sessionAllowsVoice =
    (sessionInputMode === 'voice' ||
      sessionInputMode === 'mixed' ||
      Boolean(session?.voice_enabled)) &&
    (activeConsent?.mic_consent ?? true);

  // Subscribe to SSE turn.updated / hint_revealed events during live session
  useEffect(() => {
    if (isLoading || !sessionId || isSessionInPrep || isSessionTerminal) {
      return;
    }

    const unsubscribe = subscribeInterviewEvents(sessionId, (event) => {
      const data = isRecord(event.data) ? event.data : {};

      if (event.event_type === 'turn.updated') {
        if (isRecord(data.turn)) {
          const normalizedTurn = normalizeInterviewTurn(data.turn);
          const incomingTurnId = normalizedTurn?.turn_id ?? asOptionalString(data.turn.turn_id ?? data.turn.id) ?? null;
          const isNewTurn = Boolean(incomingTurnId && incomingTurnId !== currentTurnIdRef.current);
          const turnState = extractTurnHintState(data.turn, currentQuestionHintsRef.current);

          if (isNewTurn) {
            setCurrentHintLevel(turnState.hintLevel);
            setRevealedHints(turnState.hints);
            setHintError(null);
          } else {
            setCurrentHintLevel((prev) => Math.max(prev, turnState.hintLevel));
            if (turnState.hints.length > 0) {
              setRevealedHints(turnState.hints);
            }
          }

          if (normalizedTurn) {
            setSession((prev) =>
              prev
                ? {
                    ...prev,
                    state: typeof data.state === 'string' ? data.state : prev.state,
                    current_turn: normalizedTurn,
                  }
                : prev
            );
          }
        } else if (
          data.action === 'hint' ||
          data.hint_level !== undefined ||
          data.hint_text !== undefined ||
          data.hints_given !== undefined
        ) {
          const nextLevel = asOptionalNumber(data.hint_level);
          const hintText = asOptionalString(data.hint_text) ?? asOptionalString(data.hint);
          const hintsGiven = asStringArray(data.hints_given);
          if (nextLevel !== undefined) {
            setCurrentHintLevel((prev) => Math.max(prev, nextLevel));
          }
          if (hintsGiven.length > 0) {
            setRevealedHints(hintsGiven);
          } else if (hintText && hintText.trim()) {
            setRevealedHints((prev) => {
              const next = [...prev];
              const idx = nextLevel !== undefined && nextLevel > 0 ? nextLevel - 1 : next.length;
              next[idx] = hintText.trim();
              return next;
            });
          }
        }

        if (typeof data.paused === 'boolean') {
          setIsPaused(data.paused);
        } else if (data.resumed === true) {
          setIsPaused(false);
        }
        if (typeof data.state === 'string') {
          const nextState = data.state;
          setSession((prev) => (prev ? { ...prev, state: nextState } : prev));
        }
      } else if (event.event_type === 'hint_revealed') {
        const nextLevel = asOptionalNumber(data.hint_level);
        const hintText = asOptionalString(data.hint_text) ?? asOptionalString(data.hint);
        const hintsGiven = asStringArray(data.hints_given);
        if (nextLevel !== undefined) {
          setCurrentHintLevel((prev) => Math.max(prev, nextLevel));
        }
        if (hintsGiven.length > 0) {
          setRevealedHints(hintsGiven);
        } else if (hintText && hintText.trim()) {
          setRevealedHints((prev) => {
            const next = [...prev];
            const idx = nextLevel !== undefined && nextLevel > 0 ? nextLevel - 1 : next.length;
            next[idx] = hintText.trim();
            return next;
          });
        }
      } else if (event.event_type === 'eval.completed') {
        const nextState = asOptionalString(data.state) ?? 'report_ready';
        setSession((prev) => (prev ? { ...prev, state: nextState } : prev));
      }
    });

    return () => {
      unsubscribe();
    };
  }, [isLoading, isSessionInPrep, isSessionTerminal, sessionId]);

  // Connect InterviewSpeechClient when entering live voice/mixed interview
  useEffect(() => {
    if (
      isLoading ||
      !sessionId ||
      isSessionInPrep ||
      isSessionTerminal ||
      !sessionAllowsVoice ||
      speechFallbackActive
    ) {
      return;
    }

    let alive = true;
    const client = new InterviewSpeechClient({
      autoPlayTts: true,
      initialPlaybackSpeed: playbackSpeedRef.current,
      callbacks: {
        onConnectionChange: (nextState) => {
          if (alive) setSpeechConnectionState(nextState);
        },
        onInterimCaption: (evt) => {
          if (!alive) return;
          setInterimCaption(evt.text);
        },
        onFinalTranscript: (evt) => {
          if (!alive) return;
          setInterimCaption('');
          setFinalCaption(evt.text);
          if (typeof evt.confidence === 'number') {
            setTurnConfidence(evt.confidence);
            if (evt.low_confidence || evt.confidence < 0.55) {
              setIsLowConfidence(true);
              setLowConfidenceMessage(
                'Low speech recognition confidence detected — review or edit the transcript below, or flag without rubric penalty.'
              );
            }
          } else if (evt.low_confidence) {
            setIsLowConfidence(true);
          }
          if (evt.text.trim()) {
            setCandidateInput((prev) =>
              prev.trim() ? `${prev.trimEnd()} ${evt.text.trim()}` : evt.text.trim()
            );
          }
        },
        onLowConfidence: (evt) => {
          if (!alive) return;
          setTurnConfidence(evt.confidence);
          setIsLowConfidence(true);
          setLowConfidenceMessage(
            evt.message ||
              `Speech confidence was low (${Math.round(evt.confidence * 100)}%). You can edit the transcript or flag the issue without penalty.`
          );
        },
        onTtsAudio: (evt) => {
          if (!alive) return;
          lastTtsAudioRef.current = {
            audio_url: evt.audio_url,
            audio_base64: evt.audio_base64,
            mime_type: evt.mime_type,
          };
          setIsTtsPlaying(true);
        },
        onTtsStop: () => {
          if (!alive) return;
          setIsTtsPlaying(false);
        },
        onFallback: (evt) => {
          if (!alive) return;
          setIsMicRecording(false);
          setIsPushToTalkHeld(false);
          setIsTtsPlaying(false);
          setIsVoiceMode(false);
          setSpeechFallbackActive(true);
          setSpeechFallbackReason(
            evt.message || 'Live speech unavailable; switched cleanly to text mode.'
          );
          toast.info(evt.message || 'Switched to text fallback mode without losing your draft.');
        },
        onError: (evt) => {
          if (!alive) return;
          toast.error(evt.message || 'Speech stream encountered an error.');
        },
        onMicLevel: (rms) => {
          if (!alive) return;
          setMicRmsLevel(rms);
          // Automatic barge-in when candidate starts speaking over interviewer TTS
          if (isTtsPlayingRef.current && rms > 0.025) {
            isTtsPlayingRef.current = false;
            setIsTtsPlaying(false);
            client.sendBargeIn();
          }
        },
      },
    });

    speechClientRef.current = client;

    async function initSpeechStream() {
      await Promise.resolve();
      if (!alive) return;
      try {
        const tokenResp = await fetchSpeechToken(interviewId, sessionInputMode);
        if (!alive) return;
        const connected = await client.connect(interviewId, tokenResp);
        if (!alive) return;
        if (!connected) {
          setIsVoiceMode(false);
          setSpeechFallbackActive(true);
        }
      } catch (err) {
        if (!alive) return;
        const msg =
          err instanceof Error
            ? err.message
            : 'Speech token unavailable; switched to text mode.';
        setSpeechConnectionState('fallback');
        setSpeechFallbackActive(true);
        setSpeechFallbackReason(msg);
        setIsVoiceMode(false);
      }
    }

    void initSpeechStream();

    return () => {
      alive = false;
      speechClientRef.current = null;
      void client.disconnect();
    };
  }, [
    interviewId,
    isLoading,
    sessionId,
    isSessionInPrep,
    isSessionTerminal,
    sessionAllowsVoice,
    sessionInputMode,
    speechFallbackActive,
  ]);

  // Total session countdown timer (ticks every second if not paused and active)
  useEffect(() => {
    if (isPaused || isLoading || !session || isEndingInterview) return;
    if (
      session.state === 'evaluating' ||
      session.state === 'completed' ||
      session.state === 'report_ready'
    ) {
      return;
    }

    const timer = setInterval(() => {
      setTotalRemainingSeconds((prev) => Math.max(0, prev - 1));
    }, 1000);

    return () => clearInterval(timer);
  }, [isPaused, isLoading, session, isEndingInterview]);

  // Evaluating progression redirect effect
  useEffect(() => {
    const isEvaluatingOrReady =
      isEndingInterview ||
      session?.state === 'evaluating' ||
      session?.state === 'completed' ||
      session?.state === 'report_ready';
    if (!isEvaluatingOrReady) return;

    const intervalMs = session?.state === 'report_ready' ? 250 : 1200;
    const stepTimer = setInterval(() => {
      setEvaluatingStep((prev) => (prev < 4 ? prev + 1 : 4));
    }, intervalMs);

    return () => clearInterval(stepTimer);
  }, [isEndingInterview, session?.state]);

  useEffect(() => {
    const isEvaluatingOrReady =
      session?.state === 'evaluating' ||
      session?.state === 'completed' ||
      session?.state === 'report_ready';
    if (!isEvaluatingOrReady) return;
    if (evaluatingStep < 4) return;

    const redirectTimer = setTimeout(() => {
      router.push(`/interviews/${encodeURIComponent(interviewId)}/report`);
    }, 300);
    return () => clearTimeout(redirectTimer);
  }, [session?.state, evaluatingStep, interviewId, router]);

  // Close open modals on Escape key
  useEffect(() => {
    if (!isClarifyOpen && !isEndEarlyConfirmOpen) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsClarifyOpen(false);
        setIsEndEarlyConfirmOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [isClarifyOpen, isEndEarlyConfirmOpen]);

  // Scroll to bottom of chat when turns update
  useEffect(() => {
    if (session?.turns.length) {
      turnsEndRef.current?.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth' });
    }
  }, [session?.turns.length, reducedMotion]);

  const resetTurnSpeechState = useCallback(() => {
    speechClientRef.current?.resetQuestionReplay();
    lastTtsAudioRef.current = null;
    pendingAudioRef.current = null;
    setCanReplayQuestion(true);
    setInterimCaption('');
    setFinalCaption('');
    setTurnConfidence(1.0);
    setIsLowConfidence(false);
    setLowConfidenceMessage(null);
    setFlaggedTranscription(false);
    setIsTtsPlaying(false);
  }, []);

  // Handle Prep Ready / Start Interview
  const handlePrepReady = useCallback(async () => {
    try {
      const updated = await skipPreparation(interviewId);
      setSession(updated);
      syncHintsFromSession(updated);
      resetTurnSpeechState();
      if (warmupDraft.trim()) {
        setCandidateInput((prev) => (prev.trim() ? prev : warmupDraft.trim()));
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not start the interview session.');
    }
  }, [interviewId, resetTurnSpeechState, syncHintsFromSession, warmupDraft]);

  // Handle Skip Preparation
  const handleSkipPrep = useCallback(async () => {
    try {
      const updated = await skipPreparation(interviewId);
      setSession(updated);
      syncHintsFromSession(updated);
      resetTurnSpeechState();
      if (warmupDraft.trim()) {
        setCandidateInput((prev) => (prev.trim() ? prev : warmupDraft.trim()));
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : 'Could not launch the interview session.');
    }
  }, [interviewId, resetTurnSpeechState, syncHintsFromSession, warmupDraft]);

  // Voice capture controls (Toggle & Push-to-Talk)
  const startMicCaptureFlow = useCallback(async () => {
    if (isPaused) return;

    const client = speechClientRef.current;
    if (!client) {
      toast.error('Speech client is not connected. Continuing in text mode.');
      setIsVoiceMode(false);
      setSpeechFallbackActive(true);
      return;
    }

    // Automatic barge-in if TTS is currently playing
    if (isTtsPlayingRef.current) {
      isTtsPlayingRef.current = false;
      setIsTtsPlaying(false);
      client.sendBargeIn();
    }

    const shouldRecordBlob = Boolean(
      activeConsent?.recording_consent && activeConsent?.audio_retention_policy !== 'none'
    );
    const started = await client.startMicCapture({ recordBlob: shouldRecordBlob });
    if (started) {
      setIsMicRecording(true);
    } else {
      setIsMicRecording(false);
      setIsPushToTalkHeld(false);
      setIsVoiceMode(false);
      setSpeechFallbackActive(true);
      setSpeechFallbackReason(
        'Microphone access was denied or unavailable. Switched cleanly to text fallback.'
      );
      toast.warning('Microphone unavailable — switched cleanly to text fallback.');
    }
  }, [activeConsent, isPaused]);

  const stopMicCaptureFlow = useCallback(async () => {
    const client = speechClientRef.current;
    setIsMicRecording(false);
    setIsPushToTalkHeld(false);
    setMicRmsLevel(0);
    if (!client) return;

    const result = await client.stopMicCapture();
    if (result.blob && result.blob.size > 0) {
      pendingAudioRef.current = { blob: result.blob, durationMs: result.durationMs };
    }
  }, []);

  const handleToggleMic = useCallback(async () => {
    if (isMicRecording) {
      await stopMicCaptureFlow();
    } else {
      await startMicCaptureFlow();
    }
  }, [isMicRecording, startMicCaptureFlow, stopMicCaptureFlow]);

  const handleSwitchToTextFallback = useCallback(async () => {
    if (isMicRecording) {
      await stopMicCaptureFlow();
    }
    if (isTtsPlayingRef.current) {
      isTtsPlayingRef.current = false;
      setIsTtsPlaying(false);
      speechClientRef.current?.sendBargeIn();
    } else {
      speechClientRef.current?.stopLocalPlayback();
    }
    setIsVoiceMode(false);
    setSpeechFallbackActive(true);
    setSpeechFallbackReason('Switched to Text Fallback manually. Your draft text is preserved.');
    toast.info('Switched to Text Fallback mode. Your current text was kept intact.');
  }, [isMicRecording, stopMicCaptureFlow]);

  const handleRetryVoice = useCallback(() => {
    if (activeConsent && !activeConsent.mic_consent) {
      toast.warning('Microphone consent is disabled for this session.');
      return;
    }
    setSpeechFallbackActive(false);
    setSpeechFallbackReason(null);
    setIsVoiceMode(true);
  }, [activeConsent]);

  const handleChangePlaybackSpeed = useCallback((speed: SpeechPlaybackSpeed) => {
    setPlaybackSpeed(speed);
    if (speechClientRef.current) {
      speechClientRef.current.playbackSpeed = speed;
    }
  }, []);

  // Handle submit textual / transcribed answer
  const handleSubmitCandidateAnswer = useCallback(async () => {
    if (!candidateInput.trim() || !session || isSubmittingAnswer) return;

    if (isMicRecording) {
      await stopMicCaptureFlow();
    }
    if (isTtsPlayingRef.current) {
      isTtsPlayingRef.current = false;
      setIsTtsPlaying(false);
      speechClientRef.current?.sendBargeIn();
    }

    setIsSubmittingAnswer(true);
    const currentTurnId = session.current_turn?.turn_id;
    const currentSec = session.plan?.sections[session.current_section_index];
    const currentQ = currentSec?.questions[session.current_question_index];
    const questionId = session.current_turn?.question_id || currentQ?.id || 'q_current';

    try {
      // Optionally upload encrypted audio if user explicitly opted in
      if (
        pendingAudioRef.current &&
        currentTurnId &&
        activeConsent?.recording_consent &&
        activeConsent?.audio_retention_policy !== 'none'
      ) {
        const audioPayload = pendingAudioRef.current;
        pendingAudioRef.current = null;
        await uploadEncryptedAudio(
          interviewId,
          currentTurnId,
          audioPayload.blob,
          audioPayload.durationMs
        ).catch(() => {
          // Non-blocking: never fail turn submission if encrypted audio upload fails
        });
      }

      let updated: InterviewSession;
      if (flaggedTranscription || turnConfidence < 1.0) {
        const res = await submitAnswer(interviewId, {
          question_id: questionId,
          transcript_or_text: candidateInput.trim(),
          transcription_confidence: turnConfidence,
          flagged_transcription: flaggedTranscription,
          is_clarification: false,
          request_hint: false,
        });
        updated =
          'session_id' in res && 'turns' in res
            ? res
            : await fetchInterviewSession(interviewId);
      } else {
        updated = await submitTurnAnswer(
          interviewId,
          candidateInput.trim(),
          session.current_section_index,
          session.current_question_index,
          session
        );
      }

      setSession(updated);
      setCandidateInput('');
      syncHintsFromSession(updated);
      resetTurnSpeechState();
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : 'Could not submit your answer. Please try again.'
      );
    } finally {
      setIsSubmittingAnswer(false);
    }
  }, [
    candidateInput,
    session,
    isSubmittingAnswer,
    isMicRecording,
    stopMicCaptureFlow,
    activeConsent,
    interviewId,
    flaggedTranscription,
    turnConfidence,
    resetTurnSpeechState,
    syncHintsFromSession,
  ]);

  // Handle keyboard shortcut (Cmd+Enter or Ctrl+Enter)
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
      e.preventDefault();
      void handleSubmitCandidateAnswer();
    }
  };

  // Handle Clarification query
  const handleSendClarification = async () => {
    if (!clarifyQuery.trim() || isClarifying) return;
    setIsClarifying(true);
    try {
      const questionId =
        session?.current_turn?.question_id || currentQuestion?.id || 'q_current';
      const answer = await requestClarification(interviewId, clarifyQuery.trim(), questionId);
      setClarificationHistory((prev) => [...prev, { q: clarifyQuery.trim(), a: answer }]);
      setClarifyQuery('');
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : 'Could not get clarification from the interviewer.'
      );
    } finally {
      setIsClarifying(false);
    }
  };

  // Handle Hint Request (server-authoritative POST /api/v1/interviews/{id}/hint)
  const handleRequestHint = useCallback(async () => {
    if (!session || isPaused || isRequestingHint || isSessionTerminal || isSessionInPrep) {
      return;
    }
    const targetSessionId = session.session_id || interviewId;
    const activeSec = session.plan?.sections?.[session.current_section_index];
    const activeQ = activeSec?.questions?.[session.current_question_index];
    setIsRequestingHint(true);
    setHintError(null);
    try {
      const res = await requestQuestionHint(targetSessionId);
      if (res.session) {
        const nextSess = res.session;
        setSession((prev) =>
          prev
            ? {
                ...nextSess,
                plan: nextSess.plan ?? prev.plan,
                turns: nextSess.turns.length > 0 ? nextSess.turns : prev.turns,
                current_turn: res.turn ?? nextSess.current_turn ?? prev.current_turn,
              }
            : nextSess
        );
      } else if (res.turn) {
        const nextTurn = res.turn;
        setSession((prev) => (prev ? { ...prev, current_turn: nextTurn } : prev));
      }

      const turnState = extractTurnHintState(
        res.turn ?? res.session?.current_turn,
        activeQ?.hints
      );
      const nextLevel = Math.max(res.hint_level ?? 0, turnState.hintLevel);
      const hintText = (res.hint_text || res.hint || '').trim();

      setCurrentHintLevel((prev) => Math.max(prev, nextLevel));
      if (turnState.hints.length > 0) {
        setRevealedHints(turnState.hints);
      } else if (hintText) {
        setRevealedHints((prev) => {
          const next = [...prev];
          const idx = Math.max(0, nextLevel - 1);
          next[idx] = hintText;
          return next;
        });
      }
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Could not request hint from server.';
      setHintError(message);
      toast.error(message);
    } finally {
      setIsRequestingHint(false);
    }
  }, [
    interviewId,
    isPaused,
    isRequestingHint,
    isSessionInPrep,
    isSessionTerminal,
    session,
  ]);

  // Handle Pause / Resume
  const handleTogglePause = async () => {
    const nextPaused = !isPaused;
    if (nextPaused) {
      if (isMicRecording) {
        await stopMicCaptureFlow();
      }
      if (isTtsPlayingRef.current) {
        isTtsPlayingRef.current = false;
        setIsTtsPlaying(false);
        speechClientRef.current?.stopLocalPlayback();
      }
    }

    setIsPaused(nextPaused);
    try {
      const updated = nextPaused
        ? await pauseInterview(interviewId)
        : await resumeInterview(interviewId);
      setSession(updated);
    } catch (err) {
      setIsPaused(!nextPaused);
      toast.error(err instanceof Error ? err.message : 'Could not update interview pause state.');
    }
  };

  // Handle End Interview Early
  const handleConfirmEndEarly = async () => {
    setIsEndEarlyConfirmOpen(false);
    setIsEndingInterview(true);
    setEvaluatingStep(1);
    if (speechClientRef.current) {
      await speechClientRef.current.disconnect();
    }
    try {
      const updated = await endInterviewEarly(interviewId);
      setSession(updated);
      setIsEndingInterview(false);
    } catch (err) {
      setIsEndingInterview(false);
      toast.error(err instanceof Error ? err.message : 'Could not end the interview session.');
    }
  };

  // Handle Coding Solution Submission from Coding Workspace
  const handleCodingSolutionSubmit = useCallback(
    async (result: {
      code: string;
      language: string;
      timeComplexity: string;
      spaceComplexity: string;
      approachNotes: string;
      executionResult: CodeExecutionResult;
    }) => {
      if (!session) return;
      const formattedSubmission = `[Coding Solution Submitted in ${result.language}]\n\nApproach Notes:\n${result.approachNotes || 'None specified'}\n\nStated Complexity: Time: ${result.timeComplexity}, Space: ${result.spaceComplexity}\n\nTest Results: ${result.executionResult.passed_tests}/${result.executionResult.total_tests} passed in ${result.executionResult.runtime_ms ?? result.executionResult.execution_time_ms ?? 0}ms.\n\nCode Implementation:\n\`\`\`${result.language}\n${result.code}\n\`\`\``;

      setIsSubmittingAnswer(true);
      try {
        const updated = await submitTurnAnswer(
          interviewId,
          formattedSubmission,
          session.current_section_index,
          session.current_question_index,
          session
        );
        setSession(updated);
        syncHintsFromSession(updated);
        resetTurnSpeechState();
      } catch (err) {
        toast.error(
          err instanceof Error
            ? err.message
            : 'Code passed tests, but advancing the interview turn failed.'
        );
      } finally {
        setIsSubmittingAnswer(false);
      }
    },
    [interviewId, resetTurnSpeechState, session, syncHintsFromSession]
  );

  // Current active section and question
  const currentSection = session?.plan?.sections?.[session.current_section_index] ?? null;

  const currentQuestion: QuestionCard | null =
    currentSection?.questions?.[session?.current_question_index ?? 0] ?? null;

  const currentQuestionHints = currentQuestion?.hints;

  useEffect(() => {
    currentQuestionHintsRef.current = currentQuestionHints;
    currentTurnIdRef.current = session?.current_turn?.turn_id ?? null;
  }, [currentQuestionHints, session?.current_turn?.turn_id]);

  const totalHintsAvailable = useMemo(() => {
    const qHints = currentQuestionHints?.length ?? 0;
    return Math.max(qHints > 0 ? qHints : 3, currentHintLevel, revealedHints.length);
  }, [currentHintLevel, currentQuestionHints, revealedHints.length]);

  const displayedHints = useMemo(() => {
    const count = Math.max(currentHintLevel, revealedHints.length);
    const items: string[] = [];
    for (let i = 0; i < count; i++) {
      const text = revealedHints[i] ?? currentQuestionHints?.[i] ?? '';
      if (text.trim()) {
        items.push(text);
      } else if (i < currentHintLevel) {
        items.push(`Hint level ${i + 1} revealed (tracked by evaluator).`);
      }
    }
    return items;
  }, [currentHintLevel, currentQuestionHints, revealedHints]);

  const currentPromptText =
    session?.current_turn?.interviewer_prompt ||
    currentQuestion?.question_text ||
    'Please introduce yourself and your technical background.';

  const handleReplayQuestion = async () => {
    if (isPaused) return;
    const client = speechClientRef.current;
    if (client) {
      if (!client.canReplayQuestion) {
        toast.info('Free replay already used for this question.');
        setCanReplayQuestion(false);
        return;
      }
      setIsTtsPlaying(true);
      const played = await client.replayQuestionPrompt(
        currentPromptText,
        lastTtsAudioRef.current ?? undefined
      );
      setCanReplayQuestion(client.canReplayQuestion);
      if (!played) {
        setIsTtsPlaying(false);
        toast.info('Audio replay unavailable in this browser; read the prompt caption above.');
      }
      return;
    }

    // Browser TTS fallback if WS client is not initialized (e.g., text mode)
    if (!canReplayQuestion) return;
    const fallbackClient = new InterviewSpeechClient({
      initialPlaybackSpeed: playbackSpeed,
    });
    const ok = await fallbackClient.replayQuestionPrompt(currentPromptText);
    setCanReplayQuestion(false);
    if (!ok) {
      toast.info('Browser speech synthesis unavailable.');
    }
  };

  const isCodingSection = (() => {
    const secName = currentSection?.name || session?.state || '';
    return (
      secName === 'coding_or_case' ||
      secName === 'dsa' ||
      secName === 'dsa_round' ||
      Boolean(currentQuestion?.dsa_problem)
    );
  })();

  // Format countdown string
  const formattedCountdown = useMemo(() => {
    const mins = Math.floor(totalRemainingSeconds / 60);
    const secs = totalRemainingSeconds % 60;
    return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }, [totalRemainingSeconds]);

  // Current section index in SECTION_FLOW
  const activeFlowIndex = useMemo(() => {
    const currentName = currentSection?.name || session?.state || 'introduction';
    const idx = SECTION_FLOW.findIndex((s) => s.key === currentName);
    return idx >= 0 ? idx : 0;
  }, [currentSection?.name, session?.state]);

  const rmsBarPercent = Math.min(100, Math.max(4, Math.round(micRmsLevel * 500)));

  // Loading state
  if (isLoading) {
    return (
      <div className="flex min-h-[70vh] flex-col items-center justify-center p-8 space-y-4">
        <Loader2 className="h-10 w-10 animate-spin text-primary" />
        <p className="text-sm text-muted-foreground">
          Connecting to live interview simulator environment...
        </p>
      </div>
    );
  }

  // Error state
  if (loadError || !session) {
    return (
      <div className="mx-auto max-w-lg p-8 my-12 text-center rounded-2xl border border-border bg-card space-y-4">
        <AlertCircle className="h-10 w-10 text-rose-500 mx-auto" />
        <h3 className="text-lg font-bold text-foreground">Interview Session Unavailable</h3>
        <p className="text-sm text-muted-foreground">
          {loadError || 'The requested interview could not be loaded.'}
        </p>
        <Link href="/interviews" className={cn(buttonVariants({ variant: 'outline' }), 'gap-2')}>
          Return to Interview Hub
        </Link>
      </div>
    );
  }

  // ================= STATE 1: PREP WINDOW (0–120s) =================
  if (PREP_STATES.has(session.state)) {
    return (
      <main className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6">
        <PrepWindowPanel
          interviewId={interviewId}
          roleTitle={session.role_title}
          companyName={session.company_name}
          inputMode={session.input_mode ?? 'text'}
          initialConsent={activeConsent ?? session.consent}
          initialAccessibility={session.accessibility}
          sessionState={session.state}
          degradedFlags={session.degraded_flags}
          onConsentUpdated={(updatedConsent) => {
            setActiveConsent(updatedConsent);
            if (!updatedConsent.mic_consent) {
              setIsVoiceMode(false);
              setSpeechFallbackActive(true);
            }
          }}
          onWarmupDraftChange={setWarmupDraft}
          onFallbackToText={() => {
            setIsVoiceMode(false);
            setSpeechFallbackActive(true);
            setSpeechFallbackReason('Switched to Text Mode during preparation.');
          }}
          onReadyToStart={handlePrepReady}
          onSkipToInterview={handleSkipPrep}
        />
      </main>
    );
  }

  // ================= STATE 2: EVALUATING / COMPLETED =================
  if (
    isEndingInterview ||
    session.state === 'evaluating' ||
    session.state === 'completed' ||
    session.state === 'report_ready'
  ) {
    return (
      <main className="mx-auto w-full max-w-2xl px-4 py-16 sm:px-6 text-center space-y-8">
        <div className="rounded-2xl border border-border bg-card p-8 shadow-sm space-y-6">
          <div
            className={`mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-primary/10 text-primary ${
              reducedMotion ? '' : 'animate-pulse'
            }`}
          >
            <Award className="h-8 w-8" />
          </div>

          <div className="space-y-2">
            <h2 className="text-2xl font-bold tracking-tight text-foreground">
              Evaluating Interview Performance
            </h2>
            <p className="text-sm text-muted-foreground">
              Analyzing conversational turns, rubric alignment, code efficiency, and communication clarity.
            </p>
          </div>

          <div className="space-y-3 text-left max-w-md mx-auto pt-2 text-xs">
            <div
              className={`flex items-center gap-2.5 ${
                evaluatingStep >= 1
                  ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                  : 'text-muted-foreground'
              }`}
            >
              {evaluatingStep > 1 ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
              ) : (
                <Loader2 className="h-4 w-4 animate-spin text-primary" />
              )}
              <span>Aggregating and structuring full conversational transcripts</span>
            </div>

            <div
              className={`flex items-center gap-2.5 ${
                evaluatingStep >= 2
                  ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                  : 'text-muted-foreground'
              }`}
            >
              {evaluatingStep > 2 ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
              ) : evaluatingStep === 2 ? (
                <Loader2 className="h-4 w-4 animate-spin text-primary" />
              ) : (
                <div className="h-4 w-4 rounded-full border border-border" />
              )}
              <span>Evaluating algorithmic correctness, time/space complexity, and code quality</span>
            </div>

            <div
              className={`flex items-center gap-2.5 ${
                evaluatingStep >= 3
                  ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                  : 'text-muted-foreground'
              }`}
            >
              {evaluatingStep > 3 ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
              ) : evaluatingStep === 3 ? (
                <Loader2 className="h-4 w-4 animate-spin text-primary" />
              ) : (
                <div className="h-4 w-4 rounded-full border border-border" />
              )}
              <span>
                Scoring competencies against {session.company_name} engineering rubric benchmarks
              </span>
            </div>

            <div
              className={`flex items-center gap-2.5 ${
                evaluatingStep >= 4
                  ? 'text-emerald-600 dark:text-emerald-400 font-semibold'
                  : 'text-muted-foreground'
              }`}
            >
              {evaluatingStep === 4 ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
              ) : (
                <div className="h-4 w-4 rounded-full border border-border" />
              )}
              <span>Synthesizing comprehensive feedback report and actionable recommendations</span>
            </div>
          </div>

          <div className="pt-4">
            <Button
              disabled={
                isEndingInterview &&
                session.state !== 'report_ready' &&
                session.state !== 'completed'
              }
              onClick={() => router.push(`/interviews/${encodeURIComponent(interviewId)}/report`)}
              className="gap-2 font-medium"
            >
              <span>
                {isEndingInterview &&
                session.state !== 'report_ready' &&
                session.state !== 'completed'
                  ? 'Finalizing Evaluation Report...'
                  : 'View Evaluation Report Now'}
              </span>
              <ArrowRight className="h-4 w-4" />
            </Button>
          </div>
        </div>
      </main>
    );
  }

  // ================= STATE 3: LIVE ACTIVE INTERVIEW SIMULATOR =================
  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground pb-24">
      {/* ================= 1. TOP BAR ================= */}
      <header className="sticky top-0 z-30 border-b border-border bg-card px-4 py-3 sm:px-6">
        <div className="mx-auto flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between max-w-7xl">
          {/* Left: Role, Company, Mode & Status Badges */}
          <div className="flex flex-wrap items-center gap-2.5">
            <Link
              href="/interviews"
              className="text-xs text-muted-foreground hover:text-foreground font-medium underline underline-offset-4"
            >
              Leave
            </Link>
            <span className="text-muted-foreground">•</span>
            <div>
              <span className="font-bold text-sm sm:text-base text-foreground">
                {session.role_title}
              </span>
              <span className="text-xs text-muted-foreground ml-1.5 font-medium">
                @ {session.company_name}
              </span>
            </div>

            {/* Mode Badge */}
            <span className="rounded-full bg-primary/10 border border-primary/20 px-2.5 py-0.5 text-xs font-semibold text-primary capitalize">
              {session.mode.replace('_', ' ')}
            </span>

            {/* Practice Only Badge */}
            <span className="rounded-full bg-muted border border-border px-2.5 py-0.5 text-xs font-medium text-muted-foreground">
              Practice Simulation
            </span>

            {/* Status Badge */}
            <span
              className={`rounded-full px-2.5 py-0.5 text-xs font-semibold capitalize ${
                isPaused
                  ? 'bg-amber-500/10 text-amber-600 border border-amber-500/20'
                  : speechFallbackActive || session.state === 'speech_fallback'
                    ? 'bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/20'
                    : 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border border-emerald-500/20'
              }`}
            >
              {isPaused
                ? 'Paused'
                : speechFallbackActive || session.state === 'speech_fallback'
                  ? 'Text Fallback Active'
                  : 'Live In Progress'}
            </span>
          </div>

          {/* Center: Ordered Section Indicator */}
          <div className="hidden md:flex items-center gap-1.5 overflow-x-auto py-1 text-xs">
            {SECTION_FLOW.map((sec, idx) => {
              const isDone = idx < activeFlowIndex;
              const isCurrent = idx === activeFlowIndex;
              return (
                <div key={sec.key} className="flex items-center gap-1">
                  <div
                    className={`flex items-center gap-1 rounded-md px-2 py-0.5 font-medium transition-colors ${
                      isCurrent
                        ? 'bg-primary text-primary-foreground font-semibold shadow-xs'
                        : isDone
                          ? 'bg-muted/80 text-foreground'
                          : 'text-muted-foreground opacity-60'
                    }`}
                  >
                    {isDone ? (
                      <CheckCircle2 className="h-3 w-3 text-emerald-500" />
                    ) : isCurrent && !reducedMotion ? (
                      <span className="h-1.5 w-1.5 rounded-full bg-primary-foreground animate-ping" />
                    ) : null}
                    <span className="whitespace-nowrap">{sec.short}</span>
                  </div>
                  {idx < SECTION_FLOW.length - 1 && (
                    <ChevronRight className="h-3 w-3 text-muted-foreground/40 shrink-0" />
                  )}
                </div>
              );
            })}
          </div>

          {/* Right: Captions Toggle & Countdown Timer */}
          <div className="flex items-center gap-2.5 self-end lg:self-center">
            <Button
              type="button"
              variant={captionsEnabled ? 'secondary' : 'outline'}
              size="sm"
              onClick={() => setCaptionsEnabled((v) => !v)}
              className="h-8 gap-1.5 text-xs"
              aria-pressed={captionsEnabled}
            >
              <Subtitles className="h-3.5 w-3.5" />
              <span>{captionsEnabled ? 'Captions ON' : 'Captions OFF'}</span>
            </Button>

            <div
              className={`flex items-center gap-2 rounded-xl border px-3 py-1.5 font-mono text-sm font-semibold transition-colors ${
                totalRemainingSeconds < 300
                  ? `border-rose-500/40 bg-rose-500/10 text-rose-600 dark:text-rose-400 ${
                      reducedMotion ? '' : 'animate-pulse'
                    }`
                  : 'border-border bg-muted/50 text-foreground'
              }`}
            >
              <Clock className="h-4 w-4 text-primary" />
              <span>{formattedCountdown}</span>
              {extendedTimers && (
                <span className="text-xs font-sans font-medium text-primary">1.5x</span>
              )}
            </div>
          </div>
        </div>
      </header>

      {/* Paused Banner if Paused */}
      {isPaused && (
        <div className="bg-amber-500/10 border-b border-amber-500/20 py-2.5 px-4 text-center text-xs font-semibold text-amber-900 dark:text-amber-200 flex items-center justify-center gap-2">
          <Pause className="h-3.5 w-3.5" />
          <span>
            Interview is paused. Timer has been temporarily stopped. Click &ldquo;Resume Interview&rdquo; on the bottom toolbar to continue.
          </span>
        </div>
      )}

      {/* Speech Fallback Banner */}
      {(speechFallbackActive || session.state === 'speech_fallback') && (
        <div className="border-b border-amber-500/25 bg-amber-500/10 px-4 py-2 text-xs text-amber-950 dark:text-amber-200">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0" />
              <span>
                <strong className="font-semibold">Text Fallback Active:</strong>{' '}
                {speechFallbackReason ||
                  'Live speech is unavailable; continue typing seamlessly without losing any progress.'}
              </span>
            </div>
            {sessionAllowsVoice && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={handleRetryVoice}
                className="h-7 text-xs gap-1"
              >
                <Mic className="h-3 w-3" />
                Retry Voice
              </Button>
            )}
          </div>
        </div>
      )}

      {/* Persistent Live Captions Banner (default ON) */}
      {captionsEnabled && (
        <div
          aria-live="polite"
          className="border-b border-border bg-muted/40 px-4 py-2.5 text-xs"
        >
          <div className="mx-auto max-w-7xl flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
            <div className="flex items-start gap-2 min-w-0">
              <span className="inline-flex items-center gap-1 rounded bg-primary/15 px-1.5 py-0.5 text-xs font-bold uppercase tracking-wider text-primary shrink-0">
                <Subtitles className="h-3 w-3" />
                Live Captions
              </span>
              <p className="text-foreground leading-relaxed truncate sm:whitespace-normal">
                {interimCaption ? (
                  <span>
                    <strong className="text-primary">You (live):</strong>{' '}
                    <span className="italic text-muted-foreground">{interimCaption}</span>
                  </span>
                ) : finalCaption ? (
                  <span>
                    <strong className="text-primary">You (transcribed):</strong> {finalCaption}
                  </span>
                ) : (
                  <span>
                    <strong className="text-foreground">Alex Chen:</strong> {currentPromptText}
                  </span>
                )}
              </p>
            </div>

            <div className="flex items-center gap-2 shrink-0 text-xs text-muted-foreground">
              {turnConfidence < 1.0 && (
                <span
                  className={`rounded-full px-2 py-0.5 font-mono text-xs font-semibold ${
                    isLowConfidence
                      ? 'bg-amber-500/15 text-amber-700 dark:text-amber-300'
                      : 'bg-emerald-500/15 text-emerald-700 dark:text-emerald-300'
                  }`}
                >
                  ASR {Math.round(turnConfidence * 100)}%
                </span>
              )}
              <span>Speed: {playbackSpeed}x</span>
            </div>
          </div>
        </div>
      )}

      {/* ================= 2. MAIN SIMULATOR BODY ================= */}
      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 space-y-6">
        {/* If Coding / DSA Section -> Mount Coding Workspace */}
        {isCodingSection ? (
          <div className="space-y-6">
            {/* Quick Context Card */}
            <div className="rounded-2xl border border-border bg-card p-4 sm:p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
              <div className="space-y-1">
                <div className="flex items-center gap-2">
                  <span className="rounded bg-primary/10 px-2 py-0.5 font-mono text-xs font-bold text-primary">
                    Section {activeFlowIndex + 1} of 6: Coding &amp; Case
                  </span>
                  <span className="text-xs text-muted-foreground">• Interactive IDE Workspace</span>
                </div>
                <h3 className="text-lg font-bold text-foreground">
                  {currentQuestion?.title || 'Algorithmic Problem Challenge'}
                </h3>
                <p className="text-xs text-muted-foreground">
                  {currentQuestion?.question_text ||
                    'Review the problem statement, write your implementation, test with custom input, and submit when confident.'}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => void handleReplayQuestion()}
                  disabled={!canReplayQuestion || isPaused}
                  className="gap-1.5 text-xs h-8"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>{canReplayQuestion ? 'Replay Question (1x free)' : 'Free Replay Used'}</span>
                </Button>

                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => setIsClarifyOpen(true)}
                  className="gap-1.5 text-xs h-8"
                >
                  <HelpCircle className="h-3.5 w-3.5" />
                  <span>Ask Clarification</span>
                </Button>
              </div>
            </div>

            {/* Mount Split-Pane Coding Environment */}
            <InterviewCodingWorkspace
              key={currentQuestion?.id || 'coding-workspace'}
              interviewId={interviewId}
              problem={currentQuestion?.dsa_problem}
              onSubmitSolution={handleCodingSolutionSubmit}
              onRequestHint={handleRequestHint}
              currentHintLevel={currentHintLevel}
              revealedHints={revealedHints}
              isRequestingHint={isRequestingHint}
              hintError={hintError}
              isPaused={isPaused}
            />
          </div>
        ) : (
          /* Conversational Turn Stream for Behavioral / Technical / Intro Sections */
          <div className="mx-auto max-w-4xl space-y-6">
            {/* Chronological Turns Stream */}
            <div className="space-y-4">
              {session.turns
                .filter(
                  (turn) =>
                    !(
                      !turn.candidate_response?.trim() &&
                      turn.turn_id === session.current_turn?.turn_id
                    )
                )
                .map((turn) => (
                <div key={turn.turn_id} className="space-y-3">
                  {/* Interviewer Turn Bubble */}
                  <div className="flex items-start gap-3">
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary border border-primary/20">
                      <Bot className="h-4 w-4" />
                    </div>
                    <div className="flex-1 rounded-2xl rounded-tl-sm border border-border bg-card p-4 text-xs sm:text-sm text-foreground space-y-1 shadow-xs">
                      <div className="flex items-center justify-between text-xs text-muted-foreground pb-1">
                        <span className="font-semibold text-foreground">
                          Alex Chen (Interviewer)
                        </span>
                        <span className="capitalize">{turn.section.replace('_', ' ')}</span>
                      </div>
                      <p className="leading-relaxed whitespace-pre-line">
                        {turn.interviewer_prompt}
                      </p>
                    </div>
                  </div>

                  {/* Candidate Answer Bubble */}
                  {turn.candidate_response && (
                    <div className="flex items-start justify-end gap-3">
                      <div className="max-w-[85%] rounded-2xl rounded-tr-sm border border-primary/20 bg-primary/5 p-4 text-xs sm:text-sm text-foreground space-y-1 shadow-xs">
                        <div className="flex items-center justify-between gap-3 text-xs text-muted-foreground pb-1">
                          <span className="font-semibold text-primary">You (Candidate)</span>
                          <span>
                            {turn.low_confidence_flag
                              ? 'Flagged / Low-confidence protected'
                              : 'Response recorded'}
                          </span>
                        </div>
                        <p className="leading-relaxed whitespace-pre-line">
                          {turn.candidate_response}
                        </p>
                      </div>
                      <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-secondary text-secondary-foreground border border-border">
                        <User className="h-4 w-4" />
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>

            {/* Current Active Interviewer Question Card */}
            <div className="rounded-2xl border-2 border-primary/30 bg-card p-5 sm:p-6 shadow-sm space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-full bg-primary text-primary-foreground font-semibold shadow-xs">
                    AC
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <h4 className="font-bold text-sm text-foreground">Alex Chen</h4>
                      <span className="rounded-md bg-muted px-2 py-0.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                        Staff Bar Raiser
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      Target segment:{' '}
                      <span className="font-medium capitalize text-foreground">
                        {currentSection?.title || 'Active Question'}
                      </span>
                    </p>
                  </div>
                </div>

                {/* TTS Controls: Speaking indicator, Speed Selector & 1x Free Replay */}
                <div className="flex flex-wrap items-center gap-2">
                  {/* Playback Speed Selector */}
                  <div
                    role="group"
                    aria-label="TTS Playback Speed"
                    className="inline-flex items-center rounded-lg border border-border bg-muted/40 p-0.5 text-xs"
                  >
                    {PLAYBACK_SPEEDS.map((spd) => (
                      <button
                        key={spd}
                        type="button"
                        onClick={() => handleChangePlaybackSpeed(spd)}
                        className={`min-h-10 sm:min-h-0 rounded-md px-2 py-1 font-semibold transition-colors ${
                          playbackSpeed === spd
                            ? 'bg-primary text-primary-foreground'
                            : 'text-muted-foreground hover:text-foreground'
                        }`}
                      >
                        {spd}x
                      </button>
                    ))}
                  </div>

                  {/* Replay Question (1x free) */}
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void handleReplayQuestion()}
                    disabled={!canReplayQuestion || isPaused}
                    className="h-7 gap-1 text-xs"
                  >
                    <RotateCcw className="h-3 w-3" />
                    <span>
                      {canReplayQuestion ? 'Replay Question (1x free)' : 'Free Replay Used'}
                    </span>
                  </Button>

                  {isTtsPlaying ? (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      onClick={() => {
                        isTtsPlayingRef.current = false;
                        setIsTtsPlaying(false);
                        speechClientRef.current?.sendBargeIn();
                      }}
                      className="h-7 gap-1 text-xs text-blue-700 dark:text-blue-300"
                    >
                      <VolumeX className="h-3.5 w-3.5" />
                      <span>Interrupt Audio</span>
                    </Button>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-500/10 px-2.5 py-1 text-xs font-semibold text-blue-600 dark:text-blue-400">
                      <Volume2 className="h-3.5 w-3.5 text-blue-500" />
                      <span>Prompt Ready</span>
                    </span>
                  )}
                </div>
              </div>

              {/* Spoken Prompt Text */}
              <div className="rounded-xl bg-muted/30 p-4 border border-border/80 text-foreground text-sm sm:text-base leading-relaxed font-sans">
                {currentPromptText}
              </div>

              {/* Revealed Hints (if any) */}
              {displayedHints.length > 0 && (
                <div className="space-y-2 pt-1">
                  {displayedHints.map((hint, i) => (
                    <div
                      key={i}
                      className="rounded-lg bg-amber-500/10 border border-amber-500/20 p-3 text-xs text-amber-950 dark:text-amber-200 flex items-start gap-2"
                    >
                      <Lightbulb className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
                      <div>
                        <span className="font-semibold text-amber-700 dark:text-amber-300">
                          Hint {i + 1}:{' '}
                        </span>
                        {hint}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Candidate Response Composer */}
            <div className="rounded-2xl border border-border bg-card p-5 shadow-sm space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="font-bold text-foreground uppercase tracking-wider flex items-center gap-1.5">
                  <FileText className="h-4 w-4 text-primary" />
                  Your Response
                </span>

                <div className="flex flex-wrap items-center gap-2">
                  {/* Voice / Text Fallback Toggle */}
                  {isVoiceMode ? (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void handleSwitchToTextFallback()}
                      className="h-7 text-xs gap-1 text-amber-700 dark:text-amber-300 border-amber-500/30 hover:bg-amber-500/10"
                    >
                      <MessageSquare className="h-3.5 w-3.5" />
                      <span>Switch to Text Fallback</span>
                    </Button>
                  ) : sessionAllowsVoice ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={handleRetryVoice}
                      className="h-7 text-xs gap-1 text-muted-foreground hover:text-foreground"
                    >
                      <Mic className="h-3.5 w-3.5 text-blue-500" />
                      <span>Enable Voice Input</span>
                    </Button>
                  ) : null}

                  {/* Flag Transcription Issue */}
                  <Button
                    type="button"
                    variant={flaggedTranscription ? 'secondary' : 'outline'}
                    size="sm"
                    onClick={() => setFlaggedTranscription((v) => !v)}
                    aria-pressed={flaggedTranscription}
                    className={`h-7 text-xs gap-1 ${
                      flaggedTranscription
                        ? 'border-amber-500/40 bg-amber-500/15 text-amber-800 dark:text-amber-200'
                        : ''
                    }`}
                  >
                    <Flag className="h-3.5 w-3.5" />
                    <span>
                      {flaggedTranscription ? 'Transcription Flagged' : 'Flag transcription issue'}
                    </span>
                  </Button>

                  {/* Request Hint Button */}
                  {!isSessionTerminal && !isSessionInPrep && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => void handleRequestHint()}
                      disabled={
                        isPaused ||
                        isRequestingHint ||
                        currentHintLevel >= totalHintsAvailable
                      }
                      className="h-7 text-xs gap-1"
                    >
                      {isRequestingHint ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin text-amber-500" />
                      ) : (
                        <Lightbulb className="h-3.5 w-3.5 text-amber-500" />
                      )}
                      <span>
                        {isRequestingHint
                          ? 'Requesting Hint...'
                          : currentHintLevel >= totalHintsAvailable
                            ? 'All Hints Revealed'
                            : `Hint (${currentHintLevel}/${totalHintsAvailable})`}
                      </span>
                    </Button>
                  )}

                  {/* Ask Clarification */}
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setIsClarifyOpen(true)}
                    className="h-7 text-xs gap-1"
                  >
                    <HelpCircle className="h-3.5 w-3.5 text-primary" />
                    <span>Ask Clarification</span>
                  </Button>
                </div>
              </div>

              {/* Hint Request Error Banner */}
              {hintError && (
                <div
                  role="alert"
                  className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-800 dark:text-rose-200 flex items-center gap-2"
                >
                  <AlertCircle className="h-4 w-4 text-rose-500 shrink-0" />
                  <span>{hintError}</span>
                </div>
              )}

              {/* Low-ASR Confidence Warning */}
              {(isLowConfidence || flaggedTranscription) && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-950 dark:text-amber-200 flex items-start justify-between gap-3">
                  <div className="flex items-start gap-2">
                    <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-semibold">
                        {flaggedTranscription
                          ? 'Transcription issue flagged (no rubric penalty)'
                          : `Low speech recognition confidence (${Math.round(turnConfidence * 100)}%)`}
                      </div>
                      <p className="text-xs opacity-90 mt-0.5">
                        {lowConfidenceMessage ||
                          'Please edit any misheard words below before submitting. Verbal delivery is not penalized when transcription quality is flagged.'}
                      </p>
                    </div>
                  </div>
                </div>
              )}

              {/* Live Mic Controls + RMS Volume Bar (shown in Voice / Mixed Mode) */}
              {isVoiceMode && (
                <div className="rounded-xl border border-border/80 bg-muted/30 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      {/* Toggle Mic Capture */}
                      <Button
                        type="button"
                        variant={isMicRecording ? 'destructive' : 'default'}
                        size="sm"
                        disabled={isPaused}
                        onClick={() => void handleToggleMic()}
                        aria-pressed={isMicRecording}
                        className="gap-2"
                      >
                        {isMicRecording ? (
                          <>
                            <MicOff className="h-4 w-4" />
                            <span>Stop Mic</span>
                          </>
                        ) : (
                          <>
                            <Mic className="h-4 w-4" />
                            <span>Start Mic</span>
                          </>
                        )}
                      </Button>

                      {/* Push-to-Talk Hold Button */}
                      <Button
                        type="button"
                        variant={isPushToTalkHeld ? 'secondary' : 'outline'}
                        size="sm"
                        disabled={isPaused}
                        onPointerDown={() => {
                          setIsPushToTalkHeld(true);
                          if (!isMicRecording) {
                            void startMicCaptureFlow();
                          }
                        }}
                        onPointerUp={() => {
                          if (isPushToTalkHeld) {
                            void stopMicCaptureFlow();
                          }
                        }}
                        onPointerLeave={() => {
                          if (isPushToTalkHeld) {
                            void stopMicCaptureFlow();
                          }
                        }}
                        className="gap-1.5 text-xs"
                      >
                        <Mic className="h-3.5 w-3.5" />
                        <span>{isPushToTalkHeld ? 'Release to Stop' : 'Hold to Talk (PTT)'}</span>
                      </Button>
                    </div>

                    <span className="text-xs text-muted-foreground font-mono">
                      Speech WS: {speechConnectionState}
                      {activeConsent?.recording_consent ? ' • Encrypted audio ON' : ' • Audio not stored'}
                    </span>
                  </div>

                  {/* Live RMS Volume Bar */}
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>
                        {isMicRecording
                          ? 'Listening & streaming 16kHz PCM (speaking interrupts TTS automatically)...'
                          : 'Click Start Mic or Hold to Talk. You can always type or edit below.'}
                      </span>
                      <span className="font-mono">RMS {micRmsLevel.toFixed(3)}</span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
                      <div
                        className={`h-full rounded-full transition-all duration-100 ${
                          isMicRecording ? 'bg-emerald-500' : 'bg-muted-foreground/30'
                        }`}
                        style={{ width: `${isMicRecording ? rmsBarPercent : 0}%` }}
                      />
                    </div>
                  </div>
                </div>
              )}

              {/* Persistent Text / Editable Transcript Composer (Always Available!) */}
              <textarea
                aria-label={isVoiceMode ? 'Live transcript and text response' : 'Your interview answer'}
                value={candidateInput}
                onChange={(e) => setCandidateInput(e.target.value)}
                onKeyDown={handleKeyDown}
                placeholder={
                  isVoiceMode
                    ? 'Transcribed speech appears here in real time. You can also type or edit freely (Cmd+Enter / Ctrl+Enter to submit)...'
                    : 'Type your structured answer here (press Cmd+Enter or Ctrl+Enter to submit)...'
                }
                rows={5}
                className="w-full rounded-xl border border-border bg-background p-3.5 text-xs sm:text-sm text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40 resize-y leading-relaxed"
              />

              {/* Composer Bottom Bar */}
              <div className="flex flex-wrap items-center justify-between gap-3 pt-1 text-xs">
                <span className="text-muted-foreground text-xs">
                  {candidateInput.length} characters • ~
                  {candidateInput.trim() ? candidateInput.trim().split(/\s+/).length : 0} words
                </span>

                <Button
                  onClick={handleSubmitCandidateAnswer}
                  disabled={!candidateInput.trim() || isSubmittingAnswer || isPaused}
                  className="gap-2 font-medium shadow-sm"
                >
                  <Send className="h-4 w-4" />
                  <span>{isSubmittingAnswer ? 'Evaluating...' : 'Submit Answer'}</span>
                </Button>
              </div>
            </div>

            <div ref={turnsEndRef} />
          </div>
        )}
      </main>

      {/* ================= 3. BOTTOM CONTROLS TOOLBAR ================= */}
      <footer className="fixed bottom-0 left-0 right-0 z-30 border-t border-border bg-card px-4 py-3 sm:px-6 shadow-md">
        <div className="mx-auto flex flex-wrap items-center justify-between gap-3 max-w-7xl">
          <div className="flex items-center gap-3">
            {/* Pause / Resume Button */}
            <Button
              variant="outline"
              size="sm"
              onClick={handleTogglePause}
              className="gap-1.5 text-xs h-8"
            >
              {isPaused ? (
                <>
                  <Play className="h-3.5 w-3.5 text-emerald-500 fill-emerald-500" />
                  <span>Resume Interview</span>
                </>
              ) : (
                <>
                  <Pause className="h-3.5 w-3.5" />
                  <span>Pause Interview</span>
                </>
              )}
            </Button>

            {/* Input Mode Indicator */}
            <span className="hidden sm:inline-flex items-center gap-1.5 rounded-md border border-border/60 bg-muted/50 px-2.5 py-1 text-xs text-muted-foreground font-medium">
              {isVoiceMode ? (
                <Mic className="h-3 w-3 text-blue-500" />
              ) : (
                <MessageSquare className="h-3 w-3 text-primary" />
              )}
              <span>
                {isVoiceMode
                  ? `Voice Active (${sessionInputMode})`
                  : speechFallbackActive
                    ? 'Text Fallback Mode'
                    : 'Text Input Mode'}
              </span>
            </span>
          </div>

          <div className="flex items-center gap-3">
            {/* End Interview Early Button */}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setIsEndEarlyConfirmOpen(true)}
              className="text-rose-600 hover:text-rose-700 hover:bg-rose-500/10 text-xs h-8 gap-1.5"
            >
              <Square className="h-3.5 w-3.5" />
              <span>End Interview Early</span>
            </Button>
          </div>
        </div>
      </footer>

      {/* ================= MODAL: CLARIFICATION REQUEST ================= */}
      {isClarifyOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="clarify-dialog-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-xl space-y-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <HelpCircle className="h-5 w-5 text-primary" aria-hidden="true" />
                <h3 id="clarify-dialog-title" className="font-bold text-sm text-foreground">
                  Ask Interviewer For Clarification
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setIsClarifyOpen(false)}
                className="min-h-10 sm:min-h-0 px-2 rounded-sm text-xs text-muted-foreground hover:text-foreground focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring"
              >
                Close
              </button>
            </div>

            <p className="text-xs text-muted-foreground">
              You can ask Alex to clarify constraints, scope assumptions, or expected data structures.
            </p>

            {/* Previous clarification history */}
            {clarificationHistory.length > 0 && (
              <div className="space-y-2 max-h-48 overflow-y-auto rounded-lg bg-muted/40 p-3 text-xs font-mono">
                {clarificationHistory.map((item, idx) => (
                  <div
                    key={idx}
                    className="space-y-1 border-b border-border/40 pb-2 last:border-b-0 last:pb-0"
                  >
                    <div className="text-foreground font-semibold">Q: {item.q}</div>
                    <div className="text-primary">A: {item.a}</div>
                  </div>
                ))}
              </div>
            )}

            <div className="space-y-2">
              <textarea
                aria-label="Clarification question for the interviewer"
                value={clarifyQuery}
                onChange={(e) => setClarifyQuery(e.target.value)}
                placeholder="e.g. Can we assume the inputs fit entirely into RAM? Can numbers be negative?"
                rows={3}
                className="w-full rounded-lg border border-border bg-background p-2.5 text-xs text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-1">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsClarifyOpen(false)}
                className="text-xs h-8"
              >
                Done
              </Button>
              <Button
                size="sm"
                onClick={handleSendClarification}
                disabled={!clarifyQuery.trim() || isClarifying}
                className="text-xs h-8 gap-1.5"
              >
                <Send className="h-3 w-3" />
                <span>{isClarifying ? 'Asking...' : 'Send Clarification'}</span>
              </Button>
            </div>
          </div>
        </div>
      )}

      {/* ================= MODAL: END INTERVIEW EARLY CONFIRMATION ================= */}
      {isEndEarlyConfirmOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-labelledby="end-early-dialog-title"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4 backdrop-blur-xs"
        >
          <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-xl space-y-4">
            <div className="flex items-center gap-3 text-rose-600 dark:text-rose-400">
              <ShieldAlert className="h-6 w-6" aria-hidden="true" />
              <h3 id="end-early-dialog-title" className="font-bold text-base text-foreground">
                Conclude Interview Early?
              </h3>
            </div>

            <p className="text-xs text-muted-foreground leading-relaxed">
              Are you sure you want to end this interview session now? The AI evaluation engine will score all answered questions and coding submissions up to this point and generate your performance report.
            </p>

            <div className="flex items-center justify-end gap-2 pt-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setIsEndEarlyConfirmOpen(false)}
                className="text-xs h-8"
              >
                Continue Interview
              </Button>
              <Button
                variant="destructive"
                size="sm"
                onClick={handleConfirmEndEarly}
                className="text-xs h-8 gap-1.5 font-medium"
              >
                <Square className="h-3 w-3 fill-current" />
                <span>Yes, End &amp; Generate Report</span>
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
