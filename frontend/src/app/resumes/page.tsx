'use client';

import { Suspense, useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import {
  AlertCircle,
  AlertTriangle,
  Bot,
  CheckCircle2,
  ClipboardPaste,
  Columns,
  Download,
  Edit3,
  Eye,
  FileText,
  FolderOpen,
  Layers,
  Loader2,
  Sparkles,
  Trash2,
  UploadCloud,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { ResumeAnalyzerChat } from '@/components/resumes/ResumeAnalyzerChat';
import {
  deleteLibraryResume,
  downloadResumeVersion,
  fetchResumeLibrary,
  pasteLibraryResume,
  prepareResume,
  saveResumeVersion,
  uploadLibraryResume,
  type DiagnosticIssue,
  type DiagnosticReports,
  type LibraryResume,
  type ResumePreparation,
  type ResumeVersion,
} from '@/lib/resumes';

type StudioTab = 'analyzer' | 'library';
type LensSubTab = 'audit' | 'tailor';
type ViewMode = 'diff' | 'preview' | 'editor';

function isDiagnosticReports(
  diagnostics: DiagnosticReports | DiagnosticIssue[],
): diagnostics is DiagnosticReports {
  return diagnostics !== null && !Array.isArray(diagnostics) && 'document_readability' in diagnostics;
}

function ResumeWorkspace({ initialJobId }: { initialJobId: string }) {
  const [jobId, setJobId] = useState(initialJobId);
  const [result, setResult] = useState<ResumePreparation | null>(null);
  const [draft, setDraft] = useState('');
  const [reviewed, setReviewed] = useState(false);
  const [template, setTemplate] = useState<'classic' | 'compact'>('classic');
  const [savedVersion, setSavedVersion] = useState<ResumeVersion | null>(null);
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [viewMode, setViewMode] = useState<ViewMode>('diff');
  const controller = useRef<AbortController | null>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => () => controller.current?.abort(), []);

  async function prepare(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    controller.current?.abort();
    const request = new AbortController();
    controller.current = request;
    setLoading(true);
    setError('');
    setResult(null);
    setDraft('');
    setReviewed(false);
    setSavedVersion(null);
    try {
      const prepared = await prepareResume(jobId.trim(), request.signal);
      if (request.signal.aborted) return;
      setResult(prepared);
      setDraft(prepared.draftText);
    } catch (failure) {
      if (request.signal.aborted) return;
      setError(failure instanceof Error ? failure.message : 'Could not prepare the resume. Try again.');
      requestAnimationFrame(() => errorRef.current?.focus());
    } finally {
      if (!request.signal.aborted) setLoading(false);
    }
  }

  async function saveVersion() {
    if (!reviewed || !draft.trim() || !result) return;
    setSaving(true);
    setError('');
    try {
      const version = await saveResumeVersion({ jobId: result.jobId, reviewedText: draft, template, reviewed });
      setSavedVersion(version);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save this version.');
    } finally {
      setSaving(false);
    }
  }

  async function exportVersion(format: 'pdf' | 'docx') {
    if (!savedVersion) return;
    setError('');
    try {
      await downloadResumeVersion(savedVersion, format);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : `Could not export ${format.toUpperCase()}.`);
    }
  }

  const reports: DiagnosticReports | null =
    result && isDiagnosticReports(result.diagnostics) ? result.diagnostics : null;

  const coverageMetric = result?.hireme_resume_coverage;
  const coveragePct = coverageMetric
    ? coverageMetric.percentage
    : reports && typeof reports.requirement_coverage.hireme_resume_coverage === 'object'
      ? reports.requirement_coverage.hireme_resume_coverage.percentage
      : result
        ? Math.round(
            (result.coverage.present.length /
              (result.coverage.present.length +
                result.coverage.omitted.length +
                result.coverage.unconfirmed.length +
                result.coverage.missing.length || 1)) *
              100,
          )
        : 0;

  return (
    <div className="space-y-8">
      {/* Search / Prepare Form */}
      <form onSubmit={prepare} className="rounded-xl border border-border bg-card p-5 space-y-3">
        <label htmlFor="resume-job-id" className="block text-sm font-medium">
          Job ID
        </label>
        <div className="flex flex-col gap-3 sm:flex-row">
          <input
            id="resume-job-id"
            value={jobId}
            onChange={(event) => setJobId(event.target.value)}
            required
            maxLength={200}
            aria-describedby="resume-job-help"
            placeholder="e.g. job-abc-123 or paste from URL"
            className="min-h-11 min-w-0 flex-1 rounded-md border border-input bg-background px-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />
          <Button disabled={loading || !jobId.trim()} type="submit">
            {loading ? 'Preparing…' : 'Find relevant content'}
          </Button>
        </div>
        <p id="resume-job-help" className="text-sm text-muted-foreground">
          Open this workspace from a job listing, or paste the ID from its URL.
        </p>
        {error && (
          <p ref={errorRef} tabIndex={-1} role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        {loading && (
          <p role="status" className="text-sm text-muted-foreground animate-pulse">
            Comparing your saved resume against the listing requirements…
          </p>
        )}
      </form>

      {result && (
        <>
          {/* Diagnostic Reports: 3 distinct reports */}
          <section className="space-y-4" aria-labelledby="diagnostics-heading">
            <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 border-b border-border pb-3">
              <div>
                <h2 id="diagnostics-heading" className="text-xl font-semibold tracking-tight">
                  Diagnostics &amp; Assessment for {result.jobTitle}
                </h2>
                <p className="text-xs text-muted-foreground">
                  Conservative, verifiable analysis across readability, requirement coverage, and writing quality.
                </p>
              </div>
              <div className="inline-flex items-center gap-2 rounded-lg border border-primary/20 bg-primary/10 px-3 py-1.5 text-xs font-semibold text-primary">
                <span>HireMe Resume Coverage: {coveragePct}%</span>
              </div>
            </div>

            <div className="grid gap-4 md:grid-cols-3">
              {/* Report 1: Document Readability */}
              <div className="flex flex-col rounded-xl border border-border bg-card p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <FileText className="size-4 text-primary" />
                    <h3 className="font-semibold text-sm">1. Document Readability</h3>
                  </div>
                  {reports?.document_readability.status === 'pass' ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/10 px-2 py-0.5 text-xs font-medium text-emerald-600 dark:text-emerald-400">
                      <CheckCircle2 className="size-3" /> Pass
                    </span>
                  ) : reports?.document_readability.status === 'warning' ? (
                    <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-600 dark:text-amber-400">
                      <AlertTriangle className="size-3" /> Warning
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded-full bg-destructive/10 px-2 py-0.5 text-xs font-medium text-destructive">
                      <AlertCircle className="size-3" /> Missing
                    </span>
                  )}
                </div>

                <ul className="space-y-2 text-xs text-muted-foreground flex-1">
                  <li className="flex items-start gap-2">
                    <span
                      className={`size-1.5 mt-1.5 rounded-full ${
                        reports?.document_readability.text_extracted ? 'bg-emerald-500' : 'bg-destructive'
                      }`}
                    />
                    <span>
                      Text extraction:{' '}
                      <strong className="text-foreground">
                        {reports?.document_readability.text_extracted
                          ? `Clean (${reports?.document_readability.char_count || result.originalResumeText.length} chars)`
                          : 'No text extracted'}
                      </strong>
                    </span>
                  </li>
                  <li className="flex items-start gap-2">
                    <span
                      className={`size-1.5 mt-1.5 rounded-full ${
                        reports?.document_readability.email_detected ? 'bg-emerald-500' : 'bg-amber-500'
                      }`}
                    />
                    <span>
                      Email detection:{' '}
                      <strong className="text-foreground">
                        {reports?.document_readability.email_detected ? 'Detected in text' : 'No email detected'}
                      </strong>
                    </span>
                  </li>
                  <li className="flex items-start gap-2">
                    <span
                      className={`size-1.5 mt-1.5 rounded-full ${
                        reports?.document_readability.encoding_clean ? 'bg-emerald-500' : 'bg-destructive'
                      }`}
                    />
                    <span>
                      Encoding:{' '}
                      <strong className="text-foreground">
                        {reports?.document_readability.encoding_clean ? 'Clean UTF-8' : 'Replacement chars detected'}
                      </strong>
                    </span>
                  </li>
                </ul>

                {reports?.document_readability.issues && reports.document_readability.issues.length > 0 && (
                  <div className="rounded-lg bg-muted/60 p-2.5 text-xs text-muted-foreground space-y-1">
                    {reports.document_readability.issues.map((i) => (
                      <p key={i.code}>• {i.message}</p>
                    ))}
                  </div>
                )}
              </div>

              {/* Report 2: Requirement Coverage */}
              <div className="flex flex-col rounded-xl border border-border bg-card p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Layers className="size-4 text-primary" />
                    <h3 className="font-semibold text-sm">2. Requirement Coverage</h3>
                  </div>
                  <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                    {coveragePct}% Evidence
                  </span>
                </div>

                <div className="space-y-1.5 text-xs text-muted-foreground flex-1">
                  <div className="flex justify-between py-0.5 border-b border-border/50">
                    <span className="text-emerald-600 dark:text-emerald-400 font-medium">Already in resume:</span>
                    <strong className="text-foreground">{result.coverage.present.length} skills</strong>
                  </div>
                  <div className="flex justify-between py-0.5 border-b border-border/50">
                    <span className="text-primary font-medium">Confirmed to add:</span>
                    <strong className="text-foreground">{result.coverage.omitted.length} skills</strong>
                  </div>
                  <div className="flex justify-between py-0.5 border-b border-border/50">
                    <span className="text-amber-600 dark:text-amber-400 font-medium">Unconfirmed:</span>
                    <strong className="text-foreground">{result.coverage.unconfirmed.length} skills</strong>
                  </div>
                  <div className="flex justify-between py-0.5">
                    <span className="text-muted-foreground">Missing evidence:</span>
                    <strong className="text-foreground">{result.coverage.missing.length} skills</strong>
                  </div>
                </div>

                <p className="text-xs text-muted-foreground leading-tight">
                  Metric: <strong>hireme_resume_coverage</strong>. Evaluates verified claims against listing skills; never an ATS score.
                </p>

                {reports?.requirement_coverage.issues && reports.requirement_coverage.issues.length > 0 && (
                  <div className="rounded-lg bg-muted/60 p-2.5 text-xs text-muted-foreground space-y-1">
                    {reports.requirement_coverage.issues.map((i) => (
                      <p key={i.code}>• {i.message}</p>
                    ))}
                  </div>
                )}
              </div>

              {/* Report 3: Writing Quality */}
              <div className="flex flex-col rounded-xl border border-border bg-card p-5 space-y-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <Sparkles className="size-4 text-primary" />
                    <h3 className="font-semibold text-sm">3. Writing Quality</h3>
                  </div>
                  <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium">
                    {reports?.writing_quality.word_count ??
                      result.originalResumeText.split(/\s+/).filter(Boolean).length}{' '}
                    words
                  </span>
                </div>

                <div className="space-y-2 text-xs flex-1">
                  <div>
                    <span className="text-muted-foreground block mb-1">
                      Action verbs ({reports?.writing_quality.action_verbs.length || 0} detected):
                    </span>
                    <div className="flex flex-wrap gap-1 max-h-16 overflow-y-auto">
                      {reports?.writing_quality.action_verbs.length ? (
                        reports.writing_quality.action_verbs.slice(0, 8).map((verb) => (
                          <span
                            key={verb}
                            className="rounded bg-muted px-1.5 py-0.5 text-xs font-mono text-foreground"
                          >
                            {verb}
                          </span>
                        ))
                      ) : (
                        <span className="text-muted-foreground italic">None detected</span>
                      )}
                    </div>
                  </div>

                  <div>
                    <span className="text-muted-foreground block mb-1">
                      Quantifiable metrics ({reports?.writing_quality.quantifiable_metrics.length || 0} detected):
                    </span>
                    <div className="flex flex-wrap gap-1 max-h-16 overflow-y-auto">
                      {reports?.writing_quality.quantifiable_metrics.length ? (
                        reports.writing_quality.quantifiable_metrics.slice(0, 4).map((metric, idx) => (
                          <span
                            key={idx}
                            className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-400"
                          >
                            {metric}
                          </span>
                        ))
                      ) : (
                        <span className="text-muted-foreground italic">No metrics detected</span>
                      )}
                    </div>
                  </div>
                </div>

                {reports?.writing_quality.issues && reports.writing_quality.issues.length > 0 && (
                  <div className="rounded-lg bg-muted/60 p-2.5 text-xs text-muted-foreground space-y-1">
                    {reports.writing_quality.issues.map((i) => (
                      <p key={i.code}>• {i.message}</p>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {Array.isArray(result.diagnostics) && result.diagnostics.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
                {result.diagnostics.map((item) => (
                  <li key={item.code}>{item.message}</li>
                ))}
              </ul>
            )}
          </section>

          {/* Requirement Coverage Details Chips */}
          <section className="space-y-4" aria-labelledby="coverage-breakdown-heading">
            <h3 id="coverage-breakdown-heading" className="text-base font-semibold">
              Skill Coverage Breakdown
            </h3>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {(
                [
                  [
                    'present',
                    'Already in your resume',
                    'border-emerald-500/30 bg-emerald-500/5 text-emerald-700 dark:text-emerald-400',
                  ],
                  [
                    'omitted',
                    'Confirmed experience to add',
                    'border-primary/30 bg-primary/5 text-primary',
                  ],
                  [
                    'unconfirmed',
                    'Needs confirmation',
                    'border-amber-500/30 bg-amber-500/5 text-amber-700 dark:text-amber-400',
                  ],
                  ['missing', 'No evidence saved yet', 'border-border bg-card text-muted-foreground'],
                ] as const
              ).map(([key, label, style]) => (
                <div key={key} className={`rounded-xl border p-4 ${style}`}>
                  <h4 className="font-medium text-sm text-foreground">{label}</h4>
                  <p className="mt-2 text-xs leading-relaxed">
                    {result.coverage[key].join(', ') || 'None identified'}
                  </p>
                </div>
              ))}
            </div>
            <p className="text-xs text-muted-foreground">
              Missing evidence is not a judgment about your abilities.{' '}
              <Link href="/profile" className="rounded-sm text-primary underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                Update your profile skills and projects
              </Link>{' '}
              to improve the comparison.
            </p>
          </section>

          {/* View Mode Switcher */}
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
              <div className="flex flex-wrap items-center gap-1 rounded-lg border border-border bg-muted/40 p-1 text-xs">
                <button
                  type="button"
                  onClick={() => setViewMode('diff')}
                  className={`flex min-h-10 items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    viewMode === 'diff'
                      ? 'bg-background text-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  <Columns className="size-3.5" />
                  <span>Side-by-Side Diff</span>
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode('preview')}
                  className={`flex min-h-10 items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    viewMode === 'preview'
                      ? 'bg-background text-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  <Eye className="size-3.5" />
                  <span>Single-Column Template Preview</span>
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode('editor')}
                  className={`flex min-h-10 items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    viewMode === 'editor'
                      ? 'bg-background text-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground'
                  }`}
                >
                  <Edit3 className="size-3.5" />
                  <span>Worksheet Editor</span>
                </button>
              </div>

              <div className="flex items-center gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => setViewMode('editor')}
                  className="min-h-10 gap-1.5 text-xs"
                >
                  <Download className="size-3.5" />
                  <span>Review and export</span>
                </Button>
              </div>
            </div>

            {viewMode === 'diff' && (
              <div className="space-y-4">
                <div className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">
                  Compare your saved baseline resume against matched experience highlights for this job.
                </div>

                <div className="grid gap-4 lg:grid-cols-2">
                  <div className="flex flex-col rounded-xl border border-border bg-card p-4 space-y-3">
                    <div className="flex items-center justify-between border-b border-border pb-2">
                      <h3 className="font-semibold text-sm">Original Saved Resume</h3>
                      <span className="text-xs text-muted-foreground">Baseline Reference</span>
                    </div>
                    <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-muted-foreground max-h-[600px] overflow-y-auto">
                      {result.originalResumeText || 'No saved resume text available. Upload or paste one in My Resumes.'}
                    </pre>
                  </div>

                  <div className="flex flex-col rounded-xl border border-border bg-card p-4 space-y-3">
                    <div className="flex items-center justify-between border-b border-border pb-2">
                      <h3 className="font-semibold text-sm">Targeted Additions</h3>
                      <span className="text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                        {result.selectedFacts.length} Matched {result.selectedFacts.length === 1 ? 'Highlight' : 'Highlights'}
                      </span>
                    </div>

                    <div className="space-y-3 max-h-[600px] overflow-y-auto">
                      {result.selectedFacts.length > 0 ? (
                        result.selectedFacts.map((fact) => (
                          <article
                            key={fact.factId}
                            className="rounded-lg border-2 border-emerald-500/30 bg-emerald-500/5 p-3.5 space-y-2 transition-colors"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <h4 className="font-medium text-sm text-foreground">{fact.title}</h4>
                              <span className="shrink-0 rounded-full bg-emerald-500/10 px-2 py-0.5 text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                                + {fact.kind}
                              </span>
                            </div>
                            <p className="whitespace-pre-wrap text-xs leading-relaxed text-foreground/90">
                              {fact.description}
                            </p>
                            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-emerald-500/20 text-xs text-muted-foreground">
                              <span>
                                Matched skills:{' '}
                                <strong className="text-foreground">{fact.matchedSkills.join(', ')}</strong>
                              </span>
                              <span className="font-mono text-xs">ID: {fact.factId}</span>
                            </div>
                          </article>
                        ))
                      ) : (
                        <p className="p-4 text-center text-xs text-muted-foreground">
                          No additional saved highlights matched this listing. Use the Worksheet Editor to refine your draft directly.
                        </p>
                      )}

                      <div className="pt-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setViewMode('editor')}
                          className="min-h-10 w-full text-xs"
                        >
                          Open in Worksheet Editor to Merge &amp; Refine
                        </Button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {viewMode === 'preview' && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">
                  <span>
                    Content preview based on your saved resume and matched experience. Review the exported file before submitting.
                  </span>
                  <span className="font-medium text-foreground">Single-Column Standard</span>
                </div>

                <div className="mx-auto max-w-3xl rounded-xl border border-border bg-card p-8 sm:p-12 shadow-sm font-sans space-y-6">
                  <div className="border-b border-border pb-4 text-center space-y-1.5">
                    <h3 className="text-2xl font-bold tracking-tight">Candidate Resume</h3>
                    <p className="text-xs text-muted-foreground">
                      Target Role: <span className="font-semibold text-foreground">{result.jobTitle}</span>
                    </p>
                    {reports?.document_readability.email_detected && (
                      <p className="text-xs text-primary font-mono">Contact: Email detected in saved text</p>
                    )}
                  </div>

                  <div className="space-y-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-1">
                      Technical Skills &amp; Competencies
                    </h4>
                    <div className="text-xs space-y-1">
                      <p>
                        <strong className="text-foreground">Listing Skills Present in Resume: </strong>
                        <span className="text-muted-foreground">
                          {result.coverage.present.join(', ') || 'None identified'}
                        </span>
                      </p>
                      <p>
                        <strong className="text-foreground">Additional Matched Skills: </strong>
                        <span className="text-emerald-600 dark:text-emerald-400 font-medium">
                          {result.coverage.omitted.join(', ') || 'None added'}
                        </span>
                      </p>
                    </div>
                  </div>

                  {result.selectedFacts.length > 0 && (
                    <div className="space-y-3">
                      <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-1">
                        Targeted Experience &amp; Projects
                      </h4>
                      <div className="space-y-4">
                        {result.selectedFacts.map((fact) => (
                          <div key={fact.factId} className="space-y-1">
                            <div className="flex flex-wrap items-baseline justify-between gap-2">
                              <h5 className="font-semibold text-xs text-foreground">{fact.title}</h5>
                              <span className="text-xs font-mono text-muted-foreground capitalize">
                                {fact.kind}
                              </span>
                            </div>
                            <p className="whitespace-pre-wrap text-xs text-muted-foreground leading-relaxed">
                              {fact.description}
                            </p>
                            <p className="text-xs text-muted-foreground italic">
                              Relevant skills: {fact.matchedSkills.join(', ')}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  <div className="space-y-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-1">
                      Resume Text &amp; Experience
                    </h4>
                    <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-muted-foreground">
                      {result.originalResumeText || 'No baseline resume text saved.'}
                    </pre>
                  </div>
                </div>
              </div>
            )}

            {viewMode === 'editor' && (
              <section className="space-y-4 rounded-xl border border-border bg-card p-5">
                <div>
                  <h3 className="text-base font-semibold">Review your content worksheet</h3>
                  <p className="text-xs text-muted-foreground mt-1">
                    Select relevant content, remove duplicate headings, and check every claim. Your saved profile stays unchanged.
                  </p>
                </div>

                <details className="rounded-lg border border-border p-3 text-xs">
                  <summary className="cursor-pointer rounded-sm font-medium text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
                    View original saved resume text
                  </summary>
                  <pre className="mt-2 whitespace-pre-wrap break-words font-sans text-xs text-muted-foreground">
                    {result.originalResumeText || 'No saved resume text.'}
                  </pre>
                </details>

                <div className="space-y-2">
                  <label htmlFor="resume-draft" className="block text-xs font-medium">
                    Editable Draft Text
                  </label>
                  <textarea
                    id="resume-draft"
                    value={draft}
                    onChange={(event) => {
                      setDraft(event.target.value);
                      setReviewed(false);
                      setSavedVersion(null);
                    }}
                    rows={18}
                    className="w-full rounded-lg border border-input bg-background p-4 text-xs font-mono leading-relaxed focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  />
                </div>

                <div className="space-y-3 pt-2">
                  <label className="flex items-start gap-3 text-xs">
                    <input
                      type="checkbox"
                      checked={reviewed}
                      onChange={(event) => setReviewed(event.target.checked)}
                      className="mt-0.5 size-4 rounded border-input focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    />
                    <span>I reviewed the content and confirmed that all claims are accurate and verifiable.</span>
                  </label>

                  <div className="flex flex-wrap items-center gap-3">
                    <label htmlFor="resume-template" className="text-xs font-medium">
                      Export layout
                    </label>
                    <select
                      id="resume-template"
                      value={template}
                      onChange={(event) => {
                        setTemplate(event.target.value as 'classic' | 'compact');
                        setSavedVersion(null);
                      }}
                      className="min-h-10 rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      <option value="classic">Classic</option>
                      <option value="compact">Compact</option>
                    </select>
                    <Button
                      disabled={!reviewed || !draft.trim() || saving}
                      onClick={() => void saveVersion()}
                      className="gap-2 text-xs"
                    >
                      <Download className="size-3.5" />
                      {saving ? 'Saving…' : 'Save reviewed version'}
                    </Button>
                  </div>
                  {savedVersion && (
                    <div className="space-y-2 rounded-lg border border-border p-3 text-xs">
                      <p role="status">
                        Saved version {savedVersion.id}. This text is frozen for your application record.
                      </p>
                      <div className="flex flex-wrap gap-2">
                        <Button variant="outline" onClick={() => void exportVersion('pdf')}>
                          Download PDF
                        </Button>
                        <Button variant="outline" onClick={() => void exportVersion('docx')}>
                          Download DOCX
                        </Button>
                      </div>
                      <p>
                        Use this version ID when recording an application:{' '}
                        <code className="select-all">{savedVersion.id}</code>
                      </p>
                    </div>
                  )}
                </div>

                <ul className="list-disc space-y-1.5 pl-5 text-xs text-muted-foreground pt-3 border-t border-border">
                  {result.limitations.map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
              </section>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function MyResumesManager({
  resumes,
  loading,
  onLibraryUpdated,
  onAnalyzeResume,
  onPreviewResume,
}: {
  resumes: LibraryResume[];
  loading: boolean;
  onLibraryUpdated: () => Promise<void>;
  onAnalyzeResume: (resume: LibraryResume) => void;
  onPreviewResume: (resume: LibraryResume) => void;
}) {
  const [mode, setMode] = useState<'upload' | 'paste'>('upload');
  const [pasteName, setPasteName] = useState('');
  const [pasteText, setPasteText] = useState('');
  const [busy, setBusy] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState('');
  const [error, setError] = useState('');

  async function handleFileUpload(file: File | null) {
    if (!file) return;
    setBusy(true);
    setError('');
    setStatusMessage('');
    try {
      const saved = await uploadLibraryResume(file);
      await onLibraryUpdated();
      setStatusMessage(`Added "${saved.fileName}" (${saved.extractedSkills.length} skills extracted).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not upload that resume.');
    } finally {
      setBusy(false);
    }
  }

  async function handlePasteSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!pasteText.trim()) return;
    setBusy(true);
    setError('');
    setStatusMessage('');
    try {
      const saved = await pasteLibraryResume({
        resumeText: pasteText,
        fileName: pasteName.trim() || 'pasted_resume.txt',
      });
      setPasteName('');
      setPasteText('');
      await onLibraryUpdated();
      setStatusMessage(`Saved "${saved.fileName}" (${saved.extractedSkills.length} skills extracted).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not parse and save pasted resume.');
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(resume: LibraryResume) {
    setDeletingId(resume.id);
    setError('');
    setStatusMessage('');
    try {
      await deleteLibraryResume(resume.id);
      await onLibraryUpdated();
      setStatusMessage(`Removed "${resume.fileName}".`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not remove that resume.');
    } finally {
      setDeletingId(null);
    }
  }

  return (
    <div className="space-y-6">
      {/* Add Resume Card */}
      <section className="rounded-xl border border-border bg-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold">Add a resume to your library</h2>
            <p className="text-xs text-muted-foreground">
              Upload a PDF or UTF-8 TXT file, or paste your resume text. Resumes added during onboarding or in Settings appear here automatically.
            </p>
          </div>
          <div className="inline-flex rounded-lg border border-border bg-muted/40 p-1 text-xs">
            <button
              type="button"
              onClick={() => setMode('upload')}
              className={`inline-flex min-h-10 items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                mode === 'upload' ? 'bg-background text-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <UploadCloud className="size-3.5" />
              Upload file
            </button>
            <button
              type="button"
              onClick={() => setMode('paste')}
              className={`inline-flex min-h-10 items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                mode === 'paste' ? 'bg-background text-foreground shadow-xs' : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <ClipboardPaste className="size-3.5" />
              Paste text
            </button>
          </div>
        </div>

        {mode === 'upload' ? (
          <label className="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-primary/40 bg-primary/5 p-6 text-center transition-colors hover:border-primary hover:bg-primary/10 focus-within:ring-2 focus-within:ring-ring">
            <UploadCloud className="size-7 text-primary" />
            <div className="space-y-1">
              <p className="text-sm font-medium text-foreground">
                {busy ? 'Extracting text and skills…' : 'Choose a PDF or TXT resume'}
              </p>
              <p className="text-xs text-muted-foreground">Selectable PDF or UTF-8 TXT, up to 10 MB</p>
            </div>
            <input
              type="file"
              accept=".pdf,.txt"
              disabled={busy}
              className="sr-only"
              onChange={(e) => {
                const file = e.target.files?.[0] ?? null;
                void handleFileUpload(file);
                e.target.value = '';
              }}
            />
          </label>
        ) : (
          <form onSubmit={handlePasteSubmit} className="space-y-3">
            <div>
              <label htmlFor="library-paste-name" className="mb-1 block text-xs font-medium">
                Resume label
              </label>
              <input
                id="library-paste-name"
                type="text"
                value={pasteName}
                onChange={(e) => setPasteName(e.target.value)}
                placeholder="e.g. Fullstack_Resume_2026.txt"
                className="min-h-10 w-full rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            <div>
              <label htmlFor="library-paste-text" className="mb-1 block text-xs font-medium">
                Resume text
              </label>
              <textarea
                id="library-paste-text"
                value={pasteText}
                onChange={(e) => setPasteText(e.target.value)}
                rows={7}
                required
                placeholder="Paste your plain-text or markdown resume here…"
                className="w-full rounded-md border border-input bg-background p-3 font-mono text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
              />
            </div>
            <Button type="submit" disabled={busy || !pasteText.trim()} className="gap-2">
              <ClipboardPaste className="size-4" />
              {busy ? 'Saving…' : 'Save & extract skills'}
            </Button>
          </form>
        )}

        {statusMessage && (
          <p role="status" className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2.5 text-xs text-emerald-700 dark:text-emerald-300">
            {statusMessage}
          </p>
        )}
        {error && (
          <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs text-destructive">
            {error}
          </p>
        )}
      </section>

      {/* Saved Resumes List */}
      <section className="space-y-3" aria-labelledby="saved-resumes-heading">
        <div className="flex items-center justify-between">
          <h2 id="saved-resumes-heading" className="text-lg font-semibold">
            Saved resumes ({resumes.length})
          </h2>
        </div>

        {loading ? (
          <div className="flex items-center gap-2 rounded-xl border border-border bg-card p-6 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" />
            <span>Loading your resume library…</span>
          </div>
        ) : resumes.length === 0 ? (
          <div className="rounded-xl border border-dashed border-border bg-card p-8 text-center text-sm text-muted-foreground">
            You haven&apos;t uploaded a resume yet. Upload a PDF/TXT or paste your resume above to unlock ResumeLens AI audits and job tailoring.
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-2">
            {resumes.map((resume) => (
              <article
                key={resume.id}
                className="flex flex-col justify-between rounded-xl border border-border bg-card p-5 space-y-4"
              >
                <div className="space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                        <FileText className="size-4" />
                      </div>
                      <div className="min-w-0">
                        <h3 className="truncate text-sm font-semibold text-foreground">{resume.fileName}</h3>
                        <p className="text-xs text-muted-foreground">
                          {resume.extractedSkills.length} extracted skills ·{' '}
                          {resume.resumeText.split(/\s+/).filter(Boolean).length} words
                        </p>
                      </div>
                    </div>

                    <div className="flex shrink-0 items-center gap-1.5">
                      {(resume.isPrimary || resume.source === 'onboarding' || resume.source === 'profile') && (
                        <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-xs font-semibold text-primary">
                          {resume.source === 'onboarding' ? 'Onboarding' : 'Primary'}
                        </span>
                      )}
                    </div>
                  </div>

                  {resume.extractedSkills.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {resume.extractedSkills.slice(0, 10).map((skill) => (
                        <span
                          key={skill}
                          className="rounded-md border border-border bg-secondary/50 px-2 py-0.5 text-xs font-medium text-foreground"
                        >
                          {skill}
                        </span>
                      ))}
                      {resume.extractedSkills.length > 10 && (
                        <span className="px-1.5 py-0.5 text-xs text-muted-foreground">
                          +{resume.extractedSkills.length - 10} more
                        </span>
                      )}
                    </div>
                  )}

                  {resume.resumeText && (
                    <p className="line-clamp-3 rounded-lg bg-muted/40 p-2.5 font-mono text-xs text-muted-foreground">
                      {resume.resumeText}
                    </p>
                  )}
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => onAnalyzeResume(resume)}
                      className="min-h-10 gap-1.5 text-xs"
                    >
                      <Bot className="size-3.5" />
                      Audit with ResumeLens AI
                    </Button>
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => onPreviewResume(resume)}
                      className="min-h-10 gap-1.5 text-xs"
                    >
                      <Eye className="size-3.5" />
                      Preview
                    </Button>
                  </div>

                  {resume.id !== 'profile-primary' && resume.id !== 'profile' && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={deletingId === resume.id}
                      onClick={() => void handleDelete(resume)}
                      className="min-h-10 gap-1 text-xs text-destructive hover:bg-destructive/10 hover:text-destructive"
                    >
                      <Trash2 className="size-3.5" />
                      {deletingId === resume.id ? 'Removing…' : 'Delete'}
                    </Button>
                  )}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function ResumeStudioContent() {
  const params = useSearchParams();
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  const initialJobId = params.get('jobId') || '';

  const [activeTab, setActiveTab] = useState<StudioTab>('analyzer');
  const [lensSubTab, setLensSubTab] = useState<LensSubTab>(initialJobId ? 'tailor' : 'audit');
  const [resumes, setResumes] = useState<LibraryResume[]>([]);
  const [loadingResumes, setLoadingResumes] = useState(true);
  const [libraryError, setLibraryError] = useState('');
  const [preselectedForChat, setPreselectedForChat] = useState<LibraryResume | null>(null);
  const [previewTarget, setPreviewTarget] = useState<LibraryResume | null>(null);

  useEffect(() => {
    if (initialJobId) {
      setActiveTab('analyzer');
      setLensSubTab('tailor');
    }
  }, [initialJobId]);

  const loadLibrary = useCallback(async (signal?: AbortSignal) => {
    if (!currentUser) {
      setResumes([]);
      setLoadingResumes(false);
      return;
    }
    setLoadingResumes(true);
    setLibraryError('');
    try {
      const list = await fetchResumeLibrary(signal);
      if (!signal?.aborted) setResumes(list);
    } catch (err) {
      if (!signal?.aborted) {
        setLibraryError(err instanceof Error ? err.message : 'Could not load your saved resumes.');
      }
    } finally {
      if (!signal?.aborted) setLoadingResumes(false);
    }
  }, [currentUser]);

  useEffect(() => {
    const controller = new AbortController();
    void loadLibrary(controller.signal);
    return () => controller.abort();
  }, [loadLibrary]);

  const primaryResume =
    resumes.find((r) => r.isPrimary || r.source === 'onboarding' || r.source === 'profile') ?? resumes[0] ?? null;

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 py-8 sm:px-6">
      {/* Page Header */}
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div className="space-y-1.5">
          <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-primary">
            <Sparkles className="size-4" aria-hidden="true" />
            <span>Resume Studio</span>
          </div>
          <h1 className="text-3xl font-semibold tracking-tight">
            Audit, manage, and tailor your resumes
          </h1>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Review your startup resume, run interactive gap audits against target roles or job descriptions with ResumeLens AI, and prepare tailored exports.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-4 text-sm">
          <Link href="/explore" className="rounded-sm text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            Browse jobs
          </Link>
          <Link href="/profile" className="rounded-sm text-primary underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring">
            Account &amp; Settings
          </Link>
        </div>
      </header>

      {!isHydrated ? (
        <p role="status" className="text-sm text-muted-foreground">
          Loading account…
        </p>
      ) : !currentUser ? (
        <div className="space-y-3 rounded-xl border border-border bg-card p-6">
          <h2 className="text-lg font-semibold">Sign in to open Resume Studio</h2>
          <p className="text-sm text-muted-foreground">
            Access your uploaded resumes, run ResumeLens AI audits, and export job-tailored drafts.
          </p>
          <Button onClick={openAuthModal}>Sign in</Button>
        </div>
      ) : (
        <div className="space-y-6">
          {/* Active Resume Summary Strip */}
          <section
            aria-label="Active resume summary"
            className="flex flex-col gap-3 rounded-xl border border-border bg-card p-4 sm:flex-row sm:items-center sm:justify-between"
          >
            {loadingResumes ? (
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Loader2 className="size-4 animate-spin" />
                <span>Syncing your resumes…</span>
              </div>
            ) : primaryResume ? (
              <>
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex size-10 shrink-0 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
                    <FileText className="size-5" />
                  </div>
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="truncate text-sm font-semibold text-foreground">
                        {primaryResume.fileName}
                      </span>
                      <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                        {resumes.length === 1 ? 'Active Resume' : `${resumes.length} Resumes Saved`}
                      </span>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {primaryResume.extractedSkills.length} extracted skills
                      {primaryResume.inferredSeniority ? ` · ${primaryResume.inferredSeniority} level` : ''}
                      {primaryResume.experienceYears !== null && primaryResume.experienceYears !== undefined
                        ? ` · ${primaryResume.experienceYears}+ yrs exp`
                        : ''}
                    </p>
                  </div>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setPreviewTarget(primaryResume)}
                    className="min-h-10 gap-1.5 text-xs"
                  >
                    <Eye className="size-3.5" />
                    Preview
                  </Button>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setActiveTab('library')}
                    className="min-h-10 gap-1.5 text-xs"
                  >
                    <FolderOpen className="size-3.5" />
                    My Resumes ({resumes.length})
                  </Button>
                </div>
              </>
            ) : (
              <div className="flex w-full flex-wrap items-center justify-between gap-3">
                <p className="text-sm text-muted-foreground">
                  No resume uploaded yet. Add one in My Resumes or directly inside ResumeLens AI.
                </p>
                <Button type="button" size="sm" onClick={() => setActiveTab('library')} className="min-h-10">
                  Upload or paste resume
                </Button>
              </div>
            )}
          </section>

          {libraryError && (
            <p role="alert" className="rounded-lg border border-destructive/30 bg-destructive/10 px-4 py-2.5 text-xs text-destructive">
              {libraryError}
            </p>
          )}

          {/* Unified Studio Tab Switcher */}
          <div
            role="tablist"
            aria-label="Resume Studio sections"
            className="flex flex-wrap gap-1.5 rounded-xl border border-border bg-muted/40 p-1.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'analyzer'}
              onClick={() => setActiveTab('analyzer')}
              className={`flex w-full sm:w-auto sm:flex-1 min-w-0 sm:min-w-[160px] min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                activeTab === 'analyzer'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <Bot className="size-4 text-primary" />
              <span>ResumeLens AI</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={activeTab === 'library'}
              onClick={() => setActiveTab('library')}
              className={`flex w-full sm:w-auto sm:flex-1 min-w-0 sm:min-w-[160px] min-h-11 items-center justify-center gap-2 rounded-lg px-4 py-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                activeTab === 'library'
                  ? 'bg-background text-foreground shadow-xs'
                  : 'text-muted-foreground hover:text-foreground'
              }`}
            >
              <FolderOpen className="size-4 text-primary" />
              <span>My Resumes ({resumes.length})</span>
            </button>
          </div>

          {/* Tab Panels */}
          {activeTab === 'analyzer' && (
            <div className="space-y-4">
              {/* Sub-mode switcher inside ResumeLens AI */}
              <div
                role="tablist"
                aria-label="ResumeLens AI tools"
                className="inline-flex w-full sm:w-auto flex-wrap gap-1 rounded-lg border border-border bg-card p-1 text-xs"
              >
                <button
                  type="button"
                  role="tab"
                  aria-selected={lensSubTab === 'audit'}
                  onClick={() => setLensSubTab('audit')}
                  className={`inline-flex flex-1 sm:flex-initial min-h-9 items-center justify-center gap-1.5 rounded-md px-3.5 py-1.5 font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    lensSubTab === 'audit'
                      ? 'bg-primary text-primary-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground hover:bg-secondary/60'
                  }`}
                >
                  <Sparkles className="size-3.5" />
                  <span>AI Audit &amp; Chat</span>
                </button>
                <button
                  type="button"
                  role="tab"
                  aria-selected={lensSubTab === 'tailor'}
                  onClick={() => setLensSubTab('tailor')}
                  className={`inline-flex flex-1 sm:flex-initial min-h-9 items-center justify-center gap-1.5 rounded-md px-3.5 py-1.5 font-medium transition-colors cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
                    lensSubTab === 'tailor'
                      ? 'bg-primary text-primary-foreground shadow-xs'
                      : 'text-muted-foreground hover:text-foreground hover:bg-secondary/60'
                  }`}
                >
                  <Layers className="size-3.5" />
                  <span>Tailor &amp; Export</span>
                </button>
              </div>

              {lensSubTab === 'audit' ? (
                <ResumeAnalyzerChat
                  resumes={resumes}
                  loadingResumes={loadingResumes}
                  preselectedResume={preselectedForChat}
                  onClearPreselected={() => setPreselectedForChat(null)}
                  onLibraryUpdated={() => loadLibrary()}
                />
              ) : (
                <ResumeWorkspace
                  key={`${currentUser.username}:${initialJobId}`}
                  initialJobId={initialJobId}
                />
              )}
            </div>
          )}

          {activeTab === 'library' && (
            <MyResumesManager
              resumes={resumes}
              loading={loadingResumes}
              onLibraryUpdated={() => loadLibrary()}
              onAnalyzeResume={(resume) => {
                setPreselectedForChat(resume);
                setLensSubTab('audit');
                setActiveTab('analyzer');
              }}
              onPreviewResume={(resume) => setPreviewTarget(resume)}
            />
          )}
        </div>
      )}

      {/* Resume Preview Dialog */}
      <Dialog open={Boolean(previewTarget)} onOpenChange={(open) => { if (!open) setPreviewTarget(null); }}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{previewTarget?.fileName ?? 'Resume Preview'}</DialogTitle>
            <DialogDescription>
              {previewTarget
                ? `${previewTarget.extractedSkills.length} extracted skills · ${previewTarget.resumeText.split(/\s+/).filter(Boolean).length} words`
                : ''}
            </DialogDescription>
          </DialogHeader>

          {previewTarget && (
            <div className="space-y-4">
              {previewTarget.extractedSkills.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {previewTarget.extractedSkills.map((skill) => (
                    <span
                      key={skill}
                      className="rounded-md border border-border bg-secondary/60 px-2 py-0.5 text-xs font-medium text-foreground"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
              )}
              <pre className="max-h-[55vh] overflow-y-auto whitespace-pre-wrap break-words rounded-lg border border-border bg-muted/30 p-4 font-sans text-xs leading-relaxed text-foreground">
                {previewTarget.resumeText || 'No extracted text available for this resume.'}
              </pre>
            </div>
          )}

          <DialogFooter showCloseButton>
            {previewTarget && (
              <Button
                type="button"
                onClick={() => {
                  const target = previewTarget;
                  setPreviewTarget(null);
                  setPreselectedForChat(target);
                  setLensSubTab('audit');
                  setActiveTab('analyzer');
                }}
                className="gap-1.5"
              >
                <Bot className="size-4" />
                Audit with ResumeLens AI
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </main>
  );
}

export default function ResumesPage() {
  return (
    <Suspense fallback={<p role="status" className="p-8">Loading Resume Studio…</p>}>
      <ResumeStudioContent />
    </Suspense>
  );
}
