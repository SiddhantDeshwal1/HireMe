'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { Sparkles } from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { fetchJobAssessment, fetchListingHistory, JobAssessment, ListingHistory, safeSourceUrl } from '@/lib/career';

const labels = { meets: 'Meets stated requirement', conflicts: 'Potential conflict', unknown: 'Unknown', needs_confirmation: 'Needs confirmation' };
const date = (value: string | null) => value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleString() : 'Not yet observed';

export function JobEvidencePanel({ jobId }: { jobId: string }) {
  const { currentUser, openAuthModal } = usePreferences();
  return <EvidenceContent key={`${jobId}:${currentUser?.username || 'guest'}`} jobId={jobId} signedIn={Boolean(currentUser)} signIn={openAuthModal} />;
}

function EvidenceContent({ jobId, signedIn, signIn }: { jobId: string; signedIn: boolean; signIn: () => void }) {
  const [assessment, setAssessment] = useState<JobAssessment | null>(null);
  const [history, setHistory] = useState<ListingHistory | null>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    async function load() {
      setLoading(true); setErrors([]);
      const results = await Promise.allSettled([fetchListingHistory(jobId, controller.signal), signedIn ? fetchJobAssessment(jobId, controller.signal) : Promise.resolve(null)]);
      if (controller.signal.aborted) return;
      const failures: string[] = [];
      if (results[0].status === 'fulfilled') setHistory(results[0].value); else failures.push('Listing history could not be loaded.');
      if (results[1].status === 'fulfilled') setAssessment(results[1].value); else failures.push('Your eligibility assessment could not be loaded.');
      setErrors(failures); setLoading(false);
    }
    void load(); return () => controller.abort();
  }, [jobId, signedIn, retry]);
  return <section className="my-5 space-y-4 rounded-lg border border-border bg-card p-4" aria-label="Job evidence">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h3 className="font-semibold">Before you apply</h3>
      <div className="flex items-center gap-3">
        <Link href={`/research?jobId=${encodeURIComponent(jobId)}`} className="text-xs text-primary inline-flex items-center gap-1 hover:underline underline-offset-4">
          <Sparkles className="w-3.5 h-3.5" />
          <span>Ask HireMe</span>
        </Link>
        <Link href="/career" className="text-sm text-primary underline underline-offset-4">Career profile</Link>
      </div>
    </div>
    <p className="text-xs leading-relaxed text-muted-foreground">Checks use the listing and your saved information. Unknown details need confirmation with the employer.</p>
    {loading && <p role="status" className="text-sm">Loading evidence…</p>}
    {errors.length > 0 && <div role="alert" className="text-sm"><p>{errors.join(' ')}</p><button type="button" onClick={() => setRetry(value => value + 1)} className="mt-2 min-h-10 underline">Try again</button></div>}
    {!signedIn && <button type="button" onClick={signIn} className="min-h-10 text-sm text-primary underline">Sign in for eligibility and resume coverage</button>}
    {assessment && <>
      <ul className="space-y-3">{assessment.eligibility.map(check => <li key={check.criterion} className="rounded-md bg-secondary/50 p-3 text-sm"><div className="flex flex-wrap justify-between gap-2"><span className="font-medium capitalize">{check.criterion.replaceAll('_', ' ')}</span><span className={check.status === 'conflicts' ? 'font-medium text-destructive' : 'text-muted-foreground'}>{labels[check.status]}</span></div><p className="mt-1">{check.explanation}</p>{check.evidence && <blockquote className="mt-2 border-l-2 border-border pl-3 text-muted-foreground">{check.evidence}</blockquote>}</li>)}</ul>
      <details><summary className="cursor-pointer py-2 text-sm font-medium">Skills in your profile and resume</summary><div className="space-y-2 text-sm">{([
        ['present', 'Present in your resume'], ['omitted', 'Confirmed in your career profile; absent from your resume'], ['unconfirmed', 'Needs your confirmation'], ['missing', 'No supporting evidence recorded'],
      ] as const).map(([key, label]) => <p key={key}><span className="font-medium">{label}: </span>{assessment.resumeCoverage[key].join(', ') || 'None identified'}</p>)}<p className="text-xs text-muted-foreground">Missing evidence does not mean you lack the skill. Add relevant experience to your career profile.</p></div></details>
      {safeSourceUrl(assessment.sourceUrl) && <a href={safeSourceUrl(assessment.sourceUrl)} target="_blank" rel="noopener noreferrer" className="inline-block text-sm text-primary underline">Employer source (opens in a new tab)</a>}
    </>}
    {history && <details><summary className="cursor-pointer py-2 text-sm font-medium">Observed listing history</summary><dl className="grid gap-2 text-sm"><div><dt className="text-muted-foreground">First seen by HireMe</dt><dd>{date(history.firstSeen)}</dd></div><div><dt className="text-muted-foreground">Last successful check</dt><dd>{date(history.lastCheckedAt)}</dd></div></dl>{history.events.length ? <ul className="mt-3 space-y-2 text-xs">{history.events.map((event, index) => <li key={`${event.observedAt}-${index}`}>{date(event.observedAt)} · {event.type.replaceAll('_', ' ')}{event.changedFields.length > 0 ? `: ${event.changedFields.join(', ')}` : ''}</li>)}</ul> : <p className="mt-3 text-xs text-muted-foreground">History starts when HireMe next observes this listing. A live page does not establish hiring intent.</p>}</details>}
  </section>;
}
