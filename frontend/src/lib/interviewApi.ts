/**
 * AI Interview Module API Client
 * ===============================
 * Strict TypeScript client for FastAPI `/api/v1/interviews` endpoints,
 * response normalization, mode/difficulty/persona alias mapping, and SSE streaming.
 */

import { authHeaders, getAccessToken } from '@/lib/auth';
import { resolveBackendUrl } from '@/lib/backendUrl';
import type {
  AccessibilitySettings,
  AnalyticsReplaySummary,
  AnalyticsSevenDayPlanDay,
  AnalyticsTrajectoryPoint,
  AudioRetentionPolicy,
  AudioUploadResponse,
  BackendCodeRunResponse,
  BackendDifficulty,
  BackendInterviewHistoryItem,
  BackendInterviewReportResponse,
  BackendPersona,
  CalibrationBreakdownMetrics,
  CalibrationDimensionAlignment,
  CalibrationDriftAlert,
  CalibrationSummary,
  CandidateAnalyticsSummary,
  CodeExecutionResult,
  CodeRunPayload,
  CodeRunRequest,
  CodeRunResult,
  CohortBenchmark,
  CohortBenchmarkEntry,
  CompanyLeetCodeQuestion,
  ConsentResponse,
  ConsentSettings,
  CreateInterviewPayload,
  CreateInterviewRequest,
  DeleteInterviewScope,
  DimensionAnalyticsItem,
  DSAProblem,
  DSAProblemExample,
  DSATestCase,
  HintResponse,
  HumanReviewPayload,
  HumanReviewResponse,
  InterviewDifficulty,
  InterviewDuration,
  InterviewEvaluation,
  InterviewHistoryItem,
  InterviewInputMode,
  InterviewMode,
  InterviewPlan,
  InterviewQuestion,
  InterviewReport,
  InterviewSection,
  InterviewSession,
  InterviewSSEEvent,
  InterviewStatus,
  InterviewTurn,
  InterviewType,
  PrepEvent,
  PriorityCompetencyItem,
  ProgrammingLanguage,
  ReadinessBand,
  ReplayTurnPayload,
  ReplayTurnRequest,
  RubricScoreItem,
  SourceConfidenceLabel,
  SourceEvidenceItem,
  SpeechTokenResponse,
  SubmitAnswerPayload,
  SubmitAnswerRequest,
  TestResultItem,
  TranscriptRetentionPolicy,
  UIInterviewInputMode,
  UIInterviewerTone,
  UIReadinessBand,
} from '@/types/interview';

export const BACKEND_URL = resolveBackendUrl();
export const API_BASE = `${BACKEND_URL}/api/v1`;
export const INTERVIEW_BASE = `${API_BASE}/interviews`;

// ── Strict Runtime Narrowing Helpers (Zero `any`) ────────────────────────────

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function asString(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

export function asOptionalString(value: unknown): string | undefined {
  return typeof value === 'string' ? value : undefined;
}

export function asNumber(value: unknown, fallback = 0): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

export function asOptionalNumber(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

export function asBoolean(value: unknown, fallback = false): boolean {
  return typeof value === 'boolean' ? value : fallback;
}

export function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === 'string');
}

export function asRecordArray(value: unknown): Array<Record<string, unknown>> {
  if (!Array.isArray(value)) return [];
  return value.filter(isRecord);
}

export function parseTimestampSeconds(value: unknown, fallbackSeconds?: number): number {
  if (typeof value === 'number' && Number.isFinite(value)) {
    return value > 1e12 ? value / 1000 : value;
  }
  if (typeof value === 'string' && value.trim()) {
    const parsed = Date.parse(value);
    if (!Number.isNaN(parsed)) {
      return parsed / 1000;
    }
  }
  return fallbackSeconds ?? Date.now() / 1000;
}

export function parseTimestampIso(value: unknown, fallbackIso?: string): string {
  if (typeof value === 'string' && value.trim()) {
    const parsed = Date.parse(value);
    if (!Number.isNaN(parsed)) {
      return new Date(parsed).toISOString();
    }
    return value;
  }
  if (typeof value === 'number' && Number.isFinite(value)) {
    const ms = value > 1e12 ? value : value * 1000;
    return new Date(ms).toISOString();
  }
  return fallbackIso ?? new Date().toISOString();
}

// ── Mode, Difficulty, Tone, Band & Status Alias Mappers ──────────────────────

export function toBackendMode(mode?: string | null): InterviewMode {
  switch (mode) {
    case 'dsa':
    case 'dsa_round':
      return 'dsa';
    case 'sales_case':
    case 'sales_or_case':
      return 'sales_case';
    case 'technical_screening':
    case 'system_design':
    case 'behavioral':
    case 'hiring_manager':
    case 'hr_screening':
    case 'full_mock':
      return mode;
    default:
      return 'full_mock';
  }
}

export function toUIMode(mode?: string | null): InterviewType {
  switch (mode) {
    case 'dsa':
    case 'dsa_round':
      return 'dsa_round';
    case 'sales_case':
    case 'sales_or_case':
      return 'sales_or_case';
    case 'technical_screening':
    case 'system_design':
    case 'behavioral':
    case 'hiring_manager':
    case 'hr_screening':
    case 'full_mock':
      return mode;
    default:
      return 'full_mock';
  }
}

export function toBackendDifficulty(difficulty?: string | null): BackendDifficulty {
  switch (difficulty) {
    case 'easy':
    case 'easier_practice':
      return 'easy';
    case 'stretch':
      return 'stretch';
    case 'realistic':
    default:
      return 'realistic';
  }
}

export function toUIDifficulty(difficulty?: string | null): InterviewDifficulty {
  switch (difficulty) {
    case 'easy':
    case 'easier_practice':
      return 'easier_practice';
    case 'stretch':
      return 'stretch';
    case 'realistic':
    default:
      return 'realistic';
  }
}

export function toBackendPersona(tone?: string | null): BackendPersona {
  switch (tone) {
    case 'pressure':
    case 'pressure_simulation':
      return 'pressure';
    case 'supportive':
      return 'supportive';
    case 'concise_senior':
      return 'concise_senior';
    case 'neutral':
    default:
      return 'neutral';
  }
}

export function toUITone(persona?: string | null): UIInterviewerTone {
  switch (persona) {
    case 'pressure':
    case 'pressure_simulation':
      return 'pressure_simulation';
    case 'supportive':
      return 'supportive';
    case 'concise_senior':
      return 'concise_senior';
    case 'neutral':
    default:
      return 'neutral';
  }
}

export function toDuration(value?: number | null): InterviewDuration {
  if (value === 15 || value === 30 || value === 45 || value === 60) {
    return value;
  }
  return 30;
}

export function toProgrammingLanguage(lang?: string | null): ProgrammingLanguage {
  switch (lang) {
    case 'python':
    case 'javascript':
    case 'typescript':
    case 'go':
    case 'java':
    case 'cpp':
      return lang;
    default:
      return 'python';
  }
}

export function toUIInputMode(mode?: string | null): UIInterviewInputMode {
  if (mode === 'voice' || mode === 'mixed') return mode;
  return 'text';
}

export function toAudioRetentionPolicy(value?: unknown): AudioRetentionPolicy {
  if (value === '7d' || value === '30d') return value;
  return 'none';
}

export function toTranscriptRetentionPolicy(value?: unknown): TranscriptRetentionPolicy {
  if (value === '30d' || value === '90d' || value === 'forever') return value;
  return 'session';
}

export function normalizeSourceConfidenceLabel(
  value?: unknown,
  score?: number
): SourceConfidenceLabel {
  if (value === 'High' || value === 'Medium' || value === 'Low' || value === 'Generated') {
    return value;
  }
  if (typeof value === 'string') {
    const lower = value.trim().toLowerCase();
    if (lower === 'high') return 'High';
    if (lower === 'medium') return 'Medium';
    if (lower === 'low') return 'Low';
    if (lower === 'generated') return 'Generated';
  }
  if (typeof score === 'number') {
    if (score >= 0.75) return 'High';
    if (score >= 0.45) return 'Medium';
    return 'Low';
  }
  return 'Generated';
}

export function toUIReadinessBand(band?: string | null): UIReadinessBand {
  const normalized = (band ?? '').trim().toLowerCase().replace(/[\s-]+/g, '_');
  switch (normalized) {
    case 'needs_foundations':
    case 'not_ready':
    case 'needs_practice':
      return 'needs_foundations';
    case 'developing':
    case 'needs_work':
      return 'developing';
    case 'interview_capable':
    case 'almost_ready':
    case 'ready':
      return 'interview_capable';
    case 'strong_for_expected_level':
    case 'strong_for_level':
    case 'strong':
    case 'exceptional':
      return 'strong_for_level';
    default:
      return 'developing';
  }
}

export function toUIStatus(state?: string | null): InterviewStatus {
  const normalized = (state ?? '').trim().toLowerCase();
  switch (normalized) {
    case 'completed':
    case 'evaluating':
    case 'report_ready':
      return 'completed';
    case 'paused':
      return 'paused';
    case 'cancelled':
    case 'failed':
    case 'abandoned':
      return 'abandoned';
    case 'created':
    case 'researching':
    case 'ready':
    case 'pending':
      return 'pending';
    default:
      return 'in_progress';
  }
}

export function scoreToLabel(score: number): string {
  if (score >= 3.5) return 'Exemplary / Strong';
  if (score >= 2.8) return 'Proficient';
  if (score >= 2.0) return 'Competent';
  if (score >= 1.0) return 'Developing';
  return 'Needs Foundations';
}

// ── Error Handling ───────────────────────────────────────────────────────────

export class InterviewApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'InterviewApiError';
    this.status = status;
  }
}

async function handleApiError(response: Response, defaultMessage: string): Promise<InterviewApiError> {
  const payload = (await response.json().catch(() => ({}))) as {
    detail?: string | Array<{ message?: string; msg?: string }>;
    message?: string;
  };
  let message = defaultMessage;
  if (typeof payload.detail === 'string') {
    message = payload.detail;
  } else if (Array.isArray(payload.detail) && payload.detail.length > 0) {
    const first = payload.detail[0];
    if (typeof first?.message === 'string') {
      message = first.message;
    } else if (typeof first?.msg === 'string') {
      message = first.msg;
    }
  } else if (typeof payload.message === 'string') {
    message = payload.message;
  } else {
    message = `${defaultMessage} (${response.status})`;
  }
  return new InterviewApiError(message, response.status);
}

// ── Normalizers ──────────────────────────────────────────────────────────────

