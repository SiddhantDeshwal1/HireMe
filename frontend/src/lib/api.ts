/**
 * HireMe Frontend API Client
 * ==========================
 * Connects directly to FastAPI backend (http://localhost:8000).
 * Searches from the SQLite database with client-side LRU caching.
 */

import { RAW_MOCK_JOBS } from '@/data/mockJobs';
import { authHeaders, getAccessToken } from '@/lib/auth';
import { resolveBackendUrl } from '@/lib/backendUrl';
import { calculateMatchScore } from '@/lib/matchScore';
import {
  AdminScraperStatus,
  ChatCandidateContextPayload,
  ChatJobContextPayload,
  ChatRequestPayload,
  ChatStatusResponse,
  CompanyOption,
  JobApplication,
  JobFilters,
  JobPosting,
  PaginatedResponse,
  PaginationDetails,
  ResumeAnalysisResult,
  UserPreferences,
  UserProfile,
  UserProfileDashboard,
} from '@/types/job';

function getApiBase(): string {
  return `${resolveBackendUrl()}/api/v1`;
}

// Client-side query cache (stale-while-revalidate pattern)
const clientCache = new Map<string, { data: PaginatedResponse<JobPosting>; timestamp: number }>();
const singleJobCache = new Map<string, { data: JobPosting; timestamp: number }>();
const CACHE_TTL_MS = 300_000; // 5 minutes

export interface ExploreSessionSnapshot {
  queryKey: string;
  returnHref: string;
  jobs: JobPosting[];
  pagination: PaginationDetails;
  isSampleData: boolean;
  selectedJob: JobPosting | null;
  resumeSkills: string[];
  hasResume: boolean;
  resumeLoadedForUser: string | null;
}

const DEFAULT_EXPLORE_PAGINATION: PaginationDetails = {
  page: 1,
  limit: 20,
  totalMatching: 0,
  totalPages: 1,
  hasNextPage: false,
  hasPrevPage: false,
};

let exploreSessionCache: ExploreSessionSnapshot | null = null;
let hasLoadedLiveFeed = false;

export function getExploreSessionSnapshot(): ExploreSessionSnapshot | null {
  return exploreSessionCache;
}

export function setExploreSessionSnapshot(
  patch: Partial<ExploreSessionSnapshot> | null
): ExploreSessionSnapshot | null {
  if (patch === null) {
    exploreSessionCache = null;
    return null;
  }
  const base: ExploreSessionSnapshot = exploreSessionCache ?? {
    queryKey: '',
    returnHref: '/explore',
    jobs: [],
    pagination: DEFAULT_EXPLORE_PAGINATION,
    isSampleData: false,
    selectedJob: null,
    resumeSkills: [],
    hasResume: false,
    resumeLoadedForUser: null,
  };
  exploreSessionCache = {
    ...base,
    ...patch,
  };
  if (exploreSessionCache.jobs.length > 0 && !exploreSessionCache.isSampleData) {
    hasLoadedLiveFeed = true;
  }
  return exploreSessionCache;
}

const FX_RATES_TO_USD: Record<string, number> = {
  USD: 1,
  INR: 85,
  EUR: 0.92,
  GBP: 0.78,
  CAD: 1.35,
  AUD: 1.52,
  SGD: 1.34,
};

function convertCurrency(amount: number, fromCurrency: string, toCurrency: string): number {
  const fromRate = FX_RATES_TO_USD[fromCurrency.toUpperCase()] || 1;
  const toRate = FX_RATES_TO_USD[toCurrency.toUpperCase()] || 1;
  const amountInUsd = amount / fromRate;
  return amountInUsd * toRate;
}

