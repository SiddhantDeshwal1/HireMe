'use client';

import { useEffect, useState, useMemo } from 'react';
import Link from 'next/link';
import {
  BrainCircuit,
  Plus,
  PlayCircle,
  FileCheck,
  Trash2,
  Clock,
  Code2,
  Flame,
  CheckCircle2,
  PauseCircle,
  TrendingUp,
  Sparkles,
  Search,
  Filter,
  ShieldCheck,
  BookOpen,
  Scale,
  Target,
  RotateCcw,
  ArrowUpRight,
  ArrowDownRight,
  Minus,
  Info,
  ExternalLink,
  Calendar,
  Users,
  Layers,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button, buttonVariants } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from 'cn';
import { usePreferences } from '@/context/PreferencesContext';
import {
  fetchCandidateAnalytics,
  fetchInterviewSources,
  fetchInterviewStatusRaw,
  normalizeInterviewSession,
} from '@/lib/interviewApi';
import {
  listInterviews,
  deleteInterview,
  calculateHubStatistics,
  extractValidatedLeetCodeStudyLinks,
  READINESS_BANDS,
  INTERVIEW_TYPES,
  INTERVIEW_DIFFICULTIES,
  type CandidateAnalyticsSummary,
  type CohortBenchmarkEntry,
  type DiscoveredLeetCodeStudyLink,
  type InterviewSession,
  type InterviewType,
  type InterviewStatus,
} from '@/lib/interviews';

function formatDelta(value: number): string {
  const rounded = Number(value.toFixed(1));
  if (rounded > 0) return `+${rounded.toFixed(1)}`;
  if (rounded < 0) return rounded.toFixed(1);
  return '0.0';
}