function normalizeDSAProblem(raw: unknown): DSAProblem | null {
  if (!isRecord(raw)) return null;
  const rawDifficulty = asString(raw.difficulty, 'Medium');
  const difficulty: 'Easy' | 'Medium' | 'Hard' =
    rawDifficulty === 'Easy' || rawDifficulty === 'Hard' ? rawDifficulty : 'Medium';

  const examples: DSAProblemExample[] = asRecordArray(raw.examples).map((ex) => ({
    input: asString(ex.input),
    output: asString(ex.output),
    explanation: asOptionalString(ex.explanation),
  }));

  const testCases: DSATestCase[] = asRecordArray(raw.test_cases)
    .filter((tc) => !asBoolean(tc.is_hidden, false))
    .map((tc) => ({
      input: asString(tc.input),
      expected_output: asOptionalString(tc.expected_output ?? tc.output),
      is_hidden: false,
      description: asOptionalString(tc.description),
      actual_output: asOptionalString(tc.actual_output),
      passed: typeof tc.passed === 'boolean' ? tc.passed : undefined,
      runtime_ms: asOptionalNumber(tc.runtime_ms),
    }));

  const starterCodeRecord: Record<string, string> = {};
  if (isRecord(raw.starter_code)) {
    for (const [k, v] of Object.entries(raw.starter_code)) {
      if (typeof v === 'string') {
        starterCodeRecord[k] = v;
      }
    }
  } else if (typeof raw.starter_code === 'string') {
    starterCodeRecord.python = raw.starter_code;
  }

  return {
    id: asOptionalString(raw.id ?? raw.problem_id),
    title: asString(raw.title, 'Coding Problem'),
    difficulty,
    description: asString(raw.description ?? raw.statement ?? raw.owned_prompt),
    examples,
    constraints: asStringArray(raw.constraints),
    hints: asStringArray(raw.hints),
    edge_cases: asStringArray(raw.edge_cases),
    starter_code: Object.keys(starterCodeRecord).length > 0 ? starterCodeRecord : undefined,
    test_cases: testCases,
  };
}

function normalizeQuestion(raw: Record<string, unknown>, index: number): InterviewQuestion {
  const rubric: Record<string, string> = {};
  if (isRecord(raw.rubric)) {
    for (const [k, v] of Object.entries(raw.rubric)) {
      if (typeof v === 'string') {
        rubric[k] = v;
      }
    }
  }

  return {
    id: asString(raw.id, `q_${index + 1}`),
    section: asString(raw.section ?? raw.section_name, 'role_technical'),
    title: asString(raw.title, `Question ${index + 1}`),
    question_text: asString(raw.question_text ?? raw.prompt_text ?? raw.displayed_text),
    context: asOptionalString(raw.context),
    expected_key_points: asStringArray(raw.expected_key_points ?? raw.expected_answer_elements),
    rubric: Object.keys(rubric).length > 0 ? rubric : undefined,
    time_limit_seconds: asOptionalNumber(raw.time_limit_seconds),
    max_follow_ups: asOptionalNumber(raw.max_follow_ups ?? raw.maximum_follow_ups),
    hints: asStringArray(raw.hints),
    follow_up_rules: asStringArray(raw.follow_up_rules),
    dsa_problem: normalizeDSAProblem(raw.dsa_problem),
  };
}

function normalizePlan(raw: unknown, sessionId: string, fallbackRole: string, fallbackCompany: string, fallbackMode: string): InterviewPlan | null {
  if (!isRecord(raw)) return null;
  const rawSections = asRecordArray(raw.sections);
  const sections: InterviewSection[] = rawSections.map((sec, sIdx) => ({
    id: asString(sec.id, `sec_${sIdx + 1}`),
    name: asString(sec.name, `section_${sIdx + 1}`),
    title: asString(sec.title ?? sec.name, `Section ${sIdx + 1}`),
    duration_minutes: asNumber(sec.duration_minutes, 10),
    questions: asRecordArray(sec.questions).map((q, qIdx) => normalizeQuestion(q, qIdx)),
    is_completed: asBoolean(sec.is_completed, false),
  }));

  return {
    plan_id: asString(raw.plan_id ?? raw.id, `plan_${sessionId}`),
    session_id: asString(raw.session_id, sessionId),
    mode: asString(raw.mode, fallbackMode),
    role_title: asString(raw.role_title, fallbackRole),
    company_name: asString(raw.company_name, fallbackCompany),
    total_duration_minutes: asNumber(raw.total_duration_minutes, 30),
    sections,
    plan_version: asOptionalString(raw.plan_version),
    prompt_version: asOptionalString(raw.prompt_version),
    model_id: asOptionalString(raw.model_id),
    metadata: isRecord(raw.metadata) ? raw.metadata : undefined,
  };
}

export function normalizeInterviewTurn(raw: unknown, index = 0): InterviewTurn | null {
  if (!isRecord(raw)) return null;
  const hintsGiven = asStringArray(raw.hints_given);
  const followUps = asStringArray(raw.follow_up_questions);
  const confidence = asOptionalNumber(raw.transcript_confidence);

  return {
    turn_id: asString(raw.turn_id ?? raw.id, `turn_${index + 1}`),
    turn_index: asNumber(raw.turn_index, index),
    section: asString(raw.section ?? raw.section_name, 'introduction'),
    question_id: asString(raw.question_id, `q_${index + 1}`),
    action: asString(raw.action ?? raw.question_type, 'ask_question'),
    interviewer_prompt: asString(raw.interviewer_prompt ?? raw.displayed_text ?? raw.spoken_text),
    candidate_response:
      raw.candidate_response === null || raw.candidate_transcript === null
        ? null
        : asOptionalString(raw.candidate_response ?? raw.candidate_transcript) ?? null,
    candidate_code:
      raw.candidate_code === null ? null : asOptionalString(raw.candidate_code) ?? null,
    transcript_confidence: confidence ?? null,
    low_confidence_flag:
      typeof raw.low_confidence_flag === 'boolean'
        ? raw.low_confidence_flag
        : typeof raw.transcription_flagged_by_user === 'boolean'
          ? raw.transcription_flagged_by_user
          : confidence !== undefined && confidence < 0.55,
    follow_up_count: asNumber(raw.follow_up_count, followUps.length),
    hint_level: asNumber(raw.hint_level, hintsGiven.length),
    hints_given: hintsGiven.length > 0 ? hintsGiven : undefined,
    started_at: parseTimestampSeconds(raw.started_at),
    ended_at:
      raw.ended_at !== undefined && raw.ended_at !== null
        ? parseTimestampSeconds(raw.ended_at)
        : raw.submitted_at !== undefined && raw.submitted_at !== null
          ? parseTimestampSeconds(raw.submitted_at)
          : null,
    evaluation_notes: isRecord(raw.evaluation_notes) ? raw.evaluation_notes : null,
    audio_url: asOptionalString(raw.audio_url),
  };
}

function buildPlanFromQuestions(
  rawQuestions: Array<Record<string, unknown>>,
  sessionId: string,
  roleTitle: string,
  companyName: string,
  mode: string,
  durationMinutes: number
): InterviewPlan | null {
  if (rawQuestions.length === 0) return null;
  const sectionsMap = new Map<string, InterviewQuestion[]>();
  for (let i = 0; i < rawQuestions.length; i++) {
    const q = normalizeQuestion(rawQuestions[i], i);
    const list = sectionsMap.get(q.section) ?? [];
    list.push(q);
    sectionsMap.set(q.section, list);
  }
  const sections: InterviewSection[] = Array.from(sectionsMap.entries()).map(
    ([secName, questions], idx) => ({
      id: `sec_${idx + 1}`,
      name: secName,
      title: secName.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()),
      duration_minutes: Math.max(5, Math.round(durationMinutes / Math.max(1, sectionsMap.size))),
      questions,
      is_completed: false,
    })
  );
  return {
    plan_id: `plan_${sessionId}`,
    session_id: sessionId,
    mode,
    role_title: roleTitle,
    company_name: companyName,
    total_duration_minutes: durationMinutes,
    sections,
  };
}

export function normalizeCompanyLeetCodeQuestions(
  raw: unknown
): CompanyLeetCodeQuestion[] {
  return asRecordArray(raw).map((item) => {
    const title = asString(item.title, 'Practice Problem');
    const url = asString(
      item.url ?? item.leetcode_url,
      'https://leetcode.com/problemset/'
    );
    const rawSlug = asOptionalString(item.slug);
    const slug =
      rawSlug ??
      (url.match(/problems\/([^/]+)/)?.[1] ||
        title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, ''));
    const rawDiff = asString(item.difficulty, 'Medium');
    const difficulty =
      rawDiff === 'Easy' || rawDiff === 'Medium' || rawDiff === 'Hard'
        ? rawDiff
        : 'Medium';
    return {
      problem_number: asOptionalNumber(item.problem_number),
      title,
      slug,
      url,
      difficulty,
      topic: asString(item.topic, 'Algorithms'),
      role_relevance: asOptionalString(item.role_relevance),
      source_basis: asOptionalString(item.source_basis),
      verified_via: asOptionalString(item.verified_via),
    };
  });
}