function buildJobsQuery(filters: JobFilters, limit: number = 10, preferences?: UserPreferences): string {
  const params = new URLSearchParams();

  // Keyword query
  if (filters.searchQuery.trim()) {
    params.set('q', filters.searchQuery.trim());
  }

  // Companies & Organisations
  const orgs = (filters.organisations && filters.organisations.length > 0)
    ? filters.organisations
    : (filters.companies && filters.companies.length > 0)
      ? filters.companies
      : [];
  if (orgs.length > 0) {
    params.set('organisations', orgs.join(','));
    params.set('companies', orgs.join(','));
  }

  // Resume matching
  if (filters.matchResume) {
    params.set('match_resume', 'true');
  }
  if (filters.resumeSkills && filters.resumeSkills.length > 0) {
    params.set('resume_skills', filters.resumeSkills.join(','));
  } else if (preferences?.primaryTechStack && preferences.primaryTechStack.length > 0) {
    params.set('resume_skills', preferences.primaryTechStack.join(','));
  }

  // Candidate preferences for matching engine
  if (preferences) {
    if (preferences.targetRoles && preferences.targetRoles.length > 0) {
      params.set('target_roles', preferences.targetRoles.join(','));
    }
    if (preferences.experienceLevels && preferences.experienceLevels.length > 0) {
      params.set('candidate_seniority', preferences.experienceLevels.join(','));
    }
    if (preferences.workSetups && preferences.workSetups.length > 0) {
      params.set('candidate_work_setup', preferences.workSetups.join(','));
    }
    if (preferences.minSalary && preferences.minSalary > 0) {
      params.set('candidate_salary_min', String(preferences.minSalary));
    }
  }

  // Date posted
  if (filters.datePosted && filters.datePosted !== 'all') {
    params.set('date_posted', filters.datePosted);
  }

  // Work arrangements / Work setups
  const workArrangements = (filters.workArrangements && filters.workArrangements.length > 0)
    ? filters.workArrangements
    : (filters.workSetups && filters.workSetups.length > 0)
      ? filters.workSetups
      : [];
  if (workArrangements.length > 0) {
    params.set('work_arrangement', workArrangements.join(','));
    params.set('work_setup', workArrangements.join(','));
  }

  // Employment types / Job types
  const empTypes = (filters.employmentTypes && filters.employmentTypes.length > 0)
    ? filters.employmentTypes
    : (filters.jobTypes && filters.jobTypes.length > 0)
      ? filters.jobTypes
      : [];
  if (empTypes.length > 0) {
    params.set('employment_type', empTypes.join(','));
    params.set('job_type', empTypes.join(','));
  }

  // Experience levels
  if (filters.experienceLevels && filters.experienceLevels.length > 0) {
    params.set('experience_level', filters.experienceLevels.join(','));
  }

  // Experience range & unmentioned flag
  const minExp = filters.minExperience ?? filters.experienceRange?.[0];
  if (minExp !== undefined && minExp !== null) {
    params.set('min_exp', String(minExp));
  }
  const maxExp = filters.maxExperience ?? filters.experienceRange?.[1];
  if (maxExp !== undefined && maxExp !== null) {
    params.set('max_exp', String(maxExp));
  }
  params.set('include_unmentioned_exp', String(filters.includeUnmentionedExp ?? true));

  // Salary range & currency
  if (filters.minSalary > 0) {
    params.set('min_salary', String(filters.minSalary));
  }
  if (filters.maxSalary && filters.maxSalary > 0) {
    params.set('max_salary', String(filters.maxSalary));
  }
  const currency = filters.selectedCurrency || filters.currency;
  if (currency) {
    params.set('currency', currency);
  }
  const includeNoSalary =
    filters.includeNoSalary ??
    filters.includePayNotMentioned ??
    filters.includeUnmentionedSalary;
  if (includeNoSalary !== undefined) {
    params.set('include_no_salary', String(includeNoSalary));
    params.set('include_unmentioned_salary', String(includeNoSalary));
  }

  // Student mode
  if (filters.isStudent !== undefined) {
    params.set('is_student', String(filters.isStudent));
  }
  const gradYears = filters.graduationYears || filters.gradYears;
  if (gradYears && gradYears.length > 0) {
    params.set('graduation_years', gradYears.join(','));
  }
  if (filters.degrees && filters.degrees.length > 0) {
    params.set('degrees', filters.degrees.join(','));
  }
  if (filters.strictStudentMatching !== undefined) {
    params.set('strict_student_matching', String(filters.strictStudentMatching));
  } else if (filters.studentOptional !== undefined || filters.studentCriteriaOptional !== undefined) {
    const isOptional = Boolean(filters.studentOptional ?? filters.studentCriteriaOptional);
    params.set('strict_student_matching', String(!isOptional));
  }

  // Locations & Remote
  if (filters.locations && filters.locations.length > 0) {
    params.set('locations', filters.locations.join('|'));
  }
  if (filters.remoteEligible !== undefined) {
    params.set('remote_eligible', String(filters.remoteEligible));
  }

  // Skills
  if (filters.skills && filters.skills.length > 0) {
    params.set('skills', filters.skills.join(','));
  }

  // Sort & Pagination
  params.set('sort_by', filters.sortBy || 'relevant');
  params.set('page', String(filters.page || 1));
  params.set('limit', String(filters.limit || limit));

  return `${getApiBase()}/jobs?${params.toString()}`;
}

function scoreJobs(jobs: JobPosting[], preferences: UserPreferences): JobPosting[] {
  return jobs.map((job) => {
    const { score, reasons } = calculateMatchScore(job, preferences);
    return { ...job, matchScore: score, matchReasons: reasons };
  });
}

export interface FetchJobsOptions {
  allowMockFallback?: boolean;
}

const JOBS_FETCH_TIMEOUT_MS = 15_000;
const JOBS_RETRY_DELAY_MS = 300;
const TRANSIENT_STATUS_CODES = new Set([502, 503, 504]);

function createAbortError(): Error {
  if (typeof DOMException !== 'undefined') {
    return new DOMException('The operation was aborted.', 'AbortError');
  }
  const err = new Error('The operation was aborted.');
  err.name = 'AbortError';
  return err;
}

function isCallerAbortError(err: unknown, callerSignal?: AbortSignal): boolean {
  if (callerSignal?.aborted) return true;
  if (!err || typeof err !== 'object') return false;
  return (err as { name?: string }).name === 'AbortError';
}

function createTimeoutOrCombinedSignal(
  callerSignal?: AbortSignal,
  timeoutMs: number = JOBS_FETCH_TIMEOUT_MS
): { signal: AbortSignal; cleanup: () => void } {
  if (!callerSignal) {
    return {
      signal: AbortSignal.timeout(timeoutMs),
      cleanup: () => {},
    };
  }
  if (typeof AbortSignal !== 'undefined' && typeof AbortSignal.any === 'function') {
    return {
      signal: AbortSignal.any([callerSignal, AbortSignal.timeout(timeoutMs)]),
      cleanup: () => {},
    };
  }
  const controller = new AbortController();
  const timer = setTimeout(() => {
    const timeoutErr =
      typeof DOMException !== 'undefined'
        ? new DOMException('Request timed out.', 'TimeoutError')
        : Object.assign(new Error('Request timed out.'), { name: 'TimeoutError' });
    controller.abort(timeoutErr);
  }, timeoutMs);
  const onAbort = () => {
    clearTimeout(timer);
    controller.abort(callerSignal.reason ?? createAbortError());
  };
  if (callerSignal.aborted) {
    onAbort();
  } else {
    callerSignal.addEventListener('abort', onAbort, { once: true });
  }
  return {
    signal: controller.signal,
    cleanup: () => {
      clearTimeout(timer);
      callerSignal.removeEventListener('abort', onAbort);
    },
  };
}

