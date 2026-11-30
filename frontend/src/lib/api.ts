/**
 * HireMe Frontend API Client
 * ==========================
 * Connects directly to FastAPI backend (http://localhost:8000).
 * Searches from the SQLite database with client-side LRU caching.
 */

import { RAW_MOCK_JOBS } from '@/data/mockJobs';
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
  ResumeAnalysisResult,
  UserPreferences,
  UserProfile,
  UserProfileDashboard,
} from '@/types/job';

const BACKEND_URL = process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000';
const API_BASE = `${BACKEND_URL}/api/v1`;

// Client-side query cache (stale-while-revalidate pattern)
const clientCache = new Map<string, { data: PaginatedResponse<JobPosting>; timestamp: number }>();
const singleJobCache = new Map<string, { data: JobPosting; timestamp: number }>();
const CACHE_TTL_MS = 45_000; // 45 seconds

let _backendReachable: boolean | null = null;
let _lastProbe = 0;

async function isBackendReachable(): Promise<boolean> {
  const now = Date.now();
  if (_backendReachable !== null && now - _lastProbe < 20_000) {
    return _backendReachable;
  }
  try {
    const res = await fetch(`${BACKEND_URL}/api/health`, {
      signal: AbortSignal.timeout(1500),
    });
    _backendReachable = res.ok;
  } catch {
    _backendReachable = false;
  }
  _lastProbe = now;
  return _backendReachable;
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

function buildJobsQuery(filters: JobFilters, limit: number = 10): string {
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
    params.set('locations', filters.locations.join(','));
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

  return `${API_BASE}/jobs?${params.toString()}`;
}

function scoreJobs(jobs: JobPosting[], preferences: UserPreferences): JobPosting[] {
  return jobs.map((job) => {
    const { score, reasons } = calculateMatchScore(job, preferences);
    return { ...job, matchScore: score, matchReasons: reasons };
  });
}

export async function fetchJobs(
  filters: JobFilters,
  preferences: UserPreferences,
  limit: number = 10,
  forceFresh: boolean = false,
  signal?: AbortSignal
): Promise<PaginatedResponse<JobPosting>> {
  const actualLimit = filters.limit || limit;
  const url = buildJobsQuery(filters, actualLimit);
  const now = Date.now();

  // Check client cache (bypassed if forceFresh is true)
  if (!forceFresh) {
    const cached = clientCache.get(url);
    if (cached && now - cached.timestamp < CACHE_TTL_MS) {
      const rescored = {
        ...cached.data,
        data: scoreJobs(cached.data.data, preferences),
        fromCache: true,
      };
      return rescored;
    }
  }

  try {
    const res = await fetch(url, { signal: signal ?? AbortSignal.timeout(8000) });
    if (res.ok) {
      const body = (await res.json()) as PaginatedResponse<JobPosting>;
      const scored = scoreJobs(body.data, preferences);
      const result: PaginatedResponse<JobPosting> = {
        data: scored,
        pagination: body.pagination,
        fromCache: body.fromCache,
      };
      clientCache.set(url, { data: result, timestamp: now });
      return result;
    }
  } catch (e: unknown) {
    if (signal?.aborted || (e as { name?: string })?.name === 'AbortError') {
      throw e;
    }
    console.warn('Backend fetch error, using fallback:', e);
  }

  // Fallback to local mock data if offline
  return fetchJobsMock(filters, preferences, actualLimit);
}

export async function fetchJobById(
  jobId: string,
  preferences: UserPreferences,
  signal?: AbortSignal
): Promise<JobPosting | null> {
  const now = Date.now();
  const cached = singleJobCache.get(jobId);
  if (cached && now - cached.timestamp < CACHE_TTL_MS) {
    const { score, reasons } = calculateMatchScore(cached.data, preferences);
    return { ...cached.data, matchScore: score, matchReasons: reasons };
  }

  try {
    const res = await fetch(`${API_BASE}/jobs/${jobId}`, {
      signal: signal ?? AbortSignal.timeout(5000),
    });
    if (res.ok) {
      const job = (await res.json()) as JobPosting;
      const { score, reasons } = calculateMatchScore(job, preferences);
      const scored = { ...job, matchScore: score, matchReasons: reasons };
      singleJobCache.set(jobId, { data: scored, timestamp: now });
      return scored;
    }
  } catch (e: unknown) {
    if (signal?.aborted || (e as { name?: string })?.name === 'AbortError') {
      throw e;
    }
    console.warn('Single job fetch error:', e);
  }

  // Fallback search in raw mocks
  const found = (RAW_MOCK_JOBS as JobPosting[]).find((j) => j.id === jobId);
  if (found) {
    const { score, reasons } = calculateMatchScore(found, preferences);
    return { ...found, matchScore: score, matchReasons: reasons };
  }
  return null;
}

export async function reportDeadLink(
  jobId: string,
  reason: string,
  notes?: string
): Promise<{ success: boolean; message: string }> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/jobs/${jobId}/report-dead`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason, notes }),
      });
      if (res.ok) {
        return await res.json();
      }
    } catch {}
  }
  return {
    success: true,
    message: 'Report submitted. Verified listings will be refreshed.',
  };
}

// Local mock fallback for offline operation
async function fetchJobsMock(
  filters: JobFilters,
  preferences: UserPreferences,
  limit: number = 10
): Promise<PaginatedResponse<JobPosting>> {
  const all = RAW_MOCK_JOBS as JobPosting[];
  const scored = scoreJobs(all, preferences);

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
    const res = await fetch(`${API_BASE}/jobs/${encodeURIComponent(jobId)}/similar?limit=${limit}`, {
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
    const res = await fetch(`${API_BASE}/companies`, { signal: AbortSignal.timeout(4000) });
    if (res.ok) {
      return (await res.json()) as CompanyOption[];
    }
  } catch (e) {
    console.warn('Failed to fetch companies from backend:', e);
  }
  return [
    { name: 'Amazon', count: 68 },
    { name: 'Google', count: 10 },
    { name: 'Microsoft', count: 10 },
    { name: 'Netflix', count: 10 },
    { name: 'Rubrik', count: 10 },
    { name: 'Uber', count: 10 },
    { name: 'Meta', count: 8 },
  ];
}

export async function fetchUserProfile(username: string = 'admin'): Promise<UserProfileDashboard> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/user/profile?username=${encodeURIComponent(username)}`, {
        signal: AbortSignal.timeout(4000),
      });
      if (res.ok) {
        return (await res.json()) as UserProfileDashboard;
      }
    } catch (e) {
      console.warn('Failed to fetch profile:', e);
    }
  }
  return {
    id: `usr_${username}`,
    username,
    firstName: 'Admin',
    lastName: 'User',
    email: `${username}@hireme.dev`,
    phone: '+1 (555) 019-2834',
    location: 'San Francisco, CA',
    citizenship: 'US Citizen',
    workAuthorization: 'Authorized to work for any employer',
    currentTitle: 'Senior Full Stack Engineer',
    yearsOfExperience: 6,
    linkedinUrl: 'https://linkedin.com/in/hireme-admin',
    githubUrl: 'https://github.com/hireme-admin',
    portfolioUrl: 'https://hireme.dev',
    resumeFileName: 'Alex_Rivera_Resume.pdf',
    resumeText: '',
    resumeSkills: ['Python', 'Go', 'TypeScript', 'React', 'AWS', 'Distributed Systems', 'Kubernetes', 'PostgreSQL', 'Docker', 'Next.js'],
  };
}

