import { authHeaders } from '@/lib/auth';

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

const RESUME_BASE = `${process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000'}/api/v1/resumes`;

async function resumeError(response: Response): Promise<Error> {
  const payload = await response.json().catch(() => ({}));
  return new Error(typeof payload.detail === 'string' ? payload.detail : `Resume request failed (${response.status}).`);
}

export async function saveResumeVersion(input: {
  jobId: string; reviewedText: string; template: 'classic' | 'compact'; reviewed: boolean;
}): Promise<ResumeVersion> {
  const response = await fetch(`${RESUME_BASE}/versions`, {
    method: 'POST', headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  });
  if (!response.ok) throw await resumeError(response);
  return response.json();
}

export async function listResumeVersions(jobId?: string): Promise<ResumeVersion[]> {
  const query = jobId ? `?jobId=${encodeURIComponent(jobId)}` : '';
  const response = await fetch(`${RESUME_BASE}/versions${query}`, { headers: authHeaders() });
  if (!response.ok) throw await resumeError(response);
  const result: { versions: ResumeVersion[] } = await response.json();
  return result.versions;
}

export async function downloadResumeVersion(version: ResumeVersion, format: 'pdf' | 'docx'): Promise<void> {
  const response = await fetch(`${RESUME_BASE}/versions/${encodeURIComponent(version.id)}/export?format=${format}`, { headers: authHeaders() });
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
  const response = await fetch(`${RESUME_BASE}/applications/${encodeURIComponent(appId)}/evidence`, {
    method: 'PATCH', headers: { ...authHeaders(), 'Content-Type': 'application/json' }, body: JSON.stringify(input),
  });
  if (!response.ok) throw await resumeError(response);
  const result: { application: unknown } = await response.json();
  return result.application;
}

export async function linkApplicationResume(appId: string, versionId: string): Promise<unknown> {
  const response = await fetch(`${RESUME_BASE}/applications/${encodeURIComponent(appId)}/resume`, {
    method: 'PATCH', headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ versionId }),
  });
  if (!response.ok) throw await resumeError(response);
  const result: { application: unknown } = await response.json();
  return result.application;
}

export async function prepareResume(jobId: string, signal?: AbortSignal): Promise<ResumePreparation> {
  const response = await fetch(`${process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000'}/api/v1/resumes/prepare`, {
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