function waitBeforeRetry(ms: number, callerSignal?: AbortSignal): Promise<void> {
  if (callerSignal?.aborted) {
    return Promise.reject(createAbortError());
  }
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      clearTimeout(timer);
      reject(createAbortError());
    };
    const timer = setTimeout(() => {
      callerSignal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    callerSignal?.addEventListener('abort', onAbort, { once: true });
  });
}

export function peekCachedJobs(
  filters: JobFilters,
  preferences: UserPreferences,
  limit: number = 10
): PaginatedResponse<JobPosting> | null {
  const actualLimit = filters.limit || limit;
  const url = buildJobsQuery(filters, actualLimit, preferences);
  const cached = clientCache.get(url);
  if (cached && Date.now() - cached.timestamp < CACHE_TTL_MS) {
    return {
      ...cached.data,
      fromCache: true,
    };
  }
  return null;
}

export function peekCachedJobById(jobId: string): JobPosting | null {
  if (!jobId) return null;
  const now = Date.now();
  const cached = singleJobCache.get(jobId);
  if (cached && now - cached.timestamp < CACHE_TTL_MS) {
    return cached.data;
  }
  if (exploreSessionCache?.selectedJob?.id === jobId) {
    return exploreSessionCache.selectedJob;
  }
  return exploreSessionCache?.jobs.find((job) => job.id === jobId) ?? null;
}

export async function fetchJobs(
  filters: JobFilters,
  preferences: UserPreferences,
  limit: number = 10,
  forceFresh: boolean = false,
  signal?: AbortSignal,
  options?: FetchJobsOptions
): Promise<PaginatedResponse<JobPosting>> {
  if (signal?.aborted) {
    throw createAbortError();
  }

  const actualLimit = filters.limit || limit;
  const url = buildJobsQuery(filters, actualLimit, preferences);
  const now = Date.now();

  // Check client cache (bypassed if forceFresh is true)
  if (!forceFresh) {
    const cached = clientCache.get(url);
    if (cached && now - cached.timestamp < CACHE_TTL_MS) {
      return {
        ...cached.data,
        fromCache: true,
      };
    }
  }

  let lastError: unknown = null;

  for (let attempt = 0; attempt < 2; attempt++) {
    if (signal?.aborted) {
      throw createAbortError();
    }

    const { signal: reqSignal, cleanup } = createTimeoutOrCombinedSignal(signal, JOBS_FETCH_TIMEOUT_MS);
    try {
      const res = await fetch(url, { signal: reqSignal, headers: authHeaders() });
      if (signal?.aborted) {
        throw createAbortError();
      }
      if (res.ok) {
        const body = (await res.json()) as PaginatedResponse<JobPosting>;
        if (signal?.aborted) {
          throw createAbortError();
        }
        const result: PaginatedResponse<JobPosting> = {
          data: body.data,
          pagination: body.pagination,
          fromCache: body.fromCache,
        };
        clientCache.set(url, { data: result, timestamp: Date.now() });
        if (!result.isMockData) {
          hasLoadedLiveFeed = true;
        }
        return result;
      }

      lastError = new Error(`Jobs request failed (${res.status}).`);
      if (attempt === 0 && TRANSIENT_STATUS_CODES.has(res.status)) {
        await waitBeforeRetry(JOBS_RETRY_DELAY_MS, signal);
        continue;
      }
      break;
    } catch (e: unknown) {
      if (isCallerAbortError(e, signal)) {
        throw e instanceof Error ? e : createAbortError();
      }
      lastError = e;
      if (attempt === 0) {
        await waitBeforeRetry(JOBS_RETRY_DELAY_MS, signal);
        continue;
      }
      console.warn('Backend fetch error:', e);
    } finally {
      cleanup();
    }
  }

  if (signal?.aborted) {
    throw createAbortError();
  }

  const hasLiveSessionData =
    hasLoadedLiveFeed ||
    clientCache.size > 0 ||
    Boolean(exploreSessionCache && !exploreSessionCache.isSampleData && exploreSessionCache.jobs.length > 0);
  const allowMockFallback = options?.allowMockFallback ?? !hasLiveSessionData;

  if (!allowMockFallback) {
    throw lastError instanceof Error
      ? lastError
      : new Error('Unable to load live job listings. Please try again.');
  }

  // Fallback to local mock data only when backend is unreachable and no live feed is loaded yet
  return fetchJobsMock(filters, preferences, actualLimit);
}

export async function fetchJobById(
  jobId: string,
  preferences: UserPreferences,
  signal?: AbortSignal
): Promise<JobPosting | null> {
  if (signal?.aborted) {
    throw createAbortError();
  }
  const now = Date.now();
  const cached = singleJobCache.get(jobId);
  if (cached && now - cached.timestamp < CACHE_TTL_MS) {
    return cached.data;
  }

  const { signal: reqSignal, cleanup } = createTimeoutOrCombinedSignal(signal, 10_000);
  try {
    const res = await fetch(`${getApiBase()}/jobs/${encodeURIComponent(jobId)}`, {
      signal: reqSignal,
      headers: authHeaders(),
    });
    if (signal?.aborted) {
      throw createAbortError();
    }
    if (res.ok) {
      const job = (await res.json()) as JobPosting;
      singleJobCache.set(jobId, { data: job, timestamp: Date.now() });
      return job;
    }
    if (res.status === 404) return null;
    throw new Error(`Job request failed (${res.status}).`);
  } catch (e: unknown) {
    if (isCallerAbortError(e, signal)) {
      throw e instanceof Error ? e : createAbortError();
    }
    const found = (RAW_MOCK_JOBS as JobPosting[]).find((job) => job.id === jobId);
    if (found) {
      const { score, reasons } = calculateMatchScore(found, preferences);
      return { ...found, isSampleData: true, matchScore: score, matchReasons: reasons };
    }
    throw new Error('Job details could not be loaded. Check your connection and try again.');
  } finally {
    cleanup();
  }
}

