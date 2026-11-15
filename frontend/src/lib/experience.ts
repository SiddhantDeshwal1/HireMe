import { JobPosting } from '@/types/job';

/**
 * Parses min and max experience in years from a text string (e.g. title or description).
 */
export function parseExperienceFromText(text?: string | null): { min: number | null; max: number | null } | null {
  if (!text || typeof text !== 'string') return null;

  // 1. Range: "3-5 years", "2 to 4 yrs experience", "5-7+ yrs"
  const rangeMatch = text.match(/(\d+)\s*(?:-|to)\s*(\d+)\+?\s*(?:years?|yrs?)(?:\s*(?:of)?\s*experience)?/i);
  if (rangeMatch) {
    const min = parseInt(rangeMatch[1], 10);
    const max = parseInt(rangeMatch[2], 10);
    if (!isNaN(min) && !isNaN(max) && min <= 20 && max <= 30) {
      return { min, max: Math.max(min, max) };
    }
  }

  // 2. Minimum plus: "5+ years", "3+ yrs experience"
  const plusMatch = text.match(/(\d+)\+\s*(?:years?|yrs?)(?:\s*(?:of)?\s*experience)?/i);
  if (plusMatch) {
    const min = parseInt(plusMatch[1], 10);
    if (!isNaN(min) && min <= 30) {
      return { min, max: null };
    }
  }

  // 3. Minimum phrases: "at least 3 years", "minimum 4 yrs of experience", "min 2 yrs"
  const minPhraseMatch = text.match(/(?:at least|minimum|min\.?)\s*(\d+)\+?\s*(?:years?|yrs?)/i);
  if (minPhraseMatch) {
    const min = parseInt(minPhraseMatch[1], 10);
    if (!isNaN(min) && min <= 30) {
      return { min, max: null };
    }
  }

  // 4. Maximum phrases: "up to 3 years", "maximum 2 yrs"
  const maxPhraseMatch = text.match(/(?:up to|maximum|max\.?)\s*(\d+)\s*(?:years?|yrs?)/i);
  if (maxPhraseMatch) {
    const max = parseInt(maxPhraseMatch[1], 10);
    if (!isNaN(max) && max <= 30) {
      return { min: 0, max };
    }
  }

  // 5. Explicit "X years of experience" or "X yrs experience"
  const yrsExpMatch = text.match(/(\d+)\s*(?:years?|yrs?)\s*(?:of)?\s*experience/i);
  if (yrsExpMatch) {
    const min = parseInt(yrsExpMatch[1], 10);
    if (!isNaN(min) && min <= 30) {
      return { min, max: null };
    }
  }

  return null;
}

/**
 * Formats experience range string for a job posting.
 * Priority:
 * 1. Direct fields (`minExperience`, `maxExperience`, `min_experience`, `max_experience`, `minExp`, `maxExp`).
 * 2. Regex parsing from `job.title` and `job.descriptionMarkdown` / `job.descriptionHtml`.
 * 3. Seniority fallback based on `job.experienceLevel`:
 *    - 'entry' -> '0-2 yrs exp'
 *    - 'mid' -> '2-5 yrs exp'
 *    - 'senior' -> '5-8 yrs exp'
 *    - 'lead' | 'executive' -> '8+ yrs exp'
 *    - fallback -> 'Exp: Not specified'
 */
