/**
 * AI Interview Hub, Wizard & Report Client
 * ========================================
 * Delegates all network operations to `@/lib/interviewApi` (FastAPI `/api/v1/interviews`)
 * and normalizes backend contracts into the UI-friendly interfaces consumed by
 * `/interviews`, `/interviews/new`, and `/interviews/[id]/report`.
 */

import {
  asBoolean,
  asNumber,
  asOptionalNumber,
  asOptionalString,
  asRecordArray,
  asString,
  asStringArray,
  createInterview as apiCreateInterview,
  deleteInterview as apiDeleteInterview,
  fetchCalibrationDashboard,
  fetchCandidateAnalytics,
  fetchInterviewHistoryRaw,
  fetchInterviewReportRaw,
  fetchInterviewSources,
  fetchInterviewStatusRaw,
  fetchSpeechToken,
  InterviewApiError,
  isRecord,
  normalizeInterviewSession,
  normalizeSourceEvidenceItem,
  parseTimestampIso,
  removeInterviewSource,
  replayTurn as apiReplayTurn,
  scoreToLabel,
  submitHumanReview,
  toBackendDifficulty,
  toBackendMode,
  toBackendPersona,
  toDuration,
  toProgrammingLanguage,
  toUIDifficulty,
  toUIInputMode,
  toUIMode,
  toUIReadinessBand,
  toUIStatus,
  toUITone,
  updateInterviewConsent,
  uploadEncryptedAudio,
} from '@/lib/interviewApi';
import type {
  AccessibilitySettings,
  AnalyticsReplaySummary,
  AnalyticsSevenDayPlanDay,
  AttemptComparisonItem,
  AudioUploadResponse,
  BackendInterviewHistoryItem,
  BackendInterviewReportResponse,
  CalibrationSummary,
  CandidateAnalyticsSummary,
  CohortBenchmark,
  CohortBenchmarkEntry,
  CompanyLeetCodeQuestion,
  ConsentResponse,
  ConsentSettings,
  CreateInterviewInput,
  DeleteInterviewScope,
  DimensionAnalyticsItem,
  DSATestResult,
  GapItem,
  HubStatistics,
  HumanReviewPayload,
  HumanReviewResponse,
  InterviewDifficulty,
  InterviewDuration,
  InterviewStatus,
  InterviewType,
  LeetCodeRecommendation,
  PracticePlanDay,
  PriorityCompetencyItem,
  ProgrammingLanguage,
  QuestionReview,
  ReadinessBandConfig,
  ReplayHistoryEntry,
  ReplayQuestionResult,
  SectionScore,
  SourceEvidenceItem,
  SpeechPlaybackSpeed,
  SpeechTokenResponse,
  UIInterviewInputMode,
  UIInterviewerTone,
  UIInterviewReport,
  UIInterviewSession,
  UIReadinessBand,
  VerbatimEvidence,
} from '@/types/interview';

export type ReadinessBand = UIReadinessBand;
export type InterviewInputMode = UIInterviewInputMode;
export type InterviewerTone = UIInterviewerTone;
export type InterviewReport = UIInterviewReport;
export type InterviewSession = UIInterviewSession;
export type {
  AccessibilitySettings,
  AnalyticsReplaySummary,
  AnalyticsSevenDayPlanDay,
  AttemptComparisonItem,
  AudioUploadResponse,
  CalibrationSummary,
  CandidateAnalyticsSummary,
  CohortBenchmark,
  CohortBenchmarkEntry,
  CompanyLeetCodeQuestion,
  ConsentResponse,
  ConsentSettings,
  CreateInterviewInput,
  DeleteInterviewScope,
  DimensionAnalyticsItem,
  DSATestResult,
  GapItem,
  HubStatistics,
  HumanReviewPayload,
  HumanReviewResponse,
  InterviewDifficulty,
  InterviewDuration,
  InterviewStatus,
  InterviewType,
  LeetCodeRecommendation,
  PracticePlanDay,
  PriorityCompetencyItem,
  ProgrammingLanguage,
  QuestionReview,
  ReadinessBandConfig,
  ReplayHistoryEntry,
  ReplayQuestionResult,
  SectionScore,
  SourceEvidenceItem,
  SpeechPlaybackSpeed,
  SpeechTokenResponse,
  VerbatimEvidence,
};
export {
  fetchCalibrationDashboard,
  fetchCandidateAnalytics,
  fetchInterviewSources,
  fetchSpeechToken,
  removeInterviewSource,
  submitHumanReview,
  updateInterviewConsent,
  uploadEncryptedAudio,
};

export const READINESS_BANDS: Record<UIReadinessBand, ReadinessBandConfig> = {
  needs_foundations: {
    label: 'Needs foundations',
    badgeClass: 'bg-red-500/10 text-red-600 dark:text-red-400 border-red-500/20',
    pillColor: 'text-red-500 bg-red-500',
    description: 'Core concepts require focused review before live interviews.',
    level: 0,
  },
  developing: {
    label: 'Developing',
    badgeClass: 'bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-500/20',
    pillColor: 'text-amber-500 bg-amber-500',
    description: 'Approaching readiness; key trade-offs and edge cases need polish.',
    level: 1,
  },
  interview_capable: {
    label: 'Interview-capable',
    badgeClass: 'bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-500/20',
    pillColor: 'text-blue-500 bg-blue-500',
    description: 'Meets the hiring bar for standard industry loops with clear execution.',
    level: 2,
  },
  strong_for_level: {
    label: 'Strong for expected level',
    badgeClass: 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-500/20',
    pillColor: 'text-emerald-500 bg-emerald-500',
    description: 'Exemplary clarity, high-leverage answers, and comprehensive edge-case handling.',
    level: 3,
  },
};

