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
  Search,
  Filter,
  Scale,
  ExternalLink,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button, buttonVariants } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import { usePreferences } from '@/context/PreferencesContext';
import {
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
  type DiscoveredLeetCodeStudyLink,
  type InterviewSession,
  type InterviewType,
  type InterviewStatus,
} from '@/lib/interviews';

export default function InterviewHubPage() {
  const { currentUser, isHydrated } = usePreferences();
  const [sessions, setSessions] = useState<InterviewSession[]>([]);
  const [loading, setLoading] = useState(true);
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

  const stats = useMemo(() => calculateHubStatistics(sessions), [sessions]);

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

  const isAdmin = isHydrated && currentUser?.role === 'admin';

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
          <div className="mt-8 max-w-sm">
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
          </div>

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
                  <p className="text-xs text-muted-foreground mt-0.5">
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
                          <span className="rounded bg-primary/10 px-1.5 py-0.5 font-mono text-xs font-bold text-primary">
                            #{item.problemNumber}
                          </span>
                        )}
                        {item.difficulty && (
                          <span className="rounded bg-secondary px-1.5 py-0.5 text-xs font-semibold text-secondary-foreground">
                            {item.difficulty}
                          </span>
                        )}
                        <span className="rounded border border-border px-1.5 py-0.5 text-xs text-muted-foreground">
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
                  className="h-28 rounded-xl border border-border bg-card/60"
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
                    className="group relative flex flex-col justify-between gap-4 rounded-xl border border-border bg-card p-5 transition-colors hover:border-primary/40 md:flex-row md:items-center"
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
