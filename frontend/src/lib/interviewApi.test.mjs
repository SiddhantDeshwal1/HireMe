import test, { beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcDir = path.resolve(__dirname, '..');

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith('@/')) {
      const base = path.join(srcDir, specifier.slice(2));
      for (const candidate of [
        `${base}.ts`,
        `${base}.tsx`,
        `${base}.mts`,
        `${base}.js`,
        `${base}.mjs`,
        path.join(base, 'index.ts'),
      ]) {
        if (existsSync(candidate)) {
          return nextResolve(pathToFileURL(candidate).href, context);
        }
      }
    }
    return nextResolve(specifier, context);
  },
});

const { clearAccessToken, authenticateAccount } = await import('./auth.ts');
const {
  DEFAULT_DSA_PROBLEM,
  InterviewApiError,
  buildCodeRunRequest,
  fetchCalibrationDashboard,
  fetchCandidateAnalytics,
  normalizeCodeRunResult,
  requestQuestionHint,
  runCode,
} = await import('./interviewApi.ts');

const originalFetch = globalThis.fetch;
const originalWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
const stored = new Map();
const tokenKey = 'hireme_access_token_v1';

const jsonResponse = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

Object.defineProperty(globalThis, 'window', { configurable: true, value: {} });
Object.defineProperty(globalThis, 'localStorage', {
  configurable: true,
  value: {
    getItem: (key) => stored.get(key) ?? null,
    setItem: (key, value) => stored.set(key, String(value)),
    removeItem: (key) => stored.delete(key),
  },
});

beforeEach(async () => {
  clearAccessToken();
  stored.clear();
  stored.set(tokenKey, 'jwt.login.token');
  globalThis.fetch = async () => {
    throw new Error('Unexpected network call in unit test');
  };
});

after(() => {
  clearAccessToken();
  globalThis.fetch = originalFetch;
  if (originalWindow) Object.defineProperty(globalThis, 'window', originalWindow);
  else delete globalThis.window;
  if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage);
  else delete globalThis.localStorage;
});

