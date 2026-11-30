import type { ExperienceLevel, JobFilters, JobType, WorkSetup } from '@/types/job';

export function buildFiltersFromParams(searchParams: URLSearchParams, resumeSkills: string[]): JobFilters {
  const q = searchParams.get('search') || searchParams.get('q') || '';
  const page = parseInt(searchParams.get('page') || '1', 10) || 1;
  const limitParam = searchParams.get('limit');
  const limit = limitParam !== null ? (parseInt(limitParam, 10) || 20) : 20;
  const rawSort = searchParams.get('sort_by') || searchParams.get('sort');
  const sort: JobFilters['sortBy'] = rawSort === 'salary' ? 'salary' : rawSort === 'date' || rawSort === 'newest' ? 'newest' : 'relevant';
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
  const maxExp = maxExpParam !== null && Number.isFinite(Number(maxExpParam)) ? Math.max(0, Number(maxExpParam)) : 15;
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
  const locations = rawLocations.includes('|')
    ? rawLocations.split('|').map(l => l.trim()).filter(Boolean)
    : rawLocations.includes(';')
    ? rawLocations.split(';').map(l => l.trim()).filter(Boolean)
    : rawLocations ? [rawLocations.trim()] : [];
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

export function serializeFilters(filters: JobFilters): URLSearchParams {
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
  if (maxExp !== undefined && maxExp !== 15) params.set('max_exp', String(maxExp));
  if (filters.includeUnmentionedExp === false) params.set('include_unmentioned_exp', 'false');
  if (filters.minSalary && filters.minSalary > 0) params.set('min_salary', String(filters.minSalary));
  if (filters.maxSalary && filters.maxSalary > 0) params.set('max_salary', String(filters.maxSalary));
  const curr = filters.selectedCurrency || filters.currency;
  if (curr && curr !== 'USD') params.set('currency', curr);
  if (filters.includeNoSalary === false) params.set('include_no_salary', 'false');
  if (filters.isStudent) params.set('is_student', 'true');
  const gradYears = filters.graduationYears || filters.gradYears;
  if (gradYears?.length) params.set('grad_years', gradYears.join(','));
  if (filters.degrees?.length) params.set('degrees', (filters.degrees as string[]).join(','));
  if (filters.studentOptional) params.set('student_optional', 'true');
  if (filters.locations?.length) params.set('locations', filters.locations.join('|'));
  if (filters.remoteEligible) params.set('remote_eligible', 'true');
  if (filters.skills?.length) params.set('skills', filters.skills.join(','));
  const orgs = filters.organisations?.length ? filters.organisations : (filters.companies || []);
  if (orgs.length) { params.set('organisations', orgs.join(',')); params.set('company', orgs.join(',')); }
  if (filters.matchResume) params.set('match_profile', 'true');
  return params;
}

export function safeReturnHref(value: string | null): string {
  if (!value) return '/explore';
  // Return only to known application lists, never an arbitrary redirect target.
  const path = value.split('?')[0];
  return ['/explore', '/saved-roles', '/dashboard', '/history'].includes(path) ? value : '/explore';
}
