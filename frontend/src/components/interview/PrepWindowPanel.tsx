'use client';

import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  CheckCircle2,
  Clock,
  Mic,
  MicOff,
  ShieldCheck,
  UserCheck,
  Sparkles,
  FastForward,
  Radio,
  FileText,
  Volume2,
  AlertCircle,
  AlertTriangle,
  Lock,
  MessageSquare,
  Code2,
  ExternalLink,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button } from '@/components/ui/button';
import {
  fetchInterviewSources,
  fetchInterviewStatusRaw,
  normalizeInterviewSession,
  PREPARATION_PHASES,
  subscribeInterviewEvents,
  updateInterviewConsent,
} from '@/lib/interviewApi';
import {
  extractValidatedLeetCodeStudyLinks,
  type DiscoveredLeetCodeStudyLink,
} from '@/lib/interviews';
import {
  playSpeakerCheckChime,
  runMicAndSpeakerCheck,
  type MicAndSpeakerCheckResult,
} from '@/lib/interviewSpeech';
import type {
  AccessibilitySettings,
  AudioRetentionPolicy,
  CompanyLeetCodeQuestion,
  ConsentSettings,
  InterviewInputMode,
  InterviewSession,
  SourceEvidenceItem,
  TranscriptRetentionPolicy,
} from '@/types/interview';

interface PrepWindowPanelProps {
  interviewId: string;
  roleTitle?: string;
  companyName?: string;
  inputMode?: InterviewInputMode | string;
  initialConsent?: ConsentSettings;
  initialAccessibility?: AccessibilitySettings;
  sessionState?: string;
  degradedFlags?: string[];
  initialCompanyLeetCodeLinks?: CompanyLeetCodeQuestion[];
  planMetadata?: Record<string, unknown>;
  onConsentUpdated?: (consent: ConsentSettings) => void;
  onWarmupDraftChange?: (draft: string) => void;
  onFallbackToText?: () => void;
  onReadyToStart: () => void;
  onSkipToInterview: () => void;
}

interface SseLogItem {
  id: string;
  timestamp: string;
  text: string;
}

const ACTIVE_ROUND_STATES = new Set([
  'introduction',
  'resume_discussion',
  'behavioral',
  'role_technical',
  'coding_or_case',
  'candidate_questions',
]);

