/**
 * AI Interview Module TypeScript Types
 * =====================================
 * Strict TypeScript interfaces and types (zero `any`) aligned with FastAPI
 * backend Pydantic v2 models (`backend/models/interview.py`) and UI consumers.
 */

// ── Canonical Backend Modes, States, Personas & Bands ────────────────────────

export type InterviewMode =
  | 'full_mock'
  | 'technical_screening'
  | 'dsa'
  | 'system_design'
  | 'behavioral'
  | 'hiring_manager'
  | 'hr_screening'
  | 'sales_case';

export type InterviewType =
  | 'full_mock'
  | 'technical_screening'
  | 'dsa_round'
  | 'system_design'
  | 'behavioral'
  | 'hiring_manager'
  | 'hr_screening'
  | 'sales_or_case';

export type InterviewModeAlias = InterviewMode | InterviewType;

export type InterviewState =
  | 'created'
  | 'researching'
  | 'ready'
  | 'introduction'
  | 'resume_discussion'
  | 'behavioral'
  | 'role_technical'
  | 'coding_or_case'
  | 'candidate_questions'
  | 'completed'
  | 'evaluating'
  | 'report_ready'
  | 'paused'
  | 'disconnected'
  | 'speech_fallback'
  | 'research_degraded'
  | 'model_degraded'
  | 'cancelled'
  | 'failed';

export type InterviewStatus =
  | 'pending'
  | 'in_progress'
  | 'paused'
  | 'completed'
  | 'abandoned';

export type InterviewDuration = 15 | 30 | 45 | 60;

export type BackendDifficulty = 'realistic' | 'easy' | 'stretch';
export type InterviewDifficulty = 'realistic' | 'easier_practice' | 'stretch';
export type InterviewDifficultyAlias = BackendDifficulty | InterviewDifficulty;

export type InterviewInputMode = 'text' | 'voice' | 'mixed';
export type UIInterviewInputMode = 'text' | 'voice' | 'mixed';
export type DeleteInterviewScope = 'all' | 'audio' | 'transcripts';
export type AudioRetentionPolicy = 'none' | '7d' | '30d';
export type TranscriptRetentionPolicy = 'session' | '30d' | '90d' | 'forever';
export type SpeechPlaybackSpeed = 0.75 | 1.0 | 1.25 | 1.5;

export type ProgrammingLanguage =
  | 'python'
  | 'javascript'
  | 'typescript'
  | 'go'
  | 'java'
  | 'cpp';

export type BackendPersona =
  | 'supportive'
  | 'neutral'
  | 'concise_senior'
  | 'pressure';

export type UIInterviewerTone =
  | 'supportive'
  | 'neutral'
  | 'concise_senior'
  | 'pressure_simulation';

export type InterviewerTone = BackendPersona | UIInterviewerTone;

export type UIReadinessBand =
  | 'needs_foundations'
  | 'developing'
  | 'interview_capable'
  | 'strong_for_level';

export type BackendReadinessBand =
  | 'Needs foundations'
  | 'Developing'
  | 'Interview-capable'
  | 'Strong for expected level';

export type ReadinessBand =
  | 'ready'
  | 'almost_ready'
  | 'needs_work'
  | 'not_ready'
  | 'exceptional'
  | 'strong'
  | 'needs_practice'
  | UIReadinessBand
  | BackendReadinessBand;

export type ModelActionType =
  | 'ask_question'
  | 'ask_follow_up'
  | 'clarify'
  | 'wait'
  | 'advance'
  | 'pause'
  | 'end';

// ── DSA & Code Execution Contracts ───────────────────────────────────────────

/**
 * Client-side DSA test case contract.
 * Holds only visible or user-authored custom test cases; hidden test cases and
 * expectations remain server-only and are reported via `hidden_passed`/`hidden_total`.
 */
export interface DSATestCase {
  input: string;
  expected_output?: string;
  is_hidden?: boolean;
  description?: string;
  actual_output?: string;
  passed?: boolean;
  runtime_ms?: number;
}

export interface DSAProblemExample {
  input: string;
  output: string;
  explanation?: string;
}

export interface DSAProblem {
  id?: string;
  title: string;
  difficulty: 'Easy' | 'Medium' | 'Hard';
  description: string;
  examples: DSAProblemExample[];
  constraints: string[];
  hints: string[];
  edge_cases?: string[];
  starter_code?: Record<string, string>;
  test_cases: DSATestCase[];
}