export const INTERVIEW_TYPES: Record<
  InterviewType,
  { label: string; description: string; badge: string }
> = {
  full_mock: {
    label: 'Full mock interview',
    description: 'End-to-end loop simulating technical questions, architecture, and behavioral assessment.',
    badge: 'Comprehensive',
  },
  technical_screening: {
    label: 'Technical screening',
    description: 'Rapid-fire coding, syntax nuances, runtime trade-offs, and domain depth.',
    badge: 'Screening',
  },
  dsa_round: {
    label: 'DSA round',
    description: 'Data structures & algorithms with real test runner execution and complexity audits.',
    badge: 'Algorithms',
  },
  system_design: {
    label: 'System design',
    description: 'Large-scale distributed systems, partitioning, cache invalidation, and SLA trade-offs.',
    badge: 'Architecture',
  },
  behavioral: {
    label: 'Behavioral',
    description: 'STAR framework evaluation, ownership, conflict resolution, and impact communication.',
    badge: 'STAR Method',
  },
  hiring_manager: {
    label: 'Hiring manager',
    description: 'Strategic alignment, past trade-offs, roadmap execution, and engineering culture.',
    badge: 'Leadership',
  },
  hr_screening: {
    label: 'HR screening',
    description: 'Role fit, communication clarity, compensation expectations, and work authorization.',
    badge: 'Recruiter',
  },
  sales_or_case: {
    label: 'Sales or case interview',
    description: 'Product sense, business estimation, stakeholder pitch, and metrics prioritization.',
    badge: 'Case Study',
  },
};

export const INTERVIEW_DIFFICULTIES: Record<
  InterviewDifficulty,
  { label: string; description: string }
> = {
  realistic: {
    label: 'Realistic',
    description: 'Calibrated to the actual target role and company seniority expectation.',
  },
  easier_practice: {
    label: 'Easier practice',
    description: 'Gentle warm-up with guided hints to build rhythm and confidence.',
  },
  stretch: {
    label: 'Stretch',
    description: 'Staff+ bar with intense follow-ups, hidden edge cases, and strict SLAs.',
  },
};

export const INTERVIEWER_TONES: Record<
  UIInterviewerTone,
  { label: string; description: string }
> = {
  supportive: {
    label: 'Supportive',
    description: 'Encouraging, provides helpful nudges when stuck, fosters psychological safety.',
  },
  neutral: {
    label: 'Neutral and realistic',
    description: 'Standard Silicon Valley calibration, objective listening without positive or negative cues.',
  },
  concise_senior: {
    label: 'Concise senior interviewer',
    description: 'Direct, pushes for the bottom line, quickly flags inefficiencies or hand-wavy claims.',
  },
  pressure_simulation: {
    label: 'Pressure simulation',
    description: 'Rapid pace, challenging assumptions, rigorous probing of trade-offs and edge cases.',
  },
};

export const PROGRAMMING_LANGUAGES: Record<
  ProgrammingLanguage,
  { label: string; extension: string }
> = {
  python: { label: 'Python', extension: 'py' },
  javascript: { label: 'JavaScript', extension: 'js' },
  typescript: { label: 'TypeScript', extension: 'ts' },
  go: { label: 'Go', extension: 'go' },
  java: { label: 'Java', extension: 'java' },
  cpp: { label: 'C++', extension: 'cpp' },
};

// Lightweight cache mapping `${sessionId}:${questionId}` -> `turnId` for replay calls
const questionToTurnCache = new Map<string, string>();

function cacheTurnMapping(sessionId: string, questionId?: string, turnId?: string): void {
  if (sessionId && questionId && turnId) {
    questionToTurnCache.set(`${sessionId}:${questionId}`, turnId);
  }
}

function normalizeHistoryItemToUISession(item: BackendInterviewHistoryItem): UIInterviewSession {
  const id = asString(item.session_id ?? item.id);
  const status = toUIStatus(item.state);
  const createdAt = parseTimestampIso(item.created_at);
  const updatedAt = parseTimestampIso(item.updated_at ?? item.ended_at ?? item.created_at, createdAt);
  const completedAt =
    item.completed_at ?? item.ended_at
      ? parseTimestampIso(item.completed_at ?? item.ended_at)
      : status === 'completed'
        ? updatedAt
        : undefined;

  return {
    id,
    jobId: asString(item.job_id, ''),
    jobTitle: asString(item.job_title ?? item.role_title, 'Mock Interview'),
    companyName: asString(item.company_name, 'Practice Session'),
    resumeVersionId: asOptionalString(item.resume_version_id),
    interviewType: toUIMode(item.interview_mode ?? item.mode),
    duration: toDuration(item.duration_minutes),
    difficulty: toUIDifficulty(item.difficulty),
    inputMode: toUIInputMode(item.input_mode),
    programmingLanguage: toProgrammingLanguage(item.programming_language),
    interviewerTone: toUITone(item.persona ?? item.tone),
    status,
    createdAt,
    updatedAt,
    completedAt,
    readinessBand: item.readiness_band ? toUIReadinessBand(item.readiness_band) : undefined,
    overallScore: asOptionalNumber(item.overall_score ?? item.score),
    questionsCount: asOptionalNumber(item.questions_count),
  };
}

