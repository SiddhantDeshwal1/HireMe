import { authHeaders } from '@/lib/auth';
import { resolveBackendUrl } from '@/lib/backendUrl';

export interface CareerFact {
  id: string;
  kind: 'skill' | 'project' | 'experience' | 'education' | 'certification';
  title: string;
  description: string;
  skills: string[];
  confirmed: boolean;
  company_name?: string | null;
  companyName?: string | null;
  role_title?: string | null;
  roleTitle?: string | null;
  start_date?: string | null;
  startDate?: string | null;
  end_date?: string | null;
  endDate?: string | null;
}
export interface CareerProfile {
  facts: CareerFact[];
  constraints: { country: string | null; requiresSponsorship: boolean | null; maxExperience: number | null };
  updatedAt?: string | null;
}
export interface JobAssessment {
  eligibility: { criterion: string; status: 'meets' | 'conflicts' | 'unknown' | 'needs_confirmation'; evidence: string | null; explanation: string }[];
  resumeCoverage: { present: string[]; omitted: string[]; unconfirmed: string[]; missing: string[] };
  assessedAt: string;
  sourceUrl?: string;
}
export interface ListingHistory {
  jobId: string;
  firstSeen: string | null;
  lastCheckedAt: string | null;
  events: { type: string; observedAt: string; sourceUrl: string; changedFields: string[] }[];
}
const getApiBase = () => `${resolveBackendUrl()}/api/v1`;

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${getApiBase()}${path}`, { ...options, headers: { ...authHeaders(), 'Content-Type': 'application/json' }, signal: options.signal ?? AbortSignal.timeout(15000) });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(response.status === 401 ? 'Sign in to access your career information.' : typeof body?.detail === 'string' ? body.detail : 'Could not complete the request. Please try again.');
  }
  return response.json() as Promise<T>;
}
export const fetchCareerProfile = (signal?: AbortSignal) => request<CareerProfile>('/career-profile', { signal });
export const saveCareerProfile = (profile: CareerProfile) => request<CareerProfile>('/career-profile', {
  method: 'PUT',
  body: JSON.stringify({
    facts: profile.facts.map(fact => ({ ...fact, skills: fact.skills.map(skill => skill.trim()).filter(Boolean) })),
    constraints: profile.constraints,
  }),
});
export const fetchJobAssessment = (id: string, signal?: AbortSignal) => request<JobAssessment>(`/jobs/${encodeURIComponent(id)}/assessment`, { signal });
export const fetchListingHistory = (id: string, signal?: AbortSignal) => request<ListingHistory>(`/jobs/${encodeURIComponent(id)}/history`, { signal });

export function safeSourceUrl(value: string | undefined): string | undefined {
  try { const url = new URL(value || ''); return ['http:', 'https:'].includes(url.protocol) ? url.href : undefined; } catch { return undefined; }
}
