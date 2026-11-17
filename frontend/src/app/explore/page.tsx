'use client';

import React, { useEffect, useState, useCallback, useRef, Suspense } from 'react';
import { useRouter, useSearchParams, usePathname } from 'next/navigation';
import { usePreferences } from '@/context/PreferencesContext';
import {
  ExperienceLevel,
  JobFilters,
  JobPosting,
  JobType,
  PaginationDetails,
  WorkSetup,
} from '@/types/job';
import { fetchJobs, fetchJobById, fetchUserProfile } from '@/lib/api';
import { LoadingFeedSkeleton } from '@/components/dashboard/LoadingFeedSkeleton';
import { toast } from 'sonner';
import { SearchSubHeader } from '@/components/explore/SearchSubHeader';
import { PromoBanner } from '@/components/explore/PromoBanner';
import { JobListPanel } from '@/components/explore/JobListPanel';
import { JobDetailPanel } from '@/components/explore/JobDetailPanel';

const DEFAULT_PAGINATION: PaginationDetails = {
  page: 1,
  limit: 20,
  totalMatching: 0,
  totalPages: 1,
  hasNextPage: false,
  hasPrevPage: false,
};

function buildFiltersFromParams(searchParams: URLSearchParams, resumeSkills: string[]): JobFilters {
  const q = searchParams.get('search') || searchParams.get('q') || '';
  const page = parseInt(searchParams.get('page') || '1', 10) || 1;
  const limitParam = searchParams.get('limit');
  const limit = limitParam !== null ? (parseInt(limitParam, 10) || 20) : 20;
  const sort = (searchParams.get('sort_by') || searchParams.get('sort') || 'relevant') as JobFilters['sortBy'];
  const date = (searchParams.get('date_posted') || 'all') as JobFilters['datePosted'];

  const wsParam = searchParams.get('work_arrangement') || searchParams.get('work_setup');
  const ws = wsParam ? (wsParam.split(',').map(s => s.trim()).filter(Boolean) as WorkSetup[]) : [];

  const jtParam = searchParams.get('employment_type') || searchParams.get('job_type');
  const jt = jtParam ? (jtParam.split(',').map(s => s.trim()).filter(Boolean) as JobType[]) : [];

  const el = searchParams.has('experience_level')
    ? (searchParams.get('experience_level')?.split(',').map(s => s.trim()).filter(Boolean) as ExperienceLevel[])
    : [];

  const minExpParam = searchParams.get('min_exp');
  const maxExpParam = searchParams.get('max_exp');
  const minExp = minExpParam !== null ? (parseInt(minExpParam, 10) || 0) : 0;
  const maxExp = maxExpParam !== null ? (parseInt(maxExpParam, 10) || 15) : 15;
  const expRange: [number, number] = [minExp, maxExp];

  const isStudent = searchParams.get('is_student') === 'true';
  const gradYears = (searchParams.get('grad_years') || '').split(',').map(y => y.trim()).filter(Boolean);
  const degrees = (searchParams.get('degrees') || '').split(',').map(d => d.trim()).filter(Boolean);
  const studentOptional = searchParams.get('student_optional') === 'true';

  const minSalaryParam = searchParams.get('min_salary');
  const minSalary = minSalaryParam !== null ? (parseInt(minSalaryParam, 10) || 0) : 0;
  const maxSalaryParam = searchParams.get('max_salary');
  const maxSalary = maxSalaryParam !== null ? parseInt(maxSalaryParam, 10) : undefined;
  const currency = searchParams.get('currency') || 'USD';
  const includeNoSalary = searchParams.get('include_no_salary') !== 'false';

  const rawLocations = searchParams.get('locations') || searchParams.get('location') || '';
  const locations = rawLocations.split(',').map(l => l.trim()).filter(Boolean);
  const remoteEligible = searchParams.get('remote_eligible') === 'true';

  const skills = (searchParams.get('skills') || '').split(',').map(s => s.trim()).filter(Boolean);
  const orgsRaw = searchParams.get('organisations') || searchParams.get('company') || searchParams.get('companies') || '';
  const organisations = orgsRaw.split(',').map(c => c.trim()).filter(Boolean);
  const matchResume = searchParams.get('match_profile') === 'true' || searchParams.get('match_resume') === 'true';

  return {
    searchQuery: q, datePosted: date, workSetups: ws, jobTypes: jt,
    experienceLevels: el ?? [],
    minSalary: isNaN(minSalary) ? 0 : minSalary,
    maxSalary: maxSalary !== undefined && !isNaN(maxSalary) ? maxSalary : undefined,
    currency, selectedCurrency: currency,
    includeNoSalary, includePayNotMentioned: includeNoSalary, includeUnmentionedSalary: includeNoSalary,
    experienceRange: expRange, minExperience: minExp, maxExperience: maxExp,
    includeUnmentionedExp: searchParams.get('include_unmentioned_exp') !== 'false',
    isStudent, gradYears, graduationYears: gradYears, degrees,
    studentOptional, studentCriteriaOptional: studentOptional,
    strictStudentMatching: !studentOptional,
    locations, remoteEligible, skills, organisations, companies: organisations,
    sortBy: sort, page, limit, matchResume, resumeSkills,
  };
}