export function formatExperienceRange(job: Partial<JobPosting>): string {
  if (!job) return 'Exp: Not specified';

  if (job.experienceRange) return job.experienceRange;

  const min = job.minExperience ?? job.min_experience ?? job.minExp ?? job.minYears ?? null;
  const max = job.maxExperience ?? job.max_experience ?? job.maxExp ?? job.maxYears ?? null;

  // 1. Direct numeric experience fields
  if (min != null || max != null) {
    if (min != null && max != null) {
      if (min === 0 && max === 0) return '0 yrs exp';
      if (min === max) return min === 0 ? '0 yrs exp' : `${min}+ yrs exp`;
      const sortedMin = Math.min(min, max);
      const sortedMax = Math.max(min, max);
      return `${sortedMin}-${sortedMax} yrs exp`;
    }
    if (min != null) {
      return min === 0 ? '0-1 yrs exp' : `${min}+ yrs exp`;
    }
    if (max != null) {
      return max === 0 ? '0 yrs exp' : `0-${max} yrs exp`;
    }
  }

  // 2. Regex parsing from title
  if (job.title) {
    const parsed = parseExperienceFromText(job.title);
    if (parsed) {
      if (parsed.min != null && parsed.max != null) {
        return `${parsed.min}-${parsed.max} yrs exp`;
      }
      if (parsed.min != null) {
        return parsed.min === 0 ? '0-1 yrs exp' : `${parsed.min}+ yrs exp`;
      }
      if (parsed.max != null) {
        return `0-${parsed.max} yrs exp`;
      }
    }
  }

  // 2b. Regex parsing from description
  const descriptionText = `${job.descriptionMarkdown || ''} ${job.descriptionHtml || ''}`;
  if (descriptionText.trim()) {
    const parsed = parseExperienceFromText(descriptionText);
    if (parsed) {
      if (parsed.min != null && parsed.max != null) {
        return `${parsed.min}-${parsed.max} yrs exp`;
      }
      if (parsed.min != null) {
        return parsed.min === 0 ? '0-1 yrs exp' : `${parsed.min}+ yrs exp`;
      }
      if (parsed.max != null) {
        return `0-${parsed.max} yrs exp`;
      }
    }
  }

  // 3. Seniority fallback
  const level = (job.experienceLevel || '').toLowerCase().trim();
  switch (level) {
    case 'entry':
    case 'junior':
    case 'intern':
    case 'internship':
      return '0-2 yrs exp';
    case 'mid':
    case 'mid-level':
    case 'intermediate':
      return '2-5 yrs exp';
    case 'senior':
    case 'sr':
      return '5-8 yrs exp';
    case 'lead':
    case 'staff':
    case 'principal':
    case 'executive':
    case 'director':
    case 'vp':
      return '8+ yrs exp';
    default:
      return 'Exp: Not specified';
  }
}

/**
 * Normalizes and formats employment type strings (e.g. 'full-time' -> 'Full-time').
 * Mapped to standard EmploymentType values: 'Full-time' | 'Part-time' | 'Temporary' | 'Intern'.
 */
export function formatEmploymentType(type?: string | null): string {
  if (!type || typeof type !== 'string') return '';
  const cleaned = type.toLowerCase().trim().replace(/[_-]/g, ' ');

  if (cleaned.includes('full')) return 'Full-time';
  if (cleaned.includes('part')) return 'Part-time';
  if (cleaned.includes('intern')) return 'Intern';
  if (cleaned.includes('temp') || cleaned.includes('contract')) return 'Temporary';

  return type
    .split(/[-_\s]+/)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1).toLowerCase())
    .join('-');
}

/**
 * Normalizes and formats work arrangement strings (e.g. 'on-site' -> 'Onsite').
 * Mapped to standard WorkArrangement values: 'Remote' | 'Hybrid' | 'Onsite'.
 */
export function formatWorkArrangement(setup?: string | null): string {
  if (!setup || typeof setup !== 'string') return '';
  const cleaned = setup.toLowerCase().trim().replace(/[_-]/g, ' ');

  if (cleaned.includes('remote')) return 'Remote';
  if (cleaned.includes('hybrid')) return 'Hybrid';
  if (cleaned.includes('site') || cleaned.includes('office') || cleaned.includes('person')) return 'Onsite';

  return setup.charAt(0).toUpperCase() + setup.slice(1).toLowerCase();
}

/**
 * Checks whether a job posting is flagged or suitable for students / interns.
 */
export function isStudentEligibleJob(job: Partial<JobPosting>): boolean {
  if (!job) return false;
  if (job.studentEligible || job.isStudentEligible || job.studentFriendly) return true;
  if (job.employmentType === 'Intern' || job.jobType === 'internship') return true;
  if (job.graduationYears && job.graduationYears.length > 0) return true;
  if (job.targetGraduationYears && job.targetGraduationYears.length > 0) return true;
  if (job.acceptedDegrees && job.acceptedDegrees.length > 0) return true;

  const titleLower = (job.title || '').toLowerCase();
  if (
    titleLower.includes('intern') ||
    titleLower.includes('co-op') ||
    titleLower.includes('new grad') ||
    titleLower.includes('university grad') ||
    titleLower.includes('campus')
  ) {
    return true;
  }

  return false;
}

/**
 * Normalizes degree requirements into a list of strings for badges / display.
 */
export function formatDegreeRequirements(degrees?: string[] | string | null): string[] {
  if (!degrees) return [];
  if (Array.isArray(degrees)) {
    return degrees.map((d) => String(d).trim()).filter(Boolean);
  }
  if (typeof degrees === 'string') {
    return degrees.split(/[,;]/).map((d) => d.trim()).filter(Boolean);
  }
  return [];
}