test('fetchCandidateAnalytics parses DimensionAnalyticsItem[], trajectory aliases, and suppressed <20 cohort benchmarks', async () => {
  let seenAuth = '';
  globalThis.fetch = async (url, options) => {
    assert.ok(url.endsWith('/api/v1/interviews/analytics'));
    seenAuth = options?.headers?.Authorization ?? '';
    return jsonResponse({
      total_sessions: 3,
      average_score: 3.1,
      overall_trajectory_delta: 0.65,
      strong_dimensions: [
        {
          dimension: 'system_design',
          dimension_name: 'System Design',
          attempts_count: 4,
          sessions_count: 3,
          first_score: 2.8,
          latest_score: 3.6,
          average_score: 3.25,
          trajectory_delta: 0.8,
          trend: 'improving',
        },
      ],
      weak_dimensions: [
        {
          dimension: 'complexity_analysis',
          dimension_name: 'Complexity Analysis',
          attempts_count: 3,
          sessions_count: 2,
          first_score: 2.2,
          latest_score: 2.1,
          average_score: 2.15,
          trajectory_delta: -0.1,
          trend: 'declining',
        },
      ],
      dimension_trajectories: [
        {
          dimension: 'system_design',
          dimension_name: 'System Design',
          attempts_count: 4,
          sessions_count: 3,
          first_score: 2.8,
          latest_score: 3.6,
          average_score: 3.25,
          trajectory_delta: 0.8,
          trend: 'improving',
        },
      ],
      priority_competencies: [
        {
          dimension: 'complexity_analysis',
          dimension_name: 'Complexity Analysis',
          average_score: 2.15,
          latest_score: 2.1,
          trajectory_delta: -0.1,
          priority: 'High',
          recommended_focus: 'State Big-O before coding.',
        },
      ],
      seven_day_priority_plan: [
        {
          day: 1,
          competency: 'complexity_analysis',
          theme: 'Asymptotic Analysis',
          objective: 'Analyze time & space bounds accurately',
          drill: 'Annotate 3 solutions with tight Big-O proofs',
        },
      ],
      replay_summary: {
        replayed_turns_count: 2,
        total_replay_attempts: 3,
        improved_turns_count: 2,
        average_improvement_delta: 0.55,
      },
      session_timeline: [
        {
          session_id: 'sess-1',
          created_at: '2026-11-01T10:00:00Z',
          overall_score: 2.7,
          readiness_band: 'Developing',
          job_title: 'Staff Backend Engineer',
          company_name: 'Stripe',
          interview_mode: 'full_mock',
        },
        {
          session_id: 'sess-2',
          created_at: '2026-11-05T10:00:00Z',
          overall_score: 3.35,
          readiness_band: 'Interview-capable',
          job_title: 'Senior Platform Engineer',
          company_name: 'Datadog',
          interview_mode: 'system_design',
        },
      ],
      aggregate_benchmark: {
        cohort_by: 'interview_mode',
        total_consented_sessions: null,
        sample_size_bucket: '<20',
        excluded_opt_out_users_count: 2,
        sample_size_threshold: 20,
        sample_size_sufficient: false,
        has_insufficient_sample: true,
        comparative_claims_allowed: false,
        disclaimer: 'Cohort statistics are suppressed until at least 20 consented sessions exist.',
        cohorts: {
          full_mock: {
            cohort: 'full_mock',
            sample_size: null,
            count: null,
            sample_size_bucket: '<20',
            sample_size_threshold: 20,
            sample_size_sufficient: false,
            comparative_claims_allowed: false,
            disclaimer: 'Suppressed (<20)',
            readiness_band_distribution: { Developing: 5 },
            mean_overall_score: 3.1,
            median_overall_score: 3.0,
            p25_score: 2.5,
            p75_score: 3.5,
            comparative_summary: 'Should be suppressed',
          },
        },
      },
    });
  };

  const result = await fetchCandidateAnalytics();
  assert.equal(seenAuth, 'Bearer jwt.login.token');
  assert.equal(result.total_sessions, 3);
  assert.equal(result.overall_trajectory_delta, 0.65);

  assert.equal(result.strong_dimensions.length, 1);
  assert.deepEqual(result.strong_dimensions[0], {
    dimension: 'system_design',
    dimension_name: 'System Design',
    attempts_count: 4,
    sessions_count: 3,
    first_score: 2.8,
    latest_score: 3.6,
    average_score: 3.25,
    trajectory_delta: 0.8,
    trend: 'improving',
  });

  assert.equal(result.weak_dimensions[0].dimension, 'complexity_analysis');
  assert.equal(result.weak_dimensions[0].trend, 'declining');
  assert.equal(result.dimension_trajectories.length, 1);
  assert.equal(result.priority_competencies[0].priority, 'High');
  assert.equal(result.seven_day_priority_plan[0].day, 1);
  assert.equal(result.replays_completed, 2);
  assert.equal(result.avg_replay_delta, 0.55);

  assert.equal(result.trajectory.length, 2);
  assert.equal(result.trajectory[0].job_title, 'Staff Backend Engineer');
  assert.equal(result.trajectory[0].role_title, 'Staff Backend Engineer');
  assert.equal(result.trajectory[0].interview_mode, 'full_mock');
  assert.equal(result.trajectory[0].mode, 'full_mock');
  assert.equal(result.trajectory[1].score, 3.35);

  assert.ok(result.cohort_benchmark);
  assert.equal(result.cohort_benchmark.sample_size_sufficient, false);
  assert.equal(result.cohort_benchmark.sample_size_threshold, 20);
  assert.equal(result.cohort_benchmark.total_consented_sessions, null);
  assert.equal(result.cohort_benchmark.sample_size_bucket, '<20');

  const cohort = result.cohort_benchmark.cohorts.full_mock;
  assert.equal(cohort.sample_size, null);
  assert.equal(cohort.mean_overall_score, null);
  assert.equal(cohort.median_overall_score, null);
  assert.equal(cohort.p25_score, null);
  assert.equal(cohort.p75_score, null);
  assert.equal(cohort.comparative_summary, null);
  assert.deepEqual(cohort.readiness_band_distribution, {});
});