export function normalizeInterviewSession(rawInput: unknown): InterviewSession {
  const wrapper = isRecord(rawInput) ? rawInput : {};
  const sessionObj = isRecord(wrapper.session) ? wrapper.session : wrapper;
  const jobObj = isRecord(wrapper.job) ? wrapper.job : {};
  const progressObj = isRecord(wrapper.progress) ? wrapper.progress : {};

  const sessionId = asString(
    sessionObj.session_id ?? sessionObj.id ?? wrapper.session_id ?? wrapper.id
  );
  const roleTitle = asString(
    sessionObj.role_title ??
      sessionObj.job_title ??
      jobObj.title ??
      wrapper.role_title ??
      wrapper.job_title,
    'Software Engineer'
  );
  const companyName = asString(
    sessionObj.company_name ??
      jobObj.company_name ??
      jobObj.company ??
      wrapper.company_name,
    'Tech Corp'
  );
  const rawMode = asString(
    sessionObj.mode ?? sessionObj.interview_mode ?? wrapper.mode ?? wrapper.interview_mode,
    'full_mock'
  );
  const mode = toBackendMode(rawMode);
  const durationMinutes = toDuration(
    asOptionalNumber(sessionObj.duration_minutes ?? wrapper.duration_minutes) ??
      (isRecord(sessionObj.plan) ? asOptionalNumber(sessionObj.plan.total_duration_minutes) : undefined)
  );

  const rawTurns = Array.isArray(sessionObj.turns)
    ? sessionObj.turns
    : Array.isArray(wrapper.turns)
      ? wrapper.turns
      : [];
  const turns: InterviewTurn[] = rawTurns
    .map((t, idx) => normalizeInterviewTurn(t, idx))
    .filter((t): t is InterviewTurn => t !== null);

  const rawCurrentTurn = sessionObj.current_turn ?? wrapper.current_turn;
  const currentTurn =
    normalizeInterviewTurn(rawCurrentTurn, Math.max(0, turns.length - 1)) ??
    (turns.length > 0 ? turns[turns.length - 1] : null);

  let plan = normalizePlan(
    sessionObj.plan ?? wrapper.plan,
    sessionId,
    roleTitle,
    companyName,
    mode
  );
  if (!plan && Array.isArray(wrapper.questions)) {
    plan = buildPlanFromQuestions(
      asRecordArray(wrapper.questions),
      sessionId,
      roleTitle,
      companyName,
      mode,
      durationMinutes
    );
  }

  const state = asString(sessionObj.state ?? wrapper.state, 'created');
  const currentSectionName = asOptionalString(
    sessionObj.current_section ?? progressObj.current_section_name ?? wrapper.current_section
  );

  let currentSectionIndex = asOptionalNumber(
    sessionObj.current_section_index ?? progressObj.current_section_index
  );
  if (currentSectionIndex === undefined && plan) {
    const targetSection = currentSectionName ?? state;
    const foundIdx = plan.sections.findIndex((s) => s.name === targetSection);
    currentSectionIndex = foundIdx >= 0 ? foundIdx : 0;
  }

  const persona = asOptionalString(sessionObj.persona ?? sessionObj.tone);
  const createdIso =
    typeof sessionObj.created_at === 'string'
      ? sessionObj.created_at
      : parseTimestampIso(sessionObj.created_at);
  const updatedIso =
    typeof sessionObj.updated_at === 'string'
      ? sessionObj.updated_at
      : parseTimestampIso(sessionObj.updated_at, createdIso);

  const companyLeetCode = normalizeCompanyLeetCodeQuestions(
    sessionObj.company_leetcode_questions ??
      wrapper.company_leetcode_questions ??
      (isRecord(sessionObj.metadata)
        ? sessionObj.metadata.company_leetcode_questions
        : undefined)
  );

  return {
    session_id: sessionId,
    id: sessionId,
    user_id: asOptionalString(sessionObj.user_id) ?? null,
    username: asOptionalString(sessionObj.username) ?? null,
    job_id: asOptionalString(sessionObj.job_id) ?? null,
    resume_version_id: asOptionalString(sessionObj.resume_version_id) ?? null,
    application_id: asOptionalString(sessionObj.application_id) ?? null,
    role_title: roleTitle,
    company_name: companyName,
    mode,
    interview_mode: mode,
    duration_minutes: plan?.total_duration_minutes ?? durationMinutes,
    difficulty: asOptionalString(sessionObj.difficulty),
    input_mode: asOptionalString(sessionObj.input_mode),
    programming_language: asOptionalString(sessionObj.programming_language),
    tone: persona ? toBackendPersona(persona) : undefined,
    persona: persona ? toBackendPersona(persona) : undefined,
    voice_enabled:
      typeof sessionObj.voice_enabled === 'boolean' ? sessionObj.voice_enabled : undefined,
    state,
    previous_state:
      asOptionalString(sessionObj.previous_state ?? sessionObj.prior_state) ?? null,
    prior_state:
      asOptionalString(sessionObj.prior_state ?? sessionObj.previous_state) ?? null,
    current_section: currentSectionName ?? null,
    plan,
    current_section_index: currentSectionIndex ?? 0,
    current_question_index: asNumber(
      sessionObj.current_question_index ?? progressObj.current_question_index,
      0
    ),
    current_turn: currentTurn,
    turns,
    created_at: parseTimestampSeconds(sessionObj.created_at),
    updated_at: parseTimestampSeconds(sessionObj.updated_at),
    created_at_iso: createdIso,
    updated_at_iso: updatedIso,
    started_at: asOptionalString(sessionObj.started_at) ?? null,
    ended_at: asOptionalString(sessionObj.ended_at) ?? null,
    expires_at: asOptionalNumber(sessionObj.expires_at),
    paused_at: asOptionalNumber(sessionObj.paused_at) ?? null,
    total_paused_duration_seconds: asOptionalNumber(sessionObj.total_paused_duration_seconds),
    elapsed_active_seconds: asOptionalNumber(sessionObj.elapsed_active_seconds),
    is_degraded:
      typeof sessionObj.is_degraded === 'boolean'
        ? sessionObj.is_degraded
        : Array.isArray(sessionObj.degraded_flags) && sessionObj.degraded_flags.length > 0,
    degraded_flags: asStringArray(sessionObj.degraded_flags),
    consent: isRecord(sessionObj.consent ?? wrapper.consent)
      ? (() => {
          const rawConsent = (sessionObj.consent ?? wrapper.consent) as Record<string, unknown>;
          return {
            mic_consent: asBoolean(rawConsent.mic_consent, false),
            recording_consent: asBoolean(rawConsent.recording_consent, false),
            audio_retention_policy: toAudioRetentionPolicy(rawConsent.audio_retention_policy),
            transcript_retention_policy: toTranscriptRetentionPolicy(
              rawConsent.transcript_retention_policy
            ),
          };
        })()
      : undefined,
    accessibility: isRecord(sessionObj.accessibility_options ?? sessionObj.accessibility)
      ? ((sessionObj.accessibility_options ?? sessionObj.accessibility) as AccessibilitySettings)
      : undefined,
    company_leetcode_questions: companyLeetCode.length > 0 ? companyLeetCode : undefined,
    companyLeetCodeQuestions: companyLeetCode.length > 0 ? companyLeetCode : undefined,
    metadata: isRecord(sessionObj.metadata) ? sessionObj.metadata : undefined,
  };
}

export function normalizeCodeRunResult(
  rawInput: unknown,
  submittedTestCases?: DSATestCase[]
): CodeRunResult {
  const raw = isRecord(rawInput) ? (rawInput as Partial<BackendCodeRunResponse> & Record<string, unknown>) : {};

  const visiblePassed = asNumber(raw.visible_passed, 0);
  const visibleTotal = asNumber(raw.visible_total, 0);
  const hiddenPassed = asNumber(raw.hidden_passed, 0);
  const hiddenTotal = asNumber(raw.hidden_total, 0);

  const rawResults = asRecordArray(raw.results ?? raw.test_results).filter(
    (item) => !asBoolean(item.is_hidden, false)
  );
  let normalizedResults: TestResultItem[] = rawResults.map((item, idx) => {
    const expectedOutput = asOptionalString(item.expected_output ?? item.expected);
    const actualOutput = asString(item.actual_output ?? item.actual);
    return {
      test_case_id: asOptionalString(item.test_case_id),
      test_index: asNumber(item.test_index, idx + 1),
      input: asString(item.input),
      expected_output: expectedOutput,
      actual_output: actualOutput,
      expected: expectedOutput,
      actual: actualOutput,
      passed: asBoolean(item.passed, false),
      is_hidden: false,
      execution_time_ms: asOptionalNumber(item.execution_time_ms ?? item.runtime_ms),
      runtime_ms: asOptionalNumber(item.runtime_ms ?? item.execution_time_ms),
      error_message: asOptionalString(item.error_message ?? item.error),
      error: asOptionalString(item.error ?? item.error_message),
    };
  });

  const compileOk = typeof raw.compile_ok === 'boolean' ? raw.compile_ok : true;
  const derivedTotal =
    asOptionalNumber(raw.total_tests) ??
    (visibleTotal + hiddenTotal > 0 ? visibleTotal + hiddenTotal : normalizedResults.length);
  const derivedPassed =
    asOptionalNumber(raw.passed_tests) ??
    (visibleTotal + hiddenTotal > 0
      ? visiblePassed + hiddenPassed
      : normalizedResults.filter((r) => r.passed).length);

  // If backend CodeRunResponse only returns aggregate counts, synthesize display rows
  // ONLY for visible/custom test cases. Hidden tests are never synthesized client-side
  // and are reported solely via `hidden_passed` / `hidden_total` counts.
  if (normalizedResults.length === 0 && submittedTestCases && submittedTestCases.length > 0) {
    const visibleCases = submittedTestCases.filter((tc) => !tc.is_hidden);
    normalizedResults = visibleCases.map((tc, idx) => {
      const passedCase = idx < visiblePassed;
      const expectedOut = tc.expected_output ?? '';
      const actualVal = passedCase
        ? expectedOut
        : asString(raw.error_summary ?? raw.compile_output, 'Output mismatch');
      return {
        test_index: idx + 1,
        input: tc.input,
        expected_output: expectedOut,
        actual_output: actualVal,
        expected: expectedOut,
        actual: actualVal,
        passed: compileOk && passedCase,
        is_hidden: false,
      };
    });
  }

  const allPassed =
    typeof raw.passed === 'boolean'
      ? raw.passed
      : compileOk && (derivedTotal > 0 ? derivedPassed === derivedTotal : true);

  const compileOutput = asString(raw.compile_output);
  const errorSummary = asOptionalString(raw.error_summary ?? raw.error) ?? null;
  const stdout = asString(raw.stdout, compileOk ? compileOutput : '');
  const stderr = asString(raw.stderr, !compileOk ? compileOutput || errorSummary || '' : '');

  return {
    id: asOptionalString(raw.id),
    session_id: asOptionalString(raw.session_id),
    turn_id: raw.turn_id === null ? null : asOptionalString(raw.turn_id),
    problem_id: asOptionalString(raw.problem_id),
    language: asOptionalString(raw.language),
    is_submission: typeof raw.is_submission === 'boolean' ? raw.is_submission : undefined,
    compile_ok: compileOk,
    compile_output: compileOutput,
    visible_passed: visiblePassed,
    visible_total: visibleTotal,
    hidden_passed: hiddenPassed,
    hidden_total: hiddenTotal,
    stdout,
    stderr,
    exit_code: asNumber(raw.exit_code, allPassed ? 0 : 1),
    passed: allPassed,
    total_tests: derivedTotal,
    passed_tests: derivedPassed,
    test_results: normalizedResults,
    results: normalizedResults,
    execution_time_ms: asOptionalNumber(raw.execution_time_ms ?? raw.runtime_ms),
    runtime_ms: asNumber(raw.runtime_ms ?? raw.execution_time_ms, 0),
    memory_usage_bytes: asOptionalNumber(raw.memory_usage_bytes),
    memory_kb: asNumber(raw.memory_kb, 0),
    compile_error: !compileOk ? compileOutput : asOptionalString(raw.compile_error),
    error: errorSummary,
    error_summary: errorSummary,
    sandbox_backend: asOptionalString(raw.sandbox_backend),
    created_at: asOptionalString(raw.created_at),
  };
}

function buildCreateInterviewRequest(payload: CreateInterviewPayload): CreateInterviewRequest {
  const rawMode = payload.interview_mode ?? payload.mode ?? 'full_mock';
  const rawPersona = payload.persona ?? payload.tone ?? 'neutral';
  const rawDuration = payload.duration_minutes ?? 30;
  const inputMode: InterviewInputMode = payload.input_mode ?? 'text';
  const voiceDefault = inputMode === 'voice' || inputMode === 'mixed';
  const consentInput = payload.consent;
  const micConsent =
    consentInput?.mic_consent ?? payload.mic_consent ?? voiceDefault;
  const recordingConsent =
    consentInput?.recording_consent ?? payload.recording_consent ?? false;
  const audioRetentionPolicy = toAudioRetentionPolicy(
    consentInput?.audio_retention_policy ?? payload.audio_retention_policy
  );
  const transcriptRetentionPolicy = toTranscriptRetentionPolicy(
    consentInput?.transcript_retention_policy ?? payload.transcript_retention_policy
  );

  const request: CreateInterviewRequest = {
    job_id: payload.job_id ?? null,
    resume_version_id: payload.resume_version_id ?? payload.resume_id ?? null,
    application_id: payload.application_id ?? null,
    interview_mode: toBackendMode(rawMode),
    duration_minutes: toDuration(rawDuration),
    difficulty: toBackendDifficulty(payload.difficulty),
    input_mode: inputMode,
    programming_language: payload.programming_language ?? 'python',
    persona: toBackendPersona(rawPersona),
    language: payload.language ?? 'en',
    voice_enabled: payload.voice_enabled ?? voiceDefault,
    accessibility_options: payload.accessibility_options ?? payload.accessibility ?? {},
    mic_consent: micConsent,
    recording_consent: recordingConsent,
    audio_retention_policy: audioRetentionPolicy,
    transcript_retention_policy: transcriptRetentionPolicy,
  };

  if (payload.role_title) {
    request.role_title = payload.role_title;
  }
  if (payload.company_name) {
    request.company_name = payload.company_name;
  }

  return request;
}

function buildSubmitAnswerRequest(
  payload: SubmitAnswerPayload,
  fallbackQuestionId = 'q_current'
): SubmitAnswerRequest {
  return {
    question_id: payload.question_id ?? fallbackQuestionId,
    transcript_or_text: (payload.transcript_or_text ?? payload.response_text ?? '').trim(),
    transcription_confidence:
      payload.transcription_confidence ?? payload.confidence ?? 1.0,
    flagged_transcription: payload.flagged_transcription ?? false,
    candidate_code: payload.candidate_code ?? null,
    candidate_diagram: payload.candidate_diagram ?? null,
    is_clarification: payload.is_clarification ?? false,
    request_hint: payload.request_hint ?? false,
  };
}

