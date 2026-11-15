import { ExperienceLevel, JobPosting, UserPreferences } from '@/types/job';
import {
  getSkillWeight,
  normalizeSkill,
  scanSkillsFromDescription,
} from '@/lib/skills';

export interface MatchBreakdown {
  skillScore: number;
  roleScore: number;
  levelScore: number;
  salaryScore: number;
  workScore: number;
  matchedSkills: string[];
  missingSkills: string[];
}

export interface MatchScoreResult {
  score: number;
  reasons: string[];
  breakdown: MatchBreakdown;
}

/**
 * Seniority Level Asymmetric 5x5 Transition Matrix
 * Rows: Candidate Level, Columns: Job Level
 * Stretch role = 0.82, Overqualified = 0.88, Severe flight risk = 0.15
 */
const SENIORITY_TRANSITION_MATRIX: Record<ExperienceLevel, Record<ExperienceLevel, number>> = {
  entry: {
    entry: 1.0,
    mid: 0.82,       // stretch role
    senior: 0.4,
    lead: 0.15,
    executive: 0.05,
  },
  mid: {
    entry: 0.8,      // slight overqualification
    mid: 1.0,
    senior: 0.82,    // stretch role
    lead: 0.45,
    executive: 0.15,
  },
  senior: {
    entry: 0.45,
    mid: 0.88,       // overqualified, acceptable
    senior: 1.0,
    lead: 0.82,      // stretch role
    executive: 0.45,
  },
  lead: {
    entry: 0.2,
    mid: 0.6,
    senior: 0.88,    // overqualified
    lead: 1.0,
    executive: 0.82, // stretch role
  },
  executive: {
    entry: 0.15,     // severe flight risk
    mid: 0.35,      // severe flight risk
    senior: 0.65,
    lead: 0.88,      // overqualified
    executive: 1.0,
  },
};

/**
 * Role Title Stopwords
 */
const ROLE_STOPWORDS = new Set<string>([
  'a',
  'an',
  'the',
  'and',
  'or',
  'in',
  'at',
  'for',
  'of',
  'to',
  'with',
  'senior',
  'junior',
  'mid',
  'lead',
  'principal',
  'staff',
  'director',
  'vp',
  'head',
  'intern',
  'associate',
  'chief',
  'executive',
  'sr',
  'jr',
  'level',
  'i',
  'ii',
  'iii',
  'iv',
  'v',
  'engineer',
  'developer',
  'specialist',
  'manager',
]);

/**
 * Role Title Domain Clusters for Semantic Proximity Mapping
 */
const ROLE_DOMAIN_CLUSTERS: Record<string, string[]> = {
  fullstack: [
    'fullstack',
    'full stack',
    'full-stack',
    'software engineer',
    'web developer',
    'application engineer',
  ],
  frontend: [
    'frontend',
    'front end',
    'front-end',
    'ui engineer',
    'ui developer',
    'web developer',
    'react developer',
    'javascript developer',
  ],
  backend: [
    'backend',
    'back end',
    'back-end',
    'api engineer',
    'distributed systems',
    'systems engineer',
    'server-side',
  ],
  devops: [
    'devops',
    'dev-ops',
    'site reliability',
    'sre',
    'cloud engineer',
    'infrastructure',
    'platform engineer',
  ],
  data: [
    'data engineer',
    'data scientist',
    'data analytics',
    'analytics engineer',
    'big data',
  ],
  ai: [
    'machine learning',
    'ml engineer',
    'ai engineer',
    'deep learning',
    'nlp engineer',
    'ai researcher',
  ],
  mobile: [
    'mobile engineer',
    'mobile developer',
    'ios developer',
    'android developer',
    'react native',
    'flutter',
  ],
  security: ['security engineer', 'infosec', 'cybersecurity', 'appsec'],
  qa: [
    'qa engineer',
    'test engineer',
    'automation engineer',
    'quality assurance',
    'sdet',
  ],
};

/**
 * Domain Proximity Matrix (e.g. Fullstack to Frontend = 0.85 compatibility)
 */
