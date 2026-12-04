import { authHeaders } from '@/lib/auth';
import { resolveBackendUrl } from '@/lib/backendUrl';

export interface DiagnosticIssue {
  code: string;
  message: string;
}

export interface DocumentReadabilityReport {
  status: 'pass' | 'warning' | 'missing';
  text_extracted: boolean;
  email_detected: boolean;
  encoding_clean: boolean;
  char_count?: number;
  issues: DiagnosticIssue[];
}

export interface HireMeResumeCoverageMetric {
  percentage: number;
  present_count: number;
  omitted_count: number;
  unconfirmed_count: number;
  missing_count: number;
  total_skills: number;
  ratio: string;
  present?: string[];
  omitted?: string[];
  unconfirmed?: string[];
  missing?: string[];
}

export interface RequirementCoverageReport {
  hireme_resume_coverage: HireMeResumeCoverageMetric | number;
  present: string[];
  omitted: string[];
  unconfirmed: string[];
  missing: string[];
  issues: DiagnosticIssue[];
}

export interface WritingQualityReport {
  word_count: number;
  action_verbs: string[];
  action_verb_count?: number;
  quantifiable_metrics: string[];
  metrics_count?: number;
  issues: DiagnosticIssue[];
}

export interface DiagnosticReports {
  document_readability: DocumentReadabilityReport;
  requirement_coverage: RequirementCoverageReport;
  writing_quality: WritingQualityReport;
}

export interface ResumePreparation {
  jobId: string;
  jobTitle: string;
  originalResumeText: string;
  draftText: string;
  selectedFacts: Array<{ factId: string; kind: string; title: string; description: string; matchedSkills: string[] }>;
  coverage: { present: string[]; omitted: string[]; unconfirmed: string[]; missing: string[] };
  hireme_resume_coverage?: HireMeResumeCoverageMetric;
  diagnostics: DiagnosticReports | DiagnosticIssue[];
  limitations: string[];
}

export interface ResumeVersion {
  id: string;
  jobId: string;
  jobTitle: string;
  reviewedText: string;
  template: 'classic' | 'compact';
  suggestedFactIds: string[];
  createdAt: string;
}

export interface LibraryResume {
  id: string;
  fileName: string;
  resumeText: string;
  extractedSkills: string[];
  languages?: string[];
  frameworks?: string[];
  experienceYears?: number | null;
  inferredSeniority?: string | null;
  suggestedRoles?: string[];
  source?: string;
  isPrimary?: boolean;
  createdAt: string;
  updatedAt?: string;
}

export interface AnalyzerChatMessage {
  role: 'user' | 'assistant';
  content: string;
}

export interface ResumeAnalyzerCorrection {
  issue?: string;
  before?: string;
  after?: string;
  suggestion?: string;
}

export interface ResumeAnalyzerStructuredAudit {
  readabilityMistakes?: string[];
  writingIssues?: string[];
  missingMetrics?: string[];
  weakVerbs?: string[];
  matchedSkills?: string[];
  missingSkills?: string[];
  keywordGaps?: string[];
  concreteCorrections?: Array<ResumeAnalyzerCorrection | string>;
  overallScore?: number | null;
  summary?: string;
}

export interface ResumeAnalyzerChatRequest {
  resumeId: string;
  targetRoleOrJd: string;
  message?: string;
  history?: AnalyzerChatMessage[];
  resumeText?: string;
}

export interface ResumeAnalyzerChatResponse {
  reply: string;
  analysis?: ResumeAnalyzerStructuredAudit | null;
  structured?: ResumeAnalyzerStructuredAudit | null;
  mistakes?: string[];
  corrections?: string[];
  skillGaps?: string[];
  matchedSkills?: string[];
  suggestedPrompts?: string[];
  mode?: string;
}

const getApiRoot = () => `${resolveBackendUrl()}/api/v1`;
const getResumeBase = () => `${getApiRoot()}/resumes`;