test('fetchCalibrationDashboard preserves all calibration metrics, alerts, and version breakdowns without truncation', async () => {
  globalThis.fetch = async (url) => {
    assert.ok(url.endsWith('/api/v1/interviews/calibration'));
    return jsonResponse({
      review_count: 24,
      total_reviews: 24,
      mean_absolute_error: 0.54,
      exact_within_0_5_rate: 0.75,
      within_half_point_rate: 0.75,
      pearson_correlation: 0.84,
      band_agreement_rate: 0.875,
      sample_size_sufficient: true,
      sample_size_threshold: 20,
      mae_alert_threshold: 0.5,
      calibration_status: 'drift_alert',
      alerts: [
        {
          code: 'mae_threshold_exceeded',
          severity: 'critical',
          message: 'Overall MAE exceeds 0.5 threshold.',
        },
        {
          code: 'version_drift_mae_exceeded',
          severity: 'warning',
          version_key: 'v1.0|v2.0|eval-b',
          message: 'Prompt v2.0 drifted.',
        },
      ],
      dimension_alignment: {
        problem_solving: { ai_avg: 3.1, human_avg: 2.9, mae: 0.4, count: 24 },
      },
      by_question_type: {
        dsa: {
          review_count: 24,
          mean_absolute_error: 0.54,
          exact_within_0_5_rate: 0.75,
          pearson_correlation: 0.84,
          band_agreement_rate: 0.875,
          sample_size_sufficient: true,
        },
      },
      by_rubric_version: {
        'v1.0': {
          review_count: 24,
          mean_absolute_error: 0.54,
          exact_within_0_5_rate: 0.75,
          pearson_correlation: 0.84,
          band_agreement_rate: 0.875,
          sample_size_sufficient: true,
        },
      },
      by_prompt_version: {
        'v2.0': {
          review_count: 10,
          mean_absolute_error: 0.62,
          exact_within_0_5_rate: 0.6,
          pearson_correlation: null,
          band_agreement_rate: null,
          sample_size_sufficient: false,
        },
      },
      by_evaluator_version: {
        'eval-b': {
          review_count: 24,
          mean_absolute_error: 0.54,
          exact_within_0_5_rate: 0.75,
          pearson_correlation: 0.84,
          band_agreement_rate: 0.875,
          sample_size_sufficient: true,
        },
      },
      by_version_pair: {
        'v1.0|v2.0|eval-b': {
          review_count: 24,
          mean_absolute_error: 0.54,
          exact_within_0_5_rate: 0.75,
          pearson_correlation: 0.84,
          band_agreement_rate: 0.875,
          sample_size_sufficient: true,
        },
      },
    });
  };

  const cal = await fetchCalibrationDashboard();
  assert.equal(cal.review_count, 24);
  assert.equal(cal.total_reviews, 24);
  assert.equal(cal.mean_absolute_error, 0.54);
  assert.equal(cal.exact_within_0_5_rate, 0.75);
  assert.equal(cal.pearson_correlation, 0.84);
  assert.equal(cal.band_agreement_rate, 0.875);
  assert.equal(cal.sample_size_sufficient, true);
  assert.equal(cal.sample_size_threshold, 20);
  assert.equal(cal.mae_alert_threshold, 0.5);
  assert.equal(cal.alerts.length, 2);
  assert.equal(cal.alerts[0].severity, 'critical');
  assert.equal(cal.alerts[1].version_key, 'v1.0|v2.0|eval-b');
  assert.equal(cal.by_question_type.dsa.review_count, 24);
  assert.equal(cal.by_rubric_version['v1.0'].band_agreement_rate, 0.875);
  assert.equal(cal.by_prompt_version['v2.0'].pearson_correlation, null);
  assert.equal(cal.by_evaluator_version['eval-b'].exact_within_0_5_rate, 0.75);
  assert.equal(cal.by_version_pair['v1.0|v2.0|eval-b'].mean_absolute_error, 0.54);
});

