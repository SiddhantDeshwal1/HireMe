import { authHeaders } from '@/lib/auth';

export interface CitationItem {
  url: string;
  title: string;
  excerpt: string;
}

export interface ResearchAnswer {
  answer: string;
  citations: CitationItem[];
  limitations: string[];
  mode: 'evidence' | 'llm_evidence';
}

export interface QuotaKindStatus {
  used: number;
  limit: number;
  remaining: number;
}

export interface ResearchQuotaSummary {
  chat: QuotaKindStatus;
  web: QuotaKindStatus;
  tailor: QuotaKindStatus;
}

export async function researchJob(jobId: string, question: string, signal?: AbortSignal): Promise<ResearchAnswer> {
  const response = await fetch(`${process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000'}/api/v1/research`, {
    method: 'POST',
    headers: { ...authHeaders(), 'Content-Type': 'application/json' },
    body: JSON.stringify({ jobId, question }),
    signal,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not load the research answer. Try again.');
  }
  return response.json() as Promise<ResearchAnswer>;
}

export async function fetchResearchQuota(signal?: AbortSignal): Promise<ResearchQuotaSummary | null> {
  try {
    const response = await fetch(`${process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000'}/api/v1/research/quota`, {
      headers: authHeaders(),
      signal,
    });
    if (!response.ok) return null;
    return response.json() as Promise<ResearchQuotaSummary>;
  } catch {
    return null;
  }
}