export function PrepWindowPanel({
  interviewId,
  roleTitle = 'Software Engineer',
  companyName = 'Tech Corp',
  inputMode = 'text',
  initialConsent,
  initialAccessibility,
  sessionState = 'ready',
  degradedFlags = [],
  initialCompanyLeetCodeLinks,
  planMetadata,
  onConsentUpdated,
  onWarmupDraftChange,
  onFallbackToText,
  onReadyToStart,
  onSkipToInterview,
}: PrepWindowPanelProps) {
  const voiceRequested = inputMode === 'voice' || inputMode === 'mixed';
  const reducedMotion = Boolean(initialAccessibility?.reduce_motion);

  const [secondsElapsed, setSecondsElapsed] = useState(0);
  const [manualPhaseIndex, setManualPhaseIndex] = useState<number | null>(null);
  const [isSkipping, setIsSkipping] = useState(false);
  const [logs, setLogs] = useState<SseLogItem[]>([]);

  // 0-10s Hardware check state
  const [isTestingHardware, setIsTestingHardware] = useState(false);
  const [isTestingSpeaker, setIsTestingSpeaker] = useState(false);
  const [liveMicRms, setLiveMicRms] = useState(0);
  const [hwCheckResult, setHwCheckResult] = useState<MicAndSpeakerCheckResult | null>(null);

  // 10-30s Privacy & consent state
  const [consent, setConsent] = useState<ConsentSettings>(() => ({
    mic_consent: initialConsent?.mic_consent ?? voiceRequested,
    recording_consent: initialConsent?.recording_consent ?? false,
    audio_retention_policy: initialConsent?.audio_retention_policy ?? 'none',
    transcript_retention_policy: initialConsent?.transcript_retention_policy ?? 'session',
  }));
  const [isSavingConsent, setIsSavingConsent] = useState(false);

  // 30-60s SSE research & prep status
  const [prepProgress, setPrepProgress] = useState<number>(sessionState === 'ready' ? 100 : 25);
  const [isPrepReady, setIsPrepReady] = useState<boolean>(sessionState === 'ready');
  const [isResearchDegraded, setIsResearchDegraded] = useState<boolean>(
    sessionState === 'research_degraded' || degradedFlags.includes('research_degraded')
  );
  const [researchSourceCount, setResearchSourceCount] = useState<number>(0);
  const [researchSources, setResearchSources] = useState<SourceEvidenceItem[]>([]);
  const [sessionSnapshot, setSessionSnapshot] = useState<InterviewSession | null>(null);
  const [sseMetadataRecords, setSseMetadataRecords] = useState<Array<Record<string, unknown>>>([]);
  const [researchStageText, setResearchStageText] = useState<string>(
    sessionState === 'ready'
      ? 'Interview plan, rubrics, and role prompts ready.'
      : 'Researching role patterns & calibrating rubrics...'
  );

  // 60-100s Warmup opener draft & quick practice meter
  const [warmupDraft, setWarmupDraft] = useState('');
  const [isPracticingWarmup, setIsPracticingWarmup] = useState(false);

  const totalSeconds = 120;
  const timeRemaining = Math.max(0, totalSeconds - secondsElapsed);
  const progressPercent = Math.min(100, Math.round((secondsElapsed / totalSeconds) * 100));

  const autoPhaseIndex = useMemo(() => {
    if (secondsElapsed < 10) return 0;
    if (secondsElapsed < 30) return 1;
    if (secondsElapsed < 60) return 2;
    if (secondsElapsed < 100) return 3;
    return 4;
  }, [secondsElapsed]);

  const displayedPhaseIndex = manualPhaseIndex ?? autoPhaseIndex;
  const currentPhase = PREPARATION_PHASES[displayedPhaseIndex];

  const onReadyRef = useRef(onReadyToStart);
  useEffect(() => {
    onReadyRef.current = onReadyToStart;
  }, [onReadyToStart]);

  // Timer tick (auto-enters interview at 120s)
  useEffect(() => {
    let elapsed = 0;
    const timer = setInterval(() => {
      elapsed += 1;
      setSecondsElapsed(Math.min(totalSeconds, elapsed));
      if (elapsed >= totalSeconds) {
        clearInterval(timer);
        onReadyRef.current();
      }
    }, 1000);

    return () => clearInterval(timer);
  }, [totalSeconds]);

  // Fetch initial discovered sources & session plan metadata asynchronously
  useEffect(() => {
    let alive = true;
    void Promise.allSettled([
      fetchInterviewSources(interviewId),
      fetchInterviewStatusRaw(interviewId),
    ]).then(([sourcesRes, statusRes]) => {
      if (!alive) return;
      if (sourcesRes.status === 'fulfilled') {
        setResearchSources(sourcesRes.value);
        if (sourcesRes.value.length > 0) {
          setResearchSourceCount(sourcesRes.value.length);
        }
      }
      if (statusRes.status === 'fulfilled') {
        setSessionSnapshot(normalizeInterviewSession(statusRes.value));
      }
    });
    return () => {
      alive = false;
    };
  }, [interviewId]);

  // Connect to SSE stream (`prep.progress`, `prep.ready`, `research_degraded`)
  useEffect(() => {
    const refreshPrepArtifacts = () => {
      void Promise.allSettled([
        fetchInterviewSources(interviewId),
        fetchInterviewStatusRaw(interviewId),
      ]).then(([sourcesRes, statusRes]) => {
        if (sourcesRes.status === 'fulfilled') {
          setResearchSources(sourcesRes.value);
          if (sourcesRes.value.length > 0) {
            setResearchSourceCount(sourcesRes.value.length);
          }
        }
        if (statusRes.status === 'fulfilled') {
          setSessionSnapshot(normalizeInterviewSession(statusRes.value));
        }
      });
    };

    const unsubscribe = subscribeInterviewEvents(
      interviewId,
      (parsed) => {
        const data = parsed.data ?? {};
        const message =
          typeof data.message === 'string'
            ? data.message
            : parsed.event_type || 'Event received';

        const newLog: SseLogItem = {
          id: parsed.event_id || `log_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
          timestamp: new Date().toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          }),
          text: message,
        };
        setLogs((prev) => [newLog, ...prev.slice(0, 7)]);

        if (
          'company_leetcode_links' in data ||
          'company_leetcode_questions' in data ||
          'leetcode_links' in data ||
          'source_evidence' in data
        ) {
          setSseMetadataRecords((prev) => [...prev, data]);
        }

        if (typeof data.progress === 'number' && Number.isFinite(data.progress)) {
          setPrepProgress(Math.max(0, Math.min(100, data.progress)));
        }

        const evidenceCount =
          typeof data.evidence_count === 'number'
            ? data.evidence_count
            : typeof data.sources_count === 'number'
              ? data.sources_count
              : undefined;
        if (evidenceCount !== undefined) {
          setResearchSourceCount(evidenceCount);
        }

        if (parsed.event_type === 'prep.progress') {
          setResearchStageText(message);
          if (
            data.stage === 'research_retrieved' ||
            data.stage === 'plan_finalized'
          ) {
            refreshPrepArtifacts();
          }
        }

        if (parsed.event_type === 'research_degraded' || data.degraded === true) {
          setIsResearchDegraded(true);
        }

        if (parsed.event_type === 'prep.ready' || parsed.event_type === 'prep_completed') {
          setIsPrepReady(true);
          setPrepProgress(100);
          setResearchStageText(message);
          if (Array.isArray(data.degraded_flags) && data.degraded_flags.includes('research_degraded')) {
            setIsResearchDegraded(true);
          }
          refreshPrepArtifacts();
        }

        if (
          parsed.event_type === 'state_change' &&
          typeof data.state === 'string' &&
          ACTIVE_ROUND_STATES.has(data.state)
        ) {
          onReadyRef.current();
        }
      },
      () => {
        // SSE disconnected or endpoint not ready - timer continues smoothly
      }
    );

    return () => {
      unsubscribe();
    };
  }, [interviewId]);

  const discoveredLeetCodeLinks: DiscoveredLeetCodeStudyLink[] = useMemo(
    () =>
      extractValidatedLeetCodeStudyLinks({
        sources: researchSources,
        companyQuestions: [
          ...(initialCompanyLeetCodeLinks ?? []),
          ...(sessionSnapshot?.companyLeetCodeQuestions ?? []),
          ...(sessionSnapshot?.company_leetcode_questions ?? []),
        ],
        metadataRecords: [
          planMetadata,
          sessionSnapshot?.metadata,
          sessionSnapshot?.plan?.metadata,
          ...sseMetadataRecords,
        ],
      }),
    [
      researchSources,
      initialCompanyLeetCodeLinks,
      sessionSnapshot,
      planMetadata,
      sseMetadataRecords,
    ]
  );

  const handleRunHardwareCheck = async () => {
    if (isTestingHardware) return;
    setIsTestingHardware(true);
    setLiveMicRms(0);
    try {
      const res = await runMicAndSpeakerCheck({
        playChime: true,
        sampleDurationMs: 700,
        onLevel: (rms) => setLiveMicRms(rms),
      });
      setHwCheckResult(res);
      setLiveMicRms(res.rmsLevel);
      if (res.micPermission === 'granted') {
        toast.success('Microphone and speaker check passed.');
      } else {
        toast.warning(res.error || 'Microphone unavailable; text fallback is ready.');
      }
    } finally {
      setIsTestingHardware(false);
    }
  };

  const handlePlaySpeakerChime = async () => {
    if (isTestingSpeaker) return;
    setIsTestingSpeaker(true);
    try {
      const ok = await playSpeakerCheckChime();
      if (ok) {
        toast.success('Speaker chime played.');
      } else {
        toast.info('Speaker playback was blocked or unavailable in this browser.');
      }
    } finally {
      setIsTestingSpeaker(false);
    }
  };

  const persistConsentUpdate = async (next: ConsentSettings) => {
    setConsent(next);
    setIsSavingConsent(true);
    try {
      const saved = await updateInterviewConsent(interviewId, next);
      const normalized: ConsentSettings = {
        mic_consent: saved.mic_consent,
        recording_consent: saved.recording_consent,
        audio_retention_policy: saved.audio_retention_policy,
        transcript_retention_policy: saved.transcript_retention_policy,
      };
      setConsent(normalized);
      onConsentUpdated?.(normalized);
    } catch {
      onConsentUpdated?.(next);
    } finally {
      setIsSavingConsent(false);
    }
  };

  const handleSwitchToTextMode = async () => {
    await persistConsentUpdate({
      ...consent,
      mic_consent: false,
      recording_consent: false,
      audio_retention_policy: 'none',
    });
    onFallbackToText?.();
    toast.info('Switched to Text Mode fallback cleanly.');
  };

  const handleWarmupPractice = async () => {
    if (isPracticingWarmup) return;
    setIsPracticingWarmup(true);
    try {
      const res = await runMicAndSpeakerCheck({
        playChime: false,
        sampleDurationMs: 1200,
        onLevel: (rms) => setLiveMicRms(rms),
      });
      setHwCheckResult(res);
      if (res.micPermission !== 'granted') {
        toast.info('Mic unavailable; you can type your opener in the box below.');
      }
    } finally {
      setIsPracticingWarmup(false);
    }
  };

  const handleSkip = () => {
    setIsSkipping(true);
    onSkipToInterview();
  };

  const minutesRem = Math.floor(timeRemaining / 60);
  const secondsRem = timeRemaining % 60;
  const formattedCountdown = `${String(minutesRem).padStart(2, '0')}:${String(secondsRem).padStart(2, '0')}`;
  const micBarPercent = Math.min(100, Math.max(8, Math.round(liveMicRms * 500)));

  return (
    <div className="w-full max-w-4xl mx-auto space-y-6">
      {/* Header Banner */}
      <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-500/10 px-2.5 py-0.5 text-xs font-semibold text-blue-600 dark:text-blue-400">
                <Radio className={`h-3 w-3 text-blue-500 ${reducedMotion ? '' : 'animate-pulse'}`} />
                Live Session Calibration
              </span>
              <span className="text-xs text-muted-foreground">• 2-Minute Preparation Window</span>
              <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground capitalize">
                {inputMode} mode
              </span>
            </div>
            <h2 className="text-xl font-bold tracking-tight text-foreground sm:text-2xl">
              Preparing Your {roleTitle} Interview at {companyName}
            </h2>
            <p className="text-xs text-muted-foreground sm:text-sm">
              Complete quick hardware &amp; privacy checks, preview research insights, and draft your opening pitch while the session finalizes.
            </p>
          </div>

          <div className="flex items-center gap-3 self-start sm:self-center">
            {/* Countdown Badge */}
            <div className="flex items-center gap-2 rounded-xl border border-border/80 bg-muted/60 px-3.5 py-2 font-mono text-sm font-semibold text-foreground">
              <Clock className="h-4 w-4 text-primary" />
              <span>{formattedCountdown}</span>
            </div>

            {/* Skip Button */}
            <Button
              variant="default"
              size="default"
              onClick={handleSkip}
              disabled={isSkipping}
              className="gap-2 font-medium shadow-sm"
            >
              <FastForward className="h-4 w-4" />
              {isSkipping ? 'Launching...' : 'Start Role Interview Now'}
            </Button>
          </div>
        </div>

        {/* Dynamic Progress Bar */}
        <div className="mt-6 space-y-2">
          <div className="flex items-center justify-between text-xs font-medium text-muted-foreground">
            <span>
              Phase {displayedPhaseIndex + 1} of 5: {currentPhase.title}
            </span>
            <span>{progressPercent}% Timeline Elapsed</span>
          </div>

          <div className="relative h-2.5 w-full overflow-hidden rounded-full bg-muted">
            <div
              className="h-full bg-primary transition-all duration-1000 ease-linear rounded-full"
              style={{ width: `${progressPercent}%` }}
            />
          </div>

          {/* Interactive Phase Tabs */}
          <div className="grid grid-cols-5 gap-1.5 pt-1 text-xs">
            {PREPARATION_PHASES.map((phase, idx) => {
              const isSelected = idx === displayedPhaseIndex;
              const isPassed = idx < autoPhaseIndex;
              return (
                <button
                  key={phase.id}
                  type="button"
                  onClick={() => setManualPhaseIndex(idx)}
                  className={`min-h-10 sm:min-h-0 truncate rounded-md px-2 py-1.5 text-left transition-colors ${
                    isSelected
                      ? 'bg-primary/10 font-semibold text-primary border border-primary/30'
                      : isPassed
                        ? 'text-foreground hover:bg-muted'
                        : 'text-muted-foreground hover:bg-muted/60'
                  }`}
                >
                  {phase.startSec}-{phase.endSec}s: {phase.title.split(' ')[0]}
                </button>
              );
            })}
          </div>
          {manualPhaseIndex !== null && manualPhaseIndex !== autoPhaseIndex && (
            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setManualPhaseIndex(null)}
                className="min-h-10 sm:min-h-0 px-1 rounded-sm text-xs text-primary underline underline-offset-2 focus-visible:outline-hidden focus-visible:ring-2 focus-visible:ring-ring"
              >
                Follow live timeline ({PREPARATION_PHASES[autoPhaseIndex].startSec}–{PREPARATION_PHASES[autoPhaseIndex].endSec}s)
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Main Split Grid: Active Phase Card + Timeline Tracker */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        {/* Left 2 Cols: Active Phase Interactive Details */}
        <div className="space-y-4 lg:col-span-2">
          {/* Phase 1: 0-10s Live Microphone & Speaker Hardware Test */}
          {displayedPhaseIndex === 0 && (
            <div className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                    {hwCheckResult?.micPermission === 'denied' ||
                    hwCheckResult?.micPermission === 'unavailable' ? (
                      <MicOff className="h-5 w-5 text-amber-500" />
                    ) : (
                      <Mic className="h-5 w-5" />
                    )}
                  </div>
                  <div>
                    <h3 className="font-semibold text-foreground">
                      0–10s: Live Microphone &amp; Speaker Check
                    </h3>
                    <p className="text-xs text-muted-foreground">
                      {voiceRequested
                        ? 'Verify microphone RMS input, ambient noise floor, and speaker chime.'
                        : 'Text-only mode selected — hardware check is optional.'}
                    </p>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handlePlaySpeakerChime}
                    disabled={isTestingSpeaker}
                    className="gap-1.5 text-xs"
                  >
                    <Volume2 className="h-3.5 w-3.5" />
                    {isTestingSpeaker ? 'Playing...' : 'Test Speaker'}
                  </Button>
                  <Button
                    type="button"
                    size="sm"
                    onClick={handleRunHardwareCheck}
                    disabled={isTestingHardware}
                    className="gap-1.5 text-xs"
                  >
                    <Mic className="h-3.5 w-3.5" />
                    {isTestingHardware ? 'Testing Mic...' : 'Run Mic & Speaker Check'}
                  </Button>
                </div>
              </div>

              <div className="rounded-lg border border-border/80 bg-muted/40 p-4 space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-medium text-foreground">Live RMS Input Meter</span>
                  <span className="font-mono text-xs font-semibold text-foreground">
                    {hwCheckResult
                      ? hwCheckResult.micPermission === 'granted'
                        ? `Granted • RMS ${hwCheckResult.rmsLevel.toFixed(4)} • Floor ${hwCheckResult.noiseFloor.toFixed(4)}`
                        : `Mic ${hwCheckResult.micPermission}`
                      : isTestingHardware
                        ? `Sampling (${liveMicRms.toFixed(4)})...`
                        : 'Click "Run Mic & Speaker Check" to test'}
                  </span>
                </div>

                <div className="h-3 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className={`h-full rounded-full transition-all duration-150 ${
                      hwCheckResult?.micPermission === 'denied' ||
                      hwCheckResult?.micPermission === 'unavailable'
                        ? 'bg-amber-500'
                        : 'bg-emerald-500'
                    }`}
                    style={{ width: `${hwCheckResult?.micPermission === 'denied' ? 0 : micBarPercent}%` }}
                  />
                </div>

                <div className="grid grid-cols-3 gap-2 text-xs text-muted-foreground">
                  <div>
                    Peak:{' '}
                    <span className="font-mono text-foreground">
                      {hwCheckResult ? hwCheckResult.peakLevel.toFixed(4) : '—'}
                    </span>
                  </div>
                  <div>
                    Sample Rate:{' '}
                    <span className="font-mono text-foreground">
                      {hwCheckResult?.sampleRate ? `${hwCheckResult.sampleRate} Hz` : '—'}
                    </span>
                  </div>
                  <div>
                    Speaker:{' '}
                    <span className="font-mono text-foreground">
                      {hwCheckResult?.speakerCheckPlayed ? 'Chime Played' : 'Ready'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Graceful Text-Mode Fallback if Mic Unavailable or Denied */}
              {(hwCheckResult?.micPermission === 'denied' ||
                hwCheckResult?.micPermission === 'unavailable') && (
                <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3.5 text-xs text-amber-900 dark:text-amber-200 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                  <div className="flex items-start gap-2">
                    <AlertTriangle className="h-4 w-4 text-amber-500 shrink-0 mt-0.5" />
                    <div>
                      <div className="font-semibold">Microphone Unavailable — Text Fallback Ready</div>
                      <p className="text-xs opacity-90 mt-0.5">
                        {hwCheckResult.error ||
                          'No problem! You can complete the entire interview seamlessly using the text & code composer.'}
                      </p>
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={handleSwitchToTextMode}
                    className="gap-1.5 text-xs shrink-0"
                  >
                    <MessageSquare className="h-3.5 w-3.5" />
                    Switch to Text Mode
                  </Button>
                </div>
              )}
            </div>
          )}

          {/* Phase 2: 10-30s Recording & Privacy Summary */}
          {displayedPhaseIndex === 1 && (
            <div className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-blue-500/10 text-blue-600 dark:text-blue-400">
                    <ShieldCheck className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-foreground">
                      10–30s: Recording &amp; Privacy Summary
                    </h3>
                    <p className="text-xs text-muted-foreground">
                      Review active consent choices or opt out of raw audio storage before starting.
                    </p>
                  </div>
                </div>

                {consent.recording_consent && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={isSavingConsent}
                    onClick={() =>
                      void persistConsentUpdate({
                        ...consent,
                        recording_consent: false,
                        audio_retention_policy: 'none',
                      })
                    }
                    className="text-xs gap-1.5"
                  >
                    <Lock className="h-3.5 w-3.5" />
                    Disable Raw Audio
                  </Button>
                )}
              </div>

              <div className="space-y-3 rounded-lg border border-border/80 bg-muted/30 p-4 text-xs">
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  <label className="flex items-center justify-between rounded-md border border-border/60 bg-card px-3 py-2 cursor-pointer">
                    <div>
                      <div className="font-medium text-foreground">Microphone Consent</div>
                      <div className="text-xs text-muted-foreground">
                        {consent.mic_consent ? 'Allowed for live ASR' : 'Disabled (Text mode)'}
                      </div>
                    </div>
                    <input
                      type="checkbox"
                      checked={consent.mic_consent}
                      disabled={isSavingConsent}
                      onChange={(e) =>
                        void persistConsentUpdate({
                          ...consent,
                          mic_consent: e.target.checked,
                        })
                      }
                      className="h-4 w-4 rounded border-border text-primary"
                    />
                  </label>

                  <label className="flex items-center justify-between rounded-md border border-border/60 bg-card px-3 py-2 cursor-pointer">
                    <div>
                      <div className="font-medium text-foreground">Raw Audio Recording</div>
                      <div className="text-xs text-muted-foreground">
                        {consent.recording_consent ? 'Opted in (encrypted)' : 'Disabled (Default)'}
                      </div>
                    </div>
                    <input
                      type="checkbox"
                      checked={consent.recording_consent}
                      disabled={isSavingConsent}
                      onChange={(e) => {
                        const checked = e.target.checked;
                        void persistConsentUpdate({
                          ...consent,
                          recording_consent: checked,
                          audio_retention_policy: checked
                            ? consent.audio_retention_policy === 'none'
                              ? '7d'
                              : consent.audio_retention_policy
                            : 'none',
                        });
                      }}
                      className="h-4 w-4 rounded border-border text-primary"
                    />
                  </label>
                </div>

                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 pt-1">
                  <div>
                    <label htmlFor="prep-audio-retention" className="block text-xs font-medium text-muted-foreground mb-1">
                      Audio Retention Policy
                    </label>
                    <select
                      id="prep-audio-retention"
                      value={consent.recording_consent ? consent.audio_retention_policy : 'none'}
                      disabled={isSavingConsent}
                      onChange={(e) => {
                        const policy = e.target.value as AudioRetentionPolicy;
                        void persistConsentUpdate({
                          ...consent,
                          recording_consent: policy !== 'none',
                          audio_retention_policy: policy,
                        });
                      }}
                      className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                    >
                      <option value="none">None (Raw audio not stored)</option>
                      <option value="7d">7 days (Encrypted)</option>
                      <option value="30d">30 days (Encrypted)</option>
                    </select>
                  </div>

                  <div>
                    <label htmlFor="prep-transcript-retention" className="block text-xs font-medium text-muted-foreground mb-1">
                      Transcript Retention Policy
                    </label>
                    <select
                      id="prep-transcript-retention"
                      value={consent.transcript_retention_policy}
                      disabled={isSavingConsent}
                      onChange={(e) =>
                        void persistConsentUpdate({
                          ...consent,
                          transcript_retention_policy: e.target.value as TranscriptRetentionPolicy,
                        })
                      }
                      className="w-full rounded-md border border-border bg-background px-2.5 py-1.5 text-xs text-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40"
                    >
                      <option value="session">Session only</option>
                      <option value="30d">30 days</option>
                      <option value="90d">90 days</option>
                      <option value="forever">Forever</option>
                    </select>
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Phase 3: 30-60s Interviewer Introduction + SSE Research Badge */}
          {displayedPhaseIndex === 2 && (
            <div className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10 text-primary">
                    <UserCheck className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-foreground">
                      30–60s: Interviewer Introduction &amp; Role Research
                    </h3>
                    <p className="text-xs text-muted-foreground">
                      Meet your AI interviewer while role patterns calibrate in the background.
                    </p>
                  </div>
                </div>

                {/* SSE Discovered Research Badge */}
                <div className="flex flex-wrap items-center gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-primary/25 bg-primary/10 px-2.5 py-1 text-xs font-semibold text-primary">
                    <Sparkles className="h-3 w-3" />
                    {researchSourceCount > 0
                      ? `${researchSourceCount} Research Sources Discovered`
                      : isPrepReady
                        ? 'Role Pattern Pack Ready'
                        : `Researching (${prepProgress}%)`}
                  </span>

                  {isResearchDegraded && (
                    <span className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-1 text-xs font-semibold text-amber-700 dark:text-amber-300">
                      <AlertTriangle className="h-3 w-3" />
                      research_degraded (fallback active)
                    </span>
                  )}
                </div>
              </div>

              <div className="rounded-lg border border-border/80 bg-muted/30 p-4 space-y-3">
                <div className="flex items-center gap-3">
                  <div className="flex h-12 w-12 items-center justify-center rounded-full bg-primary/10 text-primary font-bold text-lg">
                    AC
                  </div>
                  <div>
                    <div className="font-semibold text-foreground">Alex Chen</div>
                    <div className="text-xs text-muted-foreground">
                      Staff Engineer @ {companyName} • Evaluating {roleTitle}
                    </div>
                  </div>
                </div>

                <div className="space-y-1.5 text-xs text-muted-foreground pt-2 border-t border-border/60">
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-foreground">Pipeline Status:</span>
                    <span>{researchStageText}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-medium text-foreground">Rubric Alignment:</span>
                    <span>Structured 0–4 scale with verbatim evidence &amp; zero audio/accent penalty.</span>
                  </div>
                </div>
              </div>

              <div className="rounded-lg bg-blue-500/10 p-3 text-xs text-blue-700 dark:text-blue-300 flex items-start gap-2">
                <AlertCircle className="h-4 w-4 mt-0.5 shrink-0" />
                <span>
                  You can ask for clarifications or hints anytime, and switch cleanly between voice and text without losing your response.
                </span>
              </div>
            </div>
          )}

          {/* Phase 4: 60-100s Warmup "Tell me about yourself" Input */}
          {displayedPhaseIndex === 3 && (
            <div className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-3">
                  <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400">
                    <FileText className="h-5 w-5" />
                  </div>
                  <div>
                    <h3 className="font-semibold text-foreground">
                      60–100s: Warmup &ldquo;Tell Me About Yourself&rdquo;
                    </h3>
                    <p className="text-xs text-muted-foreground">
                      Draft or rehearse your opening pitch below — no waiting on spinners.
                    </p>
                  </div>
                </div>

                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={handleWarmupPractice}
                  disabled={isPracticingWarmup}
                  className="gap-1.5 text-xs"
                >
                  <Mic className="h-3.5 w-3.5" />
                  {isPracticingWarmup ? 'Listening...' : 'Quick Mic Warmup'}
                </Button>
              </div>

              <div className="grid grid-cols-1 gap-2 rounded-lg border border-border/80 bg-muted/30 p-3 text-xs sm:grid-cols-3">
                <div>
                  <span className="font-semibold text-foreground">1. Hook (20s):</span>{' '}
                  <span className="text-muted-foreground">Core specialty &amp; scope</span>
                </div>
                <div>
                  <span className="font-semibold text-foreground">2. Highlights (40s):</span>{' '}
                  <span className="text-muted-foreground">1–2 quantified engineering wins</span>
                </div>
                <div>
                  <span className="font-semibold text-foreground">3. Alignment (30s):</span>{' '}
                  <span className="text-muted-foreground">Why {roleTitle} at {companyName}</span>
                </div>
              </div>

              <div className="space-y-1.5">
                <textarea
                  aria-label="Warmup Tell me about yourself draft"
                  value={warmupDraft}
                  onChange={(e) => {
                    setWarmupDraft(e.target.value);
                    onWarmupDraftChange?.(e.target.value);
                  }}
                  rows={4}
                  placeholder={`Draft your opening statement for ${roleTitle} at ${companyName}... (You can insert this into Turn 1 once the interview begins.)`}
                  className="w-full rounded-xl border border-border bg-background p-3 text-xs sm:text-sm text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-hidden focus:ring-2 focus:ring-ring/40 resize-y"
                />
                <div className="flex items-center justify-between text-xs text-muted-foreground">
                  <span>
                    {warmupDraft.trim() ? warmupDraft.trim().split(/\s+/).length : 0} words • Saved locally for Turn 1
                  </span>
                  {isPracticingWarmup && (
                    <span className="font-mono text-emerald-600 dark:text-emerald-400">
                      Mic RMS: {liveMicRms.toFixed(4)}
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}

          {/* Phase 5: 100-120s Resume Walkthrough Quick Highlights */}
          {displayedPhaseIndex === 4 && (
            <div className="rounded-xl border border-border bg-card p-6 space-y-4">
              <div className="flex items-center gap-3">
                <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                  <Sparkles className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="font-semibold text-foreground">
                    100–120s: Resume Walkthrough &amp; Final Seeding
                  </h3>
                  <p className="text-xs text-muted-foreground">
                    Quick highlights to anchor your resume deep-dive while DSA &amp; rubrics finalize.
                  </p>
                </div>
              </div>

              <div className="rounded-lg border border-border/80 bg-muted/30 p-4 space-y-2.5 text-xs">
                <div className="flex items-center gap-2 text-foreground font-medium">
                  <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
                  <span>
                    {isPrepReady
                      ? 'DSA coding environment & calibrated rubrics seeded and ready.'
                      : `Seeding DSA problem & competency rubrics (${prepProgress}%)...`}
                  </span>
                </div>
                <div className="flex items-center gap-2 text-foreground">
                  <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
                  <span>
                    Prepare 1–2 concrete architecture decisions from your resume (trade-offs, bottlenecks, metrics).
                  </span>
                </div>
                <div className="flex items-center gap-2 text-foreground">
                  <CheckCircle2 className="h-4 w-4 text-emerald-500 shrink-0" />
                  <span>
                    {researchSourceCount > 0
                      ? `${researchSourceCount} role research signals attached to interviewer context.`
                      : isResearchDegraded
                        ? 'Fallback engineering rubric pack active (research degraded).'
                        : 'Role-specific rubrics aligned to target seniority.'}
                  </span>
                </div>
              </div>

              <div className="pt-1">
                <Button onClick={handleSkip} disabled={isSkipping} className="w-full gap-2">
                  <span>{isSkipping ? 'Launching...' : 'Start Role Interview Now'}</span>
                  <FastForward className="h-4 w-4" />
                </Button>
              </div>
            </div>
          )}

          {/* Company-Asked LeetCode Self-Study Links */}
          {discoveredLeetCodeLinks.length > 0 && (
            <section
              aria-labelledby="prep-leetcode-links-heading"
              className="rounded-xl border border-border bg-card p-5 space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-border pb-3">
                <div>
                  <h3
                    id="prep-leetcode-links-heading"
                    className="flex items-center gap-2 text-sm font-semibold text-foreground"
                  >
                    <Code2 className="h-4 w-4 text-primary" aria-hidden="true" />
                    Company-Asked LeetCode Self-Study Links
                  </h3>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    DSA problems are provided as self-study links to solve independently on LeetCode — we do not ask live DSA quiz questions during this session.
                  </p>
                </div>
                <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-primary">
                  {discoveredLeetCodeLinks.length} Verified Link
                  {discoveredLeetCodeLinks.length === 1 ? '' : 's'}
                </span>
              </div>

              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {discoveredLeetCodeLinks.map((item) => (
                  <a
                    key={item.slug}
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="group flex flex-col justify-between gap-1.5 rounded-lg border border-border/80 bg-muted/20 p-3 text-xs transition-colors hover:border-primary/40 hover:bg-muted/40"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {item.problemNumber !== undefined && (
                          <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-xs font-bold text-primary">
                            #{item.problemNumber}
                          </span>
                        )}
                        {item.difficulty && (
                          <span className="rounded bg-secondary px-1.5 py-0.5 text-xs font-semibold text-secondary-foreground">
                            {item.difficulty}
                          </span>
                        )}
                        <span className="rounded border border-border bg-card px-1.5 py-0.5 text-xs text-muted-foreground">
                          {item.sourceBasis}
                        </span>
                      </div>
                      <ExternalLink
                        className="h-3.5 w-3.5 shrink-0 text-primary"
                        aria-hidden="true"
                      />
                    </div>
                    <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                      {item.title}
                    </div>
                    {item.roleRelevance && (
                      <p className="text-xs text-muted-foreground line-clamp-2">
                        {item.roleRelevance}
                      </p>
                    )}
                  </a>
                ))}
              </div>
            </section>
          )}
        </div>

        {/* Right Col: Timeline & Live Pipeline Activity */}
        <div className="space-y-4">
          {/* Phase Progress Timeline */}
          <div className="rounded-xl border border-border bg-card p-4 space-y-3">
            <h4 className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              Preparation Timeline (0–120s)
            </h4>
            <div className="space-y-2 text-xs">
              {PREPARATION_PHASES.map((phase, idx) => {
                const isPassed = idx < autoPhaseIndex;
                const isActive = idx === displayedPhaseIndex;
                return (
                  <button
                    key={phase.id}
                    type="button"
                    onClick={() => setManualPhaseIndex(idx)}
                    className={`min-h-10 w-full text-left flex items-start gap-2.5 rounded-lg p-2 transition-colors ${
                      isActive
                        ? 'bg-primary/10 border border-primary/30 font-medium'
                        : isPassed
                          ? 'opacity-85 hover:bg-muted/50'
                          : 'opacity-55 hover:bg-muted/50'
                    }`}
                  >
                    <div className="mt-0.5">
                      {isPassed ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                      ) : isActive ? (
                        <Radio className={`h-4 w-4 text-primary ${reducedMotion ? '' : 'animate-pulse'}`} />
                      ) : (
                        <Clock className="h-4 w-4 text-muted-foreground" />
                      )}
                    </div>
                    <div className="flex-1">
                      <div className="flex items-center justify-between">
                        <span className="text-foreground font-medium">{phase.title}</span>
                        <span className="text-xs text-muted-foreground">
                          {phase.startSec}-{phase.endSec}s
                        </span>
                      </div>
                      {isActive && (
                        <p className="text-xs text-muted-foreground mt-0.5">{phase.description}</p>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Real-time SSE Pipeline Log */}
          <div className="rounded-xl border border-border bg-card p-4 space-y-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold uppercase tracking-wider text-muted-foreground">
                Pipeline Events
              </span>
              <span className="inline-flex items-center gap-1 text-xs text-emerald-600 dark:text-emerald-400">
                <span
                  className={`h-1.5 w-1.5 rounded-full bg-emerald-500 ${
                    reducedMotion ? '' : 'animate-ping'
                  }`}
                />
                {isPrepReady ? 'Ready' : `SSE ${prepProgress}%`}
              </span>
            </div>

            <div className="space-y-1.5 font-mono text-xs text-muted-foreground max-h-36 overflow-y-auto">
              {logs.length > 0 ? (
                logs.map((log) => (
                  <div key={log.id} className="truncate" title={log.text}>
                    <span className="text-foreground/50">[{log.timestamp}]</span> {log.text}
                  </div>
                ))
              ) : (
                <div>
                  <span className="text-foreground/50">[init]</span> {researchStageText}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