export function buildCodeRunRequest(
  payload: CodeRunPayload,
  isSubmission: boolean
): CodeRunRequest {
  let customTests: Array<Record<string, unknown>> | null = null;
  if (payload.custom_tests) {
    const visibleCustom = payload.custom_tests
      .filter((tc) => !asBoolean(tc.is_hidden, false) && !asBoolean(tc.hidden, false))
      .map((tc) => ({
        ...tc,
        is_hidden: false,
      }));
    customTests = visibleCustom.length > 0 ? visibleCustom : null;
  } else if (payload.custom_input) {
    customTests = [{ input: payload.custom_input, expected_output: '', is_hidden: false }];
  } else if (payload.test_cases) {
    const visibleTests = payload.test_cases
      .filter((tc) => !tc.is_hidden)
      .map((tc) => ({
        input: tc.input,
        expected_output: tc.expected_output ?? '',
        is_hidden: false,
      }));
    customTests = visibleTests.length > 0 ? visibleTests : null;
  }

  return {
    problem_id: payload.problem_id ?? payload.question_id ?? DEFAULT_DSA_PROBLEM.id ?? 'dsa_twosum2',
    language: payload.language,
    source_code: payload.source_code ?? payload.code ?? '',
    is_submission: isSubmission,
    custom_tests: customTests,
    stated_time_complexity: payload.stated_time_complexity ?? null,
    stated_space_complexity: payload.stated_space_complexity ?? null,
    approach_explanation: payload.approach_explanation ?? null,
  };
}

// ── Core FastAPI Endpoint Calls ──────────────────────────────────────────────

/**
 * Creates a new interview session via `POST /api/v1/interviews`.
 */
export async function createInterview(
  payload: CreateInterviewPayload
): Promise<InterviewSession> {
  const body = buildCreateInterviewRequest(payload);
  const response = await fetch(INTERVIEW_BASE, {
    method: 'POST',
    headers: {
      ...authHeaders(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to create interview session');
  }
  const raw = (await response.json()) as unknown;
  const session = normalizeInterviewSession(raw);
  if (payload.role_title && session.role_title === 'Software Engineer') {
    session.role_title = payload.role_title;
  }
  if (payload.company_name && session.company_name === 'Tech Corp') {
    session.company_name = payload.company_name;
  }
  return session;
}

/**
 * Fetches raw history items from `GET /api/v1/interviews/history` (with `/interviews` fallback on 404).
 */
export async function fetchInterviewHistoryRaw(): Promise<BackendInterviewHistoryItem[]> {
  let response = await fetch(`${INTERVIEW_BASE}/history`, {
    method: 'GET',
    headers: authHeaders(),
  });
  if (!response.ok && response.status === 404) {
    response = await fetch(INTERVIEW_BASE, {
      method: 'GET',
      headers: authHeaders(),
    });
  }
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to fetch interview history');
  }
  const data = (await response.json()) as unknown;
  if (Array.isArray(data)) {
    return asRecordArray(data) as unknown as BackendInterviewHistoryItem[];
  }
  if (isRecord(data)) {
    const list = data.interviews ?? data.sessions ?? data.items ?? data.history;
    if (Array.isArray(list)) {
      return asRecordArray(list) as unknown as BackendInterviewHistoryItem[];
    }
  }
  return [];
}

/**
 * Fetches the user's interview history normalized to `InterviewHistoryItem[]`.
 */
export async function fetchInterviewHistory(): Promise<InterviewHistoryItem[]> {
  const items = await fetchInterviewHistoryRaw();
  return items.map((item) => {
    const sessionId = asString(item.session_id ?? item.id);
    const mode = toBackendMode(item.interview_mode ?? item.mode);
    const tone = toBackendPersona(item.persona ?? item.tone);
    return {
      session_id: sessionId,
      id: sessionId,
      job_id: item.job_id ?? null,
      job_title: asString(item.job_title ?? item.role_title, 'Mock Interview'),
      company_name: asString(item.company_name, 'Practice Session'),
      mode,
      interview_mode: mode,
      state: asString(item.state, 'created'),
      tone,
      persona: tone,
      difficulty: asOptionalString(item.difficulty),
      input_mode: asOptionalString(item.input_mode),
      programming_language: asOptionalString(item.programming_language),
      score: asOptionalNumber(item.score ?? item.overall_score) ?? null,
      overall_score: asOptionalNumber(item.overall_score ?? item.score) ?? null,
      readiness_band: item.readiness_band
        ? (item.readiness_band as ReadinessBand)
        : null,
      created_at: parseTimestampIso(item.created_at),
      completed_at: item.completed_at ?? item.ended_at ?? null,
      ended_at: item.ended_at ?? item.completed_at ?? null,
      duration_minutes: asOptionalNumber(item.duration_minutes),
    };
  });
}

/**
 * Fetches raw status payload from `GET /api/v1/interviews/{id}/status`
 * (falling back to `GET /api/v1/interviews/{id}` only on 404).
 */
export async function fetchInterviewStatusRaw(
  sessionId: string
): Promise<Record<string, unknown>> {
  const encodedId = encodeURIComponent(sessionId);
  let response = await fetch(`${INTERVIEW_BASE}/${encodedId}/status`, {
    method: 'GET',
    headers: authHeaders(),
  });
  if (!response.ok && response.status === 404) {
    response = await fetch(`${INTERVIEW_BASE}/${encodedId}`, {
      method: 'GET',
      headers: authHeaders(),
    });
  }
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to fetch interview status');
  }
  const data = (await response.json()) as unknown;
  return isRecord(data) ? data : {};
}

/**
 * Fetches current state and active question/turn for a specific interview session.
 */
export async function fetchInterviewStatus(sessionId: string): Promise<InterviewSession> {
  const raw = await fetchInterviewStatusRaw(sessionId);
  return normalizeInterviewSession(raw);
}

/**
 * Fetches live session state for the workspace page.
 */
export async function fetchInterviewSession(id: string): Promise<InterviewSession> {
  return fetchInterviewStatus(id);
}

/**
 * Starts or activates an interview session (`POST /api/v1/interviews/{id}/start`).
 */
export async function startInterview(sessionId: string): Promise<InterviewSession> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/start`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to start interview');
  }
  const raw = (await response.json()) as unknown;
  return normalizeInterviewSession(raw);
}

/**
 * Skips the 2-minute prep window by starting the interview immediately.
 */
export async function skipPreparation(id: string): Promise<InterviewSession> {
  return startInterview(id);
}

/**
 * Pauses an ongoing interview session (`POST /api/v1/interviews/{id}/pause`).
 */
export async function pauseInterview(sessionId: string): Promise<InterviewSession> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/pause`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to pause interview');
  }
  const raw = (await response.json()) as unknown;
  return normalizeInterviewSession(raw);
}

/**
 * Resumes a paused interview session (`POST /api/v1/interviews/{id}/resume`).
 */
export async function resumeInterview(sessionId: string): Promise<InterviewSession> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/resume`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to resume interview');
  }
  const raw = (await response.json()) as unknown;
  return normalizeInterviewSession(raw);
}

/**
 * Ends an interview session and triggers evaluation (`POST /api/v1/interviews/{id}/end`).
 */
export async function endInterview(sessionId: string): Promise<InterviewSession> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/end`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to end interview');
  }
  const raw = (await response.json()) as unknown;
  return normalizeInterviewSession(raw);
}

/**
 * Alias for ending an interview early from the live workspace.
 */
export async function endInterviewEarly(id: string): Promise<InterviewSession> {
  return endInterview(id);
}

/**
 * Submits candidate response to `/api/v1/interviews/{id}/answers`.
 */
export async function submitAnswer(
  sessionId: string,
  payload: SubmitAnswerPayload
): Promise<InterviewTurn | InterviewSession> {
  const body = buildSubmitAnswerRequest(payload);
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/answers`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to submit answer');
  }
  const raw = (await response.json()) as unknown;
  if (isRecord(raw) && ('session' in raw || 'plan' in raw || 'turns' in raw || 'state' in raw)) {
    return normalizeInterviewSession(raw);
  }
  return (
    normalizeInterviewTurn(raw) ?? {
      turn_id: asString(isRecord(raw) ? raw.turn_id ?? raw.id : '', `turn_${Date.now()}`),
      turn_index: 0,
      section: 'role_technical',
      question_id: body.question_id,
      action: 'ask_question',
      interviewer_prompt: '',
      candidate_response: body.transcript_or_text,
      started_at: Date.now() / 1000,
    }
  );
}

/**
 * Submits a candidate turn answer and returns the full updated `InterviewSession`.
 */
export async function submitTurnAnswer(
  id: string,
  answer: string,
  currentSectionIndex: number,
  currentQuestionIndex: number,
  session: InterviewSession
): Promise<InterviewSession> {
  const currentSec = session.plan?.sections[currentSectionIndex];
  const currentQ = currentSec?.questions[currentQuestionIndex];
  const questionId =
    session.current_turn?.question_id || currentQ?.id || 'q_current';

  const body = buildSubmitAnswerRequest(
    {
      question_id: questionId,
      transcript_or_text: answer,
      transcription_confidence: 1.0,
      flagged_transcription: false,
      is_clarification: false,
      request_hint: false,
    },
    questionId
  );

  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(id)}/answers`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
    }
  );
  if (!response.ok) {
    // If coding solution was already submitted and advanced via `/submissions`,
    // refreshing authoritative status avoids failing on the stale coding question_id.
    if (
      response.status === 409 &&
      answer.startsWith('[Coding Solution Submitted')
    ) {
      return fetchInterviewStatus(id);
    }
    throw await handleApiError(response, 'Failed to submit interview answer');
  }

  const raw = (await response.json()) as unknown;
  if (isRecord(raw) && ('session' in raw || 'plan' in raw || 'turns' in raw)) {
    return normalizeInterviewSession(raw);
  }

  // Refresh authoritative session state when `/answers` returns a turn/action object.
  return fetchInterviewStatus(id);
}

/**
 * Requests clarification from the interviewer (`POST /api/v1/interviews/{id}/clarify`).
 */
export async function requestClarification(
  sessionId: string,
  clarificationPrompt: string,
  questionId = 'q_current'
): Promise<string> {
  const url = `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/clarify`;
  const primaryBody: SubmitAnswerRequest = {
    question_id: questionId,
    transcript_or_text: clarificationPrompt,
    transcription_confidence: 1.0,
    flagged_transcription: false,
    is_clarification: true,
    request_hint: false,
  };

  let response = await fetch(url, {
    method: 'POST',
    headers: {
      ...authHeaders(),
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(primaryBody),
  });

  if (response.status === 422) {
    response = await fetch(url, {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ question: clarificationPrompt, question_id: questionId }),
    });
  }

  if (!response.ok) {
    throw await handleApiError(response, 'Failed to request clarification');
  }

  const data = (await response.json()) as unknown;
  if (!isRecord(data)) return '';
  return asString(
    data.clarification ??
      data.response ??
      data.content ??
      data.answer ??
      data.interviewer_prompt ??
      data.displayed_text ??
      data.spoken_text
  );
}