export interface TestResultItem {
  test_case_id?: string;
  test_index?: number;
  input: string;
  expected_output?: string;
  actual_output: string;
  expected?: string;
  actual?: string;
  passed: boolean;
  is_hidden?: boolean;
  execution_time_ms?: number;
  runtime_ms?: number;
  error_message?: string;
  error?: string;
}

export interface CodeRunResult {
  id?: string;
  session_id?: string;
  turn_id?: string | null;
  problem_id?: string;
  language?: string;
  is_submission?: boolean;
  compile_ok?: boolean;
  compile_output?: string;
  visible_passed?: number;
  visible_total?: number;
  hidden_passed?: number;
  hidden_total?: number;
  stdout: string;
  stderr: string;
  exit_code: number;
  passed: boolean;
  total_tests: number;
  passed_tests: number;
  test_results?: TestResultItem[];
  results?: TestResultItem[];
  execution_time_ms?: number;
  runtime_ms?: number;
  memory_usage_bytes?: number;
  memory_kb?: number;
  compile_error?: string;
  error?: string | null;
  error_summary?: string | null;
  sandbox_backend?: string;
  created_at?: string;
}

export type TestCaseResult = TestResultItem;
export type CodeExecutionResult = CodeRunResult;

export interface BackendCodeRunResponse {
  id: string;
  session_id: string;
  turn_id?: string | null;
  username?: string | null;
  problem_id: string;
  language: string;
  source_code: string;
  is_submission: boolean;
  compile_ok: boolean;
  compile_output: string;
  visible_passed: number;
  visible_total: number;
  hidden_passed: number;
  hidden_total: number;
  runtime_ms: number;
  memory_kb: number;
  stated_time_complexity?: string | null;
  stated_space_complexity?: string | null;
  approach_explanation?: string | null;
  error_summary?: string | null;
  sandbox_backend: string;
  created_at: string;
  stdout?: string;
  stderr?: string;
  exit_code?: number;
  passed?: boolean;
  total_tests?: number;
  passed_tests?: number;
  test_results?: TestResultItem[];
  results?: TestResultItem[];
  error?: string | null;
}

// ── Plan, Question, Turn & Live Session Contracts ────────────────────────────

export interface InterviewQuestion {
  id: string;
  section: string;
  title: string;
  question_text: string;
  context?: string;
  expected_key_points?: string[];
  rubric?: Record<string, string>;
  time_limit_seconds?: number;
  max_follow_ups?: number;
  hints?: string[];
  follow_up_rules?: string[];
  dsa_problem?: DSAProblem | null;
}

export type QuestionCard = InterviewQuestion;

export interface InterviewSection {
  id: string;
  name: string;
  title: string;
  duration_minutes: number;
  questions: InterviewQuestion[];
  is_completed: boolean;
}

export interface CompetencyItem {
  name: string;
  weight: number;
  description: string;
}

export interface SectionAllocation {
  section_name: string;
  time_allocated_minutes: number;
  target_questions: number;
}

export interface InterviewPlan {
  plan_id: string;
  session_id: string;
  mode: InterviewMode | string;
  role_title: string;
  company_name: string;
  total_duration_minutes: number;
  sections: InterviewSection[];
  competency_matrix?: CompetencyItem[];
  section_allocations?: SectionAllocation[];
  company_leetcode_links?: LeetCodeRecommendation[];
  plan_version?: string;
  prompt_version?: string;
  model_id?: string;
  metadata?: Record<string, unknown>;
}

export interface InterviewTurn {
  turn_id: string;
  turn_index: number;
  section: string;
  question_id: string;
  action: ModelActionType | string;
  interviewer_prompt: string;
  candidate_response?: string | null;
  candidate_code?: string | null;
  transcript_confidence?: number | null;
  low_confidence_flag?: boolean;
  follow_up_count?: number;
  hint_level?: number;
  hints_given?: string[];
  started_at: number;
  ended_at?: number | null;
  evaluation_notes?: Record<string, unknown> | null;
  audio_url?: string;
}

export type TurnState = InterviewTurn;

export interface BackendInterviewTurnResponse {
  id: string;
  session_id: string;
  username?: string | null;
  question_id: string;
  turn_index: number;
  section_name: string;
  spoken_text: string;
  displayed_text: string;
  question_type: string;
  time_limit_seconds: number;
  candidate_transcript?: string | null;
  transcript_confidence: number;
  transcription_flagged_by_user: boolean;
  candidate_code?: string | null;
  candidate_diagram_text?: string | null;
  clarification_requests: string[];
  hints_given: string[];
  follow_up_questions: string[];
  evaluation_status: string;
  source_references: Array<Record<string, unknown>>;
  started_at: string;
  submitted_at?: string | null;
}