function ExploreContent() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { profile } = usePreferences();

  const [resumeSkills, setResumeSkills] = useState<string[]>([]);
  const [hasResume, setHasResume] = useState(false);
  const [filters, setFilters] = useState<JobFilters>(() => buildFiltersFromParams(searchParams, []));
  const [jobs, setJobs] = useState<JobPosting[]>([]);
  const [pagination, setPagination] = useState<PaginationDetails>(DEFAULT_PAGINATION);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [selectedJobId, setSelectedJobId] = useState<string | null>(() => searchParams.get('job') || null);
  const [selectedJob, setSelectedJob] = useState<JobPosting | null>(null);
  const [isDetailLoading, setIsDetailLoading] = useState(false);
  const mockToastShown = useRef(false);

  // Load companies and resume skills once
  useEffect(() => {
    let alive = true;
    fetchUserProfile('admin').then(u => {
      if (!alive) return;
      const skills = u.resumeSkills || [];
      const hasUploadedResume = !!(u.resumeFileName || skills.length > 0);
      if (skills.length) {
        setResumeSkills(skills);
        setFilters(prev => ({ ...prev, resumeSkills: skills }));
      }
      setHasResume(hasUploadedResume);
      if (hasUploadedResume) {
        localStorage.setItem('hireme_has_resume', '1');
      }
    });
    return () => { alive = false; };
  }, []);

  // Sync filters → URL
  useEffect(() => {
    const params = new URLSearchParams();
    if (filters.searchQuery?.trim()) params.set('search', filters.searchQuery.trim());
    if (filters.page > 1) params.set('page', String(filters.page));
    if (filters.limit && filters.limit !== 20) params.set('limit', String(filters.limit));
    if (filters.sortBy && filters.sortBy !== 'relevant') params.set('sort_by', filters.sortBy);
    if (filters.datePosted && filters.datePosted !== 'all') params.set('date_posted', filters.datePosted);
    if (filters.workSetups?.length) params.set('work_setup', filters.workSetups.join(','));
    if (filters.jobTypes?.length) params.set('job_type', filters.jobTypes.join(','));
    if (filters.experienceLevels?.length) params.set('experience_level', filters.experienceLevels.join(','));
    const minExp = filters.minExperience ?? filters.experienceRange?.[0];
    const maxExp = filters.maxExperience ?? filters.experienceRange?.[1];
    if (minExp !== undefined && minExp > 0) params.set('min_exp', String(minExp));
    if (maxExp !== undefined && maxExp < 15) params.set('max_exp', String(maxExp));
    if (filters.includeUnmentionedExp === false) params.set('include_unmentioned_exp', 'false');
    if (filters.minSalary && filters.minSalary > 0) params.set('min_salary', String(filters.minSalary));
    if (filters.maxSalary && filters.maxSalary > 0) params.set('max_salary', String(filters.maxSalary));
    const curr = filters.selectedCurrency || filters.currency;
    if (curr && curr !== 'USD') params.set('currency', curr);
    if (filters.includeNoSalary) params.set('include_no_salary', 'true');
    if (filters.isStudent) params.set('is_student', 'true');
    const gradYears = filters.graduationYears || filters.gradYears;
    if (gradYears?.length) params.set('grad_years', gradYears.join(','));
    if (filters.degrees?.length) params.set('degrees', (filters.degrees as string[]).join(','));
    if (filters.studentOptional) params.set('student_optional', 'true');
    if (filters.locations?.length) params.set('locations', filters.locations.join(','));
    if (filters.remoteEligible) params.set('remote_eligible', 'true');
    if (filters.skills?.length) params.set('skills', filters.skills.join(','));
    const orgs = filters.organisations?.length ? filters.organisations : (filters.companies || []);
    if (orgs.length) { params.set('organisations', orgs.join(',')); params.set('company', orgs.join(',')); }
    if (filters.matchResume) params.set('match_profile', 'true');
    if (selectedJobId) params.set('job', selectedJobId);

    const newQ = params.toString();
    if (newQ !== searchParams.toString()) {
      router.replace(newQ ? `${pathname}?${newQ}` : pathname, { scroll: false });
    }
  }, [filters, selectedJobId, pathname, router, searchParams]);

  // Fetch jobs when filters change
  useEffect(() => {
    let cancelled = false;
    setIsLoading(true);
    fetchJobs(filters, profile.preferences, filters.limit || 20)
      .then(res => {
        if (!cancelled) {
          setJobs(res.data);
          setPagination(res.pagination);
          if (res.isMockData && !mockToastShown.current) {
            mockToastShown.current = true;
            toast.warning('Backend offline — showing sample data. Start the backend server to see real scraped jobs.');
          }
          if (!selectedJobId && res.data.length > 0) {
            setSelectedJobId(res.data[0].id);
          }
        }
      })
      .catch(err => console.error('Explore fetch error:', err))
      .finally(() => { if (!cancelled) setIsLoading(false); });
    return () => { cancelled = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filters, profile.preferences]);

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
    if (!selectedJobId) { setSelectedJob(null); return; }
    let cancelled = false;
    setIsDetailLoading(true);
    fetchJobById(selectedJobId, profile.preferences)
      .then(job => { if (!cancelled) setSelectedJob(job); })
      .catch(() => { if (!cancelled) setSelectedJob(null); })
      .finally(() => { if (!cancelled) setIsDetailLoading(false); });
    return () => { cancelled = true; };
  }, [selectedJobId, profile.preferences]);

  const handleFilterChange = useCallback((partial: Partial<JobFilters>) => {
    const resetPage = partial.page === undefined;
    setFilters(prev => ({ ...prev, ...partial, page: resetPage ? 1 : (partial.page ?? prev.page) }));
  }, []);

  const handleRefresh = useCallback(async () => {
    setIsRefreshing(true);
    try {
      const res = await fetchJobs(filters, profile.preferences, filters.limit || 20, true);
      setJobs(res.data);
      setPagination(res.pagination);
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
    setFilters({
      searchQuery: '', datePosted: 'all', workSetups: [], jobTypes: [],
      experienceLevels: [], minSalary: 0, maxSalary: undefined,
      currency: 'USD', selectedCurrency: 'USD',
      includeNoSalary: false, includePayNotMentioned: false, includeUnmentionedSalary: false,
      experienceRange: [0, 15], minExperience: 0, maxExperience: 15,
      includeUnmentionedExp: true, isStudent: false, gradYears: [], graduationYears: [],
      degrees: [], studentOptional: false, studentCriteriaOptional: false,
      strictStudentMatching: true, locations: [], remoteEligible: false,
      skills: [], organisations: [], companies: [], sortBy: 'relevant', page: 1,
      limit: 20,
      matchResume: false, resumeSkills,
    });
    toast.info('Filters reset');
  }, [resumeSkills]);

  return (
    <div className="flex flex-col flex-1 min-h-0 explore-viewport overflow-hidden">
      <SearchSubHeader
        filters={filters}
        onFilterChange={handleFilterChange}
        onReset={handleReset}
      />

      <PromoBanner hasResume={hasResume} />

      {/* Two-column master-detail */}
      <div className="hidden md:grid md:grid-cols-[380px_1fr] lg:grid-cols-[420px_1fr] flex-1 min-h-0 h-full overflow-hidden border-t border-border">
        {/* Left: Job list */}
        <div className="flex flex-col w-full border-r border-border h-full min-h-0 overflow-hidden">
          <JobListPanel
            jobs={jobs}
            isLoading={isLoading}
            pagination={pagination}
            selectedJobId={selectedJobId}
            filters={filters}
            onSelectJob={(id) => setSelectedJobId(id)}
            onFilterChange={handleFilterChange}
            onRefresh={handleRefresh}
            isRefreshing={isRefreshing}
          />
        </div>

        {/* Right: Job detail */}
        <div className="flex flex-col min-w-0 h-full min-h-0 overflow-hidden">
          <JobDetailPanel job={selectedJob} isLoading={isDetailLoading} hasResume={hasResume} onSelectJob={setSelectedJobId} />
        </div>
      </div>

      {/* Mobile: show job list only */}
      <div className="md:hidden flex flex-col flex-1 min-h-0 h-full overflow-hidden border-t border-border">
        <JobListPanel
          jobs={jobs}
          isLoading={isLoading}
          pagination={pagination}
          selectedJobId={selectedJobId}
          filters={filters}
          onSelectJob={(id) => setSelectedJobId(id)}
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