test('DEFAULT_DSA_PROBLEM and buildCodeRunRequest strip hidden tests and client-side solutions', async () => {
  assert.ok(DEFAULT_DSA_PROBLEM.test_cases.length > 0);
  assert.equal(
    DEFAULT_DSA_PROBLEM.test_cases.some((tc) => tc.is_hidden === true),
    false,
    'DEFAULT_DSA_PROBLEM must not ship any is_hidden: true test cases'
  );
  assert.equal(DEFAULT_DSA_PROBLEM.hints.length <= 2, true);
  assert.equal(
    DEFAULT_DSA_PROBLEM.hints.some((h) => /def\s+twoSum|class\s+Solution|while\s+left\s*</i.test(h)),
    false,
    'DEFAULT_DSA_PROBLEM.hints must not contain a full solution'
  );

  const reqFromCases = buildCodeRunRequest(
    {
      problem_id: 'dsa_twosum2',
      language: 'python',
      source_code: 'class Solution: pass',
      test_cases: [
        { input: '[2,7,11,15], 9', expected_output: '[1,2]', is_hidden: false },
        { input: 'SECRET_INPUT', expected_output: 'SECRET_EXPECTED', is_hidden: true },
      ],
    },
    false
  );
  assert.equal(reqFromCases.custom_tests?.length, 1);
  assert.deepEqual(reqFromCases.custom_tests, [
    { input: '[2,7,11,15], 9', expected_output: '[1,2]', is_hidden: false },
  ]);

  const reqAllHidden = buildCodeRunRequest(
    {
      problem_id: 'dsa_twosum2',
      language: 'python',
      source_code: 'class Solution: pass',
      custom_tests: [
        { input: 'HIDDEN_1', expected_output: 'OUT_1', is_hidden: true },
        { input: 'HIDDEN_2', expected_output: 'OUT_2', hidden: true },
      ],
    },
    true
  );
  assert.equal(reqAllHidden.custom_tests, null);
  assert.equal(reqAllHidden.is_submission, true);

  let postedBody = null;
  globalThis.fetch = async (url, options) => {
    assert.ok(url.endsWith('/api/v1/interviews/sess-1/code-runs'));
    postedBody = JSON.parse(options.body);
    return jsonResponse({
      id: 'run-1',
      session_id: 'sess-1',
      problem_id: 'dsa_twosum2',
      language: 'python',
      is_submission: false,
      compile_ok: true,
      compile_output: '',
      visible_passed: 1,
      visible_total: 1,
      hidden_passed: 4,
      hidden_total: 5,
      runtime_ms: 18,
      memory_kb: 1024,
      results: [
        { input: '[2,7,11,15], 9', expected_output: '[1,2]', actual_output: '[1,2]', passed: true, is_hidden: false },
        { input: 'LEAKED_HIDDEN', expected_output: 'LEAKED', actual_output: 'LEAKED', passed: true, is_hidden: true },
      ],
    });
  };

  const runRes = await runCode('sess-1', {
    problem_id: 'dsa_twosum2',
    language: 'python',
    source_code: 'print([1, 2])',
    test_cases: [
      { input: '[2,7,11,15], 9', expected_output: '[1,2]', is_hidden: false },
      { input: 'SECRET', expected_output: 'SECRET_OUT', is_hidden: true },
    ],
  });

  assert.equal(postedBody.custom_tests.length, 1);
  assert.equal(postedBody.custom_tests[0].input, '[2,7,11,15], 9');
  assert.equal(runRes.hidden_passed, 4);
  assert.equal(runRes.hidden_total, 5);
  assert.equal(runRes.test_results.length, 1);
  assert.equal(runRes.test_results[0].input, '[2,7,11,15], 9');

  const aggregateOnly = normalizeCodeRunResult(
    {
      compile_ok: true,
      visible_passed: 1,
      visible_total: 1,
      hidden_passed: 3,
      hidden_total: 4,
    },
    [
      { input: 'v1', expected_output: 'o1', is_hidden: false },
      { input: 'h1', expected_output: 'ho1', is_hidden: true },
    ]
  );
  assert.equal(aggregateOnly.hidden_passed, 3);
  assert.equal(aggregateOnly.hidden_total, 4);
  assert.equal(aggregateOnly.test_results.length, 1);
  assert.equal(aggregateOnly.test_results[0].input, 'v1');
});

test('requestQuestionHint calls POST /hint and returns server-authoritative hint state', async () => {
  let requestMeta = null;
  globalThis.fetch = async (url, options) => {
    requestMeta = { url, method: options?.method, headers: options?.headers };
    return jsonResponse({
      hint: 'Consider tracking two pointers from opposite ends.',
      hint_text: 'Consider tracking two pointers from opposite ends.',
      hint_level: 2,
      turn: {
        id: 'turn-2',
        turn_index: 1,
        section_name: 'coding_or_case',
        question_id: 'q_code_1',
        displayed_text: 'Solve Two Sum II',
        hints_given: [
          'Think about sorted array invariants.',
          'Consider tracking two pointers from opposite ends.',
        ],
        started_at: '2026-12-01T12:00:00Z',
      },
    });
  };

  const res = await requestQuestionHint('sess-abc');
  assert.ok(requestMeta.url.endsWith('/api/v1/interviews/sess-abc/hint'));
  assert.equal(requestMeta.method, 'POST');
  assert.equal(requestMeta.headers.Authorization, 'Bearer jwt.login.token');
  assert.equal(res.hint_level, 2);
  assert.equal(res.hint_text, 'Consider tracking two pointers from opposite ends.');
  assert.deepEqual(res.hints_given, [
    'Think about sorted array invariants.',
    'Consider tracking two pointers from opposite ends.',
  ]);
  assert.equal(res.turn?.turn_id, 'turn-2');
  assert.equal(res.turn?.hint_level, 2);

  globalThis.fetch = async () => jsonResponse({ detail: 'No active question available for hints.' }, 409);
  await assert.rejects(requestQuestionHint('sess-abc'), (err) => {
    assert.ok(err instanceof InterviewApiError);
    assert.equal(err.status, 409);
    assert.match(err.message, /No active question/);
    return true;
  });

  // Also verify login token isn't polluted
  await assert.rejects(authenticateAccount('login', 'u', 'p').catch((e) => Promise.reject(e)));
});