export interface SessionEvent {
  event_id: string;
  session_id: string;
  event_type: string;
  timestamp: number;
  data: Record<string, unknown>;
}

export interface CompanyLeetCodeQuestion {
  problem_number?: number;
  title: string;
  slug: string;
  url: string;
  difficulty: 'Easy' | 'Medium' | 'Hard' | string;
  topic: string;
  role_relevance?: string;
  source_basis?: string;
  verified_via?: string;
}

export interface InterviewSession {
  session_id: string;
  id?: string;
  user_id?: string | null;
  username?: string | null;
  job_id?: string | null;
  resume_version_id?: string | null;
  application_id?: string | null;
  role_title: string;
  company_name: string;
  mode: InterviewMode | string;
  interview_mode?: InterviewMode | string;
  duration_minutes?: number;
  difficulty?: InterviewDifficultyAlias | string;
  input_mode?: InterviewInputMode | string;
  programming_language?: ProgrammingLanguage | string;
  tone?: InterviewerTone;
  persona?: BackendPersona | string;
  voice_enabled?: boolean;
  state: InterviewState | string;
  previous_state?: string | null;
  prior_state?: string | null;
  current_section?: string | null;
  plan?: InterviewPlan | null;
  current_section_index: number;
  current_question_index: number;
  current_turn?: InterviewTurn | null;
  turns: InterviewTurn[];
  created_at: number;
  updated_at: number;
  created_at_iso?: string;
  updated_at_iso?: string;
  started_at?: string | null;
  ended_at?: string | null;
  expires_at?: number;
  paused_at?: number | null;
  total_paused_duration_seconds?: number;
  elapsed_active_seconds?: number;
  is_degraded?: boolean;
  degraded_flags?: string[];
  consent?: ConsentSettings;
  accessibility?: AccessibilitySettings;
  company_leetcode_questions?: CompanyLeetCodeQuestion[];
  companyLeetCodeQuestions?: CompanyLeetCodeQuestion[];
  company_leetcode_links?: LeetCodeRecommendation[];
  metadata?: Record<string, unknown>;
}

export type InterviewSessionStatus = InterviewSession;

export interface HintResponse {
  hint: string;
  hint_text: string;
  hint_level: number;
  hints_given?: string[];
  turn?: InterviewTurn | null;
  session?: InterviewSession;
}

export type QuestionHintResponse = HintResponse;

export interface BackendInterviewSessionResponse {
  id: string;
  username: string;
  job_id?: string | null;
  resume_version_id?: string | null;
  application_id?: string | null;
  interview_mode: string;
  duration_minutes: number;
  difficulty: string;
  input_mode: string;
  voice_enabled: boolean;
  programming_language: string;
  persona: string;
  language: string;
  accessibility: Record<string, unknown>;
  state: string;
  prior_state?: string | null;
  degraded_flags: string[];
  current_section?: string | null;
  current_turn_index: number;
  token_budget_used: number;
  started_at?: string | null;
  ended_at?: string | null;
  created_at: string;
  updated_at: string;
  role_title?: string;
  company_name?: string;
  job_title?: string;
  company_leetcode_questions?: CompanyLeetCodeQuestion[];
}

// ── Backend Evaluation, Report & History Contracts ───────────────────────────

export interface RubricScoreItem {
  category: string;
  dimension?: string;
  score: number;
  max_score: number;
  weight?: number;
  feedback: string;
  not_scorable?: boolean;
  strengths?: string[];
  improvements?: string[];
}

export interface InterviewEvaluation {
  overall_score: number;
  readiness_band: ReadinessBand;
  summary: string;
  rubric_scores: RubricScoreItem[];
  key_strengths: string[];
  areas_for_improvement: string[];
  suggested_actions?: string[];
  evaluated_at?: string;
}

export interface CodeSubmissionItem {
  question_id: string;
  language: string;
  code: string;
  passed: boolean;
  results?: CodeRunResult;
}