export async function reportDeadLink(
  jobId: string,
  reason: string,
  notes?: string
): Promise<{ success: boolean; message: string }> {
  const result = await requestApi<{ success: boolean; message: string }>(
    `/jobs/${encodeURIComponent(jobId)}/report-dead`,
    { method: 'POST', body: JSON.stringify({ reason, notes }) },
  );
  if (!result.success) throw new Error(result.message || 'Could not send your report. Please try again.');
  clientCache.clear();
  singleJobCache.delete(jobId);
  return result;
}

// Local mock fallback for offline operation
async function fetchJobsMock(
  filters: JobFilters,
  preferences: UserPreferences,
  limit: number = 10
): Promise<PaginatedResponse<JobPosting>> {
  const all = RAW_MOCK_JOBS as JobPosting[];
  const scored = scoreJobs(all, preferences).map(job => ({ ...job, isSampleData: true }));

  const filtered = scored.filter((job) => {
    // 1. Keyword search
    if (filters.searchQuery.trim()) {
      const q = filters.searchQuery.toLowerCase();
      const inTitle = job.title.toLowerCase().includes(q);
      const inComp = job.company.name.toLowerCase().includes(q);
      const inSkills = job.skills.some((s) => s.toLowerCase().includes(q));
      const inDesc = job.descriptionMarkdown?.toLowerCase().includes(q) ?? false;
      if (!inTitle && !inComp && !inSkills && !inDesc) return false;
    }

    // 2. Date posted
    if (filters.datePosted && filters.datePosted !== 'all') {
      const postedTime = new Date(job.postedAt).getTime();
      const now = Date.now();
      const diffMs = now - postedTime;
      const hours = diffMs / (1000 * 60 * 60);
      if (filters.datePosted === '24h' && hours > 24) return false;
      if (filters.datePosted === '7d' && hours > 24 * 7) return false;
      if (filters.datePosted === '30d' && hours > 24 * 30) return false;
    }

    // 3. Work setups / Work arrangements
    const activeArrangements = (filters.workArrangements?.length ? filters.workArrangements : filters.workSetups) || [];
    if (activeArrangements.length > 0) {
      const matchesArrangement = activeArrangements.some((a) => {
        const normA = a.toLowerCase();
        const normJob = job.workSetup.toLowerCase();
        if (normA === normJob) return true;
        if (normA === 'onsite' && normJob === 'on-site') return true;
        if (normA === 'on-site' && normJob === 'onsite') return true;
        return false;
      });
      if (!matchesArrangement) return false;
    }

    // 4. Job types / Employment types
    const activeTypes = (filters.employmentTypes?.length ? filters.employmentTypes : filters.jobTypes) || [];
    if (activeTypes.length > 0) {
      const matchesType = activeTypes.some((t) => {
        const normT = t.toLowerCase();
        const normJob = job.jobType.toLowerCase();
        if (normT === normJob) return true;
        if (normT === 'intern' && normJob === 'internship') return true;
        if (normT === 'internship' && normJob === 'intern') return true;
        if (normT === 'temporary' && normJob === 'contract') return true;
        return false;
      });
      if (!matchesType) return false;
    }

    // 5. Experience levels
    if (filters.experienceLevels && filters.experienceLevels.length > 0) {
      if (!filters.experienceLevels.includes(job.experienceLevel)) return false;
    }

    // 6. Experience ranges (minExperience, maxExperience, experienceRange, includeUnmentionedExp)
    const filterMinExp = filters.minExperience ?? filters.experienceRange?.[0];
    const filterMaxExp = filters.maxExperience ?? filters.experienceRange?.[1];

    if (filterMinExp !== undefined || filterMaxExp !== undefined) {
      // Determine job experience range
      let jobMin = job.minExperience ?? job.minExp ?? job.min_experience;
      let jobMax = job.maxExperience ?? job.maxExp ?? job.max_experience;

      if (jobMin === undefined || jobMin === null) {
        // Fall back to level mapping
        const expLevelMap: Record<string, [number, number]> = {
          entry: [0, 2],
          mid: [2, 5],
          senior: [5, 8],
          lead: [8, 15],
          executive: [10, 30],
        };
        const range = expLevelMap[job.experienceLevel];
        if (range) {
          jobMin = range[0];
          jobMax = range[1];
        }
      }

      if (jobMin === undefined || jobMin === null) {
        if (!filters.includeUnmentionedExp) return false;
      } else {
        const resolvedMax = jobMax ?? jobMin;
        if (filterMinExp !== undefined && filterMinExp > 0 && resolvedMax < filterMinExp) {
          return false;
        }
        if (filterMaxExp !== undefined && filterMaxExp < 15 && jobMin > filterMaxExp) {
          return false;
        }
      }
    }

    // 7. Student mode
    if (filters.isStudent) {
      const isIntern = job.jobType === 'internship' || (job.employmentType as string)?.toLowerCase() === 'intern';
      const isEntry = job.experienceLevel === 'entry';
      const hasStudentKeywords =
        /intern|graduate|university|student|apprentice|campus|fresh/i.test(job.title) ||
        Boolean(job.studentEligible || job.isStudentEligible || job.studentFriendly);

      const isStudentMatch = isIntern || isEntry || hasStudentKeywords;
      const isStrict = filters.strictStudentMatching ?? !(filters.studentOptional ?? filters.studentCriteriaOptional);

      if (isStrict && !isStudentMatch) {
        return false;
      }

      // Check grad years if provided
      const gradYears = (filters.graduationYears || filters.gradYears) as (string | number)[] | undefined;
      if (gradYears && gradYears.length > 0 && isStrict) {
        const yearsStr = gradYears.map((y) => String(y));
        const jobYears = (job.targetGraduationYears || job.graduationYears || []) as (string | number)[];
        const jobYearsStr = jobYears.map((y) => String(y));
        const mentionsYear = yearsStr.some((yr) =>
          jobYearsStr.includes(yr) || job.descriptionMarkdown.includes(yr)
        );
        if (jobYearsStr.length > 0 && !mentionsYear) {
          return false;
        }
      }

      // Check degrees if provided
      if (filters.degrees && filters.degrees.length > 0 && isStrict) {
        const reqDegrees = filters.degrees.map((d) => String(d).toLowerCase());
        const jobDegrees = (job.acceptedDegrees || job.degreeRequirements || []).map((d) => String(d).toLowerCase());
        const hasDegreeMatch = reqDegrees.some((rd) =>
          jobDegrees.some((jd) => jd.includes(rd) || rd.includes(jd)) ||
          job.descriptionMarkdown.toLowerCase().includes(rd)
        );
        if (jobDegrees.length > 0 && !hasDegreeMatch) {
          return false;
        }
      }
    }

    // 8. Locations & Remote Eligible
    if (filters.locations && filters.locations.length > 0) {
      const city = job.location.city?.toLowerCase() || '';
      const state = job.location.state?.toLowerCase() || '';
      const country = job.location.country?.toLowerCase() || '';
      const isRemote = job.location.isRemoteEligible || job.workSetup === 'remote';

      const matchesLocation = filters.locations.some((loc) => {
        const l = loc.toLowerCase().trim();
        if (l === 'remote' || l === 'worldwide' || l === 'global') {
          return isRemote || country.includes('global') || city.includes('worldwide');
        }
        if (l === 'india' || l === 'ind' || l === 'in') {
          return country === 'in' || country === 'ind' || country.includes('india') || state === 'ka' || state === 'mh' || state === 'tn' || state === 'ts';
        }
        if (l.includes(',')) {
          const p = l.split(',')[0].trim();
          if (city.includes(p)) return true;
        }
        return city.includes(l) || state.includes(l) || country.includes(l) || (isRemote && l === 'remote');
      });
      if (!matchesLocation) return false;
    }

    if (filters.remoteEligible) {
      if (!job.location.isRemoteEligible && job.workSetup !== 'remote') {
        return false;
      }
    }

    // 9. Skills
    if (filters.skills && filters.skills.length > 0) {
      const matchesSkill = filters.skills.some((reqSkill) => {
        const lowerReq = reqSkill.toLowerCase();
        return job.skills.some((s) => s.toLowerCase() === lowerReq || s.toLowerCase().includes(lowerReq));
      });
      if (!matchesSkill) return false;
    }

    // 10. Organisations / Companies
    const orgs = (filters.organisations && filters.organisations.length > 0)
      ? filters.organisations
      : (filters.companies && filters.companies.length > 0)
        ? filters.companies
        : [];
    if (orgs.length > 0) {
      const matchesOrg = orgs.some((org) => {
        const lower = org.toLowerCase();
        return (
          job.company.name.toLowerCase() === lower ||
          job.company.domain?.toLowerCase() === lower ||
          job.company.id.toLowerCase() === lower
        );
      });
      if (!matchesOrg) return false;
    }

    // 11. Multi-currency Salaries
    const targetCurrency = ((filters.selectedCurrency || filters.currency || preferences.currency) || 'USD').toUpperCase();
    const noSalaryAllowed = filters.includeNoSalary ?? filters.includePayNotMentioned ?? filters.includeUnmentionedSalary ?? false;

    if (job.salary.min === null && job.salary.max === null) {
      if (!noSalaryAllowed && (filters.minSalary > 0 || (filters.maxSalary && filters.maxSalary > 0))) {
        return false;
      }
    } else {
      const minVal = job.salary.min;
      const maxVal = job.salary.max ?? job.salary.min;
      if (minVal !== null) {
        const interval = job.salary.interval || 'yearly';
        const mult = interval === 'hourly' ? 2000 : interval === 'monthly' ? 12 : 1;
        const jobAnnualMin = minVal * mult;
        const jobAnnualMax = (maxVal ?? minVal) * mult;

        const jobCurrency = (job.salary.currency || 'USD').toUpperCase();
        const jobMinInTarget = convertCurrency(jobAnnualMin, jobCurrency, targetCurrency);
        const jobMaxInTarget = convertCurrency(jobAnnualMax, jobCurrency, targetCurrency);

        if (filters.minSalary > 0 && jobMaxInTarget < filters.minSalary) {
          return false;
        }
        if (filters.maxSalary && filters.maxSalary > 0 && jobMinInTarget > filters.maxSalary) {
          return false;
        }
      }
    }

    return true;
  });

  const actualLimit = filters.limit || limit;
  const page = filters.page || 1;
  const offset = (page - 1) * actualLimit;
  const paged = filtered.slice(offset, offset + actualLimit);
  const totalPages = Math.max(1, Math.ceil(filtered.length / actualLimit));

  return {
    data: paged,
    pagination: {
      page,
      limit: actualLimit,
      totalMatching: filtered.length,
      totalPages,
      hasNextPage: page < totalPages,
      hasPrevPage: page > 1,
      hasMore: page < totalPages,
      duplicatesMergedCount: 0,
    },
    fromCache: false,
    isMockData: true,
  };
}