const ROLE_PROXIMITY_MATRIX: Record<string, Record<string, number>> = {
  fullstack: {
    frontend: 0.85,
    backend: 0.88,
    mobile: 0.75,
    devops: 0.7,
    data: 0.65,
  },
  frontend: {
    fullstack: 0.85,
    backend: 0.4,
    mobile: 0.78,
    devops: 0.3,
    data: 0.25,
  },
  backend: {
    fullstack: 0.88,
    frontend: 0.4,
    devops: 0.8,
    data: 0.75,
    mobile: 0.5,
    ai: 0.6,
  },
  devops: {
    backend: 0.8,
    fullstack: 0.7,
    frontend: 0.3,
    data: 0.7,
    security: 0.75,
  },
  data: {
    ai: 0.85,
    backend: 0.75,
    fullstack: 0.65,
    devops: 0.7,
  },
  ai: {
    data: 0.85,
    backend: 0.6,
    fullstack: 0.55,
  },
  mobile: {
    frontend: 0.78,
    fullstack: 0.75,
    backend: 0.5,
  },
  security: {
    devops: 0.75,
    backend: 0.65,
    fullstack: 0.6,
  },
  qa: {
    backend: 0.6,
    frontend: 0.6,
    fullstack: 0.65,
  },
};

/**
 * Infer the engineering domain cluster of a role string
 */
function inferRoleCluster(role: string): string | null {
  const lower = role.toLowerCase();
  for (const [cluster, keywords] of Object.entries(ROLE_DOMAIN_CLUSTERS)) {
    for (const kw of keywords) {
      if (lower.includes(kw)) {
        return cluster;
      }
    }
  }
  return null;
}

/**
 * Compute semantic proximity between two roles
 */
function getRoleProximity(role1: string, role2: string): number {
  const c1 = inferRoleCluster(role1);
  const c2 = inferRoleCluster(role2);
  if (!c1 || !c2) return 0.2;
  if (c1 === c2) return 0.95;
  return (
    ROLE_PROXIMITY_MATRIX[c1]?.[c2] ??
    ROLE_PROXIMITY_MATRIX[c2]?.[c1] ??
    0.25
  );
}

/**
 * Bigram Token Dice Overlap with stopword stripping
 */
function cleanRoleTokens(str: string): string[] {
  return str
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, ' ')
    .split(/\s+/)
    .filter((w) => w.length > 0 && !ROLE_STOPWORDS.has(w));
}

function getCharBigrams(str: string): Set<string> {
  const s = str.toLowerCase().replace(/[^a-z0-9]/g, '');
  const bigrams = new Set<string>();
  for (let i = 0; i < s.length - 1; i++) {
    bigrams.add(s.slice(i, i + 2));
  }
  return bigrams;
}

function computeBigramDice(str1: string, str2: string): number {
  const b1 = getCharBigrams(str1);
  const b2 = getCharBigrams(str2);
  if (b1.size === 0 && b2.size === 0) return 1.0;
  if (b1.size === 0 || b2.size === 0) return 0.0;

  let intersection = 0;
  for (const bg of b1) {
    if (b2.has(bg)) {
      intersection++;
    }
  }

  return (2 * intersection) / (b1.size + b2.size);
}

function computeTokenDice(t1: string[], t2: string[]): number {
  if (t1.length === 0 && t2.length === 0) return 1.0;
  if (t1.length === 0 || t2.length === 0) return 0.0;

  const s2 = new Set(t2);
  let intersection = 0;
  for (const token of t1) {
    if (s2.has(token)) {
      intersection++;
    }
  }

  return (2 * intersection) / (t1.length + t2.length);
}

/**
 * Sigmoid calibration mapping raw multi-criteria utility into calibrated 0–100% distribution.
 * e.g. Raw 0.43 -> ~49%, 0.59 -> ~69%, 0.69 -> ~78%, 0.80 -> ~88%, 0.90 -> ~94%
 */
function calibrateSigmoid(u: number): number {
  const k = 4.4;
  const x0 = 0.45;
  const sig = 1 / (1 + Math.exp(-k * (u - x0)));
  const sig0 = 1 / (1 + Math.exp(-k * (0 - x0)));
  const sig1 = 1 / (1 + Math.exp(-k * (1 - x0)));
  const normalized = (sig - sig0) / (sig1 - sig0);
  const score = Math.round(normalized * 88 + 10);
  return Math.min(Math.max(score, 10), 99);
}

/**
 * Orthogonal 5-Dimensional Mathematical Matching Engine
 */
