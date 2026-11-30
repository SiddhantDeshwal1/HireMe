'use client';

import { Suspense, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { useSearchParams } from 'next/navigation';
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Columns,
  Download,
  Edit3,
  Eye,
  FileText,
  Layers,
  Sparkles,
} from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { Button } from '@/components/ui/button';
import {
  prepareResume,
  saveResumeVersion,
  downloadResumeVersion,
  type DiagnosticIssue,
  type DiagnosticReports,
  type ResumePreparation,
  type ResumeVersion,
} from '@/lib/resumes';

type ViewMode = 'diff' | 'preview' | 'editor';

function isDiagnosticReports(
  diagnostics: DiagnosticReports | DiagnosticIssue[]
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

  const reports: DiagnosticReports | null = result && isDiagnosticReports(result.diagnostics)
    ? result.diagnostics
    : null;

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
          100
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
            className="min-h-11 min-w-0 flex-1 rounded-md border border-input bg-background px-3"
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
            Comparing your saved resume and confirmed career facts…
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
                  Diagnostics & Assessment for {result.jobTitle}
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
                    <span className="text-blue-600 dark:text-blue-400 font-medium">Confirmed to add:</span>
                    <strong className="text-foreground">{result.coverage.omitted.length} skills</strong>
                  </div>
                  <div className="flex justify-between py-0.5 border-b border-border/50">
                    <span className="text-amber-600 dark:text-amber-400 font-medium">Unconfirmed (Cat. 3):</span>
                    <strong className="text-foreground">{result.coverage.unconfirmed.length} skills</strong>
                  </div>
                  <div className="flex justify-between py-0.5">
                    <span className="text-muted-foreground">Missing evidence:</span>
                    <strong className="text-foreground">{result.coverage.missing.length} skills</strong>
                  </div>
                </div>

                <p className="text-[11px] text-muted-foreground leading-tight">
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
                    {reports?.writing_quality.word_count ?? result.originalResumeText.split(/\s+/).filter(Boolean).length} words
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
                            className="rounded bg-muted px-1.5 py-0.5 text-[11px] font-mono text-foreground"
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
                            className="rounded bg-emerald-500/10 px-1.5 py-0.5 text-[11px] font-medium text-emerald-700 dark:text-emerald-400"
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

            {/* Flat issues fallback for compatibility */}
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
                  ['present', 'Already in your resume', 'border-emerald-500/30 bg-emerald-500/5 text-emerald-700 dark:text-emerald-400'],
                  ['omitted', 'Confirmed experience to add', 'border-blue-500/30 bg-blue-500/5 text-blue-700 dark:text-blue-400'],
                  ['unconfirmed', 'Confirm in Career Profile', 'border-amber-500/30 bg-amber-500/5 text-amber-700 dark:text-amber-400'],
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
              <Link href="/career" className="text-primary underline">
                Add or confirm career facts
              </Link>{' '}
              to improve the comparison.
            </p>
          </section>

          {/* View Mode Switcher */}
          <section className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-3">
              <div className="flex items-center gap-1 rounded-lg border border-border bg-muted/40 p-1 text-xs">
                <button
                  type="button"
                  onClick={() => setViewMode('diff')}
                  className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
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
                  className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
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
                  className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 font-medium transition-colors ${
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
                  className="gap-1.5 text-xs"
                >
                  <Download className="size-3.5" />
                  <span>Review and export</span>
                </Button>
              </div>
            </div>

            {/* Mode 1: Side-by-Side Diff Additions */}
            {viewMode === 'diff' && (
              <div className="space-y-4">
                <div className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground">
                  Compare your saved baseline resume against confirmed career facts matched to this job. Additions are source-backed from your Career Library.
                </div>

                <div className="grid gap-4 lg:grid-cols-2">
                  {/* Left Column: Original Saved Resume */}
                  <div className="flex flex-col rounded-xl border border-border bg-card p-4 space-y-3">
                    <div className="flex items-center justify-between border-b border-border pb-2">
                      <h3 className="font-semibold text-sm">Original Saved Resume</h3>
                      <span className="text-xs text-muted-foreground">Baseline Reference</span>
                    </div>
                    <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-muted-foreground max-h-[600px] overflow-y-auto">
                      {result.originalResumeText || 'No saved resume text available. Upload or paste one in Profile.'}
                    </pre>
                  </div>

                  {/* Right Column: Additions from Confirmed Facts */}
                  <div className="flex flex-col rounded-xl border border-border bg-card p-4 space-y-3">
                    <div className="flex items-center justify-between border-b border-border pb-2">
                      <h3 className="font-semibold text-sm">Targeted Additions from Career Library</h3>
                      <span className="text-xs font-semibold text-emerald-600 dark:text-emerald-400">
                        {result.selectedFacts.length} Confirmed {result.selectedFacts.length === 1 ? 'Fact' : 'Facts'} Matched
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
                              <span className="shrink-0 rounded-full bg-emerald-500/10 px-2 py-0.5 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                                + Confirmed {fact.kind}
                              </span>
                            </div>
                            <p className="whitespace-pre-wrap text-xs leading-relaxed text-foreground/90">
                              {fact.description}
                            </p>
                            <div className="flex flex-wrap items-center justify-between gap-2 pt-1 border-t border-emerald-500/20 text-[11px] text-muted-foreground">
                              <span>
                                Matched skills:{' '}
                                <strong className="text-foreground">{fact.matchedSkills.join(', ')}</strong>
                              </span>
                              <span className="font-mono text-[10px]">Fact ID: {fact.factId}</span>
                            </div>
                          </article>
                        ))
                      ) : (
                        <p className="p-4 text-center text-xs text-muted-foreground">
                          No confirmed career facts matched the extracted skills for this job. You can add relevant
                          experience to your Career Library.
                        </p>
                      )}

                      <div className="pt-2">
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() => setViewMode('editor')}
                          className="w-full text-xs"
                        >
                          Open in Worksheet Editor to Merge & Refine
                        </Button>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            )}

            {/* Mode 2: Single-Column Template Preview */}
            {viewMode === 'preview' && (
              <div className="space-y-4">
                <div className="rounded-lg bg-muted/50 p-3 text-xs text-muted-foreground flex items-center justify-between">
                  <span>
                    Content preview based on your saved resume and confirmed career facts. Review the exported file before submitting.
                  </span>
                  <span className="font-medium text-foreground">Single-Column Standard</span>
                </div>

                <div className="mx-auto max-w-3xl rounded-xl border border-border bg-card p-8 sm:p-12 shadow-sm font-sans space-y-6">
                  {/* Resume Header */}
                  <div className="border-b border-border pb-4 text-center space-y-1.5">
                    <h3 className="text-2xl font-bold tracking-tight">Candidate Resume</h3>
                    <p className="text-xs text-muted-foreground">
                      Target Role: <span className="font-semibold text-foreground">{result.jobTitle}</span> · Career facts selected for your review
                    </p>
                    {reports?.document_readability.email_detected && (
                      <p className="text-xs text-primary font-mono">Contact: Email detected in saved text</p>
                    )}
                  </div>

                  {/* Section: Technical Skills Summary */}
                  <div className="space-y-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-1">
                      Technical Skills & Competencies
                    </h4>
                    <div className="text-xs space-y-1">
                      <p>
                        <strong className="text-foreground">Listing Skills Present in Resume: </strong>
                        <span className="text-muted-foreground">
                          {result.coverage.present.join(', ') || 'None identified'}
                        </span>
                      </p>
                      <p>
                        <strong className="text-foreground">Confirmed Library Skills (Added): </strong>
                        <span className="text-emerald-600 dark:text-emerald-400 font-medium">
                          {result.coverage.omitted.join(', ') || 'None added'}
                        </span>
                      </p>
                    </div>
                  </div>

                  {/* Section: Relevant Selected Experience & Projects */}
                  {result.selectedFacts.length > 0 && (
                    <div className="space-y-3">
                      <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-1">
                        Targeted Experience & Confirmed Projects
                      </h4>
                      <div className="space-y-4">
                        {result.selectedFacts.map((fact) => (
                          <div key={fact.factId} className="space-y-1">
                            <div className="flex items-baseline justify-between">
                              <h5 className="font-semibold text-xs text-foreground">{fact.title}</h5>
                              <span className="text-[11px] font-mono text-muted-foreground capitalize">
                                {fact.kind}
                              </span>
                            </div>
                            <p className="whitespace-pre-wrap text-xs text-muted-foreground leading-relaxed">
                              {fact.description}
                            </p>
                            <p className="text-[11px] text-muted-foreground italic">
                              Relevant skills: {fact.matchedSkills.join(', ')}
                            </p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Section: Saved Resume Text */}
                  <div className="space-y-2">
                    <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground border-b border-border/60 pb-1">
                      Resume Text & Experience
                    </h4>
                    <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-muted-foreground">
                      {result.originalResumeText || 'No baseline resume text saved.'}
                    </pre>
                  </div>
                </div>
              </div>
            )}

            {/* Mode 3: Worksheet Editor */}
            {viewMode === 'editor' && (
              <section className="space-y-4 rounded-xl border border-border bg-card p-5">
                <div>
                  <h3 className="text-base font-semibold">Review your content worksheet</h3>
                  <p className="text-xs text-muted-foreground mt-1">
                    Select relevant content, remove duplicate headings, and check every claim. Your saved profile stays unchanged.
                  </p>
                </div>

                <details className="rounded-lg border border-border p-3 text-xs">
                  <summary className="cursor-pointer font-medium text-foreground">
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
                    className="w-full rounded-lg border border-input bg-background p-4 text-xs font-mono leading-relaxed"
                  />
                </div>

                <div className="space-y-3 pt-2">
                  <label className="flex items-start gap-3 text-xs">
                    <input
                      type="checkbox"
                      checked={reviewed}
                      onChange={(event) => setReviewed(event.target.checked)}
                      className="mt-0.5 size-4 rounded border-input"
                    />
                    <span>I reviewed the content and confirmed that all claims are accurate and verifiable.</span>
                  </label>

                  <div className="flex flex-wrap items-center gap-3">
                    <label htmlFor="resume-template" className="text-xs font-medium">Export layout</label>
                    <select id="resume-template" value={template} onChange={event => { setTemplate(event.target.value as 'classic' | 'compact'); setSavedVersion(null); }} className="min-h-10 rounded-md border border-input bg-background px-3 text-sm">
                      <option value="classic">Classic</option><option value="compact">Compact</option>
                    </select>
                    <Button disabled={!reviewed || !draft.trim() || saving} onClick={() => void saveVersion()} className="gap-2 text-xs">
                      <Download className="size-3.5" />{saving ? 'Saving…' : 'Save reviewed version'}
                    </Button>
                  </div>
                  {savedVersion && <div className="space-y-2 rounded-lg border border-border p-3 text-xs">
                    <p role="status">Saved version {savedVersion.id}. This text is frozen for your application record.</p>
                    <div className="flex flex-wrap gap-2">
                      <Button variant="outline" onClick={() => void exportVersion('pdf')}>Download PDF</Button>
                      <Button variant="outline" onClick={() => void exportVersion('docx')}>Download DOCX</Button>
                    </div>
                    <p>Use this version ID when recording an application: <code className="select-all">{savedVersion.id}</code></p>
                  </div>}
                </div>

                <ul className="list-disc space-y-1.5 pl-5 text-[11px] text-muted-foreground pt-3 border-t border-border">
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

function ResumeContent() {
  const params = useSearchParams();
  const { currentUser, isHydrated, openAuthModal } = usePreferences();
  const initialJobId = params.get('jobId') || '';

  return (
    <main className="mx-auto w-full max-w-5xl space-y-6 px-4 py-8 sm:px-6">
      <header className="space-y-2">
        <h1 className="text-3xl font-semibold tracking-tight">Resume preparation</h1>
        <p className="text-sm text-muted-foreground">
          Bring relevant experience into view without inventing skills or rewriting your history.
        </p>
      </header>

      <div className="flex flex-wrap gap-4 text-sm">
        <Link href="/explore" className="text-primary underline">
          Browse jobs
        </Link>
        <Link href="/profile" className="text-primary underline">
          Upload a resume
        </Link>
        <Link href="/career" className="text-primary underline">
          Career Profile
        </Link>
      </div>

      {!isHydrated ? (
        <p role="status">Loading account…</p>
      ) : !currentUser ? (
        <div className="space-y-3 rounded-xl border border-border bg-card p-6">
          <p className="text-sm text-muted-foreground">
            Sign in to prepare content from your private career facts.
          </p>
          <Button onClick={openAuthModal}>Sign in</Button>
        </div>
      ) : (
        <ResumeWorkspace
          key={`${currentUser.username}:${initialJobId}`}
          initialJobId={initialJobId}
        />
      )}
    </main>
  );
}

export default function ResumesPage() {
  return (
    <Suspense fallback={<p role="status" className="p-8">Loading resume workspace…</p>}>
      <ResumeContent />
    </Suspense>
  );
}