function normalizeLiveSessionToUISession(rawInput: unknown): UIInterviewSession {
  const live = normalizeInterviewSession(rawInput);
  for (const turn of live.turns) {
    cacheTurnMapping(live.session_id, turn.question_id, turn.turn_id);
  }
  if (live.current_turn) {
    cacheTurnMapping(live.session_id, live.current_turn.question_id, live.current_turn.turn_id);
  }

  const status = toUIStatus(live.state);
  const createdAt = live.created_at_iso ?? parseTimestampIso(live.created_at);
  const updatedAt = live.updated_at_iso ?? parseTimestampIso(live.updated_at, createdAt);
  const completedAt = live.ended_at
    ? parseTimestampIso(live.ended_at)
    : status === 'completed'
      ? updatedAt
      : undefined;

  const questionsCount = live.plan
    ? live.plan.sections.reduce((acc, sec) => acc + sec.questions.length, 0)
    : undefined;

  return {
    id: live.session_id,
    jobId: asString(live.job_id, ''),
    jobTitle: live.role_title,
    companyName: live.company_name,
    resumeVersionId: live.resume_version_id ?? undefined,
    interviewType: toUIMode(live.interview_mode ?? live.mode),
    duration: toDuration(live.duration_minutes ?? live.plan?.total_duration_minutes),
    difficulty: toUIDifficulty(live.difficulty),
    inputMode: toUIInputMode(live.input_mode),
    programmingLanguage: toProgrammingLanguage(live.programming_language),
    interviewerTone: toUITone(live.persona ?? live.tone),
    status,
    createdAt,
    updatedAt,
    completedAt,
    questionsCount,
    consent: live.consent,
    accessibility: live.accessibility,
    companyLeetCodeQuestions: live.companyLeetCodeQuestions,
    company_leetcode_questions: live.company_leetcode_questions,
  };
}

function normalizeSectionScores(
  rawScores: BackendInterviewReportResponse['section_scores']
): SectionScore[] {
  if (!rawScores || !isRecord(rawScores)) return [];
  return Object.entries(rawScores).map(([rawName, value]) => {
    const formattedName = rawName
      .replace(/_/g, ' ')
      .replace(/\b\w/g, (ch) => ch.toUpperCase());

    if (typeof value === 'number') {
      return {
        name: formattedName,
        score: value,
        maxScore: 4,
        label: scoreToLabel(value),
        feedback: `Rubric score ${value.toFixed(1)} / 4.0`,
      };
    }

    const rec = isRecord(value) ? value : {};
    const score = asNumber(rec.score, 0);
    const maxScore = asNumber(rec.maxScore ?? rec.max_score, 4);
    return {
      name: asString(rec.name, formattedName),
      score,
      maxScore,
      label: asString(rec.label ?? rec.readiness_band, scoreToLabel(score)),
      feedback: asString(
        rec.feedback,
        rec.questions_evaluated !== undefined
          ? `Evaluated across ${asNumber(rec.questions_evaluated, 1)} question(s).`
          : `Rubric score ${score.toFixed(1)} / ${maxScore}`
      ),
    };
  });
}

function normalizeEvidenceList(
  rawEvidence: BackendInterviewReportResponse['strongest_evidence']
): VerbatimEvidence[] {
  if (!Array.isArray(rawEvidence)) return [];
  return rawEvidence.map((item) => {
    if (typeof item === 'string') {
      return {
        quote: item,
        context: 'Interview transcript evidence',
        whyStrong: 'Demonstrated clear, verifiable engineering judgment.',
      };
    }
    const rec = isRecord(item) ? item : {};
    return {
      quote: asString(rec.quote),
      context: asString(
        rec.context ?? rec.dimension_name ?? rec.category,
        'Interview transcript evidence'
      ),
      whyStrong: asString(
        rec.whyStrong ?? rec.why_strong,
        'Demonstrated clear, verifiable engineering judgment.'
      ),
    };
  });
}

function normalizeGapPriority(raw: unknown): 'high' | 'medium' | 'low' {
  const normalized = asString(raw, 'medium').toLowerCase();
  if (normalized === 'high') return 'high';
  if (normalized === 'low') return 'low';
  return 'medium';
}

function normalizeGapsList(
  rawGaps: BackendInterviewReportResponse['biggest_gaps']
): GapItem[] {
  if (!Array.isArray(rawGaps)) return [];
  return rawGaps.map((item) => {
    if (typeof item === 'string') {
      return {
        area: 'Identified Gap',
        description: item,
        actionableGuidance: 'Review the detailed question feedback and practice with structured rubrics.',
        priority: 'medium',
      };
    }
    const rec = isRecord(item) ? item : {};
    return {
      area: asString(rec.area ?? rec.dimension_name ?? rec.category, 'Skill Area'),
      description: asString(rec.description ?? rec.observed_gap),
      actionableGuidance: asString(
        rec.actionableGuidance ?? rec.constructive_advice,
        'Address this gap with targeted drills and explicit trade-off articulation.'
      ),
      priority: normalizeGapPriority(rec.priority),
    };
  });
}