/**
 * Requests the next monotonic progressive hint (`POST /api/v1/interviews/{id}/hint`).
 */
export async function requestQuestionHint(
  sessionId: string
): Promise<HintResponse> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/hint`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to request question hint');
  }
  const raw = (await response.json()) as unknown;
  const rec = isRecord(raw) ? raw : {};
  const hint = asString(rec.hint ?? rec.hint_text);
  const hintText = asString(rec.hint_text ?? rec.hint, hint);
  const turn = rec.turn ? normalizeInterviewTurn(rec.turn) : null;
  const rawHintsGiven = asStringArray(rec.hints_given);
  const hintsGiven =
    rawHintsGiven.length > 0
      ? rawHintsGiven
      : turn?.hints_given && turn.hints_given.length > 0
        ? turn.hints_given
        : hintText
          ? [hintText]
          : [];
  return {
    hint,
    hint_text: hintText,
    hint_level: asNumber(rec.hint_level, hintsGiven.length || 1),
    hints_given: hintsGiven,
    turn,
    session: isRecord(rec.session) ? normalizeInterviewSession(rec.session) : undefined,
  };
}

/**
 * Runs code in the sandbox without permanent submission (`POST /api/v1/interviews/{id}/code-runs`).
 */
export async function runCode(
  sessionId: string,
  payload: CodeRunPayload
): Promise<CodeRunResult> {
  const body = buildCodeRunRequest(payload, false);
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/code-runs`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to run code');
  }
  const raw = (await response.json()) as unknown;
  return normalizeCodeRunResult(raw, payload.test_cases);
}

/**
 * Submits final code solution for evaluation (`POST /api/v1/interviews/{id}/submissions`).
 */
export async function submitCode(
  sessionId: string,
  payload: CodeRunPayload
): Promise<CodeRunResult> {
  const body = buildCodeRunRequest(payload, true);
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/submissions`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to submit code');
  }
  const raw = (await response.json()) as unknown;
  return normalizeCodeRunResult(raw, payload.test_cases);
}

/**
 * Executes code from the coding workspace, routing to `/code-runs` or `/submissions`.
 */
export async function runCodeExecution(
  id: string,
  payload: {
    code: string;
    language: string;
    custom_input?: string;
    test_cases: DSATestCase[];
    is_submission?: boolean;
    problem_id?: string;
    question_id?: string;
    stated_time_complexity?: string;
    stated_space_complexity?: string;
    approach_explanation?: string;
  }
): Promise<CodeExecutionResult> {
  const codePayload: CodeRunPayload = {
    problem_id: payload.problem_id ?? payload.question_id ?? DEFAULT_DSA_PROBLEM.id,
    language: payload.language,
    source_code: payload.code,
    custom_input: payload.custom_input,
    test_cases: payload.test_cases,
    is_submission: Boolean(payload.is_submission),
    stated_time_complexity: payload.stated_time_complexity ?? null,
    stated_space_complexity: payload.stated_space_complexity ?? null,
    approach_explanation: payload.approach_explanation ?? null,
  };
  if (payload.is_submission) {
    return submitCode(id, codePayload);
  }
  return runCode(id, codePayload);
}

/**
 * Fetches raw backend report from `GET /api/v1/interviews/{id}/report`.
 */
export async function fetchInterviewReportRaw(
  sessionId: string
): Promise<BackendInterviewReportResponse> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/report`,
    {
      method: 'GET',
      headers: authHeaders(),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to fetch interview report');
  }
  return (await response.json()) as BackendInterviewReportResponse;
}

/**
 * Fetches the post-interview evaluation report normalized to `InterviewReport`.
 */
export async function fetchInterviewReport(
  sessionId: string
): Promise<InterviewReport> {
  const raw = await fetchInterviewReportRaw(sessionId);
  const overallScore = asNumber(raw.overall_score, 0);
  const rawBand = asString(
    raw.readiness_band ?? raw.overall_readiness_band,
    'Developing'
  );

  const rubricScores: RubricScoreItem[] = Object.entries(raw.section_scores ?? {}).map(
    ([category, val]) => {
      if (typeof val === 'number') {
        return {
          category,
          score: val,
          max_score: 4,
          feedback: '',
        };
      }
      const valRec = isRecord(val) ? val : {};
      return {
        category,
        score: asNumber(valRec.score, 0),
        max_score: asNumber(valRec.max_score, 4),
        feedback: asString(valRec.feedback ?? valRec.readiness_band),
      };
    }
  );

  const keyStrengths = (raw.strongest_evidence ?? []).map((item) =>
    typeof item === 'string'
      ? item
      : isRecord(item)
        ? asString(item.quote ?? item.why_strong)
        : ''
  ).filter(Boolean);

  const areasForImprovement = (raw.biggest_gaps ?? []).map((item) =>
    typeof item === 'string'
      ? item
      : isRecord(item)
        ? asString(item.observed_gap ?? item.constructive_advice)
        : ''
  ).filter(Boolean);

  const evaluation: InterviewEvaluation = {
    overall_score: overallScore,
    readiness_band: rawBand as ReadinessBand,
    summary: asString(
      raw.executive_summary ?? raw.summary_headline ?? raw.limitations_and_disclaimer
    ),
    rubric_scores: rubricScores,
    key_strengths: keyStrengths,
    areas_for_improvement: areasForImprovement,
    suggested_actions: asStringArray(raw.limitations),
    evaluated_at: asOptionalString(raw.generated_at ?? raw.created_at),
  };

  const actionItems = (raw.seven_day_plan ?? raw.practice_plan_7day ?? []).map(
    (day) => asString(day.theme ?? day.focus_area ?? day.objective)
  ).filter(Boolean);

  const companyLeetCode = normalizeCompanyLeetCodeQuestions(
    raw.company_leetcode_questions
  );

  return {
    session_id: asString(raw.session_id, sessionId),
    id: asOptionalString(raw.id),
    role_title: asString(raw.role_title, 'Software Engineer'),
    company_name: asString(raw.company_name, 'Tech Corp'),
    mode: toBackendMode(raw.mode),
    completed_at: parseTimestampIso(raw.generated_at ?? raw.created_at),
    duration_minutes: 30,
    overall_score: overallScore,
    readiness_band: rawBand as ReadinessBand,
    evaluation,
    transcript: [],
    action_items: actionItems,
    company_leetcode_questions: companyLeetCode.length > 0 ? companyLeetCode : undefined,
    companyLeetCodeQuestions: companyLeetCode.length > 0 ? companyLeetCode : undefined,
  };
}

/**
 * Replays or re-submits a specific turn (`POST /api/v1/interviews/{id}/turns/{turnId}/replay`).
 */
export async function replayTurn(
  sessionId: string,
  turnId: string,
  payload?: ReplayTurnPayload
): Promise<Record<string, unknown>> {
  const hasTranscript = typeof payload?.transcript_or_text === 'string' && payload.transcript_or_text.trim().length > 0;
  const body: ReplayTurnRequest | ReplayTurnPayload = hasTranscript
    ? {
        turn_id: payload?.turn_id ?? turnId,
        transcript_or_text: payload?.transcript_or_text?.trim() ?? '',
        candidate_code: payload?.candidate_code ?? null,
      }
    : (payload ?? {});

  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(turnId)}/replay`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(body),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to replay turn');
  }
  const data = (await response.json()) as unknown;
  return isRecord(data) ? data : {};
}

/**
 * Deletes an interview session or scoped artifacts (`DELETE /api/v1/interviews/{id}?scope=...`).
 */
export async function deleteInterview(
  sessionId: string,
  scope?: DeleteInterviewScope
): Promise<{ success: boolean; scope?: DeleteInterviewScope }> {
  const query = scope ? `?scope=${encodeURIComponent(scope)}` : '';
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}${query}`,
    {
      method: 'DELETE',
      headers: authHeaders(),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to delete interview');
  }
  const data = (await response.json().catch(() => ({ success: true }))) as unknown;
  if (isRecord(data) && typeof data.success === 'boolean') {
    return {
      success: data.success,
      scope:
        data.scope === 'audio' || data.scope === 'transcripts' || data.scope === 'all'
          ? data.scope
          : scope,
    };
  }
  return { success: true, scope };
}

// ── Phase 4–7 Endpoints: Speech, Consent, Audio, Sources, Analytics & Calibration ──

export function normalizeSourceEvidenceItem(raw: unknown, idx = 0): SourceEvidenceItem | null {
  if (!isRecord(raw)) return null;
  const confidenceScore = asNumber(raw.confidence_score, 0.5);
  const rawDateKind = asString(raw.date_kind, 'unknown');
  const dateKind =
    rawDateKind === 'publication' ||
    rawDateKind === 'claimed_interview' ||
    rawDateKind === 'search_engine' ||
    rawDateKind === 'unknown'
      ? rawDateKind
      : 'unknown';

  return {
    id: asOptionalString(raw.id),
    session_id: asOptionalString(raw.session_id),
    source_id: asString(raw.source_id ?? raw.id, `src_${idx + 1}`),
    provider: asString(raw.provider, 'web'),
    source_type: asString(raw.source_type, 'article'),
    url: asOptionalString(raw.url) ?? null,
    title: asOptionalString(raw.title) ?? null,
    author_or_community: asOptionalString(raw.author_or_community) ?? null,
    published_at: asOptionalString(raw.published_at) ?? null,
    claimed_interview_at: asOptionalString(raw.claimed_interview_at) ?? null,
    date_kind: dateKind,
    short_excerpt: asOptionalString(raw.short_excerpt) ?? null,
    confidence_score: confidenceScore,
    confidence_label: normalizeSourceConfidenceLabel(raw.confidence_label, confidenceScore),
    interview_stage: asOptionalString(raw.interview_stage) ?? null,
    company: asOptionalString(raw.company) ?? null,
    role: asOptionalString(raw.role) ?? null,
    location: asOptionalString(raw.location) ?? null,
    retrieved_at: asOptionalString(raw.retrieved_at),
    usage_permission: asOptionalString(raw.usage_permission),
    removal_status: asOptionalString(raw.removal_status),
  };
}

/**
 * Fetches an ephemeral speech session token & WebSocket URLs
 * (`POST /api/v1/interviews/{id}/speech-token`).
 */