function formatCohortLabel(raw: string): string {
  return raw
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

export default function InterviewHubPage() {
  const { currentUser, isHydrated } = usePreferences();
  const [sessions, setSessions] = useState<InterviewSession[]>([]);
  const [loading, setLoading] = useState(true);
  const [analytics, setAnalytics] = useState<CandidateAnalyticsSummary | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);
  const [recentLeetCodeLinks, setRecentLeetCodeLinks] = useState<DiscoveredLeetCodeStudyLink[]>([]);
  const [recentLeetCodeContext, setRecentLeetCodeContext] = useState<{
    roleTitle: string;
    companyName: string;
  } | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [statusFilter, setStatusFilter] = useState<'all' | InterviewStatus>('all');
  const [typeFilter, setTypeFilter] = useState<'all' | InterviewType>('all');
  const [deletingId, setDeletingId] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    void listInterviews().then((data) => {
      if (active) {
        setSessions(data);
        setLoading(false);
      }
    });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!isHydrated) return;
    let active = true;
    void fetchCandidateAnalytics()
      .then((data) => {
        if (active) {
          setAnalytics(data);
          setAnalyticsLoading(false);
        }
      })
      .catch(() => {
        // Guests or unauthenticated sessions should degrade gracefully without noisy errors.
        if (active) {
          setAnalytics(null);
          setAnalyticsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [isHydrated, currentUser?.username]);

  const stats = useMemo(() => calculateHubStatistics(sessions), [sessions]);

  const trajectoryTrendDelta =
    analytics && typeof analytics.overall_trajectory_delta === 'number'
      ? analytics.overall_trajectory_delta
      : null;

  useEffect(() => {
    if (sessions.length === 0) {
      return;
    }

    let active = true;
    const latestSession = sessions[0];

    void Promise.allSettled([
      fetchInterviewStatusRaw(latestSession.id),
      fetchInterviewSources(latestSession.id),
    ]).then(([statusRes, sourcesRes]) => {
      if (!active) return;
      const live =
        statusRes.status === 'fulfilled'
          ? normalizeInterviewSession(statusRes.value)
          : null;
      const sources = sourcesRes.status === 'fulfilled' ? sourcesRes.value : [];
      const extracted = extractValidatedLeetCodeStudyLinks({
        sources,
        companyQuestions: [
          ...(latestSession.companyLeetCodeQuestions ?? []),
          ...(live?.companyLeetCodeQuestions ?? []),
          ...(live?.company_leetcode_questions ?? []),
        ],
        metadataRecords: [live?.metadata, live?.plan?.metadata],
      });
      setRecentLeetCodeLinks(extracted);
      setRecentLeetCodeContext(
        extracted.length > 0
          ? {
              roleTitle: live?.role_title || latestSession.jobTitle,
              companyName: live?.company_name || latestSession.companyName,
            }
          : null
      );
    });

    return () => {
      active = false;
    };
  }, [sessions]);

  const visibleRecentLeetCodeLinks = sessions.length > 0 ? recentLeetCodeLinks : [];
  const visibleRecentLeetCodeContext =
    sessions.length > 0 ? recentLeetCodeContext : null;

  const filteredSessions = useMemo(() => {
    return sessions.filter((s) => {
      const matchesSearch =
        searchQuery === '' ||
        s.jobTitle.toLowerCase().includes(searchQuery.toLowerCase()) ||
        s.companyName.toLowerCase().includes(searchQuery.toLowerCase());
      const matchesStatus =
        statusFilter === 'all' ||
        (statusFilter === 'in_progress'
          ? s.status === 'in_progress' || s.status === 'paused'
          : s.status === statusFilter);
      const matchesType = typeFilter === 'all' || s.interviewType === typeFilter;
      return matchesSearch && matchesStatus && matchesType;
    });
  }, [sessions, searchQuery, statusFilter, typeFilter]);

  async function handleDelete(id: string, roleTitle: string) {
    if (!confirm(`Are you sure you want to delete the interview session for "${roleTitle}"?`)) {
      return;
    }
    setDeletingId(id);
    try {
      await deleteInterview(id);
      setSessions((prev) => prev.filter((s) => s.id !== id));
      toast.success('Interview session deleted successfully');
    } catch {
      toast.error('Could not delete the interview session. Please try again.');
    } finally {
      setDeletingId(null);
    }
  }

  const avgBandInfo = stats.averageReadinessBand
    ? READINESS_BANDS[stats.averageReadinessBand]
    : null;
  const isAdmin = isHydrated && currentUser?.role === 'admin';
  const strongDimensions = analytics?.strong_dimensions ?? [];
  const weakDimensions = analytics?.weak_dimensions ?? [];
  const dimensionTrajectories = analytics?.dimension_trajectories ?? [];
  const priorityCompetencies = analytics?.priority_competencies ?? [];
  const sevenDayPlan = analytics?.seven_day_priority_plan ?? [];
  const replaySummary = analytics?.replay_summary;
  const cohortBenchmark = analytics?.cohort_benchmark ?? null;
  const topPracticeItems: Array<{ key: string; label: string; score?: number | null }> =
    weakDimensions.length > 0
      ? weakDimensions.map((dim) => ({
          key: dim.dimension,
          label: dim.dimension_name,
          score: dim.latest_score,
        }))
      : priorityCompetencies.map((comp) => ({
          key: comp.dimension,
          label: comp.dimension_name,
          score: comp.latest_score,
        }));

  return (
    <div className="min-h-screen bg-background text-foreground pb-20">
      {/* Top Banner / Hero Header */}
      <div className="border-b border-border bg-gradient-to-b from-card to-background px-4 py-8 sm:px-6 lg:px-8">
        <div className="mx-auto max-w-7xl">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="inline-flex items-center gap-2 rounded-full border border-primary/20 bg-primary/5 px-3 py-1 text-xs font-medium text-primary">
                <BrainCircuit className="size-3.5" aria-hidden="true" />
                <span>AI Interview Readiness Hub • Practice Only</span>
              </div>
              <h1 className="text-3xl font-bold tracking-tight text-foreground sm:text-4xl">
                Interview Hub & History
              </h1>
              <p className="max-w-2xl text-sm text-muted-foreground sm:text-base">
                Simulate calibrated technical screenings and system design rounds, with company-asked LeetCode self-study links for independent DSA practice.
                Receive coaching reports with 0–4 rubrics for personal practice—no employer scoring or fabricated hiring probabilities.
              </p>
            </div>
            <div className="flex flex-wrap shrink-0 items-center gap-3">
              {isAdmin && (
                <Link
                  href="/interviews/calibration"
                  className={cn(buttonVariants({ variant: 'outline', size: 'lg' }), 'gap-2 shadow-xs font-semibold')}
                >
                  <Scale className="size-4 text-primary" aria-hidden="true" />
                  Judge Calibration
                </Link>
              )}
              <Link
                href="/interviews/new"
                className={cn(buttonVariants({ size: 'lg' }), 'gap-2 shadow-sm font-semibold')}
              >
                <Plus className="size-4" aria-hidden="true" />
                Start New Interview
              </Link>
            </div>
          </div>

          {/* Hub Summary Statistics */}
          <div className="mt-8 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {/* Total Interviews */}
            <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Total Interviews
                </span>
                <span className="flex size-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
                  <TrendingUp className="size-4" aria-hidden="true" />
                </span>
              </div>
              <div className="mt-3 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold tracking-tight text-foreground">
                  {stats.totalInterviews}
                </span>
                <span className="text-xs text-muted-foreground">
                  ({sessions.filter((s) => s.status === 'completed').length} completed)
                </span>
              </div>
              <p className="mt-2 text-xs text-muted-foreground">
                Practice sessions logged with granular transcripts and time metrics.
              </p>
            </div>

            {/* Average Readiness Band */}
            <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Average Readiness
                </span>
                <span className="flex size-8 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400">
                  <ShieldCheck className="size-4" aria-hidden="true" />
                </span>
              </div>
              <div className="mt-3 flex items-center gap-2">
                {avgBandInfo ? (
                  <span
                    className={`inline-flex items-center rounded-md border px-2.5 py-1 text-sm font-semibold ${avgBandInfo.badgeClass}`}
                  >
                    {avgBandInfo.label}
                  </span>
                ) : (
                  <span className="inline-flex items-center rounded-md border border-border bg-secondary px-2.5 py-1 text-sm font-semibold text-secondary-foreground">
                    Baseline Pending
                  </span>
                )}
              </div>
              <p className="mt-2 text-xs text-muted-foreground line-clamp-2">
                {avgBandInfo
                  ? avgBandInfo.description
                  : 'Complete an evaluated mock interview to establish your readiness band.'}
              </p>
            </div>

            {/* Strong Dimensions */}
            <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Strong Dimensions
                </span>
                <span className="flex size-8 items-center justify-center rounded-lg bg-blue-500/10 text-blue-600 dark:text-blue-400">
                  <Sparkles className="size-4" aria-hidden="true" />
                </span>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {strongDimensions.length > 0 ? (
                  strongDimensions.slice(0, 3).map((dim) => (
                    <span
                      key={dim.dimension}
                      className="inline-flex items-center gap-1 rounded-md bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground"
                    >
                      <span>{dim.dimension_name}</span>
                      <span className="font-mono text-[11px] text-primary">
                        {dim.latest_score.toFixed(1)}
                      </span>
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-muted-foreground">
                    {analyticsLoading
                      ? 'Loading analytics...'
                      : 'No dimensions ≥ 3.0 recorded yet.'}
                  </span>
                )}
              </div>
              <p className="mt-2 text-xs text-muted-foreground">
                Consistently scored 3.0+ across evaluation rubrics.
              </p>
            </div>

            {/* Areas to Practice */}
            <div className="rounded-xl border border-border bg-card p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-medium uppercase tracking-wider text-muted-foreground">
                  Areas to Practice
                </span>
                <span className="flex size-8 items-center justify-center rounded-lg bg-amber-500/10 text-amber-600 dark:text-amber-400">
                  <BookOpen className="size-4" aria-hidden="true" />
                </span>
              </div>
              <div className="mt-3 flex flex-wrap gap-1.5">
                {topPracticeItems.length > 0 ? (
                  topPracticeItems.slice(0, 2).map((area) => (
                    <span
                      key={area.key}
                      className="inline-flex items-center gap-1 rounded-md border border-amber-500/20 bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-300"
                    >
                      <span>{area.label}</span>
                      {area.score !== undefined && area.score !== null && (
                        <span className="font-mono text-[11px]">
                          {area.score.toFixed(1)}
                        </span>
                      )}
                    </span>
                  ))
                ) : (
                  <span className="text-xs text-muted-foreground">
                    {analyticsLoading
                      ? 'Loading focus areas...'
                      : 'No recurring weak areas flagged yet.'}
                  </span>
                )}
              </div>
              <p className="mt-2 text-xs text-muted-foreground">
                Recommended focus areas highlighted in coaching reports.
              </p>
            </div>
          </div>

          {/* Longitudinal Skill Trajectory Section */}
          <section
            aria-labelledby="longitudinal-trajectory-heading"
            className="mt-6 rounded-2xl border border-border bg-card p-6 shadow-xs"
          >
            <div className="flex flex-col gap-3 border-b border-border pb-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="space-y-1">
                <h2
                  id="longitudinal-trajectory-heading"
                  className="flex items-center gap-2 text-lg font-bold text-foreground"
                >
                  <TrendingUp className="size-5 text-primary" aria-hidden="true" />
                  Longitudinal Skill Trajectory
                </h2>
                <p className="text-xs text-muted-foreground">
                  Cross-session rubric progression, recurring dimension trends, replay score gains, and priority focus areas.
                </p>
              </div>

              {analytics && analytics.total_sessions > 0 && trajectoryTrendDelta !== null && (
                <div className="flex flex-wrap items-center gap-2">
                  <span className="rounded-lg border border-border bg-muted/40 px-3 py-1.5 text-xs font-mono font-semibold text-foreground">
                    Avg: {analytics.average_score.toFixed(1)} / 4.0
                  </span>
                  <span
                    className={cn(
                      'inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-mono font-semibold',
                      trajectoryTrendDelta > 0.05
                        ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                        : trajectoryTrendDelta < -0.05
                          ? 'border-red-500/25 bg-red-500/10 text-red-700 dark:text-red-300'
                          : 'border-border bg-secondary text-secondary-foreground'
                    )}
                  >
                    {trajectoryTrendDelta > 0.05 ? (
                      <ArrowUpRight className="size-3.5" aria-hidden="true" />
                    ) : trajectoryTrendDelta < -0.05 ? (
                      <ArrowDownRight className="size-3.5" aria-hidden="true" />
                    ) : (
                      <Minus className="size-3.5" aria-hidden="true" />
                    )}
                    Trajectory: {formatDelta(trajectoryTrendDelta)} pts
                  </span>
                </div>
              )}
            </div>

            {analyticsLoading ? (
              <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-3">
                {[1, 2, 3].map((item) => (
                  <div
                    key={item}
                    className="h-28 animate-pulse rounded-xl border border-border bg-muted/40"
                  />
                ))}
              </div>
            ) : !analytics || analytics.total_sessions === 0 ? (
              <div className="mt-4 space-y-4">
                <div className="flex flex-col gap-2 rounded-xl border border-dashed border-border bg-muted/20 p-5 sm:flex-row sm:items-center sm:justify-between">
                  <div className="flex items-start gap-3">
                    <Info className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
                    <div className="space-y-1">
                      <p className="text-sm font-medium text-foreground">
                        {!currentUser
                          ? 'Sign in to track your longitudinal skill trajectory'
                          : 'Complete your first evaluated mock interview to unlock trajectory analytics'}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {!currentUser
                          ? 'Guest sessions are temporary. Signed-in accounts track dimension deltas across completed rounds and question replays.'
                          : 'Once at least one session reaches report_ready, this panel charts your strong dimensions, recurring weak spots, replay gains, and 7-day priority plan.'}
                      </p>
                    </div>
                  </div>
                  <Link
                    href="/interviews/new"
                    className={cn(buttonVariants({ variant: 'outline', size: 'sm' }), 'shrink-0 self-start sm:self-center')}
                  >
                    Launch Practice Round
                  </Link>
                </div>

                {analytics && cohortBenchmark && (
                  <CohortBenchmarkPanel
                    benchmark={cohortBenchmark}
                    fallbackDisclaimer={analytics.cohort_sample_disclaimer}
                  />
                )}
              </div>
            ) : (
              <div className="mt-5 space-y-5">
                <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                  {/* Strong vs Recurring Weak Dimensions */}
                  <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Strong vs Recurring Weak
                      </h3>
                      <Sparkles className="size-4 text-emerald-500" aria-hidden="true" />
                    </div>
                    <div className="space-y-2.5">
                      <div>
                        <span className="text-[11px] font-semibold text-emerald-700 dark:text-emerald-300">
                          Strong Dimensions (≥ 3.0)
                        </span>
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {strongDimensions.length > 0 ? (
                            strongDimensions.map((dim) => (
                              <span
                                key={dim.dimension}
                                className="inline-flex items-center gap-1.5 rounded-md border border-emerald-500/20 bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-300"
                              >
                                <span>{dim.dimension_name}</span>
                                <span className="font-mono text-[11px]">
                                  {dim.latest_score.toFixed(1)}
                                </span>
                                {Math.abs(dim.trajectory_delta) > 0.05 && (
                                  <span className="font-mono text-[10px] opacity-80">
                                    ({formatDelta(dim.trajectory_delta)})
                                  </span>
                                )}
                              </span>
                            ))
                          ) : (
                            <span className="text-xs text-muted-foreground">
                              Building baseline across completed rounds.
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="border-t border-border/60 pt-2.5">
                        <span className="text-[11px] font-semibold text-amber-700 dark:text-amber-300">
                          Recurring Weak Dimensions (&lt; 2.5)
                        </span>
                        <div className="mt-1.5 flex flex-wrap gap-1.5">
                          {weakDimensions.length > 0 ? (
                            weakDimensions.map((dim) => (
                              <span
                                key={dim.dimension}
                                className="inline-flex items-center gap-1.5 rounded-md border border-amber-500/20 bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-700 dark:text-amber-300"
                              >
                                <span>{dim.dimension_name}</span>
                                <span className="font-mono text-[11px]">
                                  {dim.latest_score.toFixed(1)}
                                </span>
                                {Math.abs(dim.trajectory_delta) > 0.05 && (
                                  <span className="font-mono text-[10px] opacity-80">
                                    ({formatDelta(dim.trajectory_delta)})
                                  </span>
                                )}
                              </span>
                            ))
                          ) : (
                            <span className="text-xs text-muted-foreground">
                              No recurring weak dimensions flagged below 2.5.
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Replay Improvements Summary (`replay_summary`) */}
                  <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Replay Improvements
                      </h3>
                      <RotateCcw className="size-4 text-primary" aria-hidden="true" />
                    </div>
                    <div className="flex items-baseline gap-3">
                      <div>
                        <div className="text-2xl font-extrabold font-mono text-foreground">
                          {replaySummary?.replayed_turns_count ?? analytics.replays_completed}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          replayed turns
                        </div>
                      </div>
                      <div className="h-8 w-px bg-border" />
                      <div>
                        <div
                          className={cn(
                            'text-2xl font-extrabold font-mono',
                            (replaySummary?.average_improvement_delta ?? analytics.avg_replay_delta) > 0
                              ? 'text-emerald-600 dark:text-emerald-400'
                              : (replaySummary?.average_improvement_delta ?? analytics.avg_replay_delta) < 0
                                ? 'text-red-600 dark:text-red-400'
                                : 'text-foreground'
                          )}
                        >
                          {formatDelta(
                            replaySummary?.average_improvement_delta ?? analytics.avg_replay_delta
                          )}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          avg replay delta
                        </div>
                      </div>
                      {replaySummary && replaySummary.total_replay_attempts > 0 && (
                        <>
                          <div className="h-8 w-px bg-border" />
                          <div>
                            <div className="text-2xl font-extrabold font-mono text-foreground">
                              {replaySummary.improved_turns_count}/{replaySummary.replayed_turns_count}
                            </div>
                            <div className="text-[11px] text-muted-foreground">
                              improved ({replaySummary.total_replay_attempts} attempts)
                            </div>
                          </div>
                        </>
                      )}
                    </div>
                    <p className="text-xs text-muted-foreground leading-relaxed">
                      {(replaySummary?.replayed_turns_count ?? analytics.replays_completed) > 0
                        ? `Across ${replaySummary?.replayed_turns_count ?? analytics.replays_completed} re-attempted turn(s), revised answers shifted rubric scores by ${formatDelta(replaySummary?.average_improvement_delta ?? analytics.avg_replay_delta)} points on average.`
                        : 'Open any completed report and use "Replay Question" to iterate on weak answers and measure rubric gains.'}
                    </p>
                  </div>

                  {/* Priority Competencies (`priority_competencies`) */}
                  <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Priority Competencies
                      </h3>
                      <Target className="size-4 text-amber-500" aria-hidden="true" />
                    </div>
                    {priorityCompetencies.length > 0 ? (
                      <ul className="space-y-2">
                        {priorityCompetencies.slice(0, 3).map((comp) => (
                          <li
                            key={comp.dimension}
                            className="rounded-lg border border-border/70 bg-card px-3 py-2 text-xs space-y-1"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-semibold text-foreground">
                                {comp.dimension_name}
                              </span>
                              <div className="flex items-center gap-1.5 shrink-0">
                                {comp.latest_score !== null && (
                                  <span className="font-mono text-[11px] text-muted-foreground">
                                    {comp.latest_score.toFixed(1)}/4.0
                                  </span>
                                )}
                                <span
                                  className={cn(
                                    'rounded-full px-2 py-0.5 text-[10px] font-bold uppercase',
                                    comp.priority.toLowerCase() === 'high'
                                      ? 'bg-red-500/10 text-red-700 dark:text-red-300'
                                      : comp.priority.toLowerCase() === 'medium'
                                        ? 'bg-amber-500/10 text-amber-700 dark:text-amber-300'
                                        : 'bg-secondary text-secondary-foreground'
                                  )}
                                >
                                  {comp.priority}
                                </span>
                              </div>
                            </div>
                            {comp.recommended_focus && (
                              <p className="text-[11px] text-muted-foreground line-clamp-2">
                                {comp.recommended_focus}
                              </p>
                            )}
                          </li>
                        ))}
                      </ul>
                    ) : (
                      <p className="text-xs text-muted-foreground">
                        No priority competency gaps flagged.
                      </p>
                    )}
                  </div>
                </div>

                {/* Dimension Trajectories (`dimension_trajectories`) */}
                {dimensionTrajectories.length > 0 && (
                  <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        <Layers className="size-3.5 text-primary" aria-hidden="true" />
                        Dimension Trajectories ({dimensionTrajectories.length})
                      </h3>
                      <span className="text-[11px] font-mono text-muted-foreground">
                        First → Latest (0.0 – 4.0)
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                      {dimensionTrajectories.map((dim) => (
                        <div
                          key={dim.dimension}
                          className="rounded-lg border border-border bg-card p-3 space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="text-xs font-semibold text-foreground truncate">
                              {dim.dimension_name}
                            </span>
                            <span
                              className={cn(
                                'rounded-full px-2 py-0.5 text-[10px] font-semibold capitalize shrink-0',
                                dim.trend === 'improving'
                                  ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                                  : dim.trend === 'declining'
                                    ? 'bg-red-500/10 text-red-700 dark:text-red-300'
                                    : 'bg-secondary text-secondary-foreground'
                              )}
                            >
                              {dim.trend}
                            </span>
                          </div>
                          <div className="flex items-center justify-between text-[11px] text-muted-foreground font-mono">
                            <span>
                              {dim.first_score.toFixed(1)} → {dim.latest_score.toFixed(1)} (avg{' '}
                              {dim.average_score.toFixed(1)})
                            </span>
                            <span
                              className={cn(
                                'font-semibold',
                                dim.trajectory_delta > 0.05
                                  ? 'text-emerald-600 dark:text-emerald-400'
                                  : dim.trajectory_delta < -0.05
                                    ? 'text-red-600 dark:text-red-400'
                                    : 'text-muted-foreground'
                              )}
                            >
                              {formatDelta(dim.trajectory_delta)}
                            </span>
                          </div>
                          <div className="text-[10px] text-muted-foreground">
                            {dim.sessions_count} session{dim.sessions_count === 1 ? '' : 's'} •{' '}
                            {dim.attempts_count} attempt{dim.attempts_count === 1 ? '' : 's'}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Session Score Trajectory Timeline */}
                {analytics.trajectory.length > 0 && (
                  <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        Recent Evaluated Sessions ({analytics.total_sessions} total)
                      </h3>
                      <span className="text-[11px] font-mono text-muted-foreground">
                        0.0 – 4.0 Rubric Scale
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                      {analytics.trajectory.slice(-4).map((point) => {
                        const pct = Math.max(0, Math.min(100, Math.round((point.score / 4) * 100)));
                        const parsed = new Date(point.date);
                        const dateLabel = Number.isNaN(parsed.getTime())
                          ? 'Recent'
                          : parsed.toLocaleDateString('en-US', {
                              month: 'short',
                              day: 'numeric',
                            });
                        return (
                          <Link
                            key={point.session_id}
                            href={`/interviews/${encodeURIComponent(point.session_id)}/report`}
                            className="rounded-lg border border-border bg-card p-3 transition-colors hover:border-primary/40"
                          >
                            <div className="flex items-center justify-between gap-2 text-xs">
                              <span className="truncate font-semibold text-foreground">
                                {point.role_title || 'Mock Interview'}
                              </span>
                              <span className="shrink-0 font-mono font-bold text-primary">
                                {point.score.toFixed(1)}
                              </span>
                            </div>
                            <div className="mt-0.5 flex items-center justify-between text-[11px] text-muted-foreground">
                              <span className="truncate">{point.company_name || 'Practice'}</span>
                              <span>{dateLabel}</span>
                            </div>
                            <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-secondary">
                              <div
                                className="h-full rounded-full bg-primary"
                                style={{ width: `${pct}%` }}
                              />
                            </div>
                          </Link>
                        );
                      })}
                    </div>
                  </div>
                )}

                {/* 7-Day Priority Practice Plan (`seven_day_priority_plan`) */}
                {sevenDayPlan.length > 0 && (
                  <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
                    <div className="flex items-center justify-between">
                      <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-muted-foreground">
                        <Calendar className="size-3.5 text-primary" aria-hidden="true" />
                        7-Day Priority Practice Plan
                      </h3>
                      <span className="text-[11px] text-muted-foreground">
                        Tailored to your recurring competency gaps
                      </span>
                    </div>
                    <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                      {sevenDayPlan.map((dayItem) => (
                        <div
                          key={dayItem.day}
                          className="rounded-lg border border-border bg-card p-3 space-y-1.5"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="rounded-md bg-primary/10 px-2 py-0.5 font-mono text-[10px] font-bold text-primary">
                              Day {dayItem.day}
                            </span>
                            {dayItem.competency && (
                              <span className="truncate text-[10px] font-medium text-muted-foreground">
                                {formatCohortLabel(dayItem.competency)}
                              </span>
                            )}
                          </div>
                          <div className="text-xs font-semibold text-foreground">
                            {dayItem.theme}
                          </div>
                          {dayItem.objective && (
                            <p className="text-[11px] text-muted-foreground leading-snug">
                              {dayItem.objective}
                            </p>
                          )}
                          {dayItem.drill && (
                            <p className="border-t border-border/60 pt-1.5 text-[11px] text-foreground/90 leading-snug">
                              <span className="font-semibold">Drill:</span> {dayItem.drill}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Consented Cohort Benchmark (`cohort_benchmark`) */}
                {cohortBenchmark ? (
                  <CohortBenchmarkPanel
                    benchmark={cohortBenchmark}
                    fallbackDisclaimer={analytics.cohort_sample_disclaimer}
                  />
                ) : analytics.cohort_sample_disclaimer ? (
                  <p className="text-[11px] text-muted-foreground flex items-center gap-1.5">
                    <Info className="size-3.5 shrink-0" aria-hidden="true" />
                    <span>{analytics.cohort_sample_disclaimer}</span>
                  </p>
                ) : null}
              </div>
            )}
          </section>

          {/* Discovered Company-Asked LeetCode Self-Study Links */}
          {visibleRecentLeetCodeLinks.length > 0 && (
            <section
              aria-labelledby="hub-leetcode-study-heading"
              className="mt-6 rounded-2xl border border-border bg-card p-5 shadow-xs space-y-3"
            >
              <div className="flex flex-col gap-1 border-b border-border pb-3 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h2
                    id="hub-leetcode-study-heading"
                    className="flex items-center gap-2 text-sm font-bold text-foreground"
                  >
                    <Code2 className="size-4 text-primary" aria-hidden="true" />
                    Company-Asked LeetCode Self-Study Links
                    {visibleRecentLeetCodeContext && (
                      <span className="text-xs font-normal text-muted-foreground">
                        ({visibleRecentLeetCodeContext.roleTitle} @ {visibleRecentLeetCodeContext.companyName})
                      </span>
                    )}
                  </h2>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    DSA problems are provided as LeetCode-only self-study links to solve independently—not asked as live quiz questions.
                  </p>
                </div>
              </div>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {visibleRecentLeetCodeLinks.slice(0, 6).map((item) => (
                  <a
                    key={item.slug}
                    href={item.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="group flex flex-col justify-between gap-2 rounded-xl border border-border bg-background/60 p-3 text-xs transition-colors hover:border-primary/40"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {item.problemNumber !== undefined && (
                          <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-[10px] font-bold text-primary">
                            #{item.problemNumber}
                          </span>
                        )}
                        {item.difficulty && (
                          <span className="rounded bg-secondary px-1.5 py-0.5 text-[10px] font-semibold text-secondary-foreground">
                            {item.difficulty}
                          </span>
                        )}
                        <span className="rounded border border-border px-1.5 py-0.5 text-[10px] text-muted-foreground">
                          {item.sourceBasis}
                        </span>
                      </div>
                      <ExternalLink className="size-3.5 shrink-0 text-primary" aria-hidden="true" />
                    </div>
                    <div className="font-semibold text-foreground group-hover:text-primary transition-colors">
                      {item.title}
                    </div>
                  </a>
                ))}
              </div>
            </section>
          )}
        </div>
      </div>

      {/* Main Content Area */}
      <div className="mx-auto max-w-7xl px-4 pt-8 sm:px-6 lg:px-8">
        {/* Search & Filters */}
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input
              type="text"
              aria-label="Search interview sessions by role or company"
              placeholder="Search by role or company..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="pl-9 bg-card"
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Status Filter */}
            <div className="flex items-center rounded-lg border border-border bg-card p-1 text-xs">
              <button
                type="button"
                onClick={() => setStatusFilter('all')}
                className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
                  statusFilter === 'all'
                    ? 'bg-primary text-primary-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                All Status
              </button>
              <button
                type="button"
                onClick={() => setStatusFilter('completed')}
                className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
                  statusFilter === 'completed'
                    ? 'bg-primary text-primary-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                Completed
              </button>
              <button
                type="button"
                onClick={() => setStatusFilter('in_progress')}
                className={`rounded-md px-3 py-1.5 font-medium transition-colors ${
                  statusFilter === 'in_progress'
                    ? 'bg-primary text-primary-foreground shadow-xs'
                    : 'text-muted-foreground hover:text-foreground'
                }`}
              >
                Active / Paused
              </button>
            </div>

            {/* Type Filter */}
            <div className="flex items-center gap-1.5">
              <Filter className="size-4 text-muted-foreground ml-1" aria-hidden="true" />
              <select
                aria-label="Filter by interview round type"
                value={typeFilter}
                onChange={(e) => setTypeFilter(e.target.value as 'all' | InterviewType)}
                className="h-9 rounded-md border border-border bg-card px-3 text-xs text-foreground focus:outline-hidden focus:ring-2 focus:ring-primary"
              >
                <option value="all">All Round Types</option>
                {Object.entries(INTERVIEW_TYPES).map(([key, val]) => (
                  <option key={key} value={key}>
                    {val.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* Sessions List */}
        <div className="mt-6">
          {loading ? (
            <div className="space-y-4">
              {[1, 2, 3].map((n) => (
                <div
                  key={n}
                  className="h-28 animate-pulse rounded-xl border border-border bg-card/60"
                />
              ))}
            </div>
          ) : filteredSessions.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-border bg-card/50 p-12 text-center">
              <div className="mx-auto flex size-14 items-center justify-center rounded-2xl bg-secondary text-secondary-foreground">
                <BrainCircuit className="size-7" aria-hidden="true" />
              </div>
              <h3 className="mt-4 text-lg font-semibold text-foreground">
                {sessions.length === 0 ? 'No interview sessions yet' : 'No matching sessions found'}
              </h3>
              <p className="mx-auto mt-2 max-w-sm text-sm text-muted-foreground">
                {sessions.length === 0
                  ? 'Start your first calibrated AI mock interview session with tailored questions, code execution, and defensible rubrics.'
                  : 'Try adjusting your search criteria or resetting the status and interview round filters.'}
              </p>
              {sessions.length === 0 ? (
                <div className="mt-6">
                  <Link href="/interviews/new" className={cn(buttonVariants(), 'gap-2')}>
                    <Plus className="size-4" aria-hidden="true" />
                    Start Your First Interview
                  </Link>
                </div>
              ) : (
                <div className="mt-6">
                  <Button
                    variant="outline"
                    onClick={() => {
                      setSearchQuery('');
                      setStatusFilter('all');
                      setTypeFilter('all');
                    }}
                  >
                    Clear Filters
                  </Button>
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-4">
              {filteredSessions.map((session) => {
                const typeConfig = INTERVIEW_TYPES[session.interviewType] || {
                  label: session.interviewType,
                  description: '',
                  badge: 'Interview',
                };
                const diffConfig = INTERVIEW_DIFFICULTIES[session.difficulty] || {
                  label: session.difficulty,
                };
                const readinessConfig = session.readinessBand
                  ? READINESS_BANDS[session.readinessBand]
                  : null;

                const isCompleted = session.status === 'completed';
                const isInProgress = session.status === 'in_progress';
                const isPaused = session.status === 'paused';

                const parsedDate = new Date(session.completedAt || session.createdAt);
                const formattedDate = Number.isNaN(parsedDate.getTime())
                  ? 'Recent'
                  : parsedDate.toLocaleDateString('en-US', {
                      month: 'short',
                      day: 'numeric',
                      year: 'numeric',
                    });

                return (
                  <article
                    key={session.id}
                    className="group relative flex flex-col justify-between gap-4 rounded-xl border border-border bg-card p-5 shadow-xs transition-all hover:border-primary/40 hover:shadow-md md:flex-row md:items-center"
                  >
                    <div className="space-y-2">
                      {/* Top Badges */}
                      <div className="flex flex-wrap items-center gap-2">
                        {/* Status Badge */}
                        {isCompleted && (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/20 bg-emerald-500/10 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                            <CheckCircle2 className="size-3" aria-hidden="true" />
                            Completed
                          </span>
                        )}
                        {isInProgress && (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-blue-500/20 bg-blue-500/10 px-2.5 py-0.5 text-xs font-semibold text-blue-700 dark:text-blue-300">
                            <span className="size-1.5 rounded-full bg-blue-500 animate-pulse" />
                            In Progress
                          </span>
                        )}
                        {isPaused && (
                          <span className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/20 bg-amber-500/10 px-2.5 py-0.5 text-xs font-semibold text-amber-700 dark:text-amber-300">
                            <PauseCircle className="size-3" aria-hidden="true" />
                            Paused
                          </span>
                        )}

                        <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
                          {typeConfig.label}
                        </span>

                        <span className="text-xs text-muted-foreground">
                          • {formattedDate}
                        </span>
                      </div>

                      {/* Title & Company */}
                      <div>
                        <h2 className="text-base font-semibold text-foreground group-hover:text-primary transition-colors">
                          {session.jobTitle}
                        </h2>
                        <p className="text-sm font-medium text-muted-foreground">
                          {session.companyName}
                        </p>
                      </div>

                      {/* Metadata Row: Mode, Duration, Difficulty, Language */}
                      <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground pt-1">
                        <span className="inline-flex items-center gap-1">
                          <Code2 className="size-3.5" aria-hidden="true" />
                          <span className="capitalize">{session.inputMode} mode</span>
                        </span>
                        <span>•</span>
                        <span className="inline-flex items-center gap-1">
                          <Clock className="size-3.5" aria-hidden="true" />
                          <span>{session.duration} min</span>
                        </span>
                        <span>•</span>
                        <span className="inline-flex items-center gap-1">
                          <Flame className="size-3.5 text-amber-500" aria-hidden="true" />
                          <span>{diffConfig.label}</span>
                        </span>
                        <span>•</span>
                        <span className="font-mono uppercase text-foreground/80">
                          {session.programmingLanguage}
                        </span>
                      </div>
                    </div>

                    {/* Right Side: Readiness & Action Buttons */}
                    <div className="flex flex-col sm:flex-row sm:items-center gap-4 pt-3 md:pt-0 border-t border-border md:border-t-0 shrink-0">
                      {/* Readiness Band info (if completed) */}
                      {isCompleted && readinessConfig && (
                        <div className="flex flex-col sm:items-end">
                          <div className="flex items-center gap-2">
                            <span
                              className={`inline-flex items-center rounded-md border px-2.5 py-1 text-xs font-semibold ${readinessConfig.badgeClass}`}
                            >
                              {readinessConfig.label}
                            </span>
                          </div>
                          {session.overallScore !== undefined && (
                            <span className="mt-1 text-xs text-muted-foreground font-mono">
                              Rubric: {session.overallScore.toFixed(1)} / 4.0
                            </span>
                          )}
                        </div>
                      )}

                      {/* Action buttons */}
                      <div className="flex items-center gap-2">
                        {isCompleted ? (
                          <Link
                            href={`/interviews/${encodeURIComponent(session.id)}/report`}
                            className={cn(buttonVariants({ variant: 'outline', size: 'sm' }), 'gap-1.5 shadow-2xs')}
                          >
                            <FileCheck className="size-4 text-primary" aria-hidden="true" />
                            View Report
                          </Link>
                        ) : (
                          <Link
                            href={`/interviews/${encodeURIComponent(session.id)}`}
                            className={cn(buttonVariants({ size: 'sm' }), 'gap-1.5 shadow-2xs font-semibold')}
                          >
                            <PlayCircle className="size-4" aria-hidden="true" />
                            Continue Session
                          </Link>
                        )}

                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label={`Delete interview session for ${session.jobTitle}`}
                          disabled={deletingId === session.id}
                          onClick={() => handleDelete(session.id, session.jobTitle)}
                          className="text-muted-foreground hover:text-destructive hover:bg-destructive/10"
                        >
                          <Trash2 className="size-4" aria-hidden="true" />
                        </Button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function CohortBenchmarkPanel({
  benchmark,
  fallbackDisclaimer,
}: {
  benchmark: NonNullable<CandidateAnalyticsSummary['cohort_benchmark']>;
  fallbackDisclaimer?: string;
}) {
  const threshold = benchmark.sample_size_threshold || 20;
  const cohortEntries: CohortBenchmarkEntry[] = Object.values(benchmark.cohorts ?? {});
  const isSufficient = Boolean(benchmark.sample_size_sufficient);

  return (
    <div className="rounded-xl border border-border bg-background/60 p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-muted-foreground">
          <Users className="size-3.5 text-primary" aria-hidden="true" />
          Consented Cohort Benchmark ({formatCohortLabel(benchmark.cohort_by)})
        </h3>
        <span className="rounded-md border border-border bg-card px-2 py-0.5 text-[10px] font-mono text-muted-foreground">
          {isSufficient
            ? `n = ${benchmark.total_consented_sessions} consented sessions (≥ ${threshold})`
            : `Suppressed (< ${threshold} consented sessions)`}
        </span>
      </div>

      {!isSufficient ? (
        <div
          role="status"
          className="flex items-start gap-2.5 rounded-lg border border-amber-500/25 bg-amber-500/10 p-3 text-xs text-amber-900 dark:text-amber-100"
        >
          <Info className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden="true" />
          <div className="space-y-1">
            <p className="font-semibold">
              Comparative Cohort Benchmarks Suppressed (&lt; {threshold} Sample Threshold)
            </p>
            <p className="text-[11px] text-amber-800 dark:text-amber-200 leading-relaxed">
              {benchmark.disclaimer ||
                fallbackDisclaimer ||
                `Fewer than ${threshold} consented sessions are available for this cohort, so comparative scores and readiness distributions are withheld to avoid misleading small-sample claims.`}
            </p>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {cohortEntries.map((entry) => (
            <div
              key={entry.cohort}
              className="rounded-lg border border-border bg-card p-3.5 space-y-2"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-foreground">
                  {formatCohortLabel(entry.cohort)}
                </span>
                <span className="font-mono text-[11px] text-muted-foreground">
                  {entry.sample_size_sufficient
                    ? `n = ${entry.sample_size}`
                    : `< ${entry.sample_size_threshold || threshold} (suppressed)`}
                </span>
              </div>

              {!entry.sample_size_sufficient ? (
                <p className="text-[11px] text-amber-700 dark:text-amber-300">
                  {entry.disclaimer ||
                    `Suppressed (< ${entry.sample_size_threshold || threshold} consented sessions in cohort).`}
                </p>
              ) : (
                <>
                  <div className="flex flex-wrap items-baseline gap-4 text-xs">
                    <div>
                      <span className="text-muted-foreground">Mean: </span>
                      <span className="font-mono font-bold text-foreground">
                        {entry.mean_overall_score !== null
                          ? `${entry.mean_overall_score.toFixed(2)} / 4.0`
                          : 'N/A'}
                      </span>
                    </div>
                    {entry.median_overall_score !== null && (
                      <div>
                        <span className="text-muted-foreground">Median: </span>
                        <span className="font-mono font-semibold text-foreground">
                          {entry.median_overall_score.toFixed(2)}
                        </span>
                      </div>
                    )}
                  </div>

                  {Object.keys(entry.readiness_band_distribution ?? {}).length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {Object.entries(entry.readiness_band_distribution).map(
                        ([band, count]) => (
                          <span
                            key={band}
                            className="rounded-md bg-secondary px-2 py-0.5 text-[10px] font-medium text-secondary-foreground"
                          >
                            {band}: {count}
                          </span>
                        )
                      )}
                    </div>
                  )}

                  {entry.comparative_summary && (
                    <p className="text-[11px] text-muted-foreground leading-relaxed">
                      {entry.comparative_summary}
                    </p>
                  )}
                </>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