function normalizeDSADetails(raw: unknown): DSATestResult | undefined {
  if (!isRecord(raw)) return undefined;
  const visiblePassed = asNumber(raw.visiblePassed ?? raw.tests_passed, 0);
  const visibleTotal = asNumber(raw.visibleTotal ?? raw.tests_total, 0);
  const hiddenPassed = asNumber(raw.hiddenPassed ?? raw.hidden_tests_passed, 0);
  const hiddenTotal = asNumber(raw.hiddenTotal ?? raw.hidden_tests_total, 0);
  return {
    visiblePassed,
    visibleTotal,
    hiddenPassed,
    hiddenTotal,
    runtimeMs: asNumber(raw.runtimeMs ?? raw.runtime_ms, 0),
    runtimePercentile: asNumber(raw.runtimePercentile ?? raw.pass_percentage, 0),
    statedTimeComplexity: asString(
      raw.statedTimeComplexity ?? raw.candidate_time_complexity,
      'Not stated'
    ),
    optimalTimeComplexity: asString(
      raw.optimalTimeComplexity ?? raw.expected_time_complexity,
      'Optimal'
    ),
    statedSpaceComplexity: asString(
      raw.statedSpaceComplexity ?? raw.candidate_space_complexity,
      'Not stated'
    ),
    optimalSpaceComplexity: asString(
      raw.optimalSpaceComplexity ?? raw.expected_space_complexity,
      'Optimal'
    ),
  };
}

function normalizeQuestionReviews(
  sessionId: string,
  rawQuestions: Array<Record<string, unknown>>
): QuestionReview[] {
  return rawQuestions.map((q, idx) => {
    const qId = asString(q.id ?? q.question_id, `q_${idx + 1}`);
    const turnId = asOptionalString(q.turn_id ?? q.turnId);
    if (turnId) {
      cacheTurnMapping(sessionId, qId, turnId);
    }

    const score = asNumber(q.score ?? q.weighted_score, 0);
    const rubricCriteria = asStringArray(q.rubricCriteria ?? q.rubric_criteria);
    const dimensionScores = isRecord(q.dimension_scores) ? q.dimension_scores : null;
    const derivedCriteria =
      rubricCriteria.length > 0
        ? rubricCriteria
        : dimensionScores
          ? Object.keys(dimensionScores).map((k) =>
              k.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
            )
          : [];

    const gaps = asStringArray(q.identified_gaps);
    const evidence = asStringArray(q.verbatim_evidence);
    const feedback = asString(
      q.evaluatorFeedback ?? q.evaluator_feedback ?? q.follow_up_notes,
      gaps.length > 0
        ? gaps.join(' ')
        : evidence.length > 0
          ? `Key evidence observed: ${evidence[0]}`
          : 'Evaluated against calibrated 0–4 rubric criteria.'
    );

    const replayHistory = asRecordArray(q.replayHistory ?? q.replay_history).map((entry) => ({
      answer: asString(entry.answer ?? entry.transcript_or_text),
      score: asNumber(entry.score, 0),
      feedback: asString(entry.feedback),
      replayedAt: parseTimestampIso(entry.replayedAt ?? entry.replayed_at),
    }));

    return {
      id: qId,
      turnId,
      questionNumber: asNumber(q.questionNumber ?? q.question_number, idx + 1),
      category: asString(q.category, 'Technical Assessment')
        .replace(/_/g, ' ')
        .replace(/\b\w/g, (c) => c.toUpperCase()),
      prompt: asString(q.prompt ?? q.question_text ?? q.question),
      candidateAnswer: asString(
        q.candidateAnswer ?? q.candidate_answer ?? q.candidate_response ?? q.candidate_transcript,
        'No response recorded.'
      ),
      rubricCriteria: derivedCriteria,
      score,
      scoreLabel: asString(q.scoreLabel ?? q.score_label ?? q.readiness_band, scoreToLabel(score)),
      evaluatorFeedback: feedback,
      modelAnswer: asString(
        q.modelAnswer ?? q.model_answer ?? q.better_answer_structure,
        'Structure your response with clear constraints, trade-offs, and measurable outcomes.'
      ),
      dsaResult: normalizeDSADetails(q.dsaResult ?? q.dsa_details),
      replayHistory: replayHistory.length > 0 ? replayHistory : undefined,
    };
  });
}

export interface DiscoveredLeetCodeStudyLink {
  title: string;
  slug: string;
  url: string;
  problemNumber?: number;
  difficulty?: 'Easy' | 'Medium' | 'Hard';
  topic?: string;
  sourceBasis: string;
  roleRelevance?: string;
}

const VALID_SLUG_RE = /^[a-z0-9]+(?:-[a-z0-9]+)*$/i;

/**
 * Strictly validates that a URL points to a canonical LeetCode problem page
 * (`https://leetcode.com/problems/<slug>/`), rejecting discuss/problemset/non-LeetCode URLs.
 */
export function validateLeetCodeProblemUrl(rawUrl?: string | null): {
  slug: string;
  canonicalUrl: string;
} | null {
  if (!rawUrl || typeof rawUrl !== 'string') return null;
  const trimmed = rawUrl.trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== 'https:') return null;
    if (parsed.hostname !== 'leetcode.com' && parsed.hostname !== 'www.leetcode.com') {
      return null;
    }
    const match = parsed.pathname.match(/^\/problems\/([a-z0-9-]+)(?:\/.*)?$/i);
    if (!match || !match[1]) return null;
    const slug = match[1].toLowerCase();
    if (!VALID_SLUG_RE.test(slug)) return null;
    return {
      slug,
      canonicalUrl: `https://leetcode.com/problems/${slug}/`,
    };
  } catch {
    return null;
  }
}