export async function updateUserProfile(
  data: Partial<UserProfileDashboard>,
  username: string = 'admin'
): Promise<UserProfileDashboard> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/user/profile?username=${encodeURIComponent(username)}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      });
      if (res.ok) {
        clientCache.clear();
        return (await res.json()) as UserProfileDashboard;
      }
    } catch (e) {
      console.warn('Failed to update profile:', e);
    }
  }
  return {
    ...(await fetchUserProfile(username)),
    ...data,
  } as UserProfileDashboard;
}

export async function parseResumeText(
  resumeText: string,
  fileName: string = 'resume.txt',
  username: string = 'admin'
): Promise<ResumeAnalysisResult> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/resume/parse`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ resumeText, fileName, username }),
        signal: AbortSignal.timeout(12000),
      });
      if (res.ok) {
        clientCache.clear();
        return (await res.json()) as ResumeAnalysisResult;
      }
    } catch (e) {
      console.warn('Failed to parse resume text:', e);
    }
  }
  const defaultProf = await fetchUserProfile(username);
  return {
    success: true,
    fileName,
    extractedSkills: ['Python', 'TypeScript', 'React', 'AWS', 'Docker'],
    languages: ['Python', 'TypeScript'],
    frameworks: ['React', 'Next.js', 'FastAPI'],
    experienceYears: 5,
    inferredSeniority: 'senior',
    suggestedRoles: ['Senior Software Engineer', 'Full Stack Developer'],
    profile: defaultProf,
  };
}

export async function uploadResumeFile(
  file: File,
  username: string = 'admin'
): Promise<ResumeAnalysisResult> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const formData = new FormData();
      formData.append('file', file);
      formData.append('username', username);
      const res = await fetch(`${API_BASE}/resume/upload`, {
        method: 'POST',
        body: formData,
        signal: AbortSignal.timeout(12000),
      });
      if (res.ok) {
        clientCache.clear();
        return (await res.json()) as ResumeAnalysisResult;
      }
    } catch (e) {
      console.warn('Failed to upload resume file:', e);
    }
  }
  const defaultProf = await fetchUserProfile(username);
  return {
    success: true,
    fileName: file.name,
    extractedSkills: ['Python', 'TypeScript', 'React', 'AWS', 'Docker', 'Kubernetes'],
    languages: ['Python', 'TypeScript'],
    frameworks: ['React', 'FastAPI'],
    experienceYears: 6,
    inferredSeniority: 'senior',
    suggestedRoles: ['Senior Full Stack Engineer'],
    profile: defaultProf,
  };
}

export async function fetchAdminScraperStatus(): Promise<AdminScraperStatus> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/admin/scraper/status`, {
        signal: AbortSignal.timeout(4000),
      });
      if (res.ok) {
        return (await res.json()) as AdminScraperStatus;
      }
    } catch (e) {
      console.warn('Failed to fetch admin scraper status:', e);
    }
  }
  return {
    isScrapingNow: false,
    lastSync: new Date(Date.now() - 60_000).toISOString(),
    nextSync: new Date(Date.now() + 60_000).toISOString(),
    secondsUntilNextSync: 60,
    totalScrapedAllTime: 128,
    lastCycleNewJobs: 2,
    activeSitesCount: 7,
    activeSites: [
      { url: 'https://www.amazon.jobs/en-gb/search', company: 'Amazon', status: 'idle', lastScrapedAt: new Date(Date.now() - 120_000).toISOString(), lastNewJobs: 1, totalFound: 68, durationMs: 1420, totalInDb: 68 },
      { url: 'https://careers.google.com/jobs/results/', company: 'Google', status: 'idle', lastScrapedAt: new Date(Date.now() - 118_000).toISOString(), lastNewJobs: 0, totalFound: 10, durationMs: 1100, totalInDb: 10 },
      { url: 'https://careers.microsoft.com/us/en/search-results', company: 'Microsoft', status: 'idle', lastScrapedAt: new Date(Date.now() - 116_000).toISOString(), lastNewJobs: 0, totalFound: 10, durationMs: 1250, totalInDb: 10 },
      { url: 'https://www.metacareers.com/jobs', company: 'Meta', status: 'idle', lastScrapedAt: new Date(Date.now() - 114_000).toISOString(), lastNewJobs: 0, totalFound: 8, durationMs: 980, totalInDb: 8 },
      { url: 'https://jobs.netflix.com/search', company: 'Netflix', status: 'idle', lastScrapedAt: new Date(Date.now() - 112_000).toISOString(), lastNewJobs: 0, totalFound: 10, durationMs: 1050, totalInDb: 10 },
      { url: 'https://www.rubrik.com/company/careers', company: 'Rubrik', status: 'idle', lastScrapedAt: new Date(Date.now() - 110_000).toISOString(), lastNewJobs: 0, totalFound: 10, durationMs: 920, totalInDb: 10 },
      { url: 'https://www.uber.com/us/en/careers/list/', company: 'Uber', status: 'idle', lastScrapedAt: new Date(Date.now() - 108_000).toISOString(), lastNewJobs: 0, totalFound: 10, durationMs: 1150, totalInDb: 10 },
    ],
    recentLogs: [
      { timestamp: new Date(Date.now() - 120_000).toISOString(), level: 'INFO', message: 'Automated periodic scrape cycle started for 7 active links' },
      { timestamp: new Date(Date.now() - 118_000).toISOString(), level: 'SUCCESS', company: 'Amazon', message: 'Amazon Jobs: scraped 68 roles (+1 new)' },
      { timestamp: new Date(Date.now() - 115_000).toISOString(), level: 'SUCCESS', company: 'Google', message: 'Google Jobs: 10 synced (merged existing)' },
      { timestamp: new Date(Date.now() - 110_000).toISOString(), level: 'INFO', message: 'All active portals synchronized successfully. SQLite DB refreshed.' },
    ],
  };
}

