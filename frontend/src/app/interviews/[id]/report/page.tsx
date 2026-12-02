'use client';

import { Suspense, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter } from 'next/navigation';
import {
  BrainCircuit,
  ArrowLeft,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  Code2,
  ExternalLink,
  RotateCcw,
  Sparkles,
  Printer,
  ChevronDown,
  ChevronUp,
  Calendar,
  Check,
  AlertCircle,
  Layers,
  Terminal,
  Quote,
  Scale,
  Globe,
  Trash2,
  MicOff,
  FileX,
  TrendingUp,
} from 'lucide-react';
import { toast } from 'sonner';
import { Button, buttonVariants } from '@/components/ui/button';
import { cn } from 'cn';
import {
  fetchInterviewSources,
  isRecord,
  asStringArray,
} from '@/lib/interviewApi';
import {
  deleteInterview,
  getInterviewReport,
  getInterview,
  replayQuestion,
  READINESS_BANDS,
  INTERVIEW_TYPES,
  type AttemptComparisonItem,
  type DeleteInterviewScope,
  type InterviewReport,
  type InterviewSession,
  type LeetCodeRecommendation,
  type QuestionReview,
  type SourceEvidenceItem,
} from '@/lib/interviews';
import type { SourceConfidenceLabel } from '@/types/interview';