export async function fetchSimilarJobs(
  jobId: string,
  limit: number = 5,
  signal?: AbortSignal
): Promise<JobPosting[]> {
  try {
    const res = await fetch(`${getApiBase()}/jobs/${encodeURIComponent(jobId)}/similar?limit=${limit}`, {
      signal: signal ?? AbortSignal.timeout(5000),
    });
    if (res.ok) {
      const data = await res.json();
      return (data.jobs || []) as JobPosting[];
    }
  } catch (e: unknown) {
    if (signal?.aborted || (e as { name?: string })?.name === 'AbortError') {
      throw e;
    }
    console.warn('Similar jobs fetch failed:', e);
  }
  return [];
}

export async function fetchCompanies(): Promise<CompanyOption[]> {
  try {
    const res = await fetch(`${getApiBase()}/companies`, { signal: AbortSignal.timeout(4000) });
    if (res.ok) {
      return (await res.json()) as CompanyOption[];
    }
  } catch (e) {
    console.warn('Failed to fetch companies from backend:', e);
  }
  return [];
}

// Account data and mutations must never fall back to invented successful responses.
async function requestApi<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${getApiBase()}${path}`, {
      ...options,
      headers: {
        ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
        ...authHeaders(),
        ...options.headers,
      },
      signal: options.signal ?? AbortSignal.timeout(12000),
    });
  } catch {
    throw new Error('Could not reach the service. Check your connection and try again.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'The request failed. Please try again.');
  }
  return response.json() as Promise<T>;
}

function requireUsername(username: string): string {
  if (!username?.trim()) throw new Error('Sign in to access your account.');
  return encodeURIComponent(username.trim());
}

export async function fetchUserProfile(username: string): Promise<UserProfileDashboard> {
  return requestApi<UserProfileDashboard>(`/user/profile?username=${requireUsername(username)}`);
}

export async function updateUserProfile(
  data: Partial<UserProfileDashboard>,
  username: string,
): Promise<UserProfileDashboard> {
  const result = await requestApi<UserProfileDashboard>(`/user/profile?username=${requireUsername(username)}`, {
    method: 'PUT', body: JSON.stringify(data),
  });
  clientCache.clear();
  return result;
}

export async function completeOnboardingApi(
  preferences: UserPreferences,
): Promise<{ success?: boolean; onboardingCompleted?: boolean; preferences?: UserPreferences }> {
  const token = getAccessToken();
  let response: Response;
  try {
    response = await fetch(`${getApiBase()}/user/onboarding/complete`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ ...preferences, preferences }),
      signal: AbortSignal.timeout(12000),
    });
  } catch {
    throw new Error('Could not reach the service. Check your connection and try again.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not save onboarding preferences.');
  }
  clientCache.clear();
  return response.json();
}

export async function parseResumeText(
  resumeText: string,
  fileName: string = 'resume.txt',
  username: string,
): Promise<ResumeAnalysisResult> {
  requireUsername(username);
  const result = await requestApi<ResumeAnalysisResult>('/resume/parse', {
    method: 'POST', body: JSON.stringify({ resumeText, fileName, username }),
  });
  if (!result.success) throw new Error('Could not read your resume. Try a text file or enter your skills manually.');
  clientCache.clear();
  return result;
}

export async function uploadResumeFile(file: File, username: string): Promise<ResumeAnalysisResult> {
  requireUsername(username);
  const formData = new FormData();
  formData.append('file', file);
  formData.append('username', username);
  const result = await requestApi<ResumeAnalysisResult>('/resume/upload', { method: 'POST', body: formData });
  if (!result.success) throw new Error('Could not read your resume. Try a text file or enter your skills manually.');
  clientCache.clear();
  return result;
}

export async function fetchAdminScraperStatus(): Promise<AdminScraperStatus> {
  return requestApi<AdminScraperStatus>('/admin/scraper/status');
}

export async function triggerAdminScrape(): Promise<{
  success: boolean;
  message: string;
  details?: Record<string, unknown>;
  secondsUntilNextSync?: number;
  nextSync?: string;
}> {
  const result = await requestApi<{ success: boolean; message: string; secondsUntilNextSync?: number; nextSync?: string }>(
    '/admin/scraper/trigger', { method: 'POST', signal: AbortSignal.timeout(30000) },
  );
  if (!result.success) throw new Error(result.message || 'Could not start the scrape. Please try again.');
  clientCache.clear();
  return result;
}

export async function addAdminCareerLink(url: string): Promise<{ success: boolean; status: string; message: string }> {
  const result = await requestApi<{ success: boolean; status: string; message: string }>(
    '/admin/scraper/add-link', { method: 'POST', body: JSON.stringify({ url }) },
  );
  if (!result.success) throw new Error(result.message || 'Could not add the career page. Please try again.');
  clientCache.clear();
  return result;
}

// ── Application Tracking & Local Storage Pending Helpers (Requirement 5) ─────

const PENDING_APP_KEY = 'hireme_pending_application';

export interface PendingApplicationData {
  username?: string;
  jobId: string;
  jobTitle: string;
  companyName: string;
  companyLogoUrl?: string | null;
  applyUrl: string;
  timestamp: number;
}

export function setPendingApplication(data: Omit<PendingApplicationData, 'timestamp'>): void {
  if (typeof window === 'undefined') return;
  try {
    const payload: PendingApplicationData = {
      ...data,
      timestamp: Date.now(),
    };
    localStorage.setItem(PENDING_APP_KEY, JSON.stringify(payload));
  } catch (e) {
    console.warn('Failed to save pending application in localStorage:', e);
  }
}

export function getPendingApplication(): PendingApplicationData | null {
  if (typeof window === 'undefined') return null;
  try {
    const raw = localStorage.getItem(PENDING_APP_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as PendingApplicationData;
    // Expire pending check after 2 hours
    if (Date.now() - parsed.timestamp > 2 * 60 * 60 * 1000) {
      clearPendingApplication();
      return null;
    }
    return parsed;
  } catch {
    clearPendingApplication();
    return null;
  }
}

export function clearPendingApplication(): void {
  if (typeof window === 'undefined') return;
  try {
    localStorage.removeItem(PENDING_APP_KEY);
  } catch {}
}

export async function recordJobApplication(payload: {
  username: string;
  jobId: string;
  jobTitle: string;
  companyName: string;
  companyLogoUrl?: string | null;
  applyUrl: string;
  status?: 'applied' | 'not_applied' | 'interviewing';
  notes?: string;
  resume_version_id?: string;
}): Promise<{ success: boolean; application: JobApplication }> {
  requireUsername(payload.username);
  const result = await requestApi<{ success: boolean; application: JobApplication }>('/user/applications', {
    method: 'POST', body: JSON.stringify(payload),
  });
  if (!result.success) throw new Error('Could not record your application. Please try again.');
  return result;
}

export async function fetchJobApplications(username: string): Promise<JobApplication[]> {
  const body = await requestApi<{ data: JobApplication[] }>(`/user/applications?username=${requireUsername(username)}`);
  return body.data;
}

export async function updateApplicationStatus(appId: string, status: JobApplication['status']): Promise<JobApplication> {
  const result = await requestApi<{ success: boolean; application: JobApplication }>(
    `/user/applications/${encodeURIComponent(appId)}`, { method: 'PATCH', body: JSON.stringify({ status }) },
  );
  return result.application;
}

export async function deleteJobApplication(appId: string, username: string): Promise<boolean> {
  const result = await requestApi<{ success: boolean }>(
    `/user/applications/${encodeURIComponent(appId)}?username=${requireUsername(username)}`, { method: 'DELETE' },
  );
  if (!result.success) throw new Error('Could not remove the application. Please try again.');
  return true;
}

export async function fetchUserSavedJobIds(): Promise<string[]> {
  const body = await requestApi<{ savedJobIds?: string[] }>('/user/saved-jobs');
  return Array.isArray(body.savedJobIds) ? body.savedJobIds : [];
}

export async function saveUserJob(jobId: string): Promise<string[]> {
  const body = await requestApi<{ savedJobIds?: string[] }>(
    `/user/saved-jobs/${encodeURIComponent(jobId)}`,
    { method: 'POST' },
  );
  return Array.isArray(body.savedJobIds) ? body.savedJobIds : [];
}

export async function removeUserJob(jobId: string): Promise<string[]> {
  const body = await requestApi<{ savedJobIds?: string[] }>(
    `/user/saved-jobs/${encodeURIComponent(jobId)}`,
    { method: 'DELETE' },
  );
  return Array.isArray(body.savedJobIds) ? body.savedJobIds : [];
}

export async function fetchUserProfilePreferences(): Promise<UserPreferences | null> {
  const body = await requestApi<{ preferences?: Partial<UserPreferences> }>('/user/profile');
  if (!body || typeof body.preferences !== 'object' || body.preferences === null) return null;
  if (Object.keys(body.preferences).length === 0) return null;
  return body.preferences as UserPreferences;
}

export async function saveUserProfilePreferences(preferences: UserPreferences): Promise<void> {
  await requestApi('/user/profile', {
    method: 'PUT',
    body: JSON.stringify({ preferences }),
  });
}

// ── AI Career Copilot Context Sanitizers & SSE Client ────────────────────────

function toPlainTextExcerpt(raw: string | undefined, maxLength: number = 1100): string | undefined {
  if (!raw) return undefined;
  const cleaned = raw
    .replace(/<[^>]*>/g, ' ')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/[`*_~#>]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  if (!cleaned) return undefined;
  return cleaned.length > maxLength ? `${cleaned.slice(0, maxLength - 1).trimEnd()}…` : cleaned;
}

