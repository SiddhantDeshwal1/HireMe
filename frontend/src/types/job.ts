export type WorkSetup = 'remote' | 'hybrid' | 'on-site';
export type JobType = 'full-time' | 'contract' | 'internship' | 'part-time';
export type ExperienceLevel = 'entry' | 'mid' | 'senior' | 'lead' | 'executive';

export type SupportedCurrency = 'USD' | 'EUR' | 'GBP' | 'INR' | 'CAD' | 'AUD' | 'SGD' | string;
export type Currency = SupportedCurrency;
export type DegreeType = 'Associate' | 'Bachelors' | 'Masters' | 'Ph.D.';
export type GraduationBatch = '2024' | '2025' | '2026' | '2027' | '2028+';
export type EmploymentType = 'Full-time' | 'Part-time' | 'Temporary' | 'Intern';
export type WorkArrangement = 'Remote' | 'Hybrid' | 'Onsite';
export type CompensationType = 'base' | 'total_compensation' | 'ote';

export interface SalaryRange {
  min: number | null;
  max: number | null;
  currency: string;
  interval: 'yearly' | 'monthly' | 'hourly' | string;
  isEstimated: boolean;
  isPayDisclosed?: boolean;
  compensationType?: CompensationType;
}

export interface JobSource {
  platform: 'amazon' | 'google' | 'microsoft' | 'meta' | 'netflix' | 'rubrik' | 'uber' | 'linkedin' | 'greenhouse' | 'lever' | 'workday' | 'company_site' | 'other' | string;
  url: string;
  sourceJobId: string;
  scrapedAt: string;
}

export interface JobPosting {
  /** Offline examples must stay visibly separate from live listings. */
  isSampleData?: boolean;
  id: string;
  slug: string;
  title: string;
  company: {
    id: string;
    name: string;
    logoUrl: string | null;
    websiteUrl: string | null;
    isVerified: boolean;
    domain: string;
  };
  location: {
    city: string | null;
    state: string | null;
    country: string;
    isRemoteEligible: boolean;
  };
  workSetup: WorkSetup;
  jobType: JobType;
  experienceLevel: ExperienceLevel;
  salary: SalaryRange;
  descriptionHtml?: string;
  descriptionMarkdown: string;
  skills: string[];
  sources: JobSource[];
  matchScore?: number;
  matchReasons?: string[];
  postedAt: string; // ISO 8601
  updatedAt: string;
  isDead: boolean;
  reportCount: number;
  applyUrl: string;
  benefits?: string[];
  resumeMatchScore?: number;
  resumeMatchLevel?: string;
  matchedResumeSkills?: string[];
  officialJobId?: string;
  minExperience?: number | null;
  maxExperience?: number | null;
  min_experience?: number | null;
  max_experience?: number | null;
  minExp?: number | null;
  maxExp?: number | null;
  minYears?: number | null;
  maxYears?: number | null;
  experienceYears?: number | null;
  experienceRange?: string;
  studentEligible?: boolean;
  isStudentEligible?: boolean;
  studentFriendly?: boolean;
  targetGraduationYears?: number[] | string[];
  graduationYears?: number[] | string[];
  acceptedDegrees?: DegreeType[];
  degreeRequirements?: string[];
  employmentType?: EmploymentType;
  workArrangement?: WorkArrangement;
  basicQualifications?: string[] | string;
  preferredQualifications?: string[] | string;
  compensationType?: CompensationType;
}

export interface UserPreferences {
  targetRoles: string[];
  experienceLevels: ExperienceLevel[];
  workSetups: WorkSetup[];
  jobTypes: JobType[];
  preferredLocations: string[];
  minSalary: number;
  currency: Currency;
  primaryTechStack: string[];
  remoteOnly: boolean;
  maxPostingAgeDays: number;
  strictMatching: boolean;
}

export interface AuthUser {
  id: string;
  username: string;
  name: string;
  email: string;
  role: 'admin' | 'user';
  onboardingCompleted: boolean;
}

export interface UserProfile {
  id: string;
  email: string;
  name: string;
  avatarUrl: string | null;
  onboardingCompleted: boolean;
  preferences: UserPreferences;
  savedJobIds: string[];
  reportedJobIds: string[];
  createdAt: string;
  updatedAt: string;
}

export interface BestProject {
  title: string;
  skills: string[];
  link: string;
  description: string;
}

export interface UserProfileDashboard {
  id: string;
  username: string;
  firstName: string;
  lastName: string;
  email: string;
  phone: string;
  telegramChatId?: string;
  location: string;
  citizenship: string;
  workAuthorization: string;
  currentTitle: string;
  yearsOfExperience: number;
  linkedinUrl: string;
  githubUrl: string;
  portfolioUrl: string;
  leetcodeUrl?: string;
  codeforcesUrl?: string;
  bestProjects?: BestProject[];
  visaSponsorship?: string;
  militaryVeteranStatus?: string;
  governmentEmployee?: string;
  gender?: string;
  raceEthnicity?: string;
  disabilityStatus?: string;
  resumeFileName: string;
  resumeText: string;
  resumeSkills: string[];
  preferences?: UserPreferences;
  updatedAt?: string;
}