export async function fetchSpeechToken(
  sessionId: string,
  mode?: InterviewInputMode | string
): Promise<SpeechTokenResponse> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/speech-token`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(mode ? { mode } : {}),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to fetch speech token');
  }
  const raw = (await response.json()) as unknown;
  const rec = isRecord(raw) ? raw : {};
  const token = asString(rec.token).trim();
  if (!token.startsWith('spt_') || token.length <= 4) {
    throw new InterviewApiError(
      'Server did not return a valid ephemeral spt_ speech token.',
      502
    );
  }
  const wsOrigin = BACKEND_URL.replace(/^http/i, 'ws').replace(/\/+$/, '');
  const defaultWsUrl = `${wsOrigin}/api/v1/interviews/${encodeURIComponent(sessionId)}/live`;
  const resolveBackendWsUrl = (rawUrl: string): string => {
    const trimmed = rawUrl.trim();
    if (!trimmed) return defaultWsUrl;
    if (trimmed.startsWith('/api/')) {
      return `${wsOrigin}${trimmed}`;
    }
    return trimmed;
  };
  const wsUrl = resolveBackendWsUrl(asString(rec.ws_url, defaultWsUrl));
  const asrWsUrl = resolveBackendWsUrl(
    asString(rec.asr_ws_url, asString(rec.ws_url, defaultWsUrl))
  );
  return {
    token,
    ws_url: wsUrl,
    asr_ws_url: asrWsUrl,
    tts_supported: asBoolean(rec.tts_supported, false),
    expires_in_seconds: asNumber(rec.expires_in_seconds, 900),
    mode: asString(rec.mode, mode ?? 'voice'),
  };
}

/**
 * Updates microphone/recording consent and retention policies
 * (`PATCH /api/v1/interviews/{id}/consent`).
 */
export async function updateInterviewConsent(
  sessionId: string,
  consent: ConsentSettings
): Promise<ConsentResponse> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/consent`,
    {
      method: 'PATCH',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(consent),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to update interview consent');
  }
  const raw = (await response.json()) as unknown;
  const rec = isRecord(raw) ? raw : {};
  return {
    id: asOptionalString(rec.id),
    session_id: asString(rec.session_id, sessionId),
    mic_consent: asBoolean(rec.mic_consent, consent.mic_consent),
    recording_consent: asBoolean(rec.recording_consent, consent.recording_consent),
    audio_retention_policy: toAudioRetentionPolicy(
      rec.audio_retention_policy ?? consent.audio_retention_policy
    ),
    transcript_retention_policy: toTranscriptRetentionPolicy(
      rec.transcript_retention_policy ?? consent.transcript_retention_policy
    ),
    consented_at: asOptionalString(rec.consented_at),
    revoked_at: rec.revoked_at === null ? null : asOptionalString(rec.revoked_at) ?? null,
  };
}

/**
 * Uploads recorded turn audio for encrypted retention (`POST /api/v1/interviews/{id}/audio`).
 */
export async function uploadEncryptedAudio(
  sessionId: string,
  turnId: string,
  blob: Blob,
  durationMs: number
): Promise<AudioUploadResponse> {
  const formData = new FormData();
  const ext = blob.type.includes('wav')
    ? 'wav'
    : blob.type.includes('mp4')
      ? 'm4a'
      : 'webm';
  formData.append('file', blob, `turn_${turnId}.${ext}`);
  formData.append('turn_id', turnId);
  formData.append('duration_ms', String(Math.max(0, Math.round(durationMs))));
  formData.append('mime_type', blob.type || 'audio/webm');

  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/audio`,
    {
      method: 'POST',
      headers: authHeaders(),
      body: formData,
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to upload encrypted audio');
  }
  const raw = (await response.json()) as unknown;
  const rec = isRecord(raw) ? raw : {};
  return {
    asset_id: asString(rec.asset_id ?? rec.id),
    session_id: asString(rec.session_id, sessionId),
    turn_id: asString(rec.turn_id, turnId),
    duration_ms: asNumber(rec.duration_ms, Math.round(durationMs)),
    mime_type: asString(rec.mime_type, blob.type || 'audio/webm'),
    encrypted: asBoolean(rec.encrypted, true),
    retention_policy: rec.retention_policy
      ? toAudioRetentionPolicy(rec.retention_policy)
      : undefined,
    created_at: asOptionalString(rec.created_at),
  };
}

/**
 * Fetches research source evidence items for a session (`GET /api/v1/interviews/{id}/sources`).
 */
export async function fetchInterviewSources(
  sessionId: string
): Promise<SourceEvidenceItem[]> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/sources`,
    {
      method: 'GET',
      headers: authHeaders(),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to fetch interview sources');
  }
  const raw = (await response.json()) as unknown;
  const list = Array.isArray(raw)
    ? raw
    : isRecord(raw) && Array.isArray(raw.sources)
      ? raw.sources
      : isRecord(raw) && Array.isArray(raw.items)
        ? raw.items
        : [];
  return list
    .map((item, idx) => normalizeSourceEvidenceItem(item, idx))
    .filter((item): item is SourceEvidenceItem => item !== null);
}

/**
 * Removes/takedowns a research source item from a session
 * (`POST /api/v1/interviews/{id}/sources/{sourceId}/remove`).
 */