export function buildSanitizedJobContext(job: JobPosting | null): ChatJobContextPayload | null {
  if (!job) return null;

  const formattedLocation = [job.location?.city, job.location?.state, job.location?.country]
    .filter(Boolean)
    .join(', ');

  const minExperience = job.minExperience ?? job.minExp ?? job.min_experience ?? null;
  const maxExperience = job.maxExperience ?? job.maxExp ?? job.max_experience ?? null;
  const isPayDisclosed = Boolean(
    job.salary?.isPayDisclosed || job.salary?.min || job.salary?.max
  );

  const sanitizedSkills = (job.skills ?? [])
    .map((skill) => skill.trim())
    .filter(Boolean)
    .slice(0, 25);

  const descriptionExcerpt = toPlainTextExcerpt(
    job.descriptionMarkdown || job.descriptionHtml,
    1100
  );

  return {
    id: job.id,
    title: job.title,
    companyName: job.company.name,
    companyDomain: job.company.domain || undefined,
    location: formattedLocation || undefined,
    workSetup: job.workSetup,
    jobType: job.jobType,
    experienceLevel: job.experienceLevel,
    minExperience,
    maxExperience,
    salaryMin: job.salary?.min ?? null,
    salaryMax: job.salary?.max ?? null,
    salaryCurrency: job.salary?.currency || undefined,
    salaryInterval: job.salary?.interval || undefined,
    isPayDisclosed,
    skills: sanitizedSkills,
    matchScore: job.matchScore ?? null,
    descriptionExcerpt,
  };
}