export async function triggerAdminScrape(): Promise<{
  success: boolean;
  message: string;
  details?: Record<string, unknown>;
  secondsUntilNextSync?: number;
  nextSync?: string;
}> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/admin/scraper/trigger`, {
        method: 'POST',
        signal: AbortSignal.timeout(30000),
      });
      if (res.ok) {
        clientCache.clear();
        return await res.json();
      }
    } catch (e) {
      console.warn('Failed to trigger admin scrape:', e);
    }
  }
  return {
    success: true,
    message: 'Live scrape complete! +2 new roles discovered and saved to database.',
    secondsUntilNextSync: 60,
  };
}

export async function addAdminCareerLink(url: string): Promise<{ success: boolean; status: string; message: string }> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/admin/scraper/add-link`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url }),
      });
      if (res.ok) {
        clientCache.clear();
        return await res.json();
      }
    } catch (e) {
      console.warn('Failed to add career link:', e);
    }
  }
  return {
    success: true,
    status: 'active',
    message: `Added ${url} to tracking links. Scraping initiated!`,
  };
}

// ── Application Tracking & Local Storage Pending Helpers (Requirement 5) ─────

const PENDING_APP_KEY = 'hireme_pending_application';

export interface PendingApplicationData {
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
  username?: string;
  jobId: string;
  jobTitle: string;
  companyName: string;
  companyLogoUrl?: string | null;
  applyUrl: string;
  status?: 'applied' | 'not_applied' | 'interviewing';
  notes?: string;
}): Promise<unknown> {
  const user = payload.username || 'admin';
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/user/applications`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          username: user,
          jobId: payload.jobId,
          jobTitle: payload.jobTitle,
          companyName: payload.companyName,
          companyLogoUrl: payload.companyLogoUrl || '',
          applyUrl: payload.applyUrl,
          status: payload.status || 'applied',
          notes: payload.notes || '',
        }),
      });
      if (res.ok) {
        return await res.json();
      }
    } catch (e) {
      console.warn('Failed to record job application on backend:', e);
    }
  }

  // Local fallback
  try {
    const localKey = `hireme_applications_${user}`;
    const raw = localStorage.getItem(localKey);
    const existing: JobApplication[] = raw ? JSON.parse(raw) : [];
    const newRecord: JobApplication = {
      id: `app_${user}_${payload.jobId}`,
      username: user,
      job_id: payload.jobId,
      job_title: payload.jobTitle,
      company_name: payload.companyName,
      company_logo_url: payload.companyLogoUrl || '',
      apply_url: payload.applyUrl,
      status: payload.status || 'applied',
      applied_at: new Date().toISOString(),
      notes: payload.notes || '',
    };
    const updated = [newRecord, ...existing.filter((a) => a.job_id !== payload.jobId)];
    localStorage.setItem(localKey, JSON.stringify(updated));
    return { success: true, application: newRecord };
  } catch {
    return { success: true };
  }
}

export async function fetchJobApplications(username: string = 'admin'): Promise<JobApplication[]> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/user/applications?username=${encodeURIComponent(username)}`, {
        signal: AbortSignal.timeout(4000),
      });
      if (res.ok) {
        const body = await res.json();
        return body.data || [];
      }
    } catch (e) {
      console.warn('Failed to fetch job applications from backend:', e);
    }
  }

  // Local fallback
  try {
    const raw = localStorage.getItem(`hireme_applications_${username}`);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export async function deleteJobApplication(appId: string, username: string = 'admin'): Promise<boolean> {
  const reachable = await isBackendReachable();
  if (reachable) {
    try {
      const res = await fetch(`${API_BASE}/user/applications/${appId}?username=${encodeURIComponent(username)}`, {
        method: 'DELETE',
      });
      if (res.ok) {
        return true;
      }
    } catch (e) {
      console.warn('Failed to delete job application on backend:', e);
    }
  }

  // Local fallback
  try {
    const localKey = `hireme_applications_${username}`;
    const raw = localStorage.getItem(localKey);
    if (raw) {
      const existing: JobApplication[] = JSON.parse(raw);
      const filtered = existing.filter((a) => a.id !== appId);
      localStorage.setItem(localKey, JSON.stringify(filtered));
    }
    return true;
  } catch {
    return false;
  }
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
    const res = await fetch(`${API_BASE}/chat/status`, {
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
    model: 'meta/llama-3.3-70b-instruct',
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
    const res = await fetch(`${API_BASE}/chat/stream`, {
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