export interface InterviewReport {
  session_id: string;
  id?: string;
  job_id?: string | null;
  role_title: string;
  company_name: string;
  mode: InterviewMode | string;
  completed_at: string;
  duration_minutes: number;
  overall_score: number;
  readiness_band: ReadinessBand;
  evaluation: InterviewEvaluation;
  transcript: InterviewTurn[];
  code_submissions?: CodeSubmissionItem[];
  action_items: string[];
  company_leetcode_questions?: CompanyLeetCodeQuestion[];
  companyLeetCodeQuestions?: CompanyLeetCodeQuestion[];
  company_leetcode_links?: LeetCodeRecommendation[];
}

export interface BackendInterviewReportResponse {
  id: string;
  session_id: string;
  username?: string | null;
  role_title?: string;
  company_name?: string;
  mode?: string;
  readiness_band: BackendReadinessBand | UIReadinessBand | string;
  overall_readiness_band?: string;
  overall_score?: number | null;
  overall_confidence?: string;
  summary_headline?: string;
  executive_summary?: string;
  section_scores: Record<string, number | Record<string, unknown>>;
  strongest_evidence: Array<string | Record<string, unknown>>;
  biggest_gaps: Array<string | Record<string, unknown>>;
  question_feedback?: Array<Record<string, unknown>>;
  question_cards?: Array<Record<string, unknown>>;
  seven_day_plan?: Array<Record<string, unknown>>;
  practice_plan_7day?: Array<Record<string, unknown>>;
  resume_profile_suggestions?: Array<Record<string, unknown>>;
  resume_suggestions?: Array<Record<string, unknown>>;
  leetcode_practice_links?: Array<Record<string, unknown>>;
  leetcode_recommendations?: Array<Record<string, unknown>>;
  company_leetcode_questions?: Array<Record<string, unknown>>;
  source_summary?: Array<Record<string, unknown>>;
  limitations?: string[];
  limitations_and_disclaimer?: string;
  replay_deltas?: Array<Record<string, unknown>>;
  report_version?: string;
  prompt_version?: string;
  rubric_version?: string;
  evaluator_version?: string;
  generated_at?: string;
  created_at?: string;
}

export interface InterviewHistoryItem {
  session_id: string;
  id?: string;
  job_id?: string | null;
  job_title: string;
  company_name: string;
  mode: InterviewMode | string;
  interview_mode?: string;
  state: InterviewState | string;
  tone: InterviewerTone;
  persona?: string;
  difficulty?: string;
  input_mode?: string;
  programming_language?: string;
  score?: number | null;
  overall_score?: number | null;
  readiness_band?: ReadinessBand | null;
  created_at: string;
  completed_at?: string | null;
  ended_at?: string | null;
  duration_minutes?: number;
}

export interface BackendInterviewHistoryItem {
  id?: string;
  session_id?: string;
  username?: string | null;
  job_id?: string | null;
  job_title?: string | null;
  role_title?: string | null;
  company_name?: string | null;
  resume_version_id?: string | null;
  application_id?: string | null;
  interview_mode?: string;
  mode?: string;
  duration_minutes?: number;
  difficulty?: string;
  input_mode?: string | null;
  voice_enabled?: boolean | null;
  programming_language?: string | null;
  persona?: string | null;
  tone?: string | null;
  state: string;
  current_section?: string | null;
  current_turn_index?: number | null;
  readiness_band?: string | null;
  overall_score?: number | null;
  score?: number | null;
  started_at?: string | null;
  created_at: string;
  updated_at?: string | null;
  ended_at?: string | null;
  completed_at?: string | null;
  questions_count?: number | null;
}

// ── UI Hub, Wizard & Coaching Report Interfaces ──────────────────────────────

export interface ReadinessBandConfig {
  label: string;
  badgeClass: string;
  pillColor: string;
  description: string;
  level: number;
}

export interface SectionScore {
  name: string;
  score: number;
  maxScore: number;
  label: string;
  feedback: string;
}

export interface VerbatimEvidence {
  quote: string;
  context: string;
  whyStrong: string;
}

export interface GapItem {
  area: string;
  description: string;
  actionableGuidance: string;
  priority: 'high' | 'medium' | 'low';
}

export interface DSATestResult {
  visiblePassed: number;
  visibleTotal: number;
  hiddenPassed: number;
  hiddenTotal: number;
  runtimeMs: number;
  runtimePercentile: number;
  statedTimeComplexity: string;
  optimalTimeComplexity: string;
  statedSpaceComplexity: string;
  optimalSpaceComplexity: string;
}

export interface LeetCodeRecommendation {
  problem_number?: number;
  title: string;
  slug: string;
  url: string;
  leetcode_url?: string;
  difficulty: 'Easy' | 'Medium' | 'Hard';
  topics: string[];
  whyRecommended: string;
  source_basis?: string;
  verified_via?: string;
}