export function buildSanitizedCandidateContext(
  profile: UserProfile,
  dashboardProfile?: UserProfileDashboard | null
): ChatCandidateContextPayload {
  // STRICT PRIVACY & EEO ALLOWLIST:
  // Only professional skill/preference fields are read. Never access or forward PII/EEO fields.
  const seenSkills = new Set<string>();
  const mergedSkills: string[] = [];
  const candidateSkills = [
    ...(profile.preferences?.primaryTechStack ?? []),
    ...(dashboardProfile?.resumeSkills ?? []),
  ];

  for (const rawSkill of candidateSkills) {
    const trimmed = rawSkill.trim();
    if (!trimmed) continue;
    const lower = trimmed.toLowerCase();
    if (!seenSkills.has(lower)) {
      seenSkills.add(lower);
      mergedSkills.push(trimmed);
      if (mergedSkills.length >= 25) break;
    }
  }

  return {
    skills: mergedSkills,
    yearsOfExperience: dashboardProfile?.yearsOfExperience ?? null,
    targetRoles: [...(profile.preferences?.targetRoles ?? [])].slice(0, 15),
    experienceLevels: [...(profile.preferences?.experienceLevels ?? [])],
    workSetups: [...(profile.preferences?.workSetups ?? [])],
    preferredLocations: [...(profile.preferences?.preferredLocations ?? [])].slice(0, 15),
    minSalary: profile.preferences?.minSalary ?? null,
    currency: profile.preferences?.currency || 'USD',
  };
}