export async function removeInterviewSource(
  sessionId: string,
  sourceId: string
): Promise<{ success: boolean; source_id: string }> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/sources/${encodeURIComponent(sourceId)}/remove`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to remove interview source');
  }
  const raw = (await response.json().catch(() => ({ success: true }))) as unknown;
  const rec = isRecord(raw) ? raw : {};
  return {
    success: asBoolean(rec.success, true),
    source_id: asString(rec.source_id, sourceId),
  };
}

function normalizeDimensionAnalyticsList(raw: unknown): DimensionAnalyticsItem[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .map((item): DimensionAnalyticsItem | null => {
      if (typeof item === 'string') {
        return {
          dimension: item,
          dimension_name: item
            .replace(/_/g, ' ')
            .replace(/\b\w/g, (c) => c.toUpperCase()),
          attempts_count: 0,
          sessions_count: 0,
          first_score: 0,
          latest_score: 0,
          average_score: 0,
          trajectory_delta: 0,
          trend: 'stable',
        };
      }
      if (!isRecord(item)) return null;
      const dim = asString(item.dimension);
      const dimName = asString(
        item.dimension_name,
        dim.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
      );
      const rawTrend = asString(item.trend, 'stable');
      const trend =
        rawTrend === 'improving' || rawTrend === 'declining' || rawTrend === 'stable'
          ? rawTrend
          : 'stable';
      return {
        dimension: dim,
        dimension_name: dimName,
        attempts_count: asNumber(item.attempts_count, 0),
        sessions_count: asNumber(item.sessions_count, 0),
        first_score: asNumber(item.first_score, 0),
        latest_score: asNumber(item.latest_score, 0),
        average_score: asNumber(item.average_score, 0),
        trajectory_delta: asNumber(item.trajectory_delta, 0),
        trend,
      };
    })
    .filter((item): item is DimensionAnalyticsItem => item !== null);
}

function normalizeCohortBenchmark(raw: unknown): CohortBenchmark | null {
  if (!isRecord(raw)) return null;
  const cohorts: Record<string, CohortBenchmarkEntry> = {};
  if (isRecord(raw.cohorts)) {
    for (const [key, val] of Object.entries(raw.cohorts)) {
      if (!isRecord(val)) continue;
      const threshold = asNumber(val.sample_size_threshold, 20);
      const rawSampleSize = asOptionalNumber(val.sample_size ?? val.count);
      const sufficient =
        typeof val.sample_size_sufficient === 'boolean'
          ? val.sample_size_sufficient
          : (rawSampleSize ?? 0) >= threshold;
      const sampleSize =
        !sufficient && (val.sample_size === null || val.sample_size === undefined)
          ? null
          : rawSampleSize ?? (sufficient ? 0 : null);
      const count =
        !sufficient && (val.count === null || val.count === undefined)
          ? null
          : asOptionalNumber(val.count ?? val.sample_size) ?? sampleSize;
      const dist: Record<string, number> = {};
      if (isRecord(val.readiness_band_distribution)) {
        for (const [bKey, bVal] of Object.entries(val.readiness_band_distribution)) {
          if (typeof bVal === 'number' && Number.isFinite(bVal)) {
            dist[bKey] = bVal;
          }
        }
      }
      cohorts[key] = {
        cohort: asString(val.cohort, key),
        sample_size: sampleSize,
        count,
        sample_size_bucket: asOptionalString(val.sample_size_bucket),
        sample_size_threshold: threshold,
        sample_size_sufficient: sufficient,
        comparative_claims_allowed:
          typeof val.comparative_claims_allowed === 'boolean'
            ? val.comparative_claims_allowed
            : sufficient,
        disclaimer:
          val.disclaimer === null ? null : asOptionalString(val.disclaimer) ?? null,
        readiness_band_distribution: sufficient ? dist : {},
        mean_overall_score:
          sufficient && val.mean_overall_score !== null
            ? asOptionalNumber(val.mean_overall_score) ?? null
            : null,
        median_overall_score:
          sufficient && val.median_overall_score !== null
            ? asOptionalNumber(val.median_overall_score) ?? null
            : null,
        p25_score:
          sufficient && val.p25_score !== null
            ? asOptionalNumber(val.p25_score) ?? null
            : null,
        p75_score:
          sufficient && val.p75_score !== null
            ? asOptionalNumber(val.p75_score) ?? null
            : null,
        comparative_summary:
          sufficient && val.comparative_summary !== null
            ? asOptionalString(val.comparative_summary) ?? null
            : null,
      };
    }
  }

  const threshold = asNumber(raw.sample_size_threshold, 20);
  const rawTotalConsented = asOptionalNumber(raw.total_consented_sessions);
  const sufficient =
    typeof raw.sample_size_sufficient === 'boolean'
      ? raw.sample_size_sufficient
      : (rawTotalConsented ?? 0) >= threshold;
  const totalConsented =
    !sufficient && (raw.total_consented_sessions === null || raw.total_consented_sessions === undefined)
      ? null
      : rawTotalConsented ?? (sufficient ? 0 : null);

  const topDist: Record<string, number> | undefined = isRecord(raw.readiness_band_distribution)
    ? Object.fromEntries(
        Object.entries(raw.readiness_band_distribution).filter(
          (entry): entry is [string, number] =>
            typeof entry[1] === 'number' && Number.isFinite(entry[1])
        )
      )
    : undefined;

  return {
    cohort_by: asString(raw.cohort_by, 'interview_mode'),
    total_consented_sessions: totalConsented,
    sample_size_bucket: asOptionalString(raw.sample_size_bucket),
    excluded_opt_out_users_count: asNumber(raw.excluded_opt_out_users_count, 0),
    sample_size_threshold: threshold,
    sample_size_sufficient: sufficient,
    has_insufficient_sample:
      typeof raw.has_insufficient_sample === 'boolean'
        ? raw.has_insufficient_sample
        : !sufficient,
    comparative_claims_allowed:
      typeof raw.comparative_claims_allowed === 'boolean'
        ? raw.comparative_claims_allowed
        : sufficient,
    disclaimer:
      raw.disclaimer === null ? null : asOptionalString(raw.disclaimer) ?? null,
    mean_overall_score:
      sufficient && raw.mean_overall_score !== undefined && raw.mean_overall_score !== null
        ? asOptionalNumber(raw.mean_overall_score) ?? null
        : raw.mean_overall_score === null
          ? null
          : undefined,
    median_overall_score:
      sufficient && raw.median_overall_score !== undefined && raw.median_overall_score !== null
        ? asOptionalNumber(raw.median_overall_score) ?? null
        : raw.median_overall_score === null
          ? null
          : undefined,
    p25_score:
      sufficient && raw.p25_score !== undefined && raw.p25_score !== null
        ? asOptionalNumber(raw.p25_score) ?? null
        : raw.p25_score === null
          ? null
          : undefined,
    p75_score:
      sufficient && raw.p75_score !== undefined && raw.p75_score !== null
        ? asOptionalNumber(raw.p75_score) ?? null
        : raw.p75_score === null
          ? null
          : undefined,
    readiness_band_distribution: sufficient ? topDist : raw.readiness_band_distribution !== undefined ? {} : undefined,
    comparative_summary:
      sufficient && raw.comparative_summary !== undefined && raw.comparative_summary !== null
        ? asOptionalString(raw.comparative_summary) ?? null
        : raw.comparative_summary === null
          ? null
          : undefined,
    cohorts,
  };
}

function normalizeCalibrationBreakdownMap(
  raw: unknown
): Record<string, CalibrationBreakdownMetrics> {
  if (!isRecord(raw)) return {};
  const result: Record<string, CalibrationBreakdownMetrics> = {};
  for (const [key, val] of Object.entries(raw)) {
    if (!isRecord(val)) continue;
    result[key] = {
      review_count: asNumber(val.review_count ?? val.count, 0),
      mean_absolute_error: asNumber(val.mean_absolute_error ?? val.mae, 0),
      exact_within_0_5_rate: asNumber(
        val.exact_within_0_5_rate ?? val.within_half_point_rate,
        0
      ),
      pearson_correlation:
        val.pearson_correlation === null
          ? null
          : asOptionalNumber(val.pearson_correlation) ?? null,
      band_agreement_rate:
        val.band_agreement_rate === null
          ? null
          : asOptionalNumber(val.band_agreement_rate) ?? null,
      sample_size_sufficient:
        typeof val.sample_size_sufficient === 'boolean'
          ? val.sample_size_sufficient
          : undefined,
    };
  }
  return result;
}

/**
 * Fetches longitudinal candidate analytics across completed interview sessions
 * (`GET /api/v1/interviews/analytics`).
 */
export async function fetchCandidateAnalytics(): Promise<CandidateAnalyticsSummary> {
  const response = await fetch(`${INTERVIEW_BASE}/analytics`, {
    method: 'GET',
    headers: authHeaders(),
  });
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to fetch candidate analytics');
  }
  const raw = (await response.json()) as unknown;
  const rec = isRecord(raw) ? raw : {};

  const rawTrajectory = Array.isArray(rec.trajectory)
    ? rec.trajectory
    : Array.isArray(rec.session_timeline)
      ? rec.session_timeline
      : [];

  const trajectory: AnalyticsTrajectoryPoint[] = asRecordArray(rawTrajectory).map(
    (point) => {
      const jobTitle = asOptionalString(point.job_title ?? point.role_title);
      const interviewMode = asOptionalString(point.interview_mode ?? point.mode);
      return {
        session_id: asString(point.session_id),
        date: asString(point.date ?? point.created_at),
        score: asNumber(point.score ?? point.overall_score, 0),
        readiness_band: asOptionalString(point.readiness_band),
        role_title: jobTitle,
        job_title: jobTitle,
        company_name: asOptionalString(point.company_name),
        mode: interviewMode,
        interview_mode: interviewMode,
      };
    }
  );

  const rawReplaySummary = isRecord(rec.replay_summary) ? rec.replay_summary : {};
  const replaySummary: AnalyticsReplaySummary = {
    replayed_turns_count: asNumber(
      rawReplaySummary.replayed_turns_count ?? rec.replays_completed,
      0
    ),
    total_replay_attempts: asNumber(rawReplaySummary.total_replay_attempts, 0),
    improved_turns_count: asNumber(rawReplaySummary.improved_turns_count, 0),
    average_improvement_delta: asNumber(
      rawReplaySummary.average_improvement_delta ?? rec.avg_replay_delta,
      0
    ),
    replayed_turns: Array.isArray(rawReplaySummary.replayed_turns)
      ? asRecordArray(rawReplaySummary.replayed_turns).map((rt) => ({
          session_id: asString(rt.session_id),
          turn_id: asOptionalString(rt.turn_id) ?? null,
          question_id: asOptionalString(rt.question_id) ?? null,
          attempts_count: asNumber(rt.attempts_count, 0),
          original_score: asNumber(rt.original_score, 0),
          replay_score: asNumber(rt.replay_score, 0),
          delta: asNumber(rt.delta, 0),
        }))
      : undefined,
  };

  const priorityCompetencies: PriorityCompetencyItem[] = asRecordArray(
    rec.priority_competencies
  ).map((item) => ({
    dimension: asString(item.dimension),
    dimension_name: asString(
      item.dimension_name,
      asString(item.dimension)
        .replace(/_/g, ' ')
        .replace(/\b\w/g, (c) => c.toUpperCase())
    ),
    average_score:
      item.average_score === null ? null : asOptionalNumber(item.average_score) ?? null,
    latest_score:
      item.latest_score === null ? null : asOptionalNumber(item.latest_score) ?? null,
    trajectory_delta: asNumber(item.trajectory_delta, 0),
    priority: asString(item.priority, 'Medium'),
    recommended_focus: asString(item.recommended_focus),
  }));

  const sevenDayPriorityPlan: AnalyticsSevenDayPlanDay[] = asRecordArray(
    rec.seven_day_priority_plan
  ).map((dayItem, idx) => ({
    day: asNumber(dayItem.day, idx + 1),
    competency: asString(dayItem.competency),
    theme: asString(dayItem.theme, `Day ${idx + 1}`),
    objective: asString(dayItem.objective),
    drill: asString(dayItem.drill),
  }));

  const cohortBenchmark = normalizeCohortBenchmark(
    rec.cohort_benchmark ?? rec.aggregate_benchmark
  );

  const computedFallbackDelta =
    trajectory.length >= 2
      ? Number(
          (trajectory[trajectory.length - 1].score - trajectory[0].score).toFixed(4)
        )
      : 0;

  return {
    total_sessions: asNumber(rec.total_sessions ?? rec.completed_sessions_count, 0),
    average_score: asNumber(rec.average_score, 0),
    overall_trajectory_delta: asNumber(
      rec.overall_trajectory_delta,
      computedFallbackDelta
    ),
    strong_dimensions: normalizeDimensionAnalyticsList(rec.strong_dimensions),
    weak_dimensions: normalizeDimensionAnalyticsList(rec.weak_dimensions),
    dimension_trajectories: normalizeDimensionAnalyticsList(
      rec.dimension_trajectories
    ),
    priority_competencies: priorityCompetencies,
    seven_day_priority_plan: sevenDayPriorityPlan,
    replay_summary: replaySummary,
    cohort_benchmark: cohortBenchmark,
    trajectory,
    replays_completed: replaySummary.replayed_turns_count,
    avg_replay_delta: replaySummary.average_improvement_delta,
    cohort_sample_disclaimer: asString(
      rec.cohort_sample_disclaimer ?? cohortBenchmark?.disclaimer,
      'Cohort benchmarks are suppressed or generalized when sample size is small.'
    ),
    analytics_opt_out:
      typeof rec.analytics_opt_out === 'boolean' ? rec.analytics_opt_out : undefined,
  };
}

/**
 * Fetches AI-vs-human rubric calibration metrics (`GET /api/v1/interviews/calibration`).
 */
export async function fetchCalibrationDashboard(): Promise<CalibrationSummary> {
  const response = await fetch(`${INTERVIEW_BASE}/calibration`, {
    method: 'GET',
    headers: authHeaders(),
  });
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to fetch calibration dashboard');
  }
  const raw = (await response.json()) as unknown;
  const rec = isRecord(raw) ? raw : {};

  const dimensionAlignment: Record<string, CalibrationDimensionAlignment> = {};
  if (isRecord(rec.dimension_alignment)) {
    for (const [dim, val] of Object.entries(rec.dimension_alignment)) {
      if (isRecord(val)) {
        dimensionAlignment[dim] = {
          ai_avg: asNumber(val.ai_avg, 0),
          human_avg: asNumber(val.human_avg, 0),
          mae: asNumber(val.mae, 0),
          count: asNumber(val.count, 0),
        };
      }
    }
  }

  const recentReviews = Array.isArray(rec.recent_reviews)
    ? asRecordArray(rec.recent_reviews).map((item) => ({
        session_id: asString(item.session_id),
        turn_id: asString(item.turn_id),
        ai_score: asNumber(item.ai_score, 0),
        human_score: asNumber(item.human_score, 0),
        delta: asNumber(item.delta, 0),
        notes: asOptionalString(item.notes),
        reviewed_at: asString(item.reviewed_at),
      }))
    : undefined;

  const reviewCount = asNumber(rec.review_count ?? rec.total_reviews, 0);
  const sampleSizeThreshold = asNumber(rec.sample_size_threshold, 20);
  const exactWithinRate = asNumber(
    rec.exact_within_0_5_rate ?? rec.within_half_point_rate,
    0
  );

  const alerts: CalibrationDriftAlert[] = asRecordArray(rec.alerts).map((item) => {
    const rawSeverity = asString(item.severity, 'warning').toLowerCase();
    const severity: 'critical' | 'warning' | 'info' =
      rawSeverity === 'critical'
        ? 'critical'
        : rawSeverity === 'info'
          ? 'info'
          : 'warning';
    return {
      code: asString(item.code, 'calibration_alert'),
      severity,
      message: asString(item.message, 'Calibration alert triggered.'),
      question_type: asOptionalString(item.question_type),
      version_key: asOptionalString(item.version_key),
    };
  });

  return {
    review_count: reviewCount,
    total_reviews: asNumber(rec.total_reviews ?? rec.review_count, reviewCount),
    mean_absolute_error: asNumber(rec.mean_absolute_error, 0),
    exact_within_0_5_rate: exactWithinRate,
    within_half_point_rate: asNumber(
      rec.within_half_point_rate ?? rec.exact_within_0_5_rate,
      exactWithinRate
    ),
    pearson_correlation:
      rec.pearson_correlation === null
        ? null
        : asOptionalNumber(rec.pearson_correlation) ?? null,
    band_agreement_rate:
      rec.band_agreement_rate === null
        ? null
        : asOptionalNumber(rec.band_agreement_rate) ?? null,
    sample_size_sufficient:
      typeof rec.sample_size_sufficient === 'boolean'
        ? rec.sample_size_sufficient
        : reviewCount >= sampleSizeThreshold,
    sample_size_threshold: sampleSizeThreshold,
    mae_alert_threshold: asNumber(rec.mae_alert_threshold, 0.5),
    alerts,
    dimension_alignment: dimensionAlignment,
    by_question_type: normalizeCalibrationBreakdownMap(rec.by_question_type),
    by_rubric_version: normalizeCalibrationBreakdownMap(rec.by_rubric_version),
    by_prompt_version: normalizeCalibrationBreakdownMap(rec.by_prompt_version),
    by_evaluator_version: normalizeCalibrationBreakdownMap(rec.by_evaluator_version),
    by_version_pair: normalizeCalibrationBreakdownMap(rec.by_version_pair),
    recent_reviews: recentReviews,
    calibration_status: asOptionalString(rec.calibration_status),
    disclaimer:
      rec.disclaimer === null ? null : asOptionalString(rec.disclaimer) ?? null,
  };
}

/**
 * Submits human reviewer calibration scores for a turn
 * (`POST /api/v1/interviews/{id}/turns/{turnId}/human-review`).
 */
export async function submitHumanReview(
  sessionId: string,
  turnId: string,
  payload: HumanReviewPayload
): Promise<HumanReviewResponse> {
  const response = await fetch(
    `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(turnId)}/human-review`,
    {
      method: 'POST',
      headers: {
        ...authHeaders(),
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(payload),
    }
  );
  if (!response.ok) {
    throw await handleApiError(response, 'Failed to submit human review');
  }
  const raw = (await response.json()) as unknown;
  const rec = isRecord(raw) ? raw : {};
  const dimScores: Record<string, number> = {};
  if (isRecord(rec.human_dimension_scores)) {
    for (const [k, v] of Object.entries(rec.human_dimension_scores)) {
      if (typeof v === 'number' && Number.isFinite(v)) {
        dimScores[k] = v;
      }
    }
  }

  return {
    id: asOptionalString(rec.id),
    session_id: asString(rec.session_id, sessionId),
    turn_id: asString(rec.turn_id, turnId),
    human_dimension_scores:
      Object.keys(dimScores).length > 0 ? dimScores : payload.human_dimension_scores,
    human_weighted_score: asNumber(
      rec.human_weighted_score,
      payload.human_weighted_score
    ),
    ai_weighted_score: asOptionalNumber(rec.ai_weighted_score) ?? null,
    agreement_delta: asOptionalNumber(rec.agreement_delta) ?? null,
    notes: asOptionalString(rec.notes) ?? payload.notes,
    reviewed_at: asOptionalString(rec.reviewed_at),
  };
}

/**
 * Subscribes to real-time interview SSE events (`GET /api/v1/interviews/{id}/events`).
 * Returns a cleanup function to close the connection.
 */
export function subscribeInterviewEvents(
  sessionId: string,
  onEvent: (event: InterviewSSEEvent) => void,
  onError?: (error: Event | Error) => void
): () => void {
  if (typeof window === 'undefined') {
    return () => {};
  }

  const token = getAccessToken();
  const tokenQuery = token ? `?token=${encodeURIComponent(token)}` : '';
  const url = `${INTERVIEW_BASE}/${encodeURIComponent(sessionId)}/events${tokenQuery}`;

  const eventSource = new EventSource(url);

  eventSource.onmessage = (e: MessageEvent<string>) => {
    try {
      const parsed = JSON.parse(e.data) as InterviewSSEEvent;
      onEvent(parsed);
    } catch (err) {
      if (onError) {
        onError(err instanceof Error ? err : new Error(String(err)));
      }
    }
  };

  const knownEventTypes = [
    'state_change',
    'interviewer_speaking',
    'candidate_speaking',
    'turn_completed',
    'hint_revealed',
    'timer_tick',
    'model_degraded',
    'model_degraded_status',
    'session_paused',
    'session_resumed',
    'low_confidence_detected',
    'timer_expired',
    'prep_completed',
    'state_ready',
    'prep.progress',
    'prep.ready',
    'turn.updated',
    'eval.completed',
    'error',
  ];

  knownEventTypes.forEach((eventType) => {
    eventSource.addEventListener(eventType, (e: Event) => {
      const messageEvent = e as MessageEvent<string>;
      try {
        const parsed = JSON.parse(messageEvent.data) as Record<string, unknown>;
        onEvent({
          event_type: eventType,
          data: parsed,
        });
      } catch (err) {
        if (onError) {
          onError(err instanceof Error ? err : new Error(String(err)));
        }
      }
    });
  });

  eventSource.onerror = (e: Event) => {
    if (onError) {
      onError(e);
    }
  };

  return () => {
    eventSource.close();
  };
}

// ── UI Constants & Fallback Helpers ──────────────────────────────────────────

export const DEFAULT_DSA_PROBLEM: DSAProblem = {
  id: 'dsa_twosum2',
  title: 'Two Sum II - Input Array Is Sorted',
  difficulty: 'Medium',
  description:
    'Given a 1-indexed array of integers numbers that is already sorted in non-decreasing order, find two numbers such that they add up to a specific target number.\n\nReturn the indices of the two numbers, index1 and index2, as an integer array [index1, index2] of length 2.\n\nYou may not use the same element twice. Your solution must use only constant extra space.',
  examples: [
    {
      input: 'numbers = [2, 7, 11, 15], target = 9',
      output: '[1, 2]',
      explanation:
        'The sum of 2 and 7 is 9. Therefore, index1 = 1, index2 = 2. We return [1, 2].',
    },
    {
      input: 'numbers = [2, 3, 4], target = 6',
      output: '[1, 3]',
      explanation:
        'The sum of 2 and 4 is 6. Therefore index1 = 1, index2 = 3. We return [1, 3].',
    },
    {
      input: 'numbers = [-1, 0], target = -1',
      output: '[1, 2]',
      explanation:
        'The sum of -1 and 0 is -1. Therefore index1 = 1, index2 = 2. We return [1, 2].',
    },
  ],
  constraints: [
    '2 <= numbers.length <= 3 * 10^4',
    '-1000 <= numbers[i] <= 1000',
    'numbers is sorted in non-decreasing order.',
    '-1000 <= target <= 1000',
    'The tests are generated such that there is exactly one solution.',
  ],
  hints: [
    'Since the input array is already sorted in ascending order, can you utilize a two-pointer approach from opposite ends?',
    'Set a pointer left at index 0 and right at index n-1. If numbers[left] + numbers[right] > target, moving the right pointer inward decreases the sum. If the sum is less, moving the left pointer inward increases the sum.',
  ],
  edge_cases: [
    'Negative values: numbers = [-5, -3, 0, 2], target = -3 -> [2, 3]',
    'Duplicate numbers: numbers = [0, 0, 3, 4], target = 0 -> [1, 2]',
    'Minimal length: numbers = [1, 2], target = 3 -> [1, 2]',
  ],
  starter_code: {
    python: `class Solution:\n    def twoSum(self, numbers: list[int], target: int) -> list[int]:\n        # Write your O(n) two-pointer solution here\n        pass\n`,
    javascript: `/**\n * @param {number[]} numbers\n * @param {number} target\n * @return {number[]}\n */\nvar twoSum = function(numbers, target) {\n    // Write your O(n) two-pointer solution here\n};\n`,
    typescript: `function twoSum(numbers: number[], target: number): number[] {\n    // Write your O(n) two-pointer solution here\n    return [];\n}\n`,
    go: `package main\n\nfunc twoSum(numbers []int, target int) []int {\n    // Write your O(n) two-pointer solution here\n    return []int{}\n}\n`,
    java: `class Solution {\n    public int[] twoSum(int[] numbers, int target) {\n        // Write your O(n) two-pointer solution here\n        return new int[]{};\n    }\n}\n`,
    cpp: `#include <vector>\nusing namespace std;\n\nclass Solution {\npublic:\n    vector<int> twoSum(vector<int>& numbers, int target) {\n        // Write your O(n) two-pointer solution here\n        return {};\n    }\n};\n`,
  },
  test_cases: [
    {
      input: 'numbers = [2,7,11,15], target = 9',
      expected_output: '[1, 2]',
      is_hidden: false,
      description: 'Standard positive numbers pair at beginning',
    },
    {
      input: 'numbers = [2,3,4], target = 6',
      expected_output: '[1, 3]',
      is_hidden: false,
      description: 'First and third numbers sum to target',
    },
    {
      input: 'numbers = [-1,0], target = -1',
      expected_output: '[1, 2]',
      is_hidden: false,
      description: 'Negative and zero boundary case',
    },
  ],
};

