'use client';

import React, { useEffect, useState, useCallback, useMemo, useRef, Suspense } from 'react';
import { useRouter, useSearchParams, usePathname } from 'next/navigation';
import { usePreferences } from '@/context/PreferencesContext';
import {
  JobFilters,
  JobPosting,
  PaginationDetails,
} from '@/types/job';
import {
  fetchJobs,
  fetchJobById,
  fetchUserProfile,
  getExploreSessionSnapshot,
  setExploreSessionSnapshot,
  peekCachedJobs,
  peekCachedJobById,
} from '@/lib/api';
import { fetchResumeLibrary } from '@/lib/resumes';
import { LoadingFeedSkeleton } from '@/components/explore/LoadingFeedSkeleton';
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

function areStringArraysEqual(a: string[], b: string[]): boolean {
  if (a === b) return true;
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) {
    if (a[i] !== b[i]) return false;
  }
  return true;
}

function getFilterQueryFromSearch(rawQuery: string): string {
  const params = new URLSearchParams(rawQuery);
  params.delete('job');
  return params.toString();
}

function ExploreContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { profile, currentUser, isHydrated } = usePreferences();

  const rawSearchQuery = searchParams.toString();

  // Restore saved Explore filters when navigating back to /explore with empty searchParams (e.g. Navbar link).
  const [pendingRestoreHref, setPendingRestoreHref] = useState<string | null>(() => {
    if (rawSearchQuery) return null;
    const snap = getExploreSessionSnapshot();
    if (snap?.returnHref && snap.returnHref.includes('?')) {
      return snap.returnHref;
    }
    return null;
  });

  const effectiveRawQuery = rawSearchQuery || (pendingRestoreHref ? pendingRestoreHref.split('?')[1] ?? '' : '');
  const filterQuery = useMemo(() => getFilterQueryFromSearch(effectiveRawQuery), [effectiveRawQuery]);
  const returnHref = filterQuery ? `${pathname}?${filterQuery}` : pathname;

  const [initialHydration] = useState(() => {
    const snap = getExploreSessionSnapshot();
    const currentUsername = currentUser?.username ?? null;
    const canReuseResume = Boolean(
      snap && (
        (currentUsername && snap.resumeLoadedForUser === currentUsername) ||
        (!isHydrated && snap.resumeLoadedForUser !== null)
      )
    );
    const initResumeSkills = canReuseResume && snap ? snap.resumeSkills : [];
    const initHasResume = canReuseResume && snap ? snap.hasResume : false;
    const initResumeUser = canReuseResume && snap ? snap.resumeLoadedForUser : null;

    const initRawQuery =
      rawSearchQuery ||
      (snap?.returnHref && snap.returnHref.includes('?') ? snap.returnHref.split('?')[1] ?? '' : '');
    const initQuery = getFilterQueryFromSearch(initRawQuery);
    const initFilters = buildFiltersFromParams(new URLSearchParams(initQuery), initResumeSkills);
    const cachedFeed = peekCachedJobs(initFilters, profile.preferences, initFilters.limit || 20);
    const snapshotMatchesQuery = Boolean(snap && snap.queryKey === initQuery && snap.jobs.length > 0);

    const initJobs = cachedFeed ? cachedFeed.data : (snapshotMatchesQuery && snap ? snap.jobs : []);
    const initPagination = cachedFeed
      ? cachedFeed.pagination
      : (snapshotMatchesQuery && snap ? snap.pagination : DEFAULT_PAGINATION);
    const initIsSample = cachedFeed
      ? Boolean(cachedFeed.isMockData)
      : (snapshotMatchesQuery && snap ? snap.isSampleData : false);
    const hasInitialFeed = Boolean(cachedFeed || snapshotMatchesQuery);

    const initJobId = searchParams.get('job') || initJobs[0]?.id || null;
    const initSelectedJob = initJobId
      ? (snap?.selectedJob?.id === initJobId ? snap.selectedJob : peekCachedJobById(initJobId))
      : null;

    return {
      resumeSkills: initResumeSkills,
      hasResume: initHasResume,
      resumeLoadedForUser: initResumeUser,
      jobs: initJobs,
      pagination: initPagination,
      isSampleData: initIsSample,
      hasInitialFeed,
      initQuery,
      selectedJob: initSelectedJob,
    };
  });

  const [resumeSkills, setResumeSkills] = useState<string[]>(initialHydration.resumeSkills);
  const [hasResume, setHasResume] = useState<boolean>(initialHydration.hasResume);
  const [resumeLoadedForUser, setResumeLoadedForUser] = useState<string | null>(initialHydration.resumeLoadedForUser);

  const filters = useMemo(
    () => buildFiltersFromParams(new URLSearchParams(filterQuery), resumeSkills),
    [filterQuery, resumeSkills]
  );

  const [jobs, setJobs] = useState<JobPosting[]>(initialHydration.jobs);
  const [pagination, setPagination] = useState<PaginationDetails>(initialHydration.pagination);
  const [isLoading, setIsLoading] = useState<boolean>(!initialHydration.hasInitialFeed);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [isSampleData, setIsSampleData] = useState<boolean>(initialHydration.isSampleData);
  const [loadError, setLoadError] = useState<string | null>(null);
  const selectedJobId = searchParams.get('job') || jobs[0]?.id || null;
  const [selectedJob, setSelectedJob] = useState<JobPosting | null>(initialHydration.selectedJob);
  const [isDetailLoading, setIsDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  const jobsRef = useRef<JobPosting[]>(initialHydration.jobs);
  const isSampleDataRef = useRef<boolean>(initialHydration.isSampleData);
  const lastLoadedQueryKeyRef = useRef<string | null>(
    initialHydration.hasInitialFeed ? initialHydration.initQuery : null
  );
  const resumeLoadedForUserRef = useRef<string | null>(initialHydration.resumeLoadedForUser);
  const hasTriggeredRestoreRef = useRef<boolean>(false);

  useEffect(() => {
    jobsRef.current = jobs;
    isSampleDataRef.current = isSampleData;
  }, [jobs, isSampleData]);

  useEffect(() => {
    resumeLoadedForUserRef.current = resumeLoadedForUser;
  }, [resumeLoadedForUser]);

  // Apply URL restore once on mount when returning to /explore with empty searchParams
  useEffect(() => {
    if (!pendingRestoreHref) return;
    if (rawSearchQuery) {
      Promise.resolve().then(() => setPendingRestoreHref(null));
      return;
    }
    if (!hasTriggeredRestoreRef.current) {
      hasTriggeredRestoreRef.current = true;
      router.replace(pendingRestoreHref, { scroll: false });
    }
  }, [pendingRestoreHref, rawSearchQuery, router]);

  useEffect(() => {
    let alive = true;
    const username = currentUser?.username ?? null;

    if (!username) {
      if (!isHydrated) return;
      Promise.resolve().then(() => {
        if (!alive) return;
        setResumeSkills((prev) => (prev.length === 0 ? prev : []));
        setHasResume((prev) => (prev ? false : prev));
        setResumeLoadedForUser(null);
        setExploreSessionSnapshot({
          resumeSkills: [],
          hasResume: false,
          resumeLoadedForUser: null,
        });
      });
      return () => { alive = false; };
    }

    const switchingUser = Boolean(
      resumeLoadedForUserRef.current && resumeLoadedForUserRef.current !== username
    );
    if (switchingUser) {
      Promise.resolve().then(() => {
        if (!alive) return;
        setResumeSkills([]);
        setHasResume(false);
      });
    }

    let profileOk = true;
    let libOk = true;
    Promise.all([
      fetchUserProfile(username).catch(() => {
        profileOk = false;
        return null;
      }),
      fetchResumeLibrary().catch(() => {
        libOk = false;
        return [];
      }),
    ]).then(([u, lib]) => {
      if (!alive) return;
      // Do not overwrite already-loaded resume skills if both profile services failed transiently.
      if (!profileOk && !libOk && resumeLoadedForUserRef.current === username) {
        return;
      }
      const profileSkills = u?.resumeSkills || [];
      const libraryPrimary = lib.find((r) => r.isPrimary) ?? lib[0] ?? null;
      const mergedSkills = profileSkills.length > 0 ? profileSkills : (libraryPrimary?.extractedSkills || []);
      const nextHasResume = Boolean(u?.resumeFileName || u?.resumeText || mergedSkills.length || lib.length);

      setResumeSkills((prev) => (areStringArraysEqual(prev, mergedSkills) ? prev : mergedSkills));
      setHasResume((prev) => (prev === nextHasResume ? prev : nextHasResume));
      setResumeLoadedForUser(username);
      setExploreSessionSnapshot({
        resumeSkills: mergedSkills,
        hasResume: nextHasResume,
        resumeLoadedForUser: username,
      });
    }).catch(() => {
      // Job search remains available when the profile service is unavailable.
    });
    return () => { alive = false; };
  }, [currentUser?.username, isHydrated]);

  const updateUrl = useCallback((nextFilters: JobFilters, jobId?: string | null) => {
    setPendingRestoreHref(null);
    const params = serializeFilters(nextFilters);
    if (jobId) params.set('job', jobId);
    router.replace(params.size ? `${pathname}?${params}` : pathname, { scroll: false });
  }, [pathname, router]);

  const selectJob = useCallback((id: string) => {
    const params = new URLSearchParams(effectiveRawQuery);
    params.set('job', id);
    router.replace(`${pathname}?${params}`, { scroll: false });
  }, [effectiveRawQuery, pathname, router]);

  // Fetch jobs when filters change
  useEffect(() => {
    const controller = new AbortController();
    const limit = filters.limit || 20;
    const cached = retryCount === 0 ? peekCachedJobs(filters, profile.preferences, limit) : null;
    const hasDisplayedJobsForQuery =
      jobsRef.current.length > 0 && lastLoadedQueryKeyRef.current === filterQuery;
    const hasExistingLiveJobs = !isSampleDataRef.current && jobsRef.current.length > 0;

    if (cached) {
      Promise.resolve().then(() => {
        if (controller.signal.aborted) return;
        jobsRef.current = cached.data;
        isSampleDataRef.current = Boolean(cached.isMockData);
        lastLoadedQueryKeyRef.current = filterQuery;
        setJobs(cached.data);
        setPagination(cached.pagination);
        setIsSampleData(Boolean(cached.isMockData));
        setLoadError(null);
        setIsLoading(false);
        setIsRefreshing(false);
      });
      return () => {
        controller.abort();
      };
    }

    Promise.resolve().then(() => {
      if (controller.signal.aborted) return;
      setLoadError(null);
      if (hasDisplayedJobsForQuery) {
        setIsRefreshing(true);
      } else {
        setIsLoading(true);
      }
    });

    fetchJobs(filters, profile.preferences, limit, retryCount > 0, controller.signal, {
      allowMockFallback: !hasExistingLiveJobs,
    })
      .then((res) => {
        if (controller.signal.aborted) return;
        if (res.isMockData && hasExistingLiveJobs) {
          return;
        }
        jobsRef.current = res.data;
        isSampleDataRef.current = Boolean(res.isMockData);
        lastLoadedQueryKeyRef.current = filterQuery;
        setJobs(res.data);
        setPagination(res.pagination);
        setIsSampleData(Boolean(res.isMockData));
        setLoadError(null);
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted || (err as { name?: string })?.name === 'AbortError') {
          return;
        }
        if (!hasDisplayedJobsForQuery) {
          setLoadError('Jobs could not be loaded. Try again.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsLoading(false);
          setIsRefreshing(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [filters, filterQuery, profile.preferences, retryCount]);

  // Background polling every 35s (only when document is visible)
  useEffect(() => {
    let activeController: AbortController | null = null;
    const interval = setInterval(() => {
      if (typeof document !== 'undefined' && document.visibilityState !== 'visible') {
        return;
      }
      activeController?.abort();
      const controller = new AbortController();
      activeController = controller;
      const hasExistingLiveJobs = !isSampleDataRef.current && jobsRef.current.length > 0;
      fetchJobs(filters, profile.preferences, filters.limit || 20, true, controller.signal, {
        allowMockFallback: !hasExistingLiveJobs,
      })
        .then((res) => {
          if (controller.signal.aborted) return;
          if (res.isMockData && hasExistingLiveJobs) return;
          jobsRef.current = res.data;
          isSampleDataRef.current = Boolean(res.isMockData);
          lastLoadedQueryKeyRef.current = filterQuery;
          setJobs(res.data);
          setPagination(res.pagination);
          setIsSampleData(Boolean(res.isMockData));
          // Selected job ID is preserved so the user's view does not jump
        })
        .catch((err: unknown) => {
          if (controller.signal.aborted || (err as { name?: string })?.name === 'AbortError') {
            return;
          }
          console.debug('Background sync skipped or failed:', err);
        });
    }, 35_000);

    return () => {
      activeController?.abort();
      clearInterval(interval);
    };
  }, [filters, filterQuery, profile.preferences]);

  // Fetch selected job detail
  useEffect(() => {
    if (!selectedJobId) {
      Promise.resolve().then(() => {
        setSelectedJob(null);
        setIsDetailLoading(false);
        setDetailError(null);
      });
      return;
    }

    const controller = new AbortController();
    const cachedJob = peekCachedJobById(selectedJobId);
    Promise.resolve().then(() => {
      if (controller.signal.aborted) return;
      if (cachedJob) {
        setSelectedJob(cachedJob);
        setIsDetailLoading(false);
      } else {
        setIsDetailLoading(true);
      }
      setDetailError(null);
    });

    fetchJobById(selectedJobId, profile.preferences, controller.signal)
      .then((job) => {
        if (controller.signal.aborted) return;
        setSelectedJob(job);
        if (!job) {
          setDetailError('This job is no longer available. Choose another listing.');
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted || (err as { name?: string })?.name === 'AbortError') {
          return;
        }
        if (!cachedJob) {
          setSelectedJob(null);
          setDetailError('Job details could not be loaded. Try another listing or refresh the page.');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setIsDetailLoading(false);
        }
      });

    return () => {
      controller.abort();
    };
  }, [selectedJobId, profile.preferences]);

  // Persist loaded Explore state in exploreSessionCache across navigation
  useEffect(() => {
    if (isLoading || loadError || lastLoadedQueryKeyRef.current !== filterQuery) {
      return;
    }
    setExploreSessionSnapshot({
      queryKey: filterQuery,
      returnHref,
      jobs,
      pagination,
      isSampleData,
      selectedJob,
      resumeSkills,
      hasResume,
      resumeLoadedForUser,
    });
  }, [
    isLoading,
    loadError,
    filterQuery,
    returnHref,
    jobs,
    pagination,
    isSampleData,
    selectedJob,
    resumeSkills,
    hasResume,
    resumeLoadedForUser,
  ]);

  const handleFilterChange = useCallback((partial: Partial<JobFilters>) => {
    const resetPage = partial.page === undefined;
    updateUrl({ ...filters, ...partial, page: resetPage ? 1 : (partial.page ?? filters.page) });
  }, [filters, updateUrl]);

  const handleRefresh = useCallback(async () => {
    setIsRefreshing(true);
    const hasExistingLiveJobs = !isSampleDataRef.current && jobsRef.current.length > 0;
    try {
      const res = await fetchJobs(
        filters,
        profile.preferences,
        filters.limit || 20,
        true,
        undefined,
        { allowMockFallback: !hasExistingLiveJobs }
      );
      if (res.isMockData && hasExistingLiveJobs) {
        toast.error('Failed to refresh jobs');
        return;
      }
      jobsRef.current = res.data;
      isSampleDataRef.current = Boolean(res.isMockData);
      lastLoadedQueryKeyRef.current = filterQuery;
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
  }, [filters, filterQuery, profile.preferences]);

  const handleReset = useCallback(() => {
    setPendingRestoreHref(null);
    setExploreSessionSnapshot({
      queryKey: '',
      returnHref: pathname,
      selectedJob: null,
    });
    updateUrl({
      searchQuery: '', datePosted: 'all', workSetups: [], jobTypes: [],
      experienceLevels: [], minSalary: 0, maxSalary: undefined,
      currency: 'USD', selectedCurrency: 'USD',
      includeNoSalary: true, includePayNotMentioned: true, includeUnmentionedSalary: true,
      experienceRange: [0, 15], minExperience: 0, maxExperience: 15,
      includeUnmentionedExp: true, locations: [], remoteEligible: false,
      skills: [], organisations: [], companies: [], sortBy: 'relevant', page: 1,
      limit: 20,
      matchResume: false, resumeSkills,
    });
    toast.info('Filters reset');
  }, [pathname, resumeSkills, updateUrl]);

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
          <JobDetailPanel key={selectedJobId} job={selectedJob?.id === selectedJobId ? selectedJob : null} isLoading={isDetailLoading || Boolean(selectedJobId && selectedJob?.id !== selectedJobId && !detailError)} error={detailError} onSelectJob={selectJob} />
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