export async function fetchChatStatus(): Promise<ChatStatusResponse> {
  try {
    const res = await fetch(`${getApiBase()}/chat/status`, {
      signal: AbortSignal.timeout(3000),
    });
    if (res.ok) {
      return (await res.json()) as ChatStatusResponse;
    }
  } catch {
    // Offline or unreachable backend fallback
  }
  return {
    configured: false,
    provider: 'nvidia-nim',
    model: 'nvidia/nemotron-3-ultra-550b-a55b',
    streamingSupported: true,
  };
}

function isStreamAbortError(err: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true;
  if (err instanceof DOMException && err.name === 'AbortError') return true;
  if (typeof err === 'object' && err !== null && 'name' in err) {
    return (err as { name?: string }).name === 'AbortError';
  }
  return false;
}

export async function streamChatCompletion(
  payload: ChatRequestPayload,
  handlers: {
    onToken: (token: string) => void;
    onDone?: () => void;
    onError?: (code: string, message: string) => void;
  },
  signal?: AbortSignal
): Promise<void> {
  let reader: ReadableStreamDefaultReader<Uint8Array> | null = null;

  try {
    const res = await fetch(`${getApiBase()}/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'text/event-stream',
      },
      body: JSON.stringify(payload),
      signal,
    });

    if (!res.ok) {
      let errorCode =
        res.status === 429
          ? 'rate_limited'
          : res.status === 503
            ? 'missing_api_key'
            : `http_${res.status}`;
      let detailMessage = '';

      try {
        const errBody = (await res.json()) as {
          detail?: string | { code?: string; message?: string };
          code?: string;
          message?: string;
        };
        if (typeof errBody.code === 'string' && errBody.code) {
          errorCode = errBody.code;
        }
        if (typeof errBody.detail === 'string') {
          detailMessage = errBody.detail;
        } else if (errBody.detail && typeof errBody.detail === 'object') {
          if (typeof errBody.detail.code === 'string' && errBody.detail.code) {
            errorCode = errBody.detail.code;
          }
          if (typeof errBody.detail.message === 'string') {
            detailMessage = errBody.detail.message;
          }
        } else if (typeof errBody.message === 'string') {
          detailMessage = errBody.message;
        }
      } catch {
        // Non-JSON error response
      }

      const fallbackMessage =
        res.status === 429
          ? 'Rate limit reached. Please wait a moment before sending another message.'
          : res.status === 503
            ? 'AI Career Copilot is not configured yet (missing NVIDIA_API_KEY on backend).'
            : `Chat service returned HTTP ${res.status}.`;

      handlers.onError?.(errorCode, detailMessage || fallbackMessage);
      return;
    }

    if (!res.body) {
      handlers.onError?.('empty_stream', 'Streaming response body was unavailable.');
      return;
    }

    reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    let doneDispatched = false;
    let errorDispatched = false;

    const processEventLine = (rawLine: string) => {
      const trimmedLine = rawLine.trim();
      if (!trimmedLine || !trimmedLine.startsWith('data:')) return;
      const jsonText = trimmedLine.slice(5).trim();
      if (!jsonText) return;

      if (jsonText === '[DONE]') {
        if (!doneDispatched) {
          doneDispatched = true;
          handlers.onDone?.();
        }
        return;
      }

      try {
        const evt = JSON.parse(jsonText) as {
          type?: string;
          content?: string;
          code?: string;
          message?: string;
        };
        if (evt.type === 'token') {
          if (typeof evt.content === 'string' && evt.content.length > 0) {
            handlers.onToken(evt.content);
          }
        } else if (evt.type === 'error') {
          errorDispatched = true;
          handlers.onError?.(evt.code || 'error', evt.message || 'Chat error');
        } else if (evt.type === 'done') {
          if (!doneDispatched) {
            doneDispatched = true;
            handlers.onDone?.();
          }
        }
      } catch {
        // Ignore malformed SSE payload line
      }
    };

    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        buffer += decoder.decode();
        break;
      }
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split(/\r?\n/);
      buffer = lines.pop() ?? '';
      for (const line of lines) {
        processEventLine(line);
      }
    }

    if (buffer.trim()) {
      for (const line of buffer.split(/\r?\n/)) {
        processEventLine(line);
      }
    }

    if (!doneDispatched && !errorDispatched && !signal?.aborted) {
      doneDispatched = true;
      handlers.onDone?.();
    }
  } catch (err: unknown) {
    if (isStreamAbortError(err, signal)) {
      return;
    }
    handlers.onError?.(
      'network_error',
      'Unable to connect to the AI Career Copilot service. Please check that the backend is running.'
    );
  } finally {
    if (reader) {
      try {
        reader.releaseLock();
      } catch {
        // Ignore lock release errors
      }
    }
  }
}