export function calculateMatchScore(
  job: JobPosting,
  preferences: UserPreferences & { resumeSkills?: string[] },
  candidateSkills?: string[]
): MatchScoreResult {
  const reasons: string[] = [];

  // =========================================================================
  // Component 1: Skill Compatibility (Weight: 35%)
  // Jaccard + IDF weighted cosine overlap between primaryTechStack + resumeSkills and job.skills
  // Niche skills: 1.5x, Core: 1.2x, Utilities: 0.8x
  // =========================================================================
  const candidateRawSkills = [
    ...(preferences.primaryTechStack || []),
    ...(candidateSkills || []),
    ...(preferences.resumeSkills || []),
  ];

  const candidateNormMap = new Map<string, string>();
  for (const skill of candidateRawSkills) {
    if (!skill) continue;
    const norm = normalizeSkill(skill);
    if (!candidateNormMap.has(norm)) {
      candidateNormMap.set(norm, skill);
    }
  }

  // Job skills: use job.skills, or augment with description scan if skills list is sparse
  const jobSkillsList = Array.isArray(job.skills) ? [...job.skills] : [];
  if (jobSkillsList.length < 2 && (job.descriptionMarkdown || job.descriptionHtml)) {
    const scanned = scanSkillsFromDescription(
      job.descriptionMarkdown || job.descriptionHtml || ''
    );
    for (const s of scanned) {
      if (!jobSkillsList.some((js) => normalizeSkill(js) === normalizeSkill(s))) {
        jobSkillsList.push(s);
      }
    }
  }

  const jobNormMap = new Map<string, string>();
  for (const skill of jobSkillsList) {
    if (!skill) continue;
    const norm = normalizeSkill(skill);
    if (!jobNormMap.has(norm)) {
      jobNormMap.set(norm, skill);
    }
  }

  const matchedSkills: string[] = [];
  const missingSkills: string[] = [];

  for (const [norm, original] of jobNormMap.entries()) {
    if (candidateNormMap.has(norm)) {
      matchedSkills.push(original);
    } else {
      missingSkills.push(original);
    }
  }

  let skillScore = 0;
  if (jobNormMap.size === 0) {
    // Job specifies no skills, treat as general requirement
    skillScore = 0.75;
  } else if (candidateNormMap.size === 0) {
    // Candidate has no skills entered
    skillScore = 0.15;
  } else if (matchedSkills.length === 0) {
    skillScore = 0.0;
  } else {
    const sumWeights = (skills: string[]) =>
      skills.reduce((sum, s) => sum + getSkillWeight(s), 0);
    const sumSqWeights = (skills: string[]) =>
      skills.reduce((sum, s) => sum + Math.pow(getSkillWeight(s), 2), 0);

    const matchedWeight = sumWeights(matchedSkills);
    const jobWeight = sumWeights(Array.from(jobNormMap.values()));
    const coverage = jobWeight > 0 ? matchedWeight / jobWeight : 1.0;

    // Union for weighted Jaccard
    const unionNorms = new Set([
      ...Array.from(candidateNormMap.keys()),
      ...Array.from(jobNormMap.keys()),
    ]);
    const unionWeight = Array.from(unionNorms).reduce(
      (sum, n) => sum + getSkillWeight(candidateNormMap.get(n) || jobNormMap.get(n) || n),
      0
    );
    const jaccard = unionWeight > 0 ? matchedWeight / unionWeight : 0;

    // Cosine overlap
    const candNorm = Math.sqrt(
      sumSqWeights(Array.from(candidateNormMap.values()))
    );
    const jobNorm = Math.sqrt(
      sumSqWeights(Array.from(jobNormMap.values()))
    );
    const matchedSq = sumSqWeights(matchedSkills);
    const cosine =
      candNorm > 0 && jobNorm > 0 ? matchedSq / (candNorm * jobNorm) : 0;

    // Weighted blend: 55% job coverage, 30% cosine vector overlap, 15% Jaccard
    skillScore = Math.min(
      Math.max(0.55 * coverage + 0.3 * cosine + 0.15 * jaccard, 0),
      1.0
    );
  }

  if (matchedSkills.length > 0) {
    reasons.push(
      `Matched ${matchedSkills.length} skill${
        matchedSkills.length > 1 ? 's' : ''
      }: ${matchedSkills.slice(0, 3).join(', ')}${
        matchedSkills.length > 3 ? ` (+${matchedSkills.length - 3} more)` : ''
      }`
    );
  }

  // =========================================================================
  // Component 2: Role Title Compatibility (Weight: 25%)
  // Bi-gram Token Dice overlap with stopword stripping and domain proximity
  // =========================================================================
  let roleScore = 0.75; // default if targetRoles is empty
  let bestMatchedRole = '';

  if (preferences.targetRoles && preferences.targetRoles.length > 0) {
    const jobTitleTokens = cleanRoleTokens(job.title);
    let maxSim = 0;

    for (const targetRole of preferences.targetRoles) {
      const targetTokens = cleanRoleTokens(targetRole);

      // 1. Bi-gram character Dice
      const charDice = computeBigramDice(targetRole, job.title);

      // 2. Token word Dice
      const tokenDice = computeTokenDice(targetTokens, jobTitleTokens);

      // 3. Domain semantic proximity (e.g. Fullstack to Frontend = 0.85)
      const proximity = getRoleProximity(targetRole, job.title);

      const combined = Math.max(charDice, tokenDice, proximity);
      if (combined > maxSim) {
        maxSim = combined;
        bestMatchedRole = targetRole;
      }
    }

    roleScore = Math.min(Math.max(maxSim, 0.05), 1.0);

    if (roleScore >= 0.82 && bestMatchedRole) {
      reasons.push(`Matches target role "${bestMatchedRole}"`);
    } else if (roleScore >= 0.65 && bestMatchedRole) {
      reasons.push(`Related role domain for "${bestMatchedRole}"`);
    }
  }

  // =========================================================================
  // Component 3: Seniority Level Compatibility (Weight: 15%)
  // Asymmetric 5x5 transition matrix (stretch = 0.82, overqualified = 0.88, severe flight risk = 0.15)
  // =========================================================================
  let levelScore = 0.75;
  const jobLevel = job.experienceLevel || 'mid';

  if (preferences.experienceLevels && preferences.experienceLevels.length > 0) {
    let maxLevelScore = 0;
    for (const candLevel of preferences.experienceLevels) {
      const matrixRow = SENIORITY_TRANSITION_MATRIX[candLevel];
      const score = matrixRow ? matrixRow[jobLevel] ?? 0.5 : 0.5;
      if (score > maxLevelScore) {
        maxLevelScore = score;
      }
    }
    levelScore = maxLevelScore;

    if (levelScore >= 0.95) {
      reasons.push(`Fits your ${jobLevel} seniority level`);
    } else if (levelScore >= 0.82) {
      reasons.push(`High-potential stretch opportunity (${jobLevel} level)`);
    }
  }

  // =========================================================================
  // Component 4: Compensation Compatibility (Weight: 15%)
  // Continuous trapezoidal overlap comparing preferences.minSalary to [job.salary.min, job.salary.max]
  // =========================================================================
  let salaryScore = 1.0;
  const minRequired = preferences.minSalary || 0;

  if (minRequired > 0) {
    let jobMin = job.salary?.min ?? null;
    let jobMax = job.salary?.max ?? null;

    if (!jobMin && !jobMax) {
      salaryScore = 0.75; // Neutral when salary not listed
    } else {
      // Normalize intervals to yearly
      let intervalMultiplier = 1;
      if (job.salary?.interval === 'hourly') {
        intervalMultiplier = 2080;
      } else if (job.salary?.interval === 'monthly') {
        intervalMultiplier = 12;
      }

      if (jobMin) jobMin *= intervalMultiplier;
      if (jobMax) jobMax *= intervalMultiplier;

      // Currency alignment
      const jobCurr = (job.salary?.currency || 'USD').toUpperCase();
      const prefCurr = (preferences.currency || 'USD').toUpperCase();
      let currencyRate = 1.0;
      if (jobCurr === 'INR' && prefCurr === 'USD') {
        currencyRate = 1 / 85;
      } else if (jobCurr === 'USD' && prefCurr === 'INR') {
        currencyRate = 85;
      }

      if (jobMin) jobMin *= currencyRate;
      if (jobMax) jobMax *= currencyRate;

      const sMin = jobMin || (jobMax ? jobMax * 0.75 : minRequired);
      const sMax = jobMax || (jobMin ? jobMin * 1.35 : minRequired * 1.3);

      // Continuous Trapezoidal Function:
      if (minRequired <= sMin) {
        // Exceeds target minimum
        salaryScore = 1.0;
        const formatted = new Intl.NumberFormat('en-US', {
          style: 'currency',
          currency: prefCurr,
          maximumFractionDigits: 0,
        }).format(sMin);
        reasons.push(`Salary starting at ${formatted} exceeds your minimum`);
      } else if (minRequired <= sMax) {
        // Within the band: smooth linear trapezoid from 1.0 down to 0.80
        const t = (minRequired - sMin) / (sMax - sMin);
        salaryScore = 1.0 - 0.2 * t;
        reasons.push('Salary range overlaps your compensation target');
      } else if (minRequired <= sMax * 1.25) {
        // Negotiation tolerance band: continuous descent from 0.80 down to 0.25
        const t = (minRequired - sMax) / (sMax * 0.25);
        salaryScore = 0.8 - 0.55 * Math.pow(t, 1.2);
      } else {
        // Severe deficit: continuous exponential falloff
        const excess = (minRequired - sMax * 1.25) / sMax;
        salaryScore = Math.max(0.05, 0.25 * Math.exp(-2.5 * excess));
      }
    }
  }

  // =========================================================================
  // Component 5: Work Setup Compatibility (Weight: 10%)
  // Remote-only preference enforcement and geo compatibility
  // =========================================================================
  let setupScore = 0.75;
  const isJobRemote =
    job.workSetup === 'remote' || job.location?.isRemoteEligible;

  if (preferences.remoteOnly) {
    if (isJobRemote) {
      setupScore = 1.0;
      reasons.push('100% Remote flexibility');
    } else if (job.workSetup === 'hybrid') {
      setupScore = 0.2;
    } else {
      setupScore = 0.05;
    }
  } else {
    if (
      preferences.workSetups &&
      preferences.workSetups.includes(job.workSetup)
    ) {
      setupScore = 1.0;
      if (job.workSetup === 'remote') {
        reasons.push('100% Remote flexibility');
      } else {
        reasons.push(`Preferred ${job.workSetup} work setup`);
      }
    } else if (isJobRemote) {
      setupScore = 0.85;
      reasons.push('Remote flexibility available');
    } else if (job.workSetup === 'hybrid') {
      setupScore = 0.5;
    } else {
      setupScore = 0.3;
    }
  }

  // Geo compatibility
  let geoScore = 1.0;
  if (!isJobRemote && preferences.preferredLocations?.length) {
    const jobLocCity = job.location?.city?.toLowerCase() || '';
    const jobLocState = job.location?.state?.toLowerCase() || '';
    const jobLocCountry = job.location?.country?.toLowerCase() || '';

    const hasCityMatch = preferences.preferredLocations.some((loc) => {
      const l = loc.toLowerCase();
      return (
        (jobLocCity && jobLocCity.includes(l)) ||
        (jobLocState && jobLocState.includes(l)) ||
        l.includes(jobLocCity)
      );
    });

    const hasCountryMatch = preferences.preferredLocations.some((loc) => {
      const l = loc.toLowerCase();
      return jobLocCountry && (jobLocCountry.includes(l) || l.includes(jobLocCountry));
    });

    if (hasCityMatch) {
      geoScore = 1.0;
    } else if (hasCountryMatch) {
      geoScore = 0.65;
    } else {
      geoScore = 0.15;
    }
  }

  const workScore = isJobRemote
    ? setupScore
    : 0.65 * setupScore + 0.35 * geoScore;

  // =========================================================================
  // Multi-Criteria Utility Aggregation & Calibration
  // Dimension Weights: Skill 35%, Role 25%, Level 15%, Salary 15%, Work 10%
  // =========================================================================
  let rawUtility =
    0.35 * skillScore +
    0.25 * roleScore +
    0.15 * levelScore +
    0.15 * salaryScore +
    0.1 * workScore;

  // Strict constraint penalization
  if (preferences.remoteOnly && job.workSetup === 'on-site') {
    rawUtility = Math.min(rawUtility, 0.2);
  } else if (preferences.strictMatching) {
    const minDim = Math.min(
      skillScore,
      roleScore,
      levelScore,
      salaryScore,
      workScore
    );
    if (minDim < 0.2) {
      rawUtility *= 0.75 + 0.25 * (minDim / 0.2);
    }
  }

  const finalScore = calibrateSigmoid(rawUtility);

  return {
    score: finalScore,
    reasons:
      reasons.length > 0
        ? reasons
        : ['General algorithmic match based on profile preferences'],
    breakdown: {
      skillScore: Math.round(skillScore * 100),
      roleScore: Math.round(roleScore * 100),
      levelScore: Math.round(levelScore * 100),
      salaryScore: Math.round(salaryScore * 100),
      workScore: Math.round(workScore * 100),
      matchedSkills,
      missingSkills,
    },
  };
}