export function createFallbackSession(id: string): InterviewSession {
  const now = Date.now() / 1000;
  return {
    session_id: id,
    id,
    role_title: 'Staff Platform Engineer',
    company_name: 'Stripe',
    mode: 'full_mock',
    state: 'role_technical',
    current_section_index: 0,
    current_question_index: 0,
    created_at: now - 300,
    updated_at: now,
    plan: {
      plan_id: `plan_${id}`,
      session_id: id,
      mode: 'full_mock',
      role_title: 'Staff Platform Engineer',
      company_name: 'Stripe',
      total_duration_minutes: 45,
      sections: [
        {
          id: 'sec_intro',
          name: 'introduction',
          title: 'Introductions & Overview',
          duration_minutes: 5,
          is_completed: true,
          questions: [
            {
              id: 'q_intro_1',
              section: 'introduction',
              title: 'Candidate Introduction',
              question_text:
                "Welcome to your technical session! I'm Alex from Stripe. To kick things off, could you briefly introduce yourself and share what motivated you to specialize in platform infrastructure?",
              time_limit_seconds: 180,
              hints: ['Highlight 2-3 recent milestones, focus areas, and technical leadership.'],
            },
          ],
        },
        {
          id: 'sec_tech',
          name: 'role_technical',
          title: 'Role-Specific Technical Deep Dive',
          duration_minutes: 15,
          is_completed: false,
          questions: [
            {
              id: 'q_tech_1',
              section: 'role_technical',
              title: 'Idempotency and Consistency in Payments',
              question_text:
                'How would you architect a globally distributed idempotent payment ingestion API capable of 100,000 TPS with zero double-charge tolerance during regional network partitions?',
              time_limit_seconds: 300,
              hints: [
                'Discuss idempotency keys, Redis/Postgres locking, and state machines.',
                'Explain how you handle in-flight duplicate requests (lock acquisition vs cached payload).',
                'Consider network timeouts and partial failure recovery.',
              ],
            },
          ],
        },
        {
          id: 'sec_coding',
          name: 'coding_or_case',
          title: 'Coding & Algorithmic Problem',
          duration_minutes: 15,
          is_completed: false,
          questions: [
            {
              id: 'q_code_1',
              section: 'coding_or_case',
              title: 'Two Sum II - Input Array Is Sorted',
              question_text:
                'Please review the algorithmic problem on the workspace pane. Walk me through your proposed time and space complexity, discuss potential edge cases, and implement your solution with unit test verification.',
              time_limit_seconds: 600,
              dsa_problem: DEFAULT_DSA_PROBLEM,
              hints: DEFAULT_DSA_PROBLEM.hints,
            },
          ],
        },
        {
          id: 'sec_qna',
          name: 'candidate_questions',
          title: 'Candidate Questions',
          duration_minutes: 4,
          is_completed: false,
          questions: [
            {
              id: 'q_closing_1',
              section: 'candidate_questions',
              title: 'Questions for Interviewer',
              question_text:
                'We have a few minutes left! What questions do you have for me about Stripe engineering culture, team cadence, or the technical roadmap?',
              time_limit_seconds: 180,
              hints: [
                'Ask about engineering deployment velocity, testing culture, or autonomy.',
                'Ask about upcoming distributed systems challenges or team growth.',
              ],
            },
          ],
        },
      ],
    },
    current_turn: {
      turn_id: `turn_init_${id}`,
      turn_index: 0,
      section: 'introduction',
      question_id: 'q_intro_1',
      action: 'ask_question',
      interviewer_prompt:
        "Welcome to your technical session! I'm Alex from Stripe. To kick things off, could you briefly introduce yourself and share what motivated you to specialize in platform infrastructure?",
      candidate_response: null,
      started_at: now,
      hint_level: 0,
    },
    turns: [],
  };
}

export const PREPARATION_PHASES: Array<{
  id: PrepEvent['phase'];
  title: string;
  startSec: number;
  endSec: number;
  description: string;
}> = [
  {
    id: 'audio_check',
    title: 'Audio & Environment Check',
    startSec: 0,
    endSec: 10,
    description: 'Testing audio input levels, camera pipeline, and network handshake...',
  },
  {
    id: 'privacy_competency',
    title: 'Privacy Choices & Competency Extraction',
    startSec: 10,
    endSec: 30,
    description: 'Extracting target role competencies and setting session privacy flags...',
  },
  {
    id: 'interviewer_intro',
    title: 'Interviewer Persona Setup',
    startSec: 30,
    endSec: 60,
    description: 'Calibrating interviewer persona, tone calibration, and rubric benchmarks...',
  },
  {
    id: 'tell_me_about_yourself',
    title: 'Introduction & Self-Pitch Prep',
    startSec: 60,
    endSec: 100,
    description: 'Reviewing key talking points for your 90-second background opening...',
  },
  {
    id: 'resume_prep',
    title: 'Resume Walkthrough & Deep Dive Preparation',
    startSec: 100,
    endSec: 120,
    description: 'Synthesizing relevant accomplishments and architectural milestones...',
  },
];
