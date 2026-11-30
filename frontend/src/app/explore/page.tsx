'use client';

import React, { useEffect, useState, useCallback, useMemo, Suspense } from 'react';
import { useRouter, useSearchParams, usePathname } from 'next/navigation';
import { usePreferences } from '@/context/PreferencesContext';
import {
  JobFilters,
  JobPosting,
  PaginationDetails,
} from '@/types/job';
import { fetchJobs, fetchJobById, fetchUserProfile } from '@/lib/api';
import { LoadingFeedSkeleton } from '@/components/dashboard/LoadingFeedSkeleton';
import { toast } from 'sonner';
import { SearchSubHeader } from '@/components/explore/SearchSubHeader';
import { PromoBanner } from '@/components/explore/PromoBanner';
import { JobListPanel } from '@/components/explore/JobListPanel';
import { buildFiltersFromParams, serializeFilters } from '@/components/explore/jobNavigation';
import { JobDetailPanel } from '@/components/explore/JobDetailPanel';

const DEFAULT_PAGINATION: PaginationDetails = {
  page: 1,
  limit: 20,
  totalMatching: 0,
  totalPages: 1,
  hasNextPage: false,
  hasPrevPage: false,
};

function ExploreContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { profile, currentUser } = usePreferences();

  const [resumeSkills, setResumeSkills] = useState<string[]>([]);
  const [hasResume, setHasResume] = useState(false);
  const filterParams = new URLSearchParams(searchParams.toString());
  filterParams.delete('job');
  const filterQuery = filterParams.toString();
  const filters = useMemo(() => buildFiltersFromParams(new URLSearchParams(filterQuery), resumeSkills), [filterQuery, resumeSkills]);
  const [jobs, setJobs] = useState<JobPosting[]>([]);
  const [pagination, setPagination] = useState<PaginationDetails>(DEFAULT_PAGINATION);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isSampleData, setIsSampleData] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const selectedJobId = searchParams.get('job') || jobs[0]?.id || null;
  const [selectedJob, setSelectedJob] = useState<JobPosting | null>(null);
  const [isDetailLoading, setIsDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);
  const returnParams = new URLSearchParams(searchParams.toString());
  returnParams.delete('job');
  const returnHref = returnParams.size ? `${pathname}?${returnParams}` : pathname;

  useEffect(() => {
    let alive = true;
    setResumeSkills([]);
    setHasResume(false);
    if (!currentUser?.username) return;
    fetchUserProfile(currentUser.username).then(u => {
      if (!alive) return;
      const skills = u.resumeSkills || [];
      setResumeSkills(skills);
      setHasResume(Boolean(u.resumeFileName || skills.length));
    }).catch(() => {
      // Job search remains available when the profile service is unavailable.
    });
    return () => { alive = false; };
  }, [currentUser?.username]);

  const updateUrl = useCallback((nextFilters: JobFilters, jobId?: string | null) => {
    const params = serializeFilters(nextFilters);
    if (jobId) params.set('job', jobId);
    router.replace(params.size ? `${pathname}?${params}` : pathname, { scroll: false });
  }, [pathname, router]);

  const selectJob = useCallback((id: string) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set('job', id);
    router.replace(`${pathname}?${params}`, { scroll: false });
  }, [pathname, router, searchParams]);

  // Fetch jobs when filters change
  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    setLoadError(null);
    fetchJobs(filters, profile.preferences, filters.limit || 20)
      .then(res => {
        if (!cancelled) {
          setJobs(res.data);
          setPagination(res.pagination);
          setIsSampleData(Boolean(res.isMockData));
        }
      })
      .catch(() => { if (!cancelled) setLoadError('Jobs could not be loaded. Try again.'); })
      .finally(() => { if (!cancelled) setIsLoading(false); });
    return () => { cancelled = true; };
  }, [filters, profile.preferences, retryCount]);

  // Background polling every 35s (only when document is visible)
  useEffect(() => {
    let cancelled = false;
    const interval = setInterval(() => {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') {
        return;
      }
      fetchJobs(filters, profile.preferences, filters.limit || 20, true)
        .then((res) => {
          if (!cancelled) {
            setJobs(res.data);
            setPagination(res.pagination);
            setIsSampleData(Boolean(res.isMockData));
            // Selected job ID is preserved so the user's view does not jump
          }
        })
        .catch((err) => {
          console.debug('Background sync skipped or failed:', err);
        });
    }, 35_000);

    return () => {
      cancelled = true;
      clearInterval(interval);
    };
  }, [filters, profile.preferences]);

  // Fetch selected job detail
  useEffect(() => {
    if (!selectedJobId) { setSelectedJob(null); setIsDetailLoading(false); setDetailError(null); return; }
    let cancelled = false;
    setIsDetailLoading(true);
    setDetailError(null);
    fetchJobById(selectedJobId, profile.preferences)
      .then(job => { if (!cancelled) { setSelectedJob(job); if (!job) setDetailError('This job is no longer available. Choose another listing.'); } })
      .catch(() => { if (!cancelled) { setSelectedJob(null); setDetailError('Job details could not be loaded. Try another listing or refresh the page.'); } })
      .finally(() => { if (!cancelled) setIsDetailLoading(false); });
    return () => { cancelled = true; };
  }, [selectedJobId, profile.preferences]);

  const handleFilterChange = useCallback((partial: Partial<JobFilters>) => {
    const resetPage = partial.page === undefined;
    updateUrl({ ...filters, ...partial, page: resetPage ? 1 : (partial.page ?? filters.page) });
  }, [filters, updateUrl]);

  const handleRefresh = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const res = await fetchJobs(filters, profile.preferences, filters.limit || 20, true);
      setJobs(res.data);
      setPagination(res.pagination);
      setIsSampleData(Boolean(res.isMockData));
      setLoadError(null);
      toast.success('Job listings refreshed', {
        description: `Showing ${res.pagination.totalMatching.toLocaleString()} matching roles.`,
      });
    } catch (err) {
      console.error('Refresh error:', err);
      toast.error('Failed to refresh jobs');
    } finally {
      setIsRefreshing(false);
    }
  }, [filters, profile.preferences]);

  const handleReset = useCallback(() => {
    updateUrl({
      searchQuery: '', datePosted: 'all', workSetups: [], jobTypes: [],
      experienceLevels: [], minSalary: 0, maxSalary: undefined,
      currency: 'USD', selectedCurrency: 'USD',
      includeNoSalary: true, includePayNotMentioned: true, includeUnmentionedSalary: true,
      experienceRange: [0, 15], minExperience: 0, maxExperience: 15,
      includeUnmentionedExp: true, isStudent: false, gradYears: [], graduationYears: [],
      degrees: [], studentOptional: false, studentCriteriaOptional: false,
      strictStudentMatching: true, locations: [], remoteEligible: false,
      skills: [], organisations: [], companies: [], sortBy: 'relevant', page: 1,
      limit: 20,
      matchResume: false, resumeSkills,
    });
    toast.info('Filters reset');
  }, [resumeSkills, updateUrl]);

  return (
    <div className="flex flex-col flex-1 min-h-0 explore-viewport overflow-hidden">
      <SearchSubHeader
        filters={filters}
        onFilterChange={handleFilterChange}
        onReset={handleReset}
      />

      <h1 className="sr-only">Find jobs</h1>
      {currentUser && <PromoBanner hasResume={hasResume} />}
      {isSampleData && (
        <p role="status" className="border-b border-border bg-secondary px-4 py-2 text-sm text-foreground">
          Sample jobs · Live listings are unavailable. These examples are for browsing only.
        </p>
      )}
      {loadError && (
        <div role="alert" className="border-b border-border px-4 py-3 text-sm flex items-center gap-3">
          <p>{loadError}</p>
          <button type="button" className="underline underline-offset-4" onClick={() => setRetryCount(count => count + 1)}>Try again</button>
        </div>
      )}

      {/* Two-column master-detail */}
      <div className="hidden md:grid md:grid-cols-[380px_1fr] lg:grid-cols-[420px_1fr] flex-1 min-h-0 h-full overflow-hidden border-t border-border">
        {/* Left: Job list */}
        <div className="flex flex-col w-full border-r border-border h-full min-h-0 overflow-hidden">
          <JobListPanel
            jobs={jobs}
            returnHref={returnHref}
            isSampleData={isSampleData}
            isLoading={isLoading}
            pagination={pagination}
            selectedJobId={selectedJobId}
            filters={filters}
            onSelectJob={selectJob}
            onFilterChange={handleFilterChange}
            onRefresh={handleRefresh}
            isRefreshing={isRefreshing}
          />
        </div>

        {/* Right: Job detail */}
        <div className="flex flex-col min-w-0 h-full min-h-0 overflow-hidden">
          <JobDetailPanel key={selectedJobId} job={selectedJob?.id === selectedJobId ? selectedJob : null} isLoading={isDetailLoading || Boolean(selectedJobId && selectedJob?.id !== selectedJobId && !detailError)} error={detailError} hasResume={hasResume} onSelectJob={selectJob} />
        </div>
      </div>

      {/* Mobile: show job list only */}
      <div className="md:hidden flex flex-col flex-1 min-h-0 h-full overflow-hidden border-t border-border">
        <JobListPanel
          jobs={jobs}
          returnHref={returnHref}
          isSampleData={isSampleData}
          isLoading={isLoading}
          pagination={pagination}
          selectedJobId={selectedJobId}
          filters={filters}
          onSelectJob={selectJob}
          onFilterChange={handleFilterChange}
          onRefresh={handleRefresh}
          isRefreshing={isRefreshing}
        />
      </div>
    </div>
  );
}

export default function ExplorePage() {
  return (
    <Suspense fallback={
      <div className="flex flex-col flex-1 min-h-0 p-8">
        <LoadingFeedSkeleton />
      </div>
    }>
      <ExploreContent />
    </Suspense>
  );
}