export function formatLeetCodeSourceBasis(raw?: string | null): string {
  const normalized = (raw ?? '').trim().toLowerCase();
  switch (normalized) {
    case 'brave_search':
      return 'Brave Search';
    case 'leetcode_discovery':
      return 'LeetCode Discovery';
    case 'llm_knowledge':
      return 'Company/Role Pattern';
    case 'verified_catalog':
      return 'Verified Catalog';
    case 'company_research':
      return 'Company Research';
    case '':
      return 'Role Research';
    default:
      return normalized
        .replace(/[_-]+/g, ' ')
        .replace(/\b\w/g, (ch) => ch.toUpperCase());
  }
}

function parseProblemNumberFromText(title: string): number | undefined {
  const match = title.match(/^\s*#?(\d{1,5})\s*[.\-:]/);
  if (!match) return undefined;
  const num = Number(match[1]);
  return Number.isInteger(num) && num > 0 ? num : undefined;
}

function cleanLeetCodeTitle(title: string): string {
  return title
    .replace(/^\s*#?\d{1,5}\s*[.\-:]\s*/, '')
    .replace(/\s*-\s*LeetCode\s*$/i, '')
    .trim();
}

function titleFromSlug(slug: string): string {
  return slug
    .split('-')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function normalizeDifficultyLabel(raw: unknown): 'Easy' | 'Medium' | 'Hard' | undefined {
  if (typeof raw !== 'string') return undefined;
  const lower = raw.trim().toLowerCase();
  if (lower === 'easy') return 'Easy';
  if (lower === 'medium') return 'Medium';
  if (lower === 'hard') return 'Hard';
  return undefined;
}

export function extractValidatedLeetCodeStudyLinks(input: {
  sources?: SourceEvidenceItem[];
  companyQuestions?: CompanyLeetCodeQuestion[];
  metadataRecords?: Array<Record<string, unknown> | null | undefined>;
}): DiscoveredLeetCodeStudyLink[] {
  const bySlug = new Map<string, DiscoveredLeetCodeStudyLink>();

  const upsert = (candidate: DiscoveredLeetCodeStudyLink) => {
    const existing = bySlug.get(candidate.slug);
    if (!existing) {
      bySlug.set(candidate.slug, candidate);
      return;
    }
    bySlug.set(candidate.slug, {
      title:
        existing.title.length >= candidate.title.length
          ? existing.title
          : candidate.title,
      slug: existing.slug,
      url: existing.url,
      problemNumber: existing.problemNumber ?? candidate.problemNumber,
      difficulty: existing.difficulty ?? candidate.difficulty,
      topic: existing.topic ?? candidate.topic,
      sourceBasis:
        existing.sourceBasis !== 'Role Research'
          ? existing.sourceBasis
          : candidate.sourceBasis,
      roleRelevance: existing.roleRelevance ?? candidate.roleRelevance,
    });
  };

  const ingestRecord = (rec: Record<string, unknown>, fallbackBasis?: string) => {
    const rawUrl = asOptionalString(
      rec.url ?? rec.leetcode_url ?? rec.canonical_url ?? rec.link
    );
    const rawSlug = asOptionalString(rec.slug);
    const validated =
      validateLeetCodeProblemUrl(rawUrl) ??
      (!rawUrl && rawSlug && VALID_SLUG_RE.test(rawSlug.trim())
        ? {
            slug: rawSlug.trim().toLowerCase(),
            canonicalUrl: `https://leetcode.com/problems/${rawSlug.trim().toLowerCase()}/`,
          }
        : null);
    if (!validated) return;

    const rawTitle = asString(rec.title, '').trim();
    const explicitNumber = asOptionalNumber(rec.problem_number ?? rec.problemNumber);
    const validExplicitNum =
      explicitNumber !== undefined &&
      Number.isInteger(explicitNumber) &&
      explicitNumber > 0
        ? explicitNumber
        : undefined;
    const problemNumber =
      validExplicitNum ?? (rawTitle ? parseProblemNumberFromText(rawTitle) : undefined);
    const cleanedTitle = rawTitle ? cleanLeetCodeTitle(rawTitle) : '';
    const title = cleanedTitle || titleFromSlug(validated.slug);
    const basisRaw = asOptionalString(
      rec.source_basis ?? rec.sourceBasis ?? rec.verified_via ?? rec.provider
    );

    upsert({
      title,
      slug: validated.slug,
      url: validated.canonicalUrl,
      problemNumber,
      difficulty: normalizeDifficultyLabel(rec.difficulty),
      topic: asOptionalString(rec.topic),
      sourceBasis: formatLeetCodeSourceBasis(basisRaw ?? fallbackBasis),
      roleRelevance: asOptionalString(
        rec.role_relevance ?? rec.roleRelevance ?? rec.reason ?? rec.short_excerpt
      ),
    });
  };

  for (const q of input.companyQuestions ?? []) {
    const validated = validateLeetCodeProblemUrl(q.url);
    if (!validated) continue;
    const cleanedTitle = cleanLeetCodeTitle(q.title || '');
    const problemNumber =
      typeof q.problem_number === 'number' &&
      Number.isInteger(q.problem_number) &&
      q.problem_number > 0
        ? q.problem_number
        : parseProblemNumberFromText(q.title || '');
    upsert({
      title: cleanedTitle || titleFromSlug(validated.slug),
      slug: validated.slug,
      url: validated.canonicalUrl,
      problemNumber,
      difficulty: normalizeDifficultyLabel(q.difficulty),
      topic: q.topic || undefined,
      sourceBasis: formatLeetCodeSourceBasis(q.source_basis ?? 'company_research'),
      roleRelevance: q.role_relevance,
    });
  }

  for (const src of input.sources ?? []) {
    const validated = validateLeetCodeProblemUrl(src.url);
    if (!validated) continue;
    const rawTitle = (src.title ?? '').trim();
    const cleanedTitle = rawTitle ? cleanLeetCodeTitle(rawTitle) : '';
    upsert({
      title: cleanedTitle || titleFromSlug(validated.slug),
      slug: validated.slug,
      url: validated.canonicalUrl,
      problemNumber: rawTitle ? parseProblemNumberFromText(rawTitle) : undefined,
      sourceBasis: formatLeetCodeSourceBasis(src.provider || src.source_type),
      roleRelevance: src.short_excerpt ?? undefined,
    });
  }

  for (const meta of input.metadataRecords ?? []) {
    if (!meta || !isRecord(meta)) continue;
    const listKeys = [
      'company_leetcode_links',
      'company_leetcode_questions',
      'leetcode_links',
      'leetcode_practice_links',
      'source_evidence',
    ];
    for (const key of listKeys) {
      const candidates = asRecordArray(meta[key]);
      for (const item of candidates) {
        ingestRecord(
          item,
          key === 'source_evidence' ? 'leetcode_discovery' : 'company_research'
        );
      }
    }
  }

  return Array.from(bySlug.values());
}

function normalizeLeetCodeRecommendations(
  rawItems: Array<Record<string, unknown>>
): LeetCodeRecommendation[] {
  const results: LeetCodeRecommendation[] = [];
  for (const item of rawItems) {
    const rawUrl = asOptionalString(item.url ?? item.leetcode_url);
    const rawSlug = asOptionalString(item.slug);
    const validated =
      validateLeetCodeProblemUrl(rawUrl) ??
      (!rawUrl && rawSlug && VALID_SLUG_RE.test(rawSlug.trim())
        ? {
            slug: rawSlug.trim().toLowerCase(),
            canonicalUrl: `https://leetcode.com/problems/${rawSlug.trim().toLowerCase()}/`,
          }
        : null);
    if (!validated) continue;

    const rawTitle = asString(item.title, '').trim();
    const title = cleanLeetCodeTitle(rawTitle) || titleFromSlug(validated.slug);
    const rawDiff = asString(item.difficulty, 'Medium');
    const difficulty: 'Easy' | 'Medium' | 'Hard' =
      rawDiff === 'Easy' || rawDiff === 'Hard' ? rawDiff : 'Medium';
    const topics = asStringArray(item.topics);
    const singleTopic = asOptionalString(item.topic);
    const explicitNum = asOptionalNumber(item.problem_number);
    const problemNumber =
      explicitNum !== undefined && Number.isInteger(explicitNum) && explicitNum > 0
        ? explicitNum
        : rawTitle
          ? parseProblemNumberFromText(rawTitle)
          : undefined;

    results.push({
      problem_number: problemNumber,
      title,
      slug: validated.slug,
      url: validated.canonicalUrl,
      leetcode_url: validated.canonicalUrl,
      difficulty,
      topics: topics.length > 0 ? topics : singleTopic ? [singleTopic] : ['Algorithms'],
      whyRecommended: asString(item.whyRecommended ?? item.why_recommended ?? item.reason),
      source_basis: asOptionalString(item.source_basis ?? item.verified_via),
    });
  }
  return results;
}

function normalizeSevenDayPlan(
  rawPlan: Array<Record<string, unknown>>
): PracticePlanDay[] {
  return rawPlan.map((dayItem, idx) => {
    const objectives = asStringArray(dayItem.objectives);
    const singleObjective = asOptionalString(dayItem.objective);
    const tasks = asStringArray(
      dayItem.recommendedTasks ?? dayItem.recommended_tasks ?? dayItem.drills
    );
    return {
      day: asNumber(dayItem.day, idx + 1),
      focusArea: asString(dayItem.focusArea ?? dayItem.focus_area ?? dayItem.theme, `Day ${idx + 1}`),
      objectives: objectives.length > 0 ? objectives : singleObjective ? [singleObjective] : [],
      recommendedTasks: tasks,
      leetCodeSlug: asOptionalString(dayItem.leetCodeSlug ?? dayItem.leetcode_slug),
      reflectionPrompt: asString(
        dayItem.reflectionPrompt ?? dayItem.reflection_prompt ?? dayItem.reflection_question,
        'What specific improvement will you focus on in your next mock round?'
      ),
    };
  });
}

function normalizeAttemptComparisons(
  rawDeltas: Array<Record<string, unknown>>
): AttemptComparisonItem[] {
  return rawDeltas.map((d, idx) => {
    const originalScore = asNumber(d.original_score ?? d.attempt_1_score, 0);
    const replayScore = asNumber(d.replay_score ?? d.attempt_2_score, originalScore);
    return {
      turn_id: asString(d.turn_id, `turn_${idx + 1}`),
      question_id: asString(d.question_id, `q_${idx + 1}`),
      question_title: asString(d.question_title ?? d.title, `Question ${idx + 1}`),
      original_score: originalScore,
      replay_score: replayScore,
      delta: asNumber(d.delta ?? d.score_delta, Number((replayScore - originalScore).toFixed(2))),
      improved_dimensions: asStringArray(d.improved_dimensions),
    };
  });
}

function normalizeBackendReportToUIReport(
  raw: BackendInterviewReportResponse,
  requestedId: string
): UIInterviewReport {
  const sessionId = asString(raw.session_id, requestedId);
  const readinessBand = toUIReadinessBand(
    raw.readiness_band ?? raw.overall_readiness_band
  );
  const bandLabel = READINESS_BANDS[readinessBand].label;

  const rawQuestions = asRecordArray(raw.question_feedback ?? raw.question_cards);
  const questions = normalizeQuestionReviews(sessionId, rawQuestions);
  const dsaOverall = questions.find((q) => q.dsaResult)?.dsaResult;

  const roleContext = raw.role_title && raw.company_name
    ? ` for ${raw.role_title} at ${raw.company_name}`
    : '';
  const summaryHeadline = asString(
    raw.summary_headline,
    `${bandLabel} assessment${roleContext}`
  );

  const executiveSummary = asString(
    raw.executive_summary ?? raw.limitations_and_disclaimer,
    Array.isArray(raw.limitations) && raw.limitations.length > 0
      ? raw.limitations.join(' ')
      : `Evaluated on a 0–4 calibrated rubric scale${raw.overall_score !== undefined && raw.overall_score !== null ? ` with an overall weighted score of ${raw.overall_score.toFixed(1)} / 4.0` : ''}.`
  );

  const replayDeltas = normalizeAttemptComparisons(asRecordArray(raw.replay_deltas));
  const sourceSummary = asRecordArray(raw.source_summary)
    .map((item, idx) => normalizeSourceEvidenceItem(item, idx))
    .filter((item): item is SourceEvidenceItem => item !== null);
  const limitations = asStringArray(raw.limitations);

  return {
    id: asString(raw.id, `rep_${sessionId}`),
    interviewId: sessionId,
    readinessBand,
    summaryHeadline,
    executiveSummary,
    sectionScores: normalizeSectionScores(raw.section_scores),
    strongestEvidence: normalizeEvidenceList(raw.strongest_evidence),
    biggestGaps: normalizeGapsList(raw.biggest_gaps),
    questions,
    dsaOverall,
    leetCodeRecommendations: normalizeLeetCodeRecommendations(
      asRecordArray(raw.leetcode_practice_links ?? raw.leetcode_recommendations)
    ),
    sevenDayPlan: normalizeSevenDayPlan(
      asRecordArray(raw.seven_day_plan ?? raw.practice_plan_7day)
    ),
    replayDeltas: replayDeltas.length > 0 ? replayDeltas : undefined,
    sourceSummary: sourceSummary.length > 0 ? sourceSummary : undefined,
    limitations: limitations.length > 0 ? limitations : undefined,
    createdAt: parseTimestampIso(raw.generated_at ?? raw.created_at),
  };
}

// ── Public Functions Consumed by Hub, Wizard & Report Pages ──────────────────

export async function listInterviews(): Promise<UIInterviewSession[]> {
  try {
    const items = await fetchInterviewHistoryRaw();
    return items.map(normalizeHistoryItemToUISession);
  } catch (err) {
    console.warn('Could not load interview history from backend:', err);
    return [];
  }
}

export async function getInterview(id: string): Promise<UIInterviewSession | null> {
  try {
    const raw = await fetchInterviewStatusRaw(id);
    return normalizeLiveSessionToUISession(raw);
  } catch (err) {
    if (err instanceof InterviewApiError && err.status === 404) {
      return null;
    }
    console.warn('Could not fetch interview session from backend:', err);
    return null;
  }
}

export async function createInterview(
  input: CreateInterviewInput
): Promise<UIInterviewSession> {
  const voiceEnabled = input.inputMode === 'voice' || input.inputMode === 'mixed';
  const resolvedConsent: ConsentSettings = {
    mic_consent: input.consent?.mic_consent ?? voiceEnabled,
    recording_consent: input.consent?.recording_consent ?? false,
    audio_retention_policy: input.consent?.audio_retention_policy ?? 'none',
    transcript_retention_policy: input.consent?.transcript_retention_policy ?? 'session',
  };

  const session = await apiCreateInterview({
    job_id: input.jobId || null,
    resume_version_id: input.resumeVersionId ?? null,
    interview_mode: toBackendMode(input.interviewType),
    duration_minutes: input.duration,
    difficulty: toBackendDifficulty(input.difficulty),
    input_mode: input.inputMode,
    programming_language: input.programmingLanguage,
    persona: toBackendPersona(input.interviewerTone),
    voice_enabled: voiceEnabled,
    accessibility_options: input.accessibility ?? {},
    consent: resolvedConsent,
    mic_consent: resolvedConsent.mic_consent,
    recording_consent: resolvedConsent.recording_consent,
    audio_retention_policy: resolvedConsent.audio_retention_policy,
    transcript_retention_policy: resolvedConsent.transcript_retention_policy,
    role_title: input.jobTitle,
    company_name: input.companyName,
  });

  const createdIso = session.created_at_iso ?? parseTimestampIso(session.created_at);
  const updatedIso = session.updated_at_iso ?? parseTimestampIso(session.updated_at, createdIso);

  return {
    id: session.session_id,
    jobId: input.jobId,
    jobTitle: input.jobTitle || session.role_title,
    companyName: input.companyName || session.company_name,
    resumeVersionId: input.resumeVersionId,
    resumeTextSnippet: input.resumeText ? `${input.resumeText.slice(0, 160)}...` : undefined,
    interviewType: toUIMode(session.interview_mode ?? session.mode ?? input.interviewType),
    duration: toDuration(session.duration_minutes ?? input.duration),
    difficulty: toUIDifficulty(session.difficulty ?? input.difficulty),
    inputMode: toUIInputMode(session.input_mode ?? input.inputMode),
    programmingLanguage: toProgrammingLanguage(
      session.programming_language ?? input.programmingLanguage
    ),
    interviewerTone: toUITone(session.persona ?? session.tone ?? input.interviewerTone),
    status: toUIStatus(session.state),
    createdAt: createdIso,
    updatedAt: updatedIso,
    questionsCount: session.plan
      ? session.plan.sections.reduce((acc, s) => acc + s.questions.length, 0)
      : undefined,
    consent: session.consent ?? resolvedConsent,
    accessibility: session.accessibility ?? input.accessibility,
    companyLeetCodeQuestions: session.companyLeetCodeQuestions,
    company_leetcode_questions: session.company_leetcode_questions,
  };
}

export async function deleteInterview(
  id: string,
  scope?: DeleteInterviewScope
): Promise<boolean> {
  const result = await apiDeleteInterview(id, scope);
  return asBoolean(result.success, true);
}

export async function getInterviewReport(
  interviewId: string
): Promise<UIInterviewReport | null> {
  try {
    const raw = await fetchInterviewReportRaw(interviewId);
    return normalizeBackendReportToUIReport(raw, interviewId);
  } catch (err) {
    if (err instanceof InterviewApiError && err.status === 404) {
      return null;
    }
    throw err;
  }
}

async function resolveTurnIdForQuestion(
  interviewId: string,
  questionId: string
): Promise<string> {
  if (questionId.startsWith('turn_')) {
    return questionId;
  }
  const cached = questionToTurnCache.get(`${interviewId}:${questionId}`);
  if (cached) {
    return cached;
  }
  try {
    const rawStatus = await fetchInterviewStatusRaw(interviewId);
    const live = normalizeInterviewSession(rawStatus);
    for (const turn of live.turns) {
      cacheTurnMapping(interviewId, turn.question_id, turn.turn_id);
      if (turn.question_id === questionId || turn.turn_id === questionId) {
        return turn.turn_id;
      }
    }
    if (live.current_turn) {
      cacheTurnMapping(
        interviewId,
        live.current_turn.question_id,
        live.current_turn.turn_id
      );
      if (
        live.current_turn.question_id === questionId ||
        live.current_turn.turn_id === questionId
      ) {
        return live.current_turn.turn_id;
      }
    }
  } catch {
    // Fall back to questionId if session status is unavailable
  }
  return questionId;
}

export async function replayQuestion(
  interviewId: string,
  questionId: string,
  newAnswer: string
): Promise<ReplayQuestionResult> {
  const turnId = await resolveTurnIdForQuestion(interviewId, questionId);
  const raw = await apiReplayTurn(interviewId, turnId, {
    turn_id: turnId,
    transcript_or_text: newAnswer,
  });

  const evalRec = isRecord(raw.evaluation) ? raw.evaluation : null;
  const previousScore = asNumber(
    raw.previousScore ?? raw.previous_score ?? raw.attempt_1_score,
    0
  );
  const newScore = asNumber(
    raw.score ??
      raw.new_score ??
      raw.attempt_2_score ??
      raw.weighted_score ??
      evalRec?.weighted_score,
    previousScore
  );
  const scoreLabel = asString(
    raw.scoreLabel ??
      raw.score_label ??
      raw.attempt_2_band ??
      raw.readiness_band ??
      evalRec?.readiness_band,
    scoreToLabel(newScore)
  );
  const feedback = asString(
    raw.feedback ?? raw.notes ?? raw.comparison_summary,
    'Revised answer evaluated against rubric criteria.'
  );

  return {
    score: newScore,
    scoreLabel,
    feedback,
    previousScore,
  };
}

export function calculateHubStatistics(sessions: UIInterviewSession[]): HubStatistics {
  const completedWithBand = sessions.filter(
    (s): s is UIInterviewSession & { readinessBand: UIReadinessBand } =>
      s.status === 'completed' && Boolean(s.readinessBand && s.readinessBand in READINESS_BANDS)
  );
  if (completedWithBand.length === 0) {
    return {
      totalInterviews: sessions.length,
      averageReadinessBand: null,
      strongSkills: [],
      areasToPractice: [],
    };
  }

  let totalLevel = 0;
  for (const s of completedWithBand) {
    totalLevel += READINESS_BANDS[s.readinessBand].level;
  }

  const avgLevel = Math.round(totalLevel / completedWithBand.length);
  let averageReadinessBand: UIReadinessBand = 'developing';
  if (avgLevel >= 3) averageReadinessBand = 'strong_for_level';
  else if (avgLevel === 2) averageReadinessBand = 'interview_capable';
  else if (avgLevel === 1) averageReadinessBand = 'developing';
  else averageReadinessBand = 'needs_foundations';

  return {
    totalInterviews: sessions.length,
    averageReadinessBand,
    strongSkills: [],
    areasToPractice: [],
  };
}