export interface CompanyOption {
  name: string;
  count: number;
}

export interface JobFilters {
  searchQuery: string;
  datePosted: 'all' | '24h' | '7d' | '30d';
  workSetups: WorkSetup[];
  jobTypes: JobType[];
  experienceLevels: ExperienceLevel[];
  minSalary: number;
  sortBy: 'relevant' | 'newest' | 'salary';
  page: number;
  limit?: number;
  companies?: string[];
  matchResume?: boolean;
  resumeSkills?: string[];
  experienceRange?: [number, number];
  minExperience?: number;
  maxExperience?: number;
  includeUnmentionedExp?: boolean;
  isStudent?: boolean;
  studentCriteriaOptional?: boolean;
  studentOptional?: boolean;
  strictStudentMatching?: boolean;
  graduationYears?: GraduationBatch[] | string[];
  gradYears?: number[] | string[];
  degrees?: DegreeType[] | string[];
  maxSalary?: number;
  currency?: SupportedCurrency;
  selectedCurrency?: SupportedCurrency;
  includeNoSalary?: boolean;
  includePayNotMentioned?: boolean;
  includeUnmentionedSalary?: boolean;
  locations?: string[];
  remoteEligible?: boolean;
  skills?: string[];
  organisations?: string[];
  employmentTypes?: EmploymentType[] | string[];
  workArrangements?: WorkArrangement[] | string[];
  compensationType?: CompensationType;
}

export interface PaginationDetails {
  page: number;
  limit: number;
  totalMatching: number;
  totalPages: number;
  hasNextPage: boolean;
  hasPrevPage: boolean;
  nextCursor?: string | null;
  hasMore?: boolean;
  duplicatesMergedCount?: number;
}

export interface PaginatedResponse<T> {
  data: T[];
  pagination: PaginationDetails;
  fromCache?: boolean;
  isMockData?: boolean;
}

export interface ScraperLog {
  timestamp: string;
  level: string;
  message: string;
  company?: string;
}

export interface ActiveSiteStatus {
  url: string;
  company: string;
  status: string;
  lastScrapedAt: string | null;
  lastNewJobs: number;
  totalFound: number;
  durationMs: number;
  totalInDb: number;
}

export interface AdminScraperStatus {
  isScrapingNow: boolean;
  lastSync: string | null;
  nextSync: string | null;
  secondsUntilNextSync: number;
  totalScrapedAllTime: number;
  lastCycleNewJobs?: number;
  activeSitesCount: number;
  activeSites: ActiveSiteStatus[];
  recentLogs: ScraperLog[];
}

export interface ResumeAnalysisResult {
  success: boolean;
  fileName: string;
  extractedSkills: string[];
  languages: string[];
  frameworks: string[];
  experienceYears: number | null;
  inferredSeniority: string;
  suggestedRoles: string[];
  profile: UserProfileDashboard;
}

export interface JobApplication {
  id: string;
  username: string;
  job_id: string;
  job_title: string;
  company_name: string;
  company_logo_url: string;
  apply_url: string;
  status: 'preparing' | 'applied' | 'screening' | 'interviewing' | 'offer' | 'accepted' | 'rejected' | 'withdrawn' | 'closed' | 'not_applied' | 'offered';
  applied_at: string;
  notes?: string;
}

export type ChatRole = 'user' | 'assistant';

export interface ChatMessageItem {
  id: string;
  role: ChatRole;
  content: string;
  createdAt: string;
  isStreaming?: boolean;
  isError?: boolean;
}

export interface ChatJobContextPayload {
  id?: string;
  title: string;
  companyName: string;
  companyDomain?: string;
  location?: string;
  workSetup?: string;
  jobType?: string;
  experienceLevel?: string;
  minExperience?: number | null;
  maxExperience?: number | null;
  salaryMin?: number | null;
  salaryMax?: number | null;
  salaryCurrency?: string;
  salaryInterval?: string;
  isPayDisclosed?: boolean;
  skills: string[];
  matchScore?: number | null;
  descriptionExcerpt?: string;
}

export interface ChatCandidateContextPayload {
  skills: string[];
  yearsOfExperience?: number | null;
  targetRoles: string[];
  experienceLevels: string[];
  workSetups: string[];
  preferredLocations: string[];
  minSalary?: number | null;
  currency: string;
}

export interface ChatRequestPayload {
  messages: { role: ChatRole; content: string }[];
  jobContext?: ChatJobContextPayload | null;
  candidateContext?: ChatCandidateContextPayload | null;
  includeJobContext?: boolean;
}

export interface ChatStatusResponse {
  configured: boolean;
  provider: string;
  model: string;
  baseUrl?: string;
  streamingSupported: boolean;
}



