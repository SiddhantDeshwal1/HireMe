'use client';

import React, { Suspense, useEffect, useState } from 'react';
import Link from 'next/link';
import { useParams, useRouter, useSearchParams } from 'next/navigation';
import { ArrowLeft } from 'lucide-react';
import { JobPosting } from '@/types/job';
import { usePreferences } from '@/context/PreferencesContext';
import { fetchJobById } from '@/lib/api';
import { safeReturnHref } from '@/components/explore/jobNavigation';
import { JobDetailPanel } from '@/components/explore/JobDetailPanel';

function JobDetailContent() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { profile } = usePreferences();
  const [job, setJob] = useState<JobPosting | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);
  const returnHref = safeReturnHref(searchParams.get('returnTo'));

  useEffect(() => {
    let alive = true;
    setIsLoading(true);
    setError(null);
    setJob(null);
    fetchJobById(params.id, profile.preferences).then(data => {
      if (!alive) return;
      setJob(data);
      if (!data) setError('This job is no longer available. Return to the list to find another role.');
    }).catch(() => {
      if (alive) setError('Job details could not be loaded. Check your connection and try again.');
    }).finally(() => { if (alive) setIsLoading(false); });
    return () => { alive = false; };
  }, [params.id, profile.preferences, retryCount]);

  return <div className="mx-auto flex w-full max-w-4xl flex-1 flex-col px-0 sm:px-6">
    <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-4 py-4 sm:px-0">
      <Link href={returnHref} scroll={false} className="inline-flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground">
        <ArrowLeft aria-hidden="true" className="h-4 w-4" />{returnHref.includes('tab=saved') || returnHref.startsWith('/saved-roles') ? 'Back to saved jobs' : returnHref.startsWith('/my-career') || returnHref.startsWith('/history') ? 'Back to My Career' : 'Back to jobs'}
      </Link>
      {error && <button type="button" onClick={() => setRetryCount(value => value + 1)} className="text-sm underline underline-offset-4">Try again</button>}
    </div>
    <JobDetailPanel key={params.id} job={job} isLoading={isLoading} error={error} standalone
      onSelectJob={id => router.push(`/jobs/${encodeURIComponent(id)}?returnTo=${encodeURIComponent(returnHref)}`)} />
  </div>;
}

export default function JobDetailPage() {
  return <Suspense fallback={<div role="status" className="p-6 text-sm text-muted-foreground">Loading job details…</div>}><JobDetailContent /></Suspense>;
}
