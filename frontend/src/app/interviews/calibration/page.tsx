'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  AlertTriangle,
  ArrowLeft,
  BarChart3,
  CheckCircle2,
  ClipboardCheck,
  Info,
  Lock,
  RefreshCw,
  Scale,
  ShieldAlert,
  SlidersHorizontal,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button, buttonVariants } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from 'cn';
import { usePreferences } from '@/context/PreferencesContext';
import {
  fetchCalibrationDashboard,
  submitHumanReview,
} from '@/lib/interviewApi';
import type {
  CalibrationBreakdownMetrics,
  CalibrationDimensionAlignment,
  CalibrationDriftAlert,
  CalibrationSummary,
  HumanReviewPayload,
  HumanReviewResponse,
} from '@/types/interview';

const DEFAULT_DIMENSIONS: Array<{ key: string; label: string }> = [
  { key: 'technical_accuracy', label: 'Technical Accuracy' },
  { key: 'problem_solving', label: 'Problem Solving & Trade-offs' },
  { key: 'communication_clarity', label: 'Communication Clarity' },
  { key: 'edge_cases_and_testing', label: 'Edge Cases & Testing' },
  { key: 'complexity_analysis', label: 'Complexity Analysis' },
];

function formatPercent(rate: number | null): string {
  if (rate === null) return 'N/A';
  const normalized = rate <= 1 ? rate * 100 : rate;
  return `${normalized.toFixed(1)}%`;
}