export interface PracticePlanDay {
  day: number;
  focusArea: string;
  objectives: string[];
  recommendedTasks: string[];
  leetCodeSlug?: string;
  leetcode_url?: string;
  problem_number?: number;
  source_basis?: string;
  reflectionPrompt: string;
}

export type DayPracticePlan = PracticePlanDay;

export interface ReplayHistoryEntry {
  answer: string;
  score: number;
  feedback: string;
  replayedAt: string;
}

export interface QuestionReview {
  id: string;
  turnId?: string;
  questionNumber: number;
  category: string;
  prompt: string;
  candidateAnswer: string;
  rubricCriteria: string[];
  score: number;
  scoreLabel: string;
  evaluatorFeedback: string;
  modelAnswer: string;
  dsaResult?: DSATestResult;
  replayHistory?: ReplayHistoryEntry[];
}

export interface UIInterviewReport {
  id: string;
  interviewId: string;
  readinessBand: UIReadinessBand;
  summaryHeadline: string;
  executiveSummary: string;
  sectionScores: SectionScore[];
  strongestEvidence: VerbatimEvidence[];
  biggestGaps: GapItem[];
  questions: QuestionReview[];
  dsaOverall?: DSATestResult;
  leetCodeRecommendations: LeetCodeRecommendation[];
  companyLeetCodeQuestions?: CompanyLeetCodeQuestion[];
  company_leetcode_questions?: CompanyLeetCodeQuestion[];
  company_leetcode_links?: LeetCodeRecommendation[];
  sevenDayPlan: PracticePlanDay[];
  replayDeltas?: AttemptComparisonItem[];
  sourceSummary?: SourceEvidenceItem[];
  limitations?: string[];
  createdAt: string;
}

export interface UIInterviewSession {
  id: string;
  jobId: string;
  jobTitle: string;
  companyName: string;
  resumeVersionId?: string;
  resumeTextSnippet?: string;
  interviewType: InterviewType;
  duration: InterviewDuration;
  difficulty: InterviewDifficulty;
  inputMode: UIInterviewInputMode;
  programmingLanguage: ProgrammingLanguage;
  interviewerTone: UIInterviewerTone;
  status: InterviewStatus;
  createdAt: string;
  updatedAt: string;
  completedAt?: string;
  readinessBand?: UIReadinessBand;
  overallScore?: number;
  reportId?: string;
  questionsCount?: number;
  consent?: ConsentSettings;
  accessibility?: AccessibilitySettings;
  companyLeetCodeQuestions?: CompanyLeetCodeQuestion[];
  company_leetcode_questions?: CompanyLeetCodeQuestion[];
  company_leetcode_links?: LeetCodeRecommendation[];
}

export interface CreateInterviewInput {
  jobId: string;
  jobTitle: string;
  companyName: string;
  resumeVersionId?: string;
  resumeText?: string;
  interviewType: InterviewType;
  duration: InterviewDuration;
  difficulty: InterviewDifficulty;
  inputMode: UIInterviewInputMode;
  programmingLanguage: ProgrammingLanguage;
  interviewerTone: UIInterviewerTone;
  agreedToTerms: boolean;
  acknowledgedSimulation: boolean;
  consent?: Partial<ConsentSettings>;
  accessibility?: AccessibilitySettings;
}

export interface HubStatistics {
  totalInterviews: number;
  averageReadinessBand: UIReadinessBand | null;
  strongSkills: string[];
  areasToPractice: string[];
}

// ── Phase 4–7 Contracts: Consent, Speech, Sources, Analytics & Calibration ───

export interface ConsentSettings {
  mic_consent: boolean;
  recording_consent: boolean;
  audio_retention_policy: AudioRetentionPolicy;
  transcript_retention_policy: TranscriptRetentionPolicy;
}

export interface ConsentResponse extends ConsentSettings {
  id?: string;
  session_id: string;
  consented_at?: string;
  revoked_at?: string | null;
}

export interface AccessibilitySettings {
  captions_enabled?: boolean;
  extended_timers?: boolean;
  timer_multiplier?: number;
  high_contrast?: boolean;
  reduce_motion?: boolean;
  playback_speed?: SpeechPlaybackSpeed;
  [key: string]: unknown;
}

export interface SpeechTokenResponse {
  token: string;
  ws_url: string;
  asr_ws_url: string;
  tts_supported: boolean;
  expires_in_seconds: number;
  mode: InterviewInputMode | string;
}