function safeHttpUrl(rawUrl?: string | null): string | null {
  if (!rawUrl) return null;
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function safeLeetCodeProblemUrl(rawUrl?: string | null): string | null {
  const httpUrl = safeHttpUrl(rawUrl);
  if (!httpUrl) return null;
  try {
    const parsed = new URL(httpUrl);
    const hostname = parsed.hostname.toLowerCase();
    if (hostname !== 'leetcode.com' && hostname !== 'www.leetcode.com') {
      return null;
    }
    const lowerPath = parsed.pathname.toLowerCase();
    if (!lowerPath.startsWith('/problems/')) {
      return null;
    }
    const slugPart = parsed.pathname.slice('/problems/'.length).replace(/^\/+/, '');
    if (!slugPart) {
      return null;
    }
    return parsed.toString();
  } catch {
    return null;
  }
}

function getLeetCodeRecommendationMeta(item: LeetCodeRecommendation): {
  problemNumber?: number;
  sourceBasis?: string;
  verifiedVia?: string;
} {
  const unknownItem: unknown = item;
  const rec = isRecord(unknownItem) ? unknownItem : {};
  const problemNumber =
    typeof item.problem_number === 'number' && Number.isFinite(item.problem_number)
      ? item.problem_number
      : typeof rec.problem_number === 'number' && Number.isFinite(rec.problem_number)
        ? rec.problem_number
        : undefined;
  const sourceBasis =
    typeof item.source_basis === 'string' && item.source_basis.trim()
      ? item.source_basis.trim()
      : typeof rec.source_basis === 'string' && rec.source_basis.trim()
        ? rec.source_basis.trim()
        : undefined;
  const verifiedVia =
    typeof rec.verified_via === 'string' && rec.verified_via.trim()
      ? rec.verified_via.trim()
      : undefined;
  return { problemNumber, sourceBasis, verifiedVia };
}

const CONFIDENCE_BADGE_CLASSES: Record<SourceConfidenceLabel, string> = {
  High: 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300',
  Medium: 'border-blue-500/25 bg-blue-500/10 text-blue-700 dark:text-blue-300',
  Low: 'border-amber-500/25 bg-amber-500/10 text-amber-700 dark:text-amber-300',
  Generated: 'border-border bg-secondary text-secondary-foreground',
};

const DATE_KIND_LABELS: Record<string, string> = {
  publication: 'Publication date',
  claimed_interview: 'Claimed interview date',
  search_engine: 'Search indexed date',
  unknown: 'Unknown date',
};

function formatShortDate(raw?: string | null): string | null {
  if (!raw) return null;
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

function extractDimensionDeltas(item: AttemptComparisonItem): Record<string, number> {
  const unknownItem: unknown = item;
  if (!isRecord(unknownItem)) return {};
  const rawDeltas = unknownItem.dimension_deltas;
  if (!isRecord(rawDeltas)) return {};
  const result: Record<string, number> = {};
  for (const [k, v] of Object.entries(rawDeltas)) {
    if (typeof v === 'number' && Number.isFinite(v)) {
      result[k] = v;
    }
  }
  return result;
}

function ReportContent() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const id = params?.id;

  const [report, setReport] = useState<InterviewReport | null>(null);
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [fetchedSources, setFetchedSources] = useState<SourceEvidenceItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Replay Question state
  const [replayingQuestionId, setReplayingQuestionId] = useState<string | null>(null);
  const [revisedAnswer, setRevisedAnswer] = useState('');
  const [replaySubmitting, setReplaySubmitting] = useState(false);
  const [replayComparison, setReplayComparison] = useState<{
    previousScore: number;
    newScore: number;
    scoreLabel: string;
    feedback: string;
  } | null>(null);

  // Privacy & Data Deletion state
  const [pendingDeleteScope, setPendingDeleteScope] = useState<DeleteInterviewScope | null>(null);
  const [deletingScope, setDeletingScope] = useState<DeleteInterviewScope | null>(null);

  // Expanded answer models
  const [expandedModels, setExpandedModels] = useState<Record<string, boolean>>({});

  useEffect(() => {
    if (!id) return;
    let active = true;
    Promise.all([
      getInterviewReport(id),
      getInterview(id),
      fetchInterviewSources(id).catch(() => [] as SourceEvidenceItem[]),
    ])
      .then(([rep, sess, sources]) => {
        if (!active) return;
        setReport(rep);
        setSession(sess);
        setFetchedSources(sources);
        setLoading(false);
      })
      .catch((err) => {
        console.error('Failed to load interview report:', err);
        if (active) {
          setLoadError(
            err instanceof Error
              ? err.message
              : 'Could not load the evaluation report. Please try again.'
          );
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [id]);

  const combinedSources = useMemo(() => {
    const merged: SourceEvidenceItem[] = [];
    const seen = new Set<string>();
    const addUnique = (src: SourceEvidenceItem) => {
      const key = src.source_id || `${src.provider}:${src.url ?? ''}:${src.title ?? ''}`;
      if (seen.has(key)) return;
      seen.add(key);
      merged.push(src);
    };
    for (const src of fetchedSources) addUnique(src);
    for (const src of report?.sourceSummary ?? []) addUnique(src);
    return merged;
  }, [fetchedSources, report?.sourceSummary]);

  const replayMatrixItems = useMemo<AttemptComparisonItem[]>(() => {
    if (!report) return [];
    const byKey = new Map<string, AttemptComparisonItem>();
    for (const item of report.replayDeltas ?? []) {
      byKey.set(item.question_id || item.turn_id, item);
    }
    for (const q of report.questions) {
      if (q.replayHistory && q.replayHistory.length > 0 && !byKey.has(q.id)) {
        const latest = q.replayHistory[q.replayHistory.length - 1];
        const orig = q.replayHistory[0].score;
        byKey.set(q.id, {
          turn_id: q.turnId ?? q.id,
          question_id: q.id,
          question_title: q.prompt,
          original_score: orig,
          replay_score: latest.score,
          delta: Number((latest.score - orig).toFixed(2)),
          improved_dimensions: [],
        });
      }
    }
    return Array.from(byKey.values());
  }, [report]);

  function toggleModelAnswer(questionId: string) {
    setExpandedModels((prev) => ({
      ...prev,
      [questionId]: !prev[questionId],
    }));
  }

  function startReplay(question: QuestionReview) {
    setReplayingQuestionId(question.id);
    setRevisedAnswer(question.candidateAnswer);
    setReplayComparison(null);
  }

  async function handleReplaySubmit(e: React.FormEvent, questionId: string) {
    e.preventDefault();
    if (!id || !revisedAnswer.trim()) return;
    setReplaySubmitting(true);
    try {
      const result = await replayQuestion(id, questionId, revisedAnswer.trim());
      setReplayComparison({
        previousScore: result.previousScore,
        newScore: result.score,
        scoreLabel: result.scoreLabel,
        feedback: result.feedback,
      });

      const resultUnknown: unknown = result;
      const improvedDims = isRecord(resultUnknown)
        ? asStringArray(resultUnknown.improved_dimensions)
        : [];

      if (report) {
        const targetQuestion = report.questions.find((q) => q.id === questionId);
        const updatedQuestions = report.questions.map((q) => {
          if (q.id === questionId) {
            const history = q.replayHistory ? [...q.replayHistory] : [];
            history.push({
              answer: revisedAnswer.trim(),
              score: result.score,
              feedback: result.feedback,
              replayedAt: new Date().toISOString(),
            });
            return {
              ...q,
              score: result.score,
              scoreLabel: result.scoreLabel,
              evaluatorFeedback: result.feedback,
              candidateAnswer: revisedAnswer.trim(),
              replayHistory: history,
            };
          }
          return q;
        });

        const existingDeltas = report.replayDeltas ? [...report.replayDeltas] : [];
        const deltaIdx = existingDeltas.findIndex((d) => d.question_id === questionId);
        const nextDeltaItem: AttemptComparisonItem = {
          turn_id: targetQuestion?.turnId ?? questionId,
          question_id: questionId,
          question_title: targetQuestion?.prompt ?? `Question ${targetQuestion?.questionNumber ?? ''}`,
          original_score:
            deltaIdx >= 0 ? existingDeltas[deltaIdx].original_score : result.previousScore,
          replay_score: result.score,
          delta: Number(
            (
              result.score -
              (deltaIdx >= 0 ? existingDeltas[deltaIdx].original_score : result.previousScore)
            ).toFixed(2)
          ),
          improved_dimensions: improvedDims,
        };
        if (deltaIdx >= 0) {
          existingDeltas[deltaIdx] = nextDeltaItem;
        } else {
          existingDeltas.push(nextDeltaItem);
        }

        setReport({
          ...report,
          questions: updatedQuestions,
          replayDeltas: existingDeltas,
        });
      }

      // Sync authoritative server replay_deltas if backend persisted them on report
      void getInterviewReport(id)
        .then((refreshed) => {
          if (refreshed && refreshed.replayDeltas && refreshed.replayDeltas.length > 0) {
            setReport((prev) =>
              prev ? { ...prev, replayDeltas: refreshed.replayDeltas } : refreshed
            );
          }
        })
        .catch(() => null);

      toast.success('Question re-evaluated! Score comparison updated.');
    } catch {
      toast.error('Could not submit revised answer. Please try again.');
    } finally {
      setReplaySubmitting(false);
    }
  }

  async function handleConfirmedDelete(scope: DeleteInterviewScope) {
    if (!id) return;
    setDeletingScope(scope);
    try {
      await deleteInterview(id, scope);
      setPendingDeleteScope(null);
      if (scope === 'audio') {
        toast.success('Audio recordings deleted for this interview session.');
      } else if (scope === 'transcripts') {
        toast.success('Candidate transcripts deleted for this interview session.');
        setReport((prev) =>
          prev
            ? {
                ...prev,
                questions: prev.questions.map((q) => ({
                  ...q,
                  candidateAnswer: '[Transcript deleted by candidate]',
                })),
              }
            : prev
        );
      } else {
        toast.success('Entire interview session deleted.');
        router.push('/interviews');
      }
    } catch {
      toast.error('Failed to complete deletion request. Please try again.');
    } finally {
      setDeletingScope(null);
    }
  }

  if (loading) {
    return (
      <div className="min-h-screen bg-background flex flex-col items-center justify-center p-8 text-center space-y-4">
        <div className="size-10 animate-spin rounded-full border-2 border-primary border-t-transparent" />
        <p className="text-sm text-muted-foreground">Generating Defensible Coaching Report...</p>
      </div>
    );
  }

  if (!report) {
    return (
      <div className="min-h-screen bg-background p-8 flex flex-col items-center justify-center text-center">
        <AlertCircle className="size-12 text-destructive mb-3" />
        <h2 className="text-xl font-bold">{loadError ? 'Unable to Load Report' : 'Report Not Found'}</h2>
        <p className="mt-2 text-sm text-muted-foreground max-w-md">
          {loadError || 'Could not find an evaluation report for this interview session.'}
        </p>
        <Link href="/interviews" className={cn(buttonVariants(), 'mt-6')}>
          Return to Interview Hub
        </Link>
      </div>
    );
  }

  const bandInfo = READINESS_BANDS[report.readinessBand] ?? READINESS_BANDS.developing;
  const evaluatedDate = new Date(report.createdAt);
  const formattedEvaluatedDate = Number.isNaN(evaluatedDate.getTime())
    ? 'Recently'
    : evaluatedDate.toLocaleDateString();

  return (
    <div className="min-h-screen bg-background text-foreground pb-28">
      {/* Top Breadcrumb & Actions Bar */}
      <div className="border-b border-border bg-card px-4 py-4 sm:px-6 lg:px-8 print:hidden">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-2">
          <Link
            href="/interviews"
            className={cn(
              buttonVariants({ variant: 'ghost', size: 'sm' }),
              'gap-1.5 -ml-2 text-muted-foreground hover:text-foreground'
            )}
          >
            <ArrowLeft className="size-4" aria-hidden="true" />
            Back to Hub & History
          </Link>
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => window.print()}
              className="gap-1.5 text-xs shadow-2xs"
            >
              <Printer className="size-3.5" aria-hidden="true" />
              Print / Save PDF
            </Button>
            <Link
              href="/interviews/new"
              className={cn(buttonVariants({ size: 'sm' }), 'gap-1.5 text-xs shadow-2xs')}
            >
              <BrainCircuit className="size-3.5" aria-hidden="true" />
              Practice Another Round
            </Link>
          </div>
        </div>
      </div>

      <div className="mx-auto max-w-6xl px-4 pt-8 sm:px-6 lg:px-8 space-y-10">
        {/* 1. Header & Overall Readiness Band */}
        <section className="rounded-2xl border border-border bg-card p-6 sm:p-8 shadow-xs">
          <div className="flex flex-col gap-6 md:flex-row md:items-start md:justify-between">
            <div className="space-y-2 max-w-3xl">
              <div className="flex flex-wrap items-center gap-2">
                <span className="inline-flex items-center gap-1.5 rounded-full border border-primary/20 bg-primary/5 px-3 py-1 text-xs font-semibold text-primary">
                  <ShieldCheck className="size-3.5" aria-hidden="true" />
                  Calibrated Coaching Report • Practice Only
                </span>
                {session && (
                  <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-medium text-secondary-foreground">
                    {session.jobTitle} @ {session.companyName} ({INTERVIEW_TYPES[session.interviewType]?.label ?? session.interviewType})
                  </span>
                )}
                <span className="text-xs text-muted-foreground">
                  • Evaluated on {formattedEvaluatedDate}
                </span>
              </div>
              <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                {report.summaryHeadline}
              </h1>
              <p className="text-sm text-muted-foreground leading-relaxed">
                {report.executiveSummary}
              </p>
            </div>

            {/* Readiness Band Card */}
            <div className="shrink-0 rounded-xl border border-border bg-muted/30 p-5 md:max-w-xs w-full">
              <div className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                Overall Readiness Band
              </div>
              <div className="mt-2.5 flex items-center gap-2">
                <span
                  className={`inline-flex items-center rounded-lg border px-3 py-1.5 text-base font-bold shadow-2xs ${bandInfo.badgeClass}`}
                >
                  {bandInfo.label}
                </span>
              </div>
              <p className="mt-2 text-xs text-muted-foreground leading-normal">
                {bandInfo.description}
              </p>
              {/* Practice disclaimer & calibrated rubric note */}
              <div className="mt-3.5 pt-3 border-t border-border flex items-start gap-2 text-[11px] text-muted-foreground">
                <Scale className="size-3.5 text-primary shrink-0 mt-0.5" aria-hidden="true" />
                <span>
                  <strong>Practice Simulation Only:</strong> Rubric scores reflect observed mock performance on a 0–4 scale for coaching—not an employer hiring decision or probability prediction.
                </span>
              </div>
            </div>
          </div>
        </section>

        {/* 2. Section Breakdown & Scores (0-4 scale) */}
        <section className="space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-lg font-bold text-foreground flex items-center gap-2">
                <Layers className="size-5 text-primary" aria-hidden="true" />
                Section Breakdown & Rubric Scores
              </h2>
              <p className="text-xs text-muted-foreground">
                Assessed across 5 core technical dimensions on a strict 0.0 to 4.0 competency scale.
              </p>
            </div>
            <div className="hidden sm:flex items-center gap-2 text-xs text-muted-foreground">
              <span className="font-mono">0: Incomplete</span> •
              <span className="font-mono">1: Developing</span> •
              <span className="font-mono">2: Capable</span> •
              <span className="font-mono">3: Proficient</span> •
              <span className="font-mono">4: Exemplary</span>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {report.sectionScores.map((sec) => {
              const percentage = Math.round((sec.score / sec.maxScore) * 100);
              let barColor = 'bg-primary';
              if (sec.score >= 3.5) barColor = 'bg-emerald-500';
              else if (sec.score >= 2.8) barColor = 'bg-blue-500';
              else if (sec.score >= 2.0) barColor = 'bg-amber-500';
              else barColor = 'bg-red-500';

              return (
                <div
                  key={sec.name}
                  className="rounded-xl border border-border bg-card p-5 shadow-xs space-y-3"
                >
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-xs font-bold text-foreground leading-tight">
                      {sec.name}
                    </h3>
                    <span className="font-mono text-xs font-bold text-foreground shrink-0">
                      {sec.score.toFixed(1)} / {sec.maxScore}
                    </span>
                  </div>

                  {/* Progress bar */}
                  <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${barColor}`}
                      style={{ width: `${percentage}%` }}
                    />
                  </div>

                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-semibold text-primary">{sec.label}</span>
                    <span className="text-muted-foreground font-mono">0–4 rubric scale</span>
                  </div>

                  <p className="text-xs text-muted-foreground leading-relaxed pt-1 border-t border-border/60">
                    {sec.feedback}
                  </p>
                </div>
              );
            })}
          </div>
        </section>

        {/* 3. Strongest Evidence & Biggest Gaps */}
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          {/* Strongest Evidence */}
          <section className="rounded-xl border border-emerald-500/20 bg-emerald-500/5 p-6 shadow-xs space-y-4">
            <div className="flex items-center gap-2">
              <Sparkles className="size-5 text-emerald-600 dark:text-emerald-400" aria-hidden="true" />
              <h2 className="text-base font-bold text-emerald-950 dark:text-emerald-100">
                Strongest Observable Evidence
              </h2>
            </div>
            <p className="text-xs text-emerald-900/80 dark:text-emerald-200/80">
              Verbatim quotes demonstrating senior engineering clarity and production readiness.
            </p>

            <div className="space-y-3 pt-1">
              {report.strongestEvidence.map((ev, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-emerald-500/20 bg-background/80 p-4 shadow-2xs space-y-2"
                >
                  <div className="flex items-start gap-2">
                    <Quote className="size-4 text-emerald-600 shrink-0 mt-0.5" />
                    <p className="italic text-xs font-medium text-foreground leading-relaxed">
                      {ev.quote}
                    </p>
                  </div>
                  <div className="text-[11px] text-muted-foreground">
                    <strong className="text-foreground">Context:</strong> {ev.context}
                  </div>
                  <div className="text-[11px] text-emerald-700 dark:text-emerald-300">
                    <strong className="text-emerald-800 dark:text-emerald-200">Why Strong:</strong>{' '}
                    {ev.whyStrong}
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Biggest Gaps with Actionable Guidance */}
          <section className="rounded-xl border border-amber-500/20 bg-amber-500/5 p-6 shadow-xs space-y-4">
            <div className="flex items-center gap-2">
              <AlertTriangle className="size-5 text-amber-600 dark:text-amber-400" aria-hidden="true" />
              <h2 className="text-base font-bold text-amber-950 dark:text-amber-100">
                Biggest Gaps & Remediation Steps
              </h2>
            </div>
            <p className="text-xs text-amber-900/80 dark:text-amber-200/80">
              Targeted improvements to address before heading into live interviewer loops.
            </p>

            <div className="space-y-3 pt-1">
              {report.biggestGaps.map((gap, idx) => {
                let priorityBadge = 'bg-amber-500/10 text-amber-700 dark:text-amber-300';
                if (gap.priority === 'high') {
                  priorityBadge = 'bg-red-500/10 text-red-700 dark:text-red-300';
                }
                return (
                  <div
                    key={idx}
                    className="rounded-lg border border-amber-500/20 bg-background/80 p-4 shadow-2xs space-y-2"
                  >
                    <div className="flex items-center justify-between">
                      <h3 className="text-xs font-bold text-foreground">{gap.area}</h3>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider ${priorityBadge}`}
                      >
                        {gap.priority} priority
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground leading-relaxed">
                      {gap.description}
                    </p>
                    <div className="rounded-md border border-amber-500/20 bg-amber-500/10 p-2.5 text-[11px] text-amber-800 dark:text-amber-200">
                      <strong className="font-semibold">Actionable Guidance:</strong>{' '}
                      {gap.actionableGuidance}
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>

        {/* 4. Question-by-Question Review with Rubrics, Scores, Model Answers & Replay */}
        <section className="space-y-6">
          <div className="border-b border-border pb-3">
            <h2 className="text-lg font-bold text-foreground flex items-center gap-2">
              <Code2 className="size-5 text-primary" aria-hidden="true" />
              Question-by-Question Audit & Replay
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Review full transcripts, evaluator grading rubrics, and model answers. Use &quot;Replay Question&quot; to practice a weak question again and compare score deltas.
            </p>
          </div>

          {/* Replay Comparison Matrix */}
          {replayMatrixItems.length > 0 && (
            <div className="rounded-xl border border-primary/25 bg-card p-5 shadow-xs space-y-4">
              <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-border pb-3">
                <div>
                  <h3 className="text-sm font-bold text-foreground flex items-center gap-2">
                    <TrendingUp className="size-4 text-primary" aria-hidden="true" />
                    Replay Comparison Matrix
                  </h3>
                  <p className="text-xs text-muted-foreground mt-0.5">
                    Side-by-side comparison of original turn scores versus replayed revision attempts and improved rubric dimensions.
                  </p>
                </div>
                <span className="text-xs font-mono text-muted-foreground">
                  {replayMatrixItems.length} replayed turn{replayMatrixItems.length === 1 ? '' : 's'}
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border text-[11px] uppercase tracking-wider text-muted-foreground">
                      <th className="py-2 pr-4 font-semibold">Question / Turn</th>
                      <th className="py-2 px-3 font-semibold">Original</th>
                      <th className="py-2 px-3 font-semibold">Replayed</th>
                      <th className="py-2 px-3 font-semibold">Score Delta</th>
                      <th className="py-2 pl-3 font-semibold">Improved Dimensions & Deltas</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/70">
                    {replayMatrixItems.map((item) => {
                      const dimDeltas = extractDimensionDeltas(item);
                      const dimDeltaEntries = Object.entries(dimDeltas);
                      const deltaText =
                        item.delta > 0
                          ? `+${item.delta.toFixed(2)}`
                          : item.delta.toFixed(2);
                      return (
                        <tr key={`${item.turn_id}-${item.question_id}`} className="align-top">
                          <td className="py-3 pr-4 font-medium text-foreground max-w-xs">
                            <div className="line-clamp-2">{item.question_title}</div>
                          </td>
                          <td className="py-3 px-3 font-mono text-muted-foreground whitespace-nowrap">
                            {item.original_score.toFixed(1)} / 4.0
                          </td>
                          <td className="py-3 px-3 font-mono font-bold text-foreground whitespace-nowrap">
                            {item.replay_score.toFixed(1)} / 4.0
                          </td>
                          <td className="py-3 px-3 whitespace-nowrap">
                            <span
                              className={cn(
                                'inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-xs font-semibold',
                                item.delta > 0
                                  ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300'
                                  : item.delta < 0
                                    ? 'border-red-500/25 bg-red-500/10 text-red-700 dark:text-red-300'
                                    : 'border-border bg-secondary text-secondary-foreground'
                              )}
                            >
                              {deltaText}
                            </span>
                          </td>
                          <td className="py-3 pl-3">
                            {item.improved_dimensions.length > 0 || dimDeltaEntries.length > 0 ? (
                              <div className="flex flex-wrap gap-1.5">
                                {item.improved_dimensions.map((dim) => (
                                  <span
                                    key={dim}
                                    className="inline-flex items-center rounded-md border border-emerald-500/20 bg-emerald-500/10 px-2 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-300"
                                  >
                                    {dim.replace(/_/g, ' ')}
                                  </span>
                                ))}
                                {dimDeltaEntries.map(([dim, dVal]) => (
                                  <span
                                    key={dim}
                                    className="inline-flex items-center rounded-md border border-border bg-muted/50 px-2 py-0.5 font-mono text-[11px] text-foreground"
                                  >
                                    {dim.replace(/_/g, ' ')}: {dVal > 0 ? `+${dVal.toFixed(1)}` : dVal.toFixed(1)}
                                  </span>
                                ))}
                              </div>
                            ) : (
                              <span className="text-muted-foreground">
                                Re-evaluated on 0–4 rubric
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          <div className="space-y-6">
            {report.questions.map((question) => {
              const isReplaying = replayingQuestionId === question.id;
              const isModelExpanded = expandedModels[question.id];

              return (
                <div
                  key={question.id}
                  className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-5"
                >
                  {/* Question Header */}
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 border-b border-border pb-4">
                    <div className="flex items-center gap-2.5">
                      <span className="flex size-7 items-center justify-center rounded-lg bg-primary/10 text-xs font-bold text-primary">
                        Q{question.questionNumber}
                      </span>
                      <div>
                        <span className="rounded-md bg-secondary px-2 py-0.5 text-[11px] font-medium text-secondary-foreground">
                          {question.category}
                        </span>
                      </div>
                    </div>

                    <div className="flex items-center gap-3">
                      <div className="flex items-center gap-1.5">
                        <span className="text-xs text-muted-foreground">Rubric Score:</span>
                        <span className="font-mono text-sm font-bold text-foreground">
                          {question.score.toFixed(1)} / 4.0
                        </span>
                        <span className="rounded-md bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                          {question.scoreLabel}
                        </span>
                      </div>

                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => (isReplaying ? setReplayingQuestionId(null) : startReplay(question))}
                        className="gap-1.5 text-xs shadow-2xs"
                      >
                        <RotateCcw className="size-3.5" aria-hidden="true" />
                        {isReplaying ? 'Close Replay' : 'Replay Question'}
                      </Button>
                    </div>
                  </div>

                  {/* Prompt Text */}
                  <div className="space-y-1">
                    <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                      Question Prompt
                    </h3>
                    <p className="text-sm font-medium text-foreground leading-relaxed">
                      {question.prompt}
                    </p>
                  </div>

                  {/* Candidate's Answer */}
                  <div className="space-y-1">
                    <h3 className="text-xs font-semibold text-muted-foreground uppercase tracking-wider">
                      Candidate Answer / Code Submission
                    </h3>
                    <div className="rounded-lg border border-border bg-muted/30 p-3.5 text-xs text-foreground/90 font-mono leading-relaxed whitespace-pre-wrap">
                      {question.candidateAnswer}
                    </div>
                  </div>

                  {/* DSA Execution Results (if available) */}
                  {question.dsaResult && (
                    <div className="rounded-lg border border-border bg-card p-4 space-y-3">
                      <div className="flex items-center justify-between border-b border-border/60 pb-2">
                        <span className="text-xs font-bold text-foreground flex items-center gap-1.5">
                          <Terminal className="size-3.5 text-primary" />
                          DSA Test Runner Execution
                        </span>
                        <span className="font-mono text-xs text-emerald-600 dark:text-emerald-400 font-semibold">
                          Visible: {question.dsaResult.visiblePassed}/{question.dsaResult.visibleTotal} • Hidden: {question.dsaResult.hiddenPassed}/{question.dsaResult.hiddenTotal} passed
                        </span>
                      </div>
                      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs font-mono">
                        <div className="rounded-md bg-secondary/50 p-2">
                          <span className="text-[10px] text-muted-foreground block">Runtime</span>
                          <span className="font-bold">{question.dsaResult.runtimeMs}ms</span>{' '}
                          <span className="text-[10px] text-emerald-600">
                            (&gt;{question.dsaResult.runtimePercentile}%)
                          </span>
                        </div>
                        <div className="rounded-md bg-secondary/50 p-2">
                          <span className="text-[10px] text-muted-foreground block">Stated Time</span>
                          <span className="font-bold">{question.dsaResult.statedTimeComplexity}</span>
                        </div>
                        <div className="rounded-md bg-secondary/50 p-2">
                          <span className="text-[10px] text-muted-foreground block">Optimal Time</span>
                          <span className="font-bold text-primary">{question.dsaResult.optimalTimeComplexity}</span>
                        </div>
                        <div className="rounded-md bg-secondary/50 p-2">
                          <span className="text-[10px] text-muted-foreground block">Space Complexity</span>
                          <span className="font-bold">{question.dsaResult.optimalSpaceComplexity}</span>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Rubric Criteria & Evaluator Commentary */}
                  <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                    <div className="rounded-lg border border-border p-3.5 space-y-2">
                      <h4 className="text-xs font-semibold text-foreground">
                        Evaluated Rubric Criteria
                      </h4>
                      <ul className="space-y-1.5">
                        {question.rubricCriteria.map((c, i) => (
                          <li key={i} className="flex items-start gap-2 text-xs text-muted-foreground">
                            <Check className="size-3.5 text-emerald-500 shrink-0 mt-0.5" />
                            <span>{c}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div className="rounded-lg border border-border p-3.5 space-y-2">
                      <h4 className="text-xs font-semibold text-foreground">
                        Evaluator Feedback
                      </h4>
                      <p className="text-xs text-muted-foreground leading-relaxed">
                        {question.evaluatorFeedback}
                      </p>
                    </div>
                  </div>

                  {/* Replay Question Interactive Form */}
                  {isReplaying && (
                    <div className="rounded-xl border border-primary/40 bg-primary/5 p-5 space-y-4 transition-all">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-2">
                          <RotateCcw className="size-4 text-primary" />
                          <h4 className="text-sm font-bold text-primary">
                            Replay Question {question.questionNumber}: Submit Improved Answer
                          </h4>
                        </div>
                        <span className="text-xs text-muted-foreground">
                          Previous Score: {question.score.toFixed(1)} / 4.0
                        </span>
                      </div>

                      <form onSubmit={(e) => handleReplaySubmit(e, question.id)} className="space-y-3">
                        <textarea
                          rows={5}
                          aria-label={`Revised answer for Question ${question.questionNumber}`}
                          value={revisedAnswer}
                          onChange={(e) => setRevisedAnswer(e.target.value)}
                          placeholder="Type or paste your revised answer / code with stronger trade-offs, edge-case coverage, and complexity derivations..."
                          className="w-full rounded-lg border border-border bg-card p-3 text-xs font-mono text-foreground focus:outline-hidden focus:ring-2 focus:ring-primary leading-relaxed"
                          required
                        />

                        {replayComparison && (
                          <div className="rounded-lg border border-emerald-500/20 bg-emerald-500/10 p-3.5 space-y-1.5 text-xs text-emerald-900 dark:text-emerald-100">
                            <div className="flex items-center gap-2 font-bold">
                              <CheckCircle2 className="size-4 text-emerald-600" />
                              <span>Evaluation Delta:</span>
                              <span className="font-mono">
                                {replayComparison.previousScore.toFixed(1)} →{' '}
                                {replayComparison.newScore.toFixed(1)} / 4.0 (
                                {replayComparison.newScore >= replayComparison.previousScore
                                  ? `+${(replayComparison.newScore - replayComparison.previousScore).toFixed(1)} pts`
                                  : `${(replayComparison.newScore - replayComparison.previousScore).toFixed(1)} pts`}
                                )
                              </span>
                            </div>
                            <p className="text-xs text-emerald-800 dark:text-emerald-200">
                              {replayComparison.feedback}
                            </p>
                          </div>
                        )}

                        <div className="flex items-center justify-end gap-2 pt-1">
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => setReplayingQuestionId(null)}
                          >
                            Cancel
                          </Button>
                          <Button
                            type="submit"
                            size="sm"
                            disabled={replaySubmitting || !revisedAnswer.trim()}
                            className="gap-1.5 font-semibold"
                          >
                            {replaySubmitting ? 'Evaluating Revision...' : 'Submit & Compare Scores'}
                          </Button>
                        </div>
                      </form>
                    </div>
                  )}

                  {/* Better Answer Model Accordion */}
                  <div className="rounded-lg border border-border bg-muted/20">
                    <button
                      type="button"
                      aria-expanded={Boolean(isModelExpanded)}
                      onClick={() => toggleModelAnswer(question.id)}
                      className="flex w-full items-center justify-between p-3.5 text-left text-xs font-semibold text-foreground hover:text-primary transition-colors"
                    >
                      <span className="flex items-center gap-2">
                        <Sparkles className="size-4 text-primary" />
                        Better Answer Model / Optimal Approach
                      </span>
                      {isModelExpanded ? (
                        <ChevronUp className="size-4" />
                      ) : (
                        <ChevronDown className="size-4" />
                      )}
                    </button>
                    {isModelExpanded && (
                      <div className="border-t border-border p-4 text-xs font-mono text-muted-foreground whitespace-pre-wrap leading-relaxed bg-card rounded-b-lg">
                        {question.modelAnswer}
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* 5. Recommended LeetCode Practice Links */}
        <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-border pb-3">
            <div>
              <h2 className="text-base font-bold text-foreground flex items-center gap-2">
                <Code2 className="size-5 text-primary" aria-hidden="true" />
                Recommended LeetCode Practice
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                Curated algorithms to reinforce your highest leverage gaps.
              </p>
            </div>
            {/* Clear Attribution Requirement */}
            <div className="text-[11px] text-muted-foreground">
              Questions and problem names courtesy of LeetCode. Links direct to LeetCode&apos;s canonical problem URLs.
            </div>
          </div>

          {report.leetCodeRecommendations.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border bg-muted/20 p-4 text-xs text-muted-foreground">
              No LeetCode practice recommendations are available for this session. Review the question-by-question feedback and 7-day plan below for targeted drills.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3 pt-1">
              {report.leetCodeRecommendations.map((item, idx) => {
                let diffBadge = 'bg-blue-500/10 text-blue-600 dark:text-blue-400';
                if (item.difficulty === 'Medium') {
                  diffBadge = 'bg-amber-500/10 text-amber-600 dark:text-amber-400';
                } else if (item.difficulty === 'Hard') {
                  diffBadge = 'bg-red-500/10 text-red-600 dark:text-red-400';
                }

                const validatedUrl = safeLeetCodeProblemUrl(item.url || item.leetcode_url);
                const { problemNumber, sourceBasis, verifiedVia } =
                  getLeetCodeRecommendationMeta(item);

                return (
                  <div
                    key={`${item.slug}-${idx}`}
                    className="group flex flex-col justify-between rounded-lg border border-border bg-card p-4 shadow-2xs hover:border-primary/40 transition-all space-y-3"
                  >
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          {problemNumber !== undefined && (
                            <span className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-[10px] font-bold text-foreground">
                              #{problemNumber}
                            </span>
                          )}
                          <span
                            className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${diffBadge}`}
                          >
                            {item.difficulty}
                          </span>
                        </div>
                        {validatedUrl ? (
                          <a
                            href={validatedUrl}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                          >
                            <span>Solve on LeetCode</span>
                            <ExternalLink className="size-3" />
                          </a>
                        ) : (
                          <span className="text-[11px] text-muted-foreground">
                            Canonical URL unavailable
                          </span>
                        )}
                      </div>

                      <h3 className="text-sm font-bold text-foreground group-hover:text-primary transition-colors">
                        {problemNumber !== undefined &&
                        !item.title.trim().startsWith(`#${problemNumber}`) &&
                        !item.title.trim().startsWith(`${problemNumber}.`)
                          ? `#${problemNumber} ${item.title}`
                          : item.title}
                      </h3>

                      {(sourceBasis || verifiedVia) && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          {verifiedVia && (
                            <span className="inline-flex items-center gap-1 rounded-md border border-emerald-500/25 bg-emerald-500/10 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300">
                              <ShieldCheck className="size-3" aria-hidden="true" />
                              Verified ({verifiedVia.replace(/_/g, ' ')})
                            </span>
                          )}
                          {sourceBasis && (
                            <span className="inline-flex items-center rounded-md border border-border bg-muted/60 px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                              {sourceBasis.replace(/_/g, ' ')}
                            </span>
                          )}
                        </div>
                      )}

                      <div className="flex flex-wrap gap-1">
                        {item.topics.map((t) => (
                          <span
                            key={t}
                            className="rounded-md bg-secondary px-1.5 py-0.5 text-[10px] text-secondary-foreground"
                          >
                            {t}
                          </span>
                        ))}
                      </div>

                      <p className="text-xs text-muted-foreground leading-relaxed pt-1">
                        {item.whyRecommended}
                      </p>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        {/* 6. Personalized 7-Day Practice Plan */}
        <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-5">
          <div className="border-b border-border pb-3">
            <h2 className="text-base font-bold text-foreground flex items-center gap-2">
              <Calendar className="size-5 text-primary" aria-hidden="true" />
              Personalized 7-Day Practice Plan
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Structured daily roadmap to transform identified weak spots into verifiable strengths before your next interview.
            </p>
          </div>

          <div className="space-y-3">
            {report.sevenDayPlan.map((dayPlan) => (
              <div
                key={dayPlan.day}
                className="rounded-lg border border-border bg-card p-4 transition-all hover:border-primary/40 space-y-2.5"
              >
                <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1">
                  <div className="flex items-center gap-2.5">
                    <span className="flex size-6 items-center justify-center rounded-full bg-primary text-xs font-bold text-primary-foreground">
                      {dayPlan.day}
                    </span>
                    <h3 className="text-xs font-bold text-foreground">
                      Day {dayPlan.day}: {dayPlan.focusArea}
                    </h3>
                  </div>
                  {(() => {
                    const dayLeetCodeUrl = safeLeetCodeProblemUrl(dayPlan.leetcode_url);
                    const practiceLabel = dayPlan.leetCodeSlug
                      ? dayPlan.problem_number !== undefined
                        ? `#${dayPlan.problem_number} ${dayPlan.leetCodeSlug}`
                        : dayPlan.leetCodeSlug
                      : dayLeetCodeUrl
                        ? 'LeetCode Practice'
                        : null;
                    if (!practiceLabel) return null;
                    return dayLeetCodeUrl ? (
                      <a
                        href={dayLeetCodeUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[11px] font-mono font-semibold text-primary hover:underline"
                      >
                        <span>Practice: {practiceLabel}</span>
                        <ExternalLink className="size-3" aria-hidden="true" />
                      </a>
                    ) : (
                      <span className="text-[11px] font-mono text-primary">
                        Practice: {practiceLabel}
                      </span>
                    );
                  })()}
                </div>

                <div className="grid grid-cols-1 gap-2 md:grid-cols-2 text-xs text-muted-foreground pt-1">
                  <div>
                    <span className="font-semibold text-foreground block mb-1">
                      Key Objectives:
                    </span>
                    <ul className="space-y-1">
                      {dayPlan.objectives.map((obj, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <Check className="size-3 text-emerald-500 shrink-0 mt-0.5" />
                          <span>{obj}</span>
                        </li>
                      ))}
                    </ul>
                  </div>

                  <div>
                    <span className="font-semibold text-foreground block mb-1">
                      Recommended Action:
                    </span>
                    <ul className="space-y-1">
                      {dayPlan.recommendedTasks.map((task, i) => (
                        <li key={i} className="flex items-start gap-1.5">
                          <span className="size-1 rounded-full bg-primary shrink-0 mt-1.5" />
                          <span>{task}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                </div>

                <div className="rounded-md border border-border/60 bg-muted/30 p-2 text-[11px] text-muted-foreground italic">
                  <strong>Daily Reflection:</strong> &quot;{dayPlan.reflectionPrompt}&quot;
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* 7. Company Research & Pattern Sources */}
        <section className="rounded-xl border border-border bg-card p-6 shadow-xs space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-border pb-3">
            <div>
              <h2 className="text-base font-bold text-foreground flex items-center gap-2">
                <Globe className="size-5 text-primary" aria-hidden="true" />
                Company Research &amp; Pattern Sources
              </h2>
              <p className="text-xs text-muted-foreground mt-0.5">
                External engineering references and repository pattern sources used to contextualize this practice simulation.
              </p>
            </div>
            <span className="text-[11px] text-muted-foreground max-w-sm">
              Historical context only—never a claim or guarantee that any topic will appear in a real interview.
            </span>
          </div>

          {combinedSources.length === 0 ? (
            <div className="rounded-lg border border-dashed border-border bg-muted/20 p-4 text-xs text-muted-foreground">
              No external company research sources were cited for this session; questions were synthesized from standard role-calibrated engineering rubrics.
            </div>
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              {combinedSources.map((src, idx) => {
                const safeUrl = safeHttpUrl(src.url);
                const confidenceClass =
                  CONFIDENCE_BADGE_CLASSES[src.confidence_label] ??
                  CONFIDENCE_BADGE_CLASSES.Generated;
                const dateKindLabel =
                  DATE_KIND_LABELS[src.date_kind] ?? 'Unknown date';
                const displayDate =
                  formatShortDate(src.published_at) ??
                  formatShortDate(src.claimed_interview_at);
                const displayTitle =
                  src.title ||
                  `${src.provider.replace(/_/g, ' ')} • ${src.source_type.replace(/_/g, ' ')}`;

                return (
                  <article
                    key={src.source_id || idx}
                    className="flex flex-col justify-between rounded-lg border border-border bg-background/70 p-4 shadow-2xs space-y-3"
                  >
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span
                          className={cn(
                            'inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-bold',
                            confidenceClass
                          )}
                        >
                          {src.confidence_label} Confidence
                        </span>
                        <span className="text-[11px] text-muted-foreground font-mono">
                          {dateKindLabel}
                          {displayDate ? ` • ${displayDate}` : ''}
                        </span>
                      </div>

                      <h3 className="text-sm font-semibold text-foreground leading-snug">
                        {displayTitle}
                      </h3>

                      {src.short_excerpt && (
                        <p className="text-xs text-muted-foreground leading-relaxed line-clamp-3">
                          {src.short_excerpt}
                        </p>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2.5 text-[11px] text-muted-foreground">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="rounded bg-secondary px-1.5 py-0.5 font-medium text-secondary-foreground">
                          {src.provider}
                        </span>
                        {src.author_or_community && (
                          <span>• {src.author_or_community}</span>
                        )}
                        {src.interview_stage && (
                          <span>• {src.interview_stage}</span>
                        )}
                      </div>

                      {safeUrl && (
                        <a
                          href={safeUrl}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 font-semibold text-primary hover:underline"
                        >
                          <span>View Source</span>
                          <ExternalLink className="size-3" aria-hidden="true" />
                        </a>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {/* 8. Privacy & Data Deletion Controls */}
        <section className="rounded-xl border border-destructive/25 bg-card p-6 shadow-xs space-y-4 print:hidden">
          <div className="border-b border-border pb-3">
            <h2 className="text-base font-bold text-foreground flex items-center gap-2">
              <ShieldCheck className="size-5 text-destructive" aria-hidden="true" />
              Privacy &amp; Data Deletion Controls
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Selectively erase recorded audio assets, candidate transcripts, or the entire mock interview session. Deletions are permanent.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={deletingScope !== null}
              onClick={() => setPendingDeleteScope('audio')}
              className="gap-1.5 text-xs"
            >
              <MicOff className="size-3.5" aria-hidden="true" />
              Delete Audio Recordings Only
            </Button>

            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={deletingScope !== null}
              onClick={() => setPendingDeleteScope('transcripts')}
              className="gap-1.5 text-xs"
            >
              <FileX className="size-3.5" aria-hidden="true" />
              Delete Transcripts Only
            </Button>

            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={deletingScope !== null}
              onClick={() => setPendingDeleteScope('all')}
              className="gap-1.5 text-xs"
            >
              <Trash2 className="size-3.5" aria-hidden="true" />
              Delete Entire Session
            </Button>
          </div>

          {pendingDeleteScope && (
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive/10 p-4 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="space-y-0.5 text-xs">
                <p className="font-bold text-destructive">
                  {pendingDeleteScope === 'audio'
                    ? 'Confirm deletion of audio recordings only?'
                    : pendingDeleteScope === 'transcripts'
                      ? 'Confirm deletion of candidate transcripts only?'
                      : 'Confirm permanent deletion of the entire interview session?'}
                </p>
                <p className="text-muted-foreground">
                  {pendingDeleteScope === 'audio'
                    ? 'Encrypted voice recordings will be purged while keeping your rubric scores and coaching report.'
                    : pendingDeleteScope === 'transcripts'
                      ? 'Your spoken/typed answer transcripts will be wiped while preserving aggregate session metadata.'
                      : 'All turns, audio, transcripts, code runs, and this coaching report will be permanently removed.'}
                </p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={deletingScope !== null}
                  onClick={() => setPendingDeleteScope(null)}
                >
                  Cancel
                </Button>
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  disabled={deletingScope !== null}
                  onClick={() => void handleConfirmedDelete(pendingDeleteScope)}
                >
                  {deletingScope === pendingDeleteScope ? 'Deleting...' : 'Confirm Delete'}
                </Button>
              </div>
            </div>
          )}
        </section>

        {/* Bottom Navigation & CTA */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4 rounded-xl border border-border bg-card p-6 shadow-sm print:hidden">
          <div>
            <h3 className="text-sm font-bold text-foreground">Ready for another calibrated round?</h3>
            <p className="text-xs text-muted-foreground mt-0.5">
              Target a different company, stretch difficulty, or behavioral leadership loop.
            </p>
          </div>
          <div className="flex flex-col sm:flex-row items-center gap-3 w-full sm:w-auto">
            <Link
              href="/interviews"
              className={cn(buttonVariants({ variant: 'outline' }), 'w-full sm:w-auto')}
            >
              Return to Hub
            </Link>
            <Link
              href="/interviews/new"
              className={cn(buttonVariants(), 'w-full sm:w-auto gap-2 font-semibold shadow-sm')}
            >
              <BrainCircuit className="size-4" aria-hidden="true" />
              Start New Interview
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function InterviewReportPage() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen flex items-center justify-center p-8 text-sm text-muted-foreground">
          Loading interview report...
        </div>
      }
    >
      <ReportContent />
    </Suspense>
  );
}