export default function InterviewCalibrationPage() {
  const { currentUser, isHydrated } = usePreferences();
  const isAdmin = isHydrated && currentUser?.role === 'admin';

  const [dashboard, setDashboard] = useState<CalibrationSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  // Human review submission form state
  const [sessionId, setSessionId] = useState('');
  const [turnId, setTurnId] = useState('');
  const [dimensionScores, setDimensionScores] = useState<Record<string, number>>({
    technical_accuracy: 2.5,
    problem_solving: 2.5,
    communication_clarity: 3.0,
    edge_cases_and_testing: 2.5,
    complexity_analysis: 2.5,
  });
  const [useManualWeighted, setUseManualWeighted] = useState(false);
  const [manualWeightedScore, setManualWeightedScore] = useState(2.6);
  const [notes, setNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [lastSubmitted, setLastSubmitted] = useState<HumanReviewResponse | null>(null);

  const computedWeightedScore = useMemo(() => {
    const vals = Object.values(dimensionScores);
    if (vals.length === 0) return 0;
    const sum = vals.reduce((acc, v) => acc + v, 0);
    return Number((sum / vals.length).toFixed(2));
  }, [dimensionScores]);

  const effectiveWeightedScore = useManualWeighted
    ? manualWeightedScore
    : computedWeightedScore;

  const refreshMetrics = useCallback(async () => {
    setRefreshing(true);
    setLoadError(null);
    try {
      const summary = await fetchCalibrationDashboard();
      setDashboard(summary);
    } catch (err) {
      setLoadError(
        err instanceof Error
          ? err.message
          : 'Unable to load calibration dashboard metrics.'
      );
    } finally {
      setRefreshing(false);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!isHydrated || !isAdmin) return;
    let active = true;
    void fetchCalibrationDashboard()
      .then((summary) => {
        if (!active) return;
        setDashboard(summary);
        setLoadError(null);
        setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(
          err instanceof Error
            ? err.message
            : 'Unable to load calibration dashboard metrics.'
        );
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [isHydrated, isAdmin]);

  async function handleSubmitReview(e: React.FormEvent) {
    e.preventDefault();
    if (!sessionId.trim() || !turnId.trim()) {
      toast.error('Session ID and Turn ID are required.');
      return;
    }

    setSubmitting(true);
    const payload: HumanReviewPayload = {
      human_dimension_scores: dimensionScores,
      human_weighted_score: effectiveWeightedScore,
      notes: notes.trim() || undefined,
    };

    try {
      const saved = await submitHumanReview(
        sessionId.trim(),
        turnId.trim(),
        payload
      );
      setLastSubmitted(saved);
      toast.success('Human calibration review recorded. Metrics refreshed.');
      setTurnId('');
      setNotes('');
      await refreshMetrics();
    } catch (err) {
      toast.error(
        err instanceof Error
          ? err.message
          : 'Failed to submit human calibration review.'
      );
    } finally {
      setSubmitting(false);
    }
  }

  const sampleThreshold = dashboard?.sample_size_threshold || 20;
  const maeAlertThreshold = dashboard?.mae_alert_threshold || 0.5;
  const isSampleSufficient = Boolean(
    dashboard &&
      dashboard.sample_size_sufficient &&
      dashboard.review_count >= sampleThreshold
  );

  const effectiveAlerts: CalibrationDriftAlert[] = useMemo(() => {
    if (!dashboard) return [];
    const alerts = [...dashboard.alerts];
    if (
      isSampleSufficient &&
      dashboard.mean_absolute_error > maeAlertThreshold &&
      !alerts.some((a) => a.code === 'mae_threshold_exceeded')
    ) {
      alerts.push({
        code: 'mae_threshold_exceeded',
        severity: 'critical',
        message: `Overall calibration MAE (${dashboard.mean_absolute_error.toFixed(3)}) exceeds the ${maeAlertThreshold.toFixed(2)} drift threshold.`,
      });
    }
    return alerts;
  }, [dashboard, isSampleSufficient, maeAlertThreshold]);

  if (!isHydrated) {
    return (
      <div className="min-h-screen bg-background flex items-center justify-center p-8">
        <div className="flex flex-col items-center gap-3 text-center">
          <div className="size-9 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          <p className="text-sm text-muted-foreground">
            Verifying administrator permissions...
          </p>
        </div>
      </div>
    );
  }

  if (!isAdmin) {
    return (
      <div className="min-h-screen bg-background text-foreground px-4 py-16 sm:px-6 lg:px-8">
        <div className="mx-auto max-w-lg rounded-2xl border border-border bg-card p-8 text-center shadow-sm space-y-4">
          <div className="mx-auto flex size-12 items-center justify-center rounded-xl bg-destructive/10 text-destructive">
            <Lock className="size-6" aria-hidden="true" />
          </div>
          <h1 className="text-xl font-bold text-foreground">
            Administrator Access Restricted
          </h1>
          <p className="text-sm text-muted-foreground leading-relaxed">
            The Judge Calibration &amp; Agreement Workbench is restricted to signed-in administrators auditing AI vs. human rubric scoring alignment.
          </p>
          <div className="pt-2">
            <Link
              href="/interviews"
              className={cn(buttonVariants({ variant: 'default' }), 'gap-2')}
            >
              <ArrowLeft className="size-4" aria-hidden="true" />
              Return to Interview Hub
            </Link>
          </div>
        </div>
      </div>
    );
  }

  const breakdownSections: Array<{
    title: string;
    data: Record<string, CalibrationBreakdownMetrics>;
  }> = dashboard
    ? [
        { title: 'By Question Type', data: dashboard.by_question_type },
        { title: 'By Rubric Version', data: dashboard.by_rubric_version },
        { title: 'By Prompt Version', data: dashboard.by_prompt_version },
        { title: 'By Evaluator Version', data: dashboard.by_evaluator_version },
        { title: 'By Version Pair (Rubric | Prompt | Evaluator)', data: dashboard.by_version_pair },
      ].filter((section) => Object.keys(section.data).length > 0)
    : [];

  const dimensionAlignmentEntries: Array<[string, CalibrationDimensionAlignment]> =
    dashboard ? Object.entries(dashboard.dimension_alignment) : [];

  return (
    <div className="min-h-screen bg-background text-foreground pb-20">
      {/* Header Bar */}
      <div className="border-b border-border bg-card px-4 py-5 sm:px-6 lg:px-8">
        <div className="mx-auto max-w-7xl flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <Link
              href="/interviews"
              className={cn(
                buttonVariants({ variant: 'ghost', size: 'sm' }),
                'gap-1.5 -ml-2 text-muted-foreground hover:text-foreground mb-1'
              )}
            >
              <ArrowLeft className="size-4" aria-hidden="true" />
              Back to Interview Hub
            </Link>
            <div className="flex items-center gap-2.5">
              <Scale className="size-6 text-primary" aria-hidden="true" />
              <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                Judge Calibration &amp; Agreement Workbench
              </h1>
            </div>
            <p className="text-xs sm:text-sm text-muted-foreground max-w-3xl">
              Audit human-vs-AI rubric agreement across 0–4 scoring anchors, track prompt and rubric version drift, and log calibrated human reviews.
            </p>
          </div>

          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={refreshing || loading}
            onClick={() => void refreshMetrics()}
            className="gap-1.5 self-start sm:self-center"
          >
            <RefreshCw
              className={cn('size-3.5', refreshing && 'animate-spin')}
              aria-hidden="true"
            />
            Refresh Metrics
          </Button>
        </div>
      </div>

      <div className="mx-auto max-w-7xl px-4 pt-8 sm:px-6 lg:px-8 space-y-8">
        {loading ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {[1, 2, 3, 4, 5].map((n) => (
              <div
                key={n}
                className="h-28 animate-pulse rounded-xl border border-border bg-card/60"
              />
            ))}
          </div>
        ) : loadError ? (
          <div className="rounded-xl border border-destructive/30 bg-destructive/10 p-6 space-y-3">
            <div className="flex items-center gap-2 text-sm font-bold text-destructive">
              <ShieldAlert className="size-5" aria-hidden="true" />
              Failed to Load Calibration Dashboard
            </div>
            <p className="text-xs text-muted-foreground">{loadError}</p>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => void refreshMetrics()}
            >
              Retry
            </Button>
          </div>
        ) : dashboard ? (
          <>
            {/* Explicit <20 sample disclaimer */}
            {!isSampleSufficient && (
              <div
                role="status"
                className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-900 dark:text-amber-100"
              >
                <AlertTriangle
                  className="size-5 shrink-0 text-amber-600 dark:text-amber-400 mt-0.5"
                  aria-hidden="true"
                />
                <div className="space-y-1">
                  <p className="font-bold">
                    Insufficient Calibration Sample (&lt; {sampleThreshold} reviews: {dashboard.review_count} / {sampleThreshold})
                  </p>
                  <p className="text-amber-800 dark:text-amber-200 leading-relaxed">
                    {dashboard.disclaimer ||
                      `Sample size is below ${sampleThreshold} paired human-AI reviews. Agreement statistics (MAE, ≤0.5 rate, Pearson r, band agreement) are suppressed until ${sampleThreshold} reviews are recorded.`}
                  </p>
                </div>
              </div>
            )}

            {/* Key Agreement KPI Cards */}
            <section aria-label="Calibration Summary Metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5">
              <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Review Count
                </span>
                <div className="mt-2 text-3xl font-extrabold font-mono text-foreground">
                  {dashboard.review_count}
                </div>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  {isSampleSufficient
                    ? `Sufficient sample (≥ ${sampleThreshold})`
                    : `${Math.max(0, sampleThreshold - dashboard.review_count)} more for baseline`}
                </p>
              </div>

              <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Mean Absolute Error
                </span>
                <div
                  className={cn(
                    'mt-2 font-extrabold font-mono',
                    !isSampleSufficient
                      ? 'text-lg text-muted-foreground'
                      : dashboard.mean_absolute_error > maeAlertThreshold
                        ? 'text-3xl text-destructive'
                        : 'text-3xl text-foreground'
                  )}
                >
                  {isSampleSufficient
                    ? dashboard.mean_absolute_error.toFixed(3)
                    : 'Suppressed'}
                </div>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  {isSampleSufficient
                    ? `Target ≤ ${maeAlertThreshold.toFixed(2)} on 0–4 scale`
                    : `Requires ≥ ${sampleThreshold} reviews`}
                </p>
              </div>

              <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Within 0.5 pts Rate
                </span>
                <div
                  className={cn(
                    'mt-2 font-extrabold font-mono',
                    isSampleSufficient
                      ? 'text-3xl text-emerald-600 dark:text-emerald-400'
                      : 'text-lg text-muted-foreground'
                  )}
                >
                  {isSampleSufficient
                    ? formatPercent(dashboard.exact_within_0_5_rate)
                    : 'Suppressed'}
                </div>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  {isSampleSufficient ? '|AI − Human| ≤ 0.50' : `Suppressed (< ${sampleThreshold})`}
                </p>
              </div>

              <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Pearson Correlation
                </span>
                <div
                  className={cn(
                    'mt-2 font-extrabold font-mono',
                    isSampleSufficient ? 'text-3xl text-foreground' : 'text-lg text-muted-foreground'
                  )}
                >
                  {!isSampleSufficient
                    ? 'Suppressed'
                    : dashboard.pearson_correlation !== null
                      ? dashboard.pearson_correlation.toFixed(3)
                      : 'N/A'}
                </div>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  {isSampleSufficient ? 'Linear score alignment (r)' : `Suppressed (< ${sampleThreshold})`}
                </p>
              </div>

              <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                  Band Agreement Rate
                </span>
                <div
                  className={cn(
                    'mt-2 font-extrabold font-mono',
                    isSampleSufficient ? 'text-3xl text-primary' : 'text-lg text-muted-foreground'
                  )}
                >
                  {isSampleSufficient
                    ? formatPercent(dashboard.band_agreement_rate)
                    : 'Suppressed'}
                </div>
                <p className="mt-1 text-[11px] text-muted-foreground">
                  {isSampleSufficient ? 'Exact readiness band match' : `Suppressed (< ${sampleThreshold})`}
                </p>
              </div>
            </section>

            {/* Drift Alerts */}
            <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-3">
              <div className="flex items-center justify-between border-b border-border pb-3">
                <h2 className="text-base font-bold text-foreground flex items-center gap-2">
                  <ShieldAlert className="size-5 text-primary" aria-hidden="true" />
                  Drift &amp; Sample Alerts
                </h2>
                <div className="flex items-center gap-2">
                  <span className="rounded-md border border-border bg-muted/40 px-2.5 py-0.5 text-[11px] font-mono text-muted-foreground">
                    MAE Threshold: {maeAlertThreshold.toFixed(2)}
                  </span>
                  {dashboard.calibration_status && (
                    <span className="rounded-md bg-secondary px-2.5 py-0.5 text-xs font-medium text-secondary-foreground capitalize">
                      Status: {dashboard.calibration_status.replace(/_/g, ' ')}
                    </span>
                  )}
                </div>
              </div>

              {effectiveAlerts.length === 0 ? (
                <div className="flex items-center gap-2 rounded-lg border border-emerald-500/20 bg-emerald-500/10 p-3 text-xs text-emerald-800 dark:text-emerald-200">
                  <CheckCircle2 className="size-4 text-emerald-600 shrink-0" aria-hidden="true" />
                  <span>No prompt, rubric, or evaluator MAE drift alerts detected.</span>
                </div>
              ) : (
                <div className="space-y-2.5">
                  {effectiveAlerts.map((alert, idx) => (
                    <div
                      key={`${alert.code}-${idx}`}
                      className={cn(
                        'flex items-start gap-2.5 rounded-lg border p-3 text-xs',
                        alert.severity === 'critical'
                          ? 'border-destructive/30 bg-destructive/10 text-destructive'
                          : alert.severity === 'warning'
                            ? 'border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-200'
                            : 'border-border bg-muted/40 text-foreground'
                      )}
                    >
                      <AlertTriangle className="size-4 shrink-0 mt-0.5" aria-hidden="true" />
                      <div>
                        <span className="font-mono font-bold uppercase mr-2">
                          [{alert.code}]
                        </span>
                        <span>{alert.message}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* Rubric / Prompt / Question Type Breakdowns & Dimension Alignment */}
            {(breakdownSections.length > 0 || dimensionAlignmentEntries.length > 0) && (
              <section className="space-y-4">
                <h2 className="text-lg font-bold text-foreground flex items-center gap-2">
                  <BarChart3 className="size-5 text-primary" aria-hidden="true" />
                  Rubric, Prompt &amp; Dimension Breakdowns
                </h2>

                <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
                  {breakdownSections.map((section) => (
                    <div
                      key={section.title}
                      className="rounded-xl border border-border bg-card p-5 shadow-xs space-y-3"
                    >
                      <h3 className="text-sm font-bold text-foreground border-b border-border pb-2">
                        {section.title}
                      </h3>
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead>
                            <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted-foreground">
                              <th className="py-2 pr-3 font-semibold">Bucket</th>
                              <th className="py-2 px-2 font-semibold">Reviews</th>
                              <th className="py-2 px-2 font-semibold">MAE</th>
                              <th className="py-2 px-2 font-semibold">≤0.5 Rate</th>
                              <th className="py-2 px-2 font-semibold">Pearson r</th>
                              <th className="py-2 pl-2 font-semibold">Band Match</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border/70">
                            {Object.entries(section.data).map(([bucket, m]) => {
                              const rowSufficient =
                                m.sample_size_sufficient ??
                                m.review_count >= sampleThreshold;
                              const rowExceeded =
                                rowSufficient &&
                                m.mean_absolute_error > maeAlertThreshold;

                              return (
                                <tr key={bucket}>
                                  <td className="py-2.5 pr-3 font-mono font-semibold text-foreground">
                                    {bucket}
                                  </td>
                                  <td className="py-2.5 px-2 font-mono">{m.review_count}</td>
                                  {!rowSufficient ? (
                                    <td
                                      colSpan={4}
                                      className="py-2.5 pl-2 text-muted-foreground"
                                    >
                                      <span className="inline-flex items-center rounded-md border border-amber-500/25 bg-amber-500/10 px-2 py-0.5 text-[11px] font-medium text-amber-800 dark:text-amber-200">
                                        Suppressed (&lt; {sampleThreshold} reviews)
                                      </span>
                                    </td>
                                  ) : (
                                    <>
                                      <td
                                        className={cn(
                                          'py-2.5 px-2 font-mono',
                                          rowExceeded && 'font-bold text-destructive'
                                        )}
                                      >
                                        {m.mean_absolute_error.toFixed(3)}
                                      </td>
                                      <td className="py-2.5 px-2 font-mono">
                                        {formatPercent(m.exact_within_0_5_rate)}
                                      </td>
                                      <td className="py-2.5 px-2 font-mono">
                                        {m.pearson_correlation !== null
                                          ? m.pearson_correlation.toFixed(3)
                                          : 'N/A'}
                                      </td>
                                      <td className="py-2.5 pl-2 font-mono">
                                        {formatPercent(m.band_agreement_rate)}
                                      </td>
                                    </>
                                  )}
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  ))}

                  {dimensionAlignmentEntries.length > 0 && (
                    <div className="rounded-xl border border-border bg-card p-5 shadow-xs space-y-3">
                      <h3 className="text-sm font-bold text-foreground border-b border-border pb-2">
                        Per-Dimension Alignment
                      </h3>
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead>
                            <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted-foreground">
                              <th className="py-2 pr-3 font-semibold">Dimension</th>
                              <th className="py-2 px-2 font-semibold">AI Avg</th>
                              <th className="py-2 px-2 font-semibold">Human Avg</th>
                              <th className="py-2 px-2 font-semibold">MAE</th>
                              <th className="py-2 pl-2 font-semibold">Count</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-border/70">
                            {dimensionAlignmentEntries.map(([dim, d]) => (
                              <tr key={dim}>
                                <td className="py-2.5 pr-3 font-medium text-foreground capitalize">
                                  {dim.replace(/_/g, ' ')}
                                </td>
                                <td className="py-2.5 px-2 font-mono">{d.ai_avg.toFixed(2)}</td>
                                <td className="py-2.5 px-2 font-mono">{d.human_avg.toFixed(2)}</td>
                                <td className="py-2.5 px-2 font-mono">{d.mae.toFixed(3)}</td>
                                <td className="py-2.5 pl-2 font-mono">{d.count}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </div>
                  )}
                </div>
              </section>
            )}

            {/* Human Calibration Review Submission Form */}
            <section className="rounded-2xl border border-border bg-card p-6 shadow-xs space-y-5">
              <div className="border-b border-border pb-3">
                <h2 className="text-lg font-bold text-foreground flex items-center gap-2">
                  <ClipboardCheck className="size-5 text-primary" aria-hidden="true" />
                  Submit Human Calibration Review
                </h2>
                <p className="text-xs text-muted-foreground mt-0.5">
                  Score an evaluated interview turn independently on the 0.0–4.0 rubric scale to measure agreement against the AI evaluator.
                </p>
              </div>

              <form onSubmit={(e) => void handleSubmitReview(e)} className="space-y-6">
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div className="space-y-1.5">
                    <label
                      htmlFor="cal-session-id"
                      className="text-xs font-semibold text-foreground block"
                    >
                      Interview Session ID
                    </label>
                    <Input
                      id="cal-session-id"
                      type="text"
                      value={sessionId}
                      onChange={(e) => setSessionId(e.target.value)}
                      placeholder="e.g. sess_01H..."
                      required
                    />
                  </div>
                  <div className="space-y-1.5">
                    <label
                      htmlFor="cal-turn-id"
                      className="text-xs font-semibold text-foreground block"
                    >
                      Turn ID
                    </label>
                    <Input
                      id="cal-turn-id"
                      type="text"
                      value={turnId}
                      onChange={(e) => setTurnId(e.target.value)}
                      placeholder="e.g. turn_01H..."
                      required
                    />
                  </div>
                </div>

                {/* 0-4 Dimension Score Sliders */}
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-foreground flex items-center gap-1.5">
                      <SlidersHorizontal className="size-4 text-primary" aria-hidden="true" />
                      Human Dimension Scores (0.0 – 4.0)
                    </span>
                    <span className="text-xs font-mono text-muted-foreground">
                      Computed Mean: <strong className="text-foreground">{computedWeightedScore.toFixed(2)}</strong> / 4.0
                    </span>
                  </div>

                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    {DEFAULT_DIMENSIONS.map((dim) => {
                      const val = dimensionScores[dim.key] ?? 2.5;
                      return (
                        <div
                          key={dim.key}
                          className="rounded-lg border border-border bg-muted/20 p-3.5 space-y-2"
                        >
                          <div className="flex items-center justify-between text-xs">
                            <label
                              htmlFor={`slider-${dim.key}`}
                              className="font-semibold text-foreground"
                            >
                              {dim.label}
                            </label>
                            <span className="font-mono font-bold text-primary">
                              {val.toFixed(1)} / 4.0
                            </span>
                          </div>
                          <input
                            id={`slider-${dim.key}`}
                            type="range"
                            min={0}
                            max={4}
                            step={0.5}
                            value={val}
                            onChange={(e) =>
                              setDimensionScores((prev) => ({
                                ...prev,
                                [dim.key]: Number(e.target.value),
                              }))
                            }
                            className="w-full accent-primary cursor-pointer"
                          />
                        </div>
                      );
                    })}
                  </div>
                </div>

                {/* Overall Weighted Score & Audit Notes */}
                <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                  <div className="rounded-lg border border-border bg-muted/20 p-4 space-y-2.5">
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-semibold text-foreground">
                        Weighted Score Override
                      </span>
                      <label className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground cursor-pointer">
                        <input
                          type="checkbox"
                          checked={useManualWeighted}
                          onChange={(e) => setUseManualWeighted(e.target.checked)}
                          className="accent-primary"
                        />
                        Override
                      </label>
                    </div>
                    <div className="text-2xl font-extrabold font-mono text-foreground">
                      {effectiveWeightedScore.toFixed(2)} / 4.0
                    </div>
                    {useManualWeighted && (
                      <input
                        aria-label="Manual weighted score"
                        type="range"
                        min={0}
                        max={4}
                        step={0.1}
                        value={manualWeightedScore}
                        onChange={(e) => setManualWeightedScore(Number(e.target.value))}
                        className="w-full accent-primary cursor-pointer"
                      />
                    )}
                    <p className="text-[11px] text-muted-foreground flex items-start gap-1.5">
                      <Info className="size-3.5 shrink-0 mt-0.5" aria-hidden="true" />
                      <span>
                        0: Incomplete • 1: Developing • 2: Capable • 3: Proficient • 4: Exemplary
                      </span>
                    </p>
                  </div>

                  <div className="md:col-span-2 space-y-1.5">
                    <label
                      htmlFor="cal-audit-notes"
                      className="text-xs font-semibold text-foreground block"
                    >
                      Calibration Audit Notes
                    </label>
                    <textarea
                      id="cal-audit-notes"
                      rows={4}
                      value={notes}
                      onChange={(e) => setNotes(e.target.value)}
                      placeholder="Document rationale for rubric anchor scores, edge-case handling observations, or AI evaluator discrepancies..."
                      className="w-full rounded-lg border border-border bg-background p-3 text-xs text-foreground focus:outline-hidden focus:ring-2 focus:ring-primary leading-relaxed"
                    />
                  </div>
                </div>

                {lastSubmitted && (
                  <div className="rounded-lg border border-emerald-500/25 bg-emerald-500/10 p-4 text-xs text-emerald-900 dark:text-emerald-100 space-y-1">
                    <div className="flex items-center gap-2 font-bold">
                      <CheckCircle2 className="size-4 text-emerald-600" aria-hidden="true" />
                      <span>
                        Saved Review for {lastSubmitted.session_id} / {lastSubmitted.turn_id}
                      </span>
                    </div>
                    <p className="font-mono">
                      Human: {lastSubmitted.human_weighted_score.toFixed(2)}
                      {lastSubmitted.ai_weighted_score !== null &&
                      lastSubmitted.ai_weighted_score !== undefined
                        ? ` • AI: ${lastSubmitted.ai_weighted_score.toFixed(2)}`
                        : ''}
                      {lastSubmitted.agreement_delta !== null &&
                      lastSubmitted.agreement_delta !== undefined
                        ? ` • Delta: ${lastSubmitted.agreement_delta > 0 ? '+' : ''}${lastSubmitted.agreement_delta.toFixed(2)}`
                        : ''}
                    </p>
                  </div>
                )}

                <div className="flex justify-end">
                  <Button
                    type="submit"
                    disabled={submitting || !sessionId.trim() || !turnId.trim()}
                    className="gap-2 font-semibold"
                  >
                    <ClipboardCheck className="size-4" aria-hidden="true" />
                    {submitting ? 'Submitting Review...' : 'Submit Calibration Review'}
                  </Button>
                </div>
              </form>
            </section>

            {/* Recent Reviews Log */}
            {dashboard.recent_reviews && dashboard.recent_reviews.length > 0 && (
              <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-3">
                <h2 className="text-base font-bold text-foreground">
                  Recent Calibration Reviews
                </h2>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted-foreground">
                        <th className="py-2 pr-3 font-semibold">Session / Turn</th>
                        <th className="py-2 px-2 font-semibold">AI Score</th>
                        <th className="py-2 px-2 font-semibold">Human Score</th>
                        <th className="py-2 px-2 font-semibold">Delta</th>
                        <th className="py-2 pl-2 font-semibold">Notes</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border/70">
                      {dashboard.recent_reviews.map((rev, idx) => (
                        <tr key={`${rev.session_id}-${rev.turn_id}-${idx}`}>
                          <td className="py-2.5 pr-3 font-mono text-foreground">
                            {rev.session_id} / {rev.turn_id}
                          </td>
                          <td className="py-2.5 px-2 font-mono">
                            {rev.ai_score.toFixed(2)}
                          </td>
                          <td className="py-2.5 px-2 font-mono font-semibold">
                            {rev.human_score.toFixed(2)}
                          </td>
                          <td className="py-2.5 px-2 font-mono">
                            {rev.delta > 0 ? `+${rev.delta.toFixed(2)}` : rev.delta.toFixed(2)}
                          </td>
                          <td className="py-2.5 pl-2 text-muted-foreground max-w-md truncate">
                            {rev.notes || '—'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </section>
            )}
          </>
        ) : null}
      </div>
    </div>
  );
}