export interface AudioUploadResponse {
  asset_id: string;
  session_id: string;
  turn_id: string;
  duration_ms: number;
  mime_type: string;
  encrypted: boolean;
  retention_policy?: AudioRetentionPolicy;
  created_at?: string;
}

export type SourceConfidenceLabel = 'High' | 'Medium' | 'Low' | 'Generated';
export type SourceDateKind =
  | 'publication'
  | 'claimed_interview'
  | 'search_engine'
  | 'unknown';

export interface SourceEvidenceItem {
  id?: string;
  session_id?: string;
  source_id: string;
  provider: string;
  source_type: string;
  url?: string | null;
  title?: string | null;
  author_or_community?: string | null;
  published_at?: string | null;
  claimed_interview_at?: string | null;
  date_kind: SourceDateKind | string;
  short_excerpt?: string | null;
  confidence_score: number;
  confidence_label: SourceConfidenceLabel;
  interview_stage?: string | null;
  company?: string | null;
  role?: string | null;
  location?: string | null;
  retrieved_at?: string;
  usage_permission?: string;
  removal_status?: string;
}

export interface AnalyticsTrajectoryPoint {
  session_id: string;
  date: string;
  score: number;
  readiness_band?: string;
  role_title?: string;
  job_title?: string;
  company_name?: string;
  mode?: string;
  interview_mode?: string;
}

export interface DimensionAnalyticsItem {
  dimension: string;
  dimension_name: string;
  attempts_count: number;
  sessions_count: number;
  first_score: number;
  latest_score: number;
  average_score: number;
  trajectory_delta: number;
  trend: 'improving' | 'declining' | 'stable' | string;
}

export interface PriorityCompetencyItem {
  dimension: string;
  dimension_name: string;
  average_score: number | null;
  latest_score: number | null;
  trajectory_delta: number;
  priority: 'High' | 'Medium' | 'Low' | string;
  recommended_focus: string;
}

export interface AnalyticsSevenDayPlanDay {
  day: number;
  competency: string;
  theme: string;
  objective: string;
  drill: string;
}

export interface AnalyticsReplayTurnItem {
  session_id: string;
  turn_id?: string | null;
  question_id?: string | null;
  attempts_count: number;
  original_score: number;
  replay_score: number;
  delta: number;
}

export interface AnalyticsReplaySummary {
  replayed_turns_count: number;
  total_replay_attempts: number;
  improved_turns_count: number;
  average_improvement_delta: number;
  replayed_turns?: AnalyticsReplayTurnItem[];
}

export interface CohortBenchmarkEntry {
  cohort: string;
  sample_size: number | null;
  count: number | null;
  sample_size_bucket?: string;
  sample_size_threshold: number;
  sample_size_sufficient: boolean;
  comparative_claims_allowed: boolean;
  disclaimer: string | null;
  readiness_band_distribution: Record<string, number>;
  mean_overall_score: number | null;
  median_overall_score: number | null;
  p25_score: number | null;
  p75_score: number | null;
  comparative_summary: string | null;
}

export interface CohortBenchmark {
  cohort_by: string;
  total_consented_sessions: number | null;
  sample_size_bucket?: string;
  excluded_opt_out_users_count: number;
  sample_size_threshold: number;
  sample_size_sufficient: boolean;
  has_insufficient_sample: boolean;
  comparative_claims_allowed: boolean;
  disclaimer: string | null;
  mean_overall_score?: number | null;
  median_overall_score?: number | null;
  p25_score?: number | null;
  p75_score?: number | null;
  readiness_band_distribution?: Record<string, number>;
  comparative_summary?: string | null;
  cohorts: Record<string, CohortBenchmarkEntry>;
}

export interface CandidateAnalyticsSummary {
  total_sessions: number;
  average_score: number;
  overall_trajectory_delta?: number | null;
  strong_dimensions: DimensionAnalyticsItem[];
  weak_dimensions: DimensionAnalyticsItem[];
  dimension_trajectories: DimensionAnalyticsItem[];
  priority_competencies: PriorityCompetencyItem[];
  seven_day_priority_plan: AnalyticsSevenDayPlanDay[];
  replay_summary: AnalyticsReplaySummary;
  cohort_benchmark: CohortBenchmark | null;
  trajectory: AnalyticsTrajectoryPoint[];
  replays_completed: number;
  avg_replay_delta: number;
  cohort_sample_disclaimer: string;
  analytics_opt_out?: boolean;
}

