'use client';

import React, { useState, useEffect, useMemo, Suspense } from 'react';
import Link from 'next/link';
import { useSearchParams, useRouter } from 'next/navigation';
import { Bookmark, Search, Loader2 } from 'lucide-react';
import { usePreferences } from '@/context/PreferencesContext';
import { JobPosting } from '@/types/job';
import { fetchJobById } from '@/lib/api';
import { JobListCard } from '@/components/explore/JobListCard';
import { JobDetailPanel } from '@/components/explore/JobDetailPanel';
import { useListScroll } from '@/components/explore/useListScroll';

function SavedRolesContent() {
  const { profile, toggleSaveJob, currentUser } = usePreferences();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [savedJobs, setSavedJobs] = useState<JobPosting[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [failedCount, setFailedCount] = useState(0);
  const [missingIds, setMissingIds] = useState<string[]>([]);
  const [retryCount, setRetryCount] = useState(0);
  const searchQuery = searchParams.get('search') || '';
  const selectedJobId = searchParams.get('job');
  const returnParams = new URLSearchParams(searchParams.toString());
  returnParams.delete('job');
  const returnHref = returnParams.size ? `/saved-roles?${returnParams}` : '/saved-roles';
  const { ref, rememberScroll } = useListScroll(returnHref, !isLoading);

  useEffect(() => {
    let alive = true;
    setIsLoading(true);
    setFailedCount(0);
    setMissingIds([]);
    setSavedJobs([]);
    Promise.allSettled(profile.savedJobIds.map(id => fetchJobById(id, profile.preferences)))
      .then(results => {
        if (!alive) return;
        const jobs: JobPosting[] = [];
        const missing: string[] = [];
        let failures = 0;
        results.forEach((result, index) => {
          if (result.status === 'rejected') failures++;
          else if (result.value) jobs.push(result.value);
          else missing.push(profile.savedJobIds[index]);
        });
        setSavedJobs(jobs);
        setMissingIds(missing);
        setFailedCount(failures);
        setIsLoading(false);
      });
    return () => { alive = false; };
  }, [profile.savedJobIds, profile.preferences, currentUser?.username, retryCount]);

  const filteredJobs = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return query ? savedJobs.filter(job => [job.title, job.company.name, ...job.skills].some(value => value.toLowerCase().includes(query))) : savedJobs;
  }, [savedJobs, searchQuery]);
  const selectedJob = filteredJobs.find(job => job.id === selectedJobId) || filteredJobs[0] || null;

  const updateUrl = (name: string, value: string) => {
    const params = new URLSearchParams(searchParams.toString());
    if (value) params.set(name, value); else params.delete(name);
    if (name === 'search') params.delete('job');
    router.replace(params.size ? `/saved-roles?${params}` : '/saved-roles', { scroll: false });
  };

  return (
    <div className="flex flex-col flex-1 min-h-0 explore-viewport overflow-hidden">
      <header className="shrink-0 border-b border-border bg-background px-4 py-5 sm:px-6">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h1 className="text-xl font-semibold tracking-tight">Saved jobs</h1>
            <p className="mt-1 text-sm text-muted-foreground">{profile.savedJobIds.length} saved {profile.savedJobIds.length === 1 ? 'job' : 'jobs'}</p>
          </div>
          <div className="relative w-full sm:w-64">
            <Search aria-hidden="true" className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <label htmlFor="saved-job-search" className="sr-only">Search saved jobs</label>
            <input id="saved-job-search" type="search" value={searchQuery} onChange={event => updateUrl('search', event.target.value)} placeholder="Title, company, or skill…"
              className="h-10 w-full rounded-lg border border-border bg-background pl-9 pr-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring" />
          </div>
        </div>
      </header>

      {failedCount > 0 && <div role="alert" className="border-b border-border px-4 py-3 text-sm flex flex-wrap items-center gap-3">
        <p>{failedCount} saved {failedCount === 1 ? 'job could' : 'jobs could'} not be loaded.</p>
        <button type="button" className="underline underline-offset-4" onClick={() => setRetryCount(value => value + 1)}>Try again</button>
      </div>}
      {missingIds.length > 0 && <details className="shrink-0 border-b border-border px-4 py-3 text-sm">
        <summary className="cursor-pointer text-muted-foreground">{missingIds.length} saved {missingIds.length === 1 ? 'listing is' : 'listings are'} no longer available</summary>
        <ul className="mt-2 space-y-2">{missingIds.map(id => <li key={id} className="flex flex-wrap justify-between gap-2">
          <span className="break-all text-muted-foreground">Listing {id}</span>
          <button type="button" className="underline underline-offset-4" onClick={() => toggleSaveJob(id)}>Remove saved listing</button>
        </li>)}</ul>
      </details>}

      {isLoading ? <div role="status" className="flex flex-1 items-center justify-center gap-2 text-sm text-muted-foreground"><Loader2 aria-hidden="true" className="h-4 w-4 animate-spin" />Loading saved jobs…</div>
        : profile.savedJobIds.length === 0 ? <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center">
          <Bookmark aria-hidden="true" className="h-7 w-7 text-muted-foreground" />
          <h2 className="text-lg font-semibold">No saved jobs yet</h2>
          <p className="max-w-sm text-sm text-muted-foreground">Save a job while browsing to find it here later.</p>
          <Link href="/explore" className="mt-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground hover:opacity-90">Browse jobs</Link>
        </div>
        : <div className="grid flex-1 min-h-0 md:grid-cols-[minmax(280px,360px)_1fr] lg:grid-cols-[400px_1fr]">
          <div ref={ref} onScroll={rememberScroll} className="min-h-0 overflow-y-auto divide-y divide-border md:border-r md:border-border panel-scroll-container">
            {filteredJobs.length === 0 ? <div className="p-8 text-center">
              <h2 className="text-sm font-semibold">{searchQuery ? 'No matching saved jobs' : 'No available saved jobs'}</h2>
              <p className="mt-2 text-sm text-muted-foreground">{searchQuery ? 'Try another title, company, or skill.' : 'Browse jobs to find another role.'}</p>
              {searchQuery && <button type="button" onClick={() => updateUrl('search', '')} className="mt-3 text-sm underline underline-offset-4">Clear search</button>}
            </div> : filteredJobs.map(job => <JobListCard key={job.id} job={job} isActive={job.id === selectedJob?.id} isSaved
              href={`/jobs/${encodeURIComponent(job.id)}?returnTo=${encodeURIComponent(returnHref)}`}
              onClick={() => updateUrl('job', job.id)} onToggleSave={() => toggleSaveJob(job.id)} />)}
          </div>
          <div className="hidden min-w-0 min-h-0 md:flex md:flex-col"><JobDetailPanel key={selectedJob?.id} job={selectedJob} isLoading={false} onSelectJob={id => router.push(`/jobs/${encodeURIComponent(id)}?returnTo=${encodeURIComponent(returnHref)}`)} /></div>
        </div>}
    </div>
  );
}

export default function SavedRolesPage() {
  const { currentUser, isHydrated } = usePreferences();
  if (!isHydrated) return <div role="status" className="p-6 text-sm text-muted-foreground">Loading saved jobs…</div>;
  return <Suspense fallback={<div role="status" className="p-6 text-sm text-muted-foreground">Loading saved jobs…</div>}><SavedRolesContent key={currentUser?.username ?? 'guest'} /></Suspense>;
}