async function resumeError(response: Response): Promise<Error> {
  const payload = await response.json().catch(() => ({}));
  return new Error(typeof payload.detail === 'string' ? payload.detail : `Resume request failed (${response.status}).`);
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === 'string' && item.trim().length > 0);
}

function normalizeLibraryResume(raw: Record<string, unknown>, index = 0): LibraryResume {
  const id = String(raw.id ?? raw.resumeId ?? `resume-${index}`);
  const fileName = String(raw.name ?? raw.fileName ?? raw.filename ?? 'Saved Resume');
  const resumeText = String(raw.resumeText ?? raw.text ?? raw.content ?? '');
  const extractedSkills = asStringArray(raw.extractedSkills ?? raw.resumeSkills ?? raw.skills);
  return {
    id,
    fileName,
    resumeText,
    extractedSkills,
    languages: asStringArray(raw.languages),
    frameworks: asStringArray(raw.frameworks),
    experienceYears: typeof raw.experienceYears === 'number' ? raw.experienceYears : null,
    inferredSeniority: typeof raw.inferredSeniority === 'string' ? raw.inferredSeniority : null,
    suggestedRoles: asStringArray(raw.suggestedRoles),
    source: typeof raw.source === 'string' ? raw.source : undefined,
    isPrimary: Boolean(raw.isPrimary ?? raw.primary),
    createdAt: typeof raw.createdAt === 'string' ? raw.createdAt : typeof raw.updatedAt === 'string' ? raw.updatedAt : new Date().toISOString(),
    updatedAt: typeof raw.updatedAt === 'string' ? raw.updatedAt : undefined,
  };
}

export async function fetchResumeLibrary(signal?: AbortSignal): Promise<LibraryResume[]> {
  const response = await fetch(`${getResumeBase()}/library`, {
    headers: authHeaders(),
    cache: 'no-store',
    signal,
  });
  if (response.status === 404) {
    // Graceful fallback if the library route is not mounted yet: read primary resume from profile.
    const profileRes = await fetch(`${getApiRoot()}/user/profile`, {
      headers: authHeaders(),
      cache: 'no-store',
      signal,
    });
    if (!profileRes.ok) return [];
    const profile = (await profileRes.json().catch(() => null)) as Record<string, unknown> | null;
    if (!profile || (!profile.resumeText && !profile.resumeFileName)) return [];
    return [
      normalizeLibraryResume({
        id: 'profile-primary',
        fileName: profile.resumeFileName || 'Primary Resume',
        resumeText: profile.resumeText || '',
        extractedSkills: profile.resumeSkills || [],
        experienceYears: profile.yearsOfExperience ?? null,
        source: 'profile',
        isPrimary: true,
        createdAt: profile.updatedAt || new Date().toISOString(),
      }),
    ];
  }
  if (!response.ok) throw await resumeError(response);
  const payload = (await response.json()) as Record<string, unknown> | unknown[];
  const list = Array.isArray(payload)
    ? payload
    : Array.isArray(payload.resumes)
      ? payload.resumes
      : Array.isArray(payload.data)
        ? payload.data
        : [];
  return list
    .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
    .map((item, idx) => normalizeLibraryResume(item, idx));
}

export async function uploadLibraryResume(file: File): Promise<LibraryResume> {
  const formData = new FormData();
  formData.append('file', file);

  let response = await fetch(`${getResumeBase()}/library/upload`, {
    method: 'POST',
    headers: authHeaders(),
    body: formData,
  });

  if (response.status === 404 || response.status === 405) {
    response = await fetch(`${getApiRoot()}/resume/upload`, {
      method: 'POST',
      headers: authHeaders(),
      body: formData,
    });
  }

  if (!response.ok) throw await resumeError(response);
  const payload = (await response.json()) as Record<string, unknown>;
  const item = (payload.resume ?? payload.data ?? payload) as Record<string, unknown>;
  return normalizeLibraryResume({
    ...item,
    fileName: item.fileName ?? item.name ?? payload.fileName ?? file.name,
    extractedSkills: item.extractedSkills ?? item.resumeSkills ?? payload.extractedSkills,
  });
}