export interface HumanReviewPayload {
  human_dimension_scores: Record<string, number>;
  human_weighted_score: number;
  notes?: string;
}

export interface HumanReviewResponse extends HumanReviewPayload {
  id?: string;
  session_id: string;
  turn_id: string;
  ai_weighted_score?: number | null;
  agreement_delta?: number | null;
  reviewed_at?: string;
}

export interface CalibrationDimensionAlignment {
  ai_avg: number;
  human_avg: number;
  mae: number;
  count: number;
}

export interface CalibrationBreakdownMetrics {
  review_count: number;
  mean_absolute_error: number;
  exact_within_0_5_rate: number;
  pearson_correlation: number | null;
  band_agreement_rate: number | null;
  sample_size_sufficient?: boolean;
}

export interface CalibrationDriftAlert {
  code: string;
  severity: 'critical' | 'warning' | 'info';
  message: string;
  question_type?: string;
  version_key?: string;
}

export interface CalibrationSummary {
  review_count: number;
  total_reviews: number;
  mean_absolute_error: number;
  exact_within_0_5_rate: number;
  within_half_point_rate: number;
  pearson_correlation: number | null;
  band_agreement_rate: number | null;
  sample_size_sufficient: boolean;
  sample_size_threshold: number;
  mae_alert_threshold: number;
  alerts: CalibrationDriftAlert[];
  dimension_alignment: Record<string, CalibrationDimensionAlignment>;
  by_question_type: Record<string, CalibrationBreakdownMetrics>;
  by_rubric_version: Record<string, CalibrationBreakdownMetrics>;
  by_prompt_version: Record<string, CalibrationBreakdownMetrics>;
  by_evaluator_version: Record<string, CalibrationBreakdownMetrics>;
  by_version_pair: Record<string, CalibrationBreakdownMetrics>;
  recent_reviews?: Array<{
    session_id: string;
    turn_id: string;
    ai_score: number;
    human_score: number;
    delta: number;
    notes?: string;
    reviewed_at: string;
  }>;
  calibration_status?: string;
  disclaimer?: string | null;
}

export interface AttemptComparisonItem {
  turn_id: string;
  question_id: string;
  question_title: string;
  original_score: number;
  replay_score: number;
  delta: number;
  improved_dimensions: string[];
}

export type InterviewWsEvent =
  | {
      type: 'transcript.interim';
      text: string;
      confidence?: number;
      turn_id?: string;
      timestamp?: number;
    }
  | {
      type: 'transcript.final';
      text: string;
      confidence?: number;
      low_confidence?: boolean;
      turn_id?: string;
      timestamp?: number;
    }
  | {
      type: 'tts.audio';
      audio_base64?: string;
      audio_url?: string;
      mime_type?: string;
      text?: string;
      turn_id?: string;
      sample_rate?: number;
      is_final?: boolean;
    }
  | {
      type: 'tts.stop';
      reason?: string;
      turn_id?: string;
    }
  | {
      type: 'speech.low_confidence';
      confidence: number;
      text?: string;
      threshold?: number;
      turn_id?: string;
      message?: string;
    }
  | {
      type: 'speech.fallback';
      reason: string;
      fallback_mode?: 'text' | 'browser_tts';
      message?: string;
    }
  | {
      type: 'state.sync';
      state: InterviewState | string;
      current_section?: string | null;
      current_turn?: InterviewTurn | null;
      elapsed_active_seconds?: number;
      is_paused?: boolean;
      playback_speed?: SpeechPlaybackSpeed | number;
    }
  | {
      type: 'error';
      code?: string;
      message: string;
      recoverable?: boolean;
    };

// ── Strict FastAPI Request Contracts (`ConfigDict(extra="forbid")`) ──────────

export interface CreateInterviewRequest {
  job_id?: string | null;
  resume_version_id?: string | null;
  application_id?: string | null;
  interview_mode: InterviewMode;
  duration_minutes: InterviewDuration;
  difficulty: BackendDifficulty;
  input_mode: InterviewInputMode;
  programming_language: string;
  persona: BackendPersona;
  language: string;
  voice_enabled: boolean;
  accessibility_options: Record<string, unknown>;
  mic_consent?: boolean;
  recording_consent?: boolean;
  audio_retention_policy?: AudioRetentionPolicy;
  transcript_retention_policy?: TranscriptRetentionPolicy;
  role_title?: string;
  company_name?: string;
}

export interface SubmitAnswerRequest {
  question_id: string;
  transcript_or_text: string;
  transcription_confidence: number;
  flagged_transcription: boolean;
  candidate_code?: string | null;
  candidate_diagram?: string | null;
  is_clarification: boolean;
  request_hint: boolean;
}

export interface CodeRunRequest {
  problem_id: string;
  language: string;
  source_code: string;
  is_submission: boolean;
  custom_tests?: Array<Record<string, unknown>> | null;
  stated_time_complexity?: string | null;
  stated_space_complexity?: string | null;
  approach_explanation?: string | null;
}

export interface ReplayTurnRequest {
  turn_id: string;
  transcript_or_text: string;
  candidate_code?: string | null;
}

export type ConsentUpdateRequest = ConsentSettings;

export interface TranscriptFlagRequest {
  turn_id: string;
  corrected_text?: string | null;
  flag_reason: string;
}

// ── Flexible Frontend Payloads (Normalized Before Sending) ───────────────────

export interface CreateInterviewPayload {
  job_id?: string | null;
  application_id?: string | null;
  resume_version_id?: string | null;
  resume_id?: string | null;
  interview_mode?: InterviewModeAlias;
  mode?: InterviewModeAlias;
  duration_minutes?: InterviewDuration | number;
  difficulty?: InterviewDifficultyAlias;
  input_mode?: InterviewInputMode;
  programming_language?: ProgrammingLanguage | string;
  persona?: InterviewerTone;
  tone?: InterviewerTone;
  language?: string;
  voice_enabled?: boolean;
  accessibility_options?: AccessibilitySettings;
  accessibility?: AccessibilitySettings;
  consent?: Partial<ConsentSettings>;
  mic_consent?: boolean;
  recording_consent?: boolean;
  audio_retention_policy?: AudioRetentionPolicy;
  transcript_retention_policy?: TranscriptRetentionPolicy;
  role_title?: string;
  company_name?: string;
  focus_areas?: string[];
  custom_notes?: string;
}

export interface SubmitAnswerPayload {
  question_id?: string;
  turn_id?: string;
  transcript_or_text?: string;
  response_text?: string;
  transcription_confidence?: number;
  confidence?: number;
  flagged_transcription?: boolean;
  candidate_code?: string | null;
  candidate_diagram?: string | null;
  is_clarification?: boolean;
  request_hint?: boolean;
  audio_base64?: string;
  time_taken_seconds?: number;
}

export interface CodeRunPayload {
  problem_id?: string;
  question_id?: string;
  language: string;
  source_code?: string;
  code?: string;
  custom_input?: string;
  custom_tests?: Array<Record<string, unknown>>;
  test_cases?: DSATestCase[];
  is_submission?: boolean;
  stated_time_complexity?: string | null;
  stated_space_complexity?: string | null;
  approach_explanation?: string | null;
}

export interface ReplayTurnPayload {
  turn_id?: string;
  transcript_or_text?: string;
  candidate_code?: string | null;
  voice_speed?: number;
  audio_format?: 'mp3' | 'wav';
}

export interface ReplayQuestionResult {
  score: number;
  scoreLabel: string;
  feedback: string;
  previousScore: number;
}

export interface ClarifyResponse {
  clarification?: string;
  response?: string;
  content?: string;
  answer?: string;
  interviewer_prompt?: string;
  spoken_text?: string;
}

// ── SSE & Preparation Timeline Contracts ─────────────────────────────────────

export interface InterviewSSEEvent {
  event_id?: string;
  session_id?: string;
  event_type:
    | 'state_change'
    | 'interviewer_speaking'
    | 'candidate_speaking'
    | 'turn_completed'
    | 'hint_revealed'
    | 'timer_tick'
    | 'model_degraded'
    | 'model_degraded_status'
    | 'session_paused'
    | 'session_resumed'
    | 'low_confidence_detected'
    | 'timer_expired'
    | 'prep_completed'
    | 'state_ready'
    | 'prep.progress'
    | 'prep.ready'
    | 'turn.updated'
    | 'eval.completed'
    | 'error'
    | string;
  timestamp?: number;
  data: Record<string, unknown>;
}

export interface PrepEvent {
  id: string;
  phase:
    | 'audio_check'
    | 'privacy_competency'
    | 'interviewer_intro'
    | 'tell_me_about_yourself'
    | 'resume_prep';
  title: string;
  detail: string;
  timestamp: number;
  completed: boolean;
}