export async function pasteLibraryResume(input: {
  resumeText: string;
  fileName?: string;
}): Promise<LibraryResume> {
  const cleanLabel = input.fileName?.trim() || 'Pasted Resume';
  let response = await fetch(`${getResumeBase()}/library/paste`, {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: cleanLabel,
      resumeText: input.resumeText,
    }),
  });

  if (response.status === 404 || response.status === 405) {
    response = await fetch(`${getApiRoot()}/resume/parse`, {
      method: 'POST',
      headers: { ...authHeaders(), 'Content-Type': 'application/json' },
      body: JSON.stringify({
        resumeText: input.resumeText,
        fileName: cleanLabel,
      }),
    });
  }

  if (!response.ok) throw await resumeError(response);
  const payload = (await response.json()) as Record<string, unknown>;
  const item = (payload.resume ?? payload.data ?? payload) as Record<string, unknown>;
  return normalizeLibraryResume({
    ...item,
    fileName: item.fileName ?? item.name ?? payload.fileName ?? cleanLabel,
    resumeText: item.resumeText ?? input.resumeText,
    extractedSkills: item.extractedSkills ?? item.resumeSkills ?? payload.extractedSkills,
  });
}

export async function deleteLibraryResume(id: string): Promise<void> {
  const response = await fetch(`${getResumeBase()}/library/${encodeURIComponent(id)}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!response.ok) throw await resumeError(response);
}

function mapBackendAudit(rawAudit: unknown): ResumeAnalyzerStructuredAudit | null {
  if (!rawAudit || typeof rawAudit !== 'object') return null;
  const audit = rawAudit as Record<string, unknown>;

  // If already in ResumeAnalyzerStructuredAudit shape
  if (
    'readabilityMistakes' in audit ||
    'concreteCorrections' in audit ||
    'matchedSkills' in audit
  ) {
    return audit as ResumeAnalyzerStructuredAudit;
  }

  const readability = (audit.readability as Record<string, unknown> | undefined) ?? {};
  const writingQuality = (audit.writingQuality as Record<string, unknown> | undefined) ?? {};
  const gapAnalysis = (audit.gapAnalysis as Record<string, unknown> | undefined) ?? {};

  const rIssues = Array.isArray(readability.issues)
    ? readability.issues
        .map((i) => (i && typeof i === 'object' ? String((i as Record<string, unknown>).message ?? '') : ''))
        .filter(Boolean)
    : [];
  const wIssues = Array.isArray(writingQuality.issues)
    ? writingQuality.issues
        .map((i) => (i && typeof i === 'object' ? String((i as Record<string, unknown>).message ?? '') : ''))
        .filter(Boolean)
    : [];

  const weakPhrases = Array.isArray(writingQuality.weakPhrases)
    ? Array.from(
        new Set(
          writingQuality.weakPhrases
            .map((w) => (w && typeof w === 'object' ? String((w as Record<string, unknown>).phrase ?? '') : ''))
            .filter(Boolean),
        ),
      )
    : [];

  const lineFixes = Array.isArray(writingQuality.lineFixes)
    ? writingQuality.lineFixes
        .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === 'object'))
        .map((f) => ({
          issue: typeof f.issue === 'string' ? f.issue : undefined,
          before: typeof f.originalLine === 'string' ? f.originalLine : undefined,
          suggestion: typeof f.suggestion === 'string' ? f.suggestion : undefined,
        }))
    : [];

  const missingMetrics = lineFixes
    .filter((f) => f.issue?.toLowerCase().includes('metric') && f.before)
    .map((f) => f.before as string);

  return {
    readabilityMistakes: rIssues,
    writingIssues: wIssues,
    missingMetrics,
    weakVerbs: weakPhrases,
    matchedSkills: asStringArray(gapAnalysis.matchedSkills),
    missingSkills: asStringArray(gapAnalysis.missingSkills),
    keywordGaps: asStringArray(gapAnalysis.missingKeywords),
    concreteCorrections: lineFixes,
    overallScore: typeof gapAnalysis.coveragePercent === 'number' ? gapAnalysis.coveragePercent : null,
  };
}

export async function chatResumeAnalyzer(
  input: ResumeAnalyzerChatRequest,
  signal?: AbortSignal,
): Promise<ResumeAnalyzerChatResponse> {
  const messages: AnalyzerChatMessage[] = [
    ...(input.history ?? []),
    ...(input.message?.trim() ? [{ role: 'user' as const, content: input.message.trim() }] : []),
  ];

  const response = await fetch(`${getResumeBase()}/analyzer/chat`, {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({
      resumeId: input.resumeId,
      targetRoleOrJd: input.targetRoleOrJd,
      messages,
    }),
    signal,
  });
  if (!response.ok) throw await resumeError(response);
  const payload = (await response.json()) as Record<string, unknown>;
  const reply = String(payload.reply ?? payload.answer ?? payload.message ?? payload.content ?? '');
  const mappedAudit = mapBackendAudit(payload.audit ?? payload.analysis ?? payload.structured);

  return {
    reply,
    analysis: mappedAudit,
    structured: mappedAudit,
    mistakes: asStringArray(payload.mistakes),
    corrections: asStringArray(payload.corrections),
    skillGaps: asStringArray(payload.skillGaps),
    matchedSkills: asStringArray(payload.matchedSkills),
    suggestedPrompts: asStringArray(payload.suggestedPrompts),
    mode: typeof payload.mode === 'string' ? payload.mode : undefined,
  };
}

export async function saveResumeVersion(input: {
  jobId: string; reviewedText: string; template: 'classic' | 'compact'; reviewed: boolean;
}): Promise<ResumeVersion> {
  const response = await fetch(`${getResumeBase()}/versions`, {
    method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  if (!response.ok) throw await resumeError(response);
  return response.json();
}

export async function listResumeVersions(jobId?: string): Promise<ResumeVersion[]> {
  const query = jobId ? `?jobId=${encodeURIComponent(jobId)}` : '';
  const response = await fetch(`${getResumeBase()}/versions${query}`, { headers: authHeaders() });
  if (!response.ok) throw await resumeError(response);
  const result: { versions: ResumeVersion[] } = await response.json();
  return result.versions;
}

export async function downloadResumeVersion(version: ResumeVersion, format: 'pdf' | 'docx'): Promise<void> {
  const response = await fetch(`${getResumeBase()}/versions/${encodeURIComponent(version.id)}/export?format=${format}`, { headers: authHeaders() });
  if (!response.ok) throw await resumeError(response);
  const url = URL.createObjectURL(await response.blob());
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `hireme-${version.id}.${format}`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function updateApplicationEvidence(appId: string, input: {
  tier: 'employer_page_opened' | 'user_reported' | 'confirmation_verified';
  confirmationText?: string;
  confirmationNotes?: string;
}): Promise<unknown> {
  const response = await fetch(`${getResumeBase()}/applications/${encodeURIComponent(appId)}/evidence`, {
    method: 'PATCH', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify(input),
  });
  if (!response.ok) throw await resumeError(response);
  const result: { application: unknown } = await response.json();
  return result.application;
}

export async function linkApplicationResume(appId: string, versionId: string): Promise<unknown> {
  const response = await fetch(`${getResumeBase()}/applications/${encodeURIComponent(appId)}/resume`, {
    method: 'PATCH', headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ versionId }),
  });
  if (!response.ok) throw await resumeError(response);
  const result: { application: unknown } = await response.json();
  return result.application;
}

export async function prepareResume(jobId: string, signal?: AbortSignal): Promise<ResumePreparation> {
  const response = await fetch(`${getResumeBase()}/prepare`, {
    method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ jobId }), signal,
  });
  if (!response.ok) {
    if (response.status === 401) throw new Error('Sign in again to prepare your resume.');
    if (response.status === 404) throw new Error('This job could not be found. Choose a current listing from Explore.');
    throw new Error('Your resume could not be prepared. Please try again.');
  }
  return response.json();
}
