import { authHeaders } from '@/lib/auth';

const API_BASE = `${process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000'}/api/v1/user`;

export type AlertChannel = 'none' | 'email' | 'telegram';
export type SavedSearch = {
  id: string;
  name: string;
  search_query: Record<string, string | number>;
  alert_channel: AlertChannel;
  is_active: boolean;
};
export type CompanyWatch = { id: string; company_name: string; company_domain: string; is_active: boolean };
export type AlertDestination = { channel: 'email' | 'telegram'; destination: string; verified: boolean };
export type AlertContactSettings = { email?: string; telegramChatId?: string };
export type AlertProviderStatus = { emailConfigured: boolean; telegramConfigured: boolean };

class AlertRequestError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method,
    headers: { ...authHeaders(), ...(body ? { 'Content-Type': 'application/json' } : {}) },
    body: body ? JSON.stringify(body) : undefined,
    cache: 'no-store',
    signal: AbortSignal.timeout(10000),
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new AlertRequestError(
      typeof payload.detail === 'string' ? payload.detail : 'The alert request failed.',
      response.status,
    );
  }
  return payload as T;
}

export async function fetchAlertSettings() {
  const [searches, watches, destinationsRes] = await Promise.all([
    request<{ data: SavedSearch[] }>('/saved-searches'),
    request<{ data: CompanyWatch[] }>('/company-watches'),
    request<{
      data: AlertDestination[];
      settings?: AlertContactSettings;
      providerStatus?: AlertProviderStatus;
    }>('/alert-destinations'),
  ]);

  let settings: AlertContactSettings = destinationsRes.settings ?? {};
  if (!destinationsRes.settings) {
    try {
      const profile = await request<{ email?: string; telegramChatId?: string }>('/profile');
      settings = {
        email: profile.email?.trim() || undefined,
        telegramChatId: profile.telegramChatId?.trim() || undefined,
      };
    } catch {
      settings = {};
    }
  }

  return {
    searches: searches.data,
    watches: watches.data,
    destinations: destinationsRes.data,
    settings,
    providerStatus: destinationsRes.providerStatus ?? {
      emailConfigured: true,
      telegramConfigured: true,
    },
  };
}

export async function saveAlertContactSettings(input: AlertContactSettings) {
  const payload: AlertContactSettings = {};
  if (input.email !== undefined) payload.email = input.email.trim();
  if (input.telegramChatId !== undefined) payload.telegramChatId = input.telegramChatId.trim();

  try {
    return await request<{ success?: boolean; settings?: AlertContactSettings }>(
      '/alert-destinations/sync-settings',
      'POST',
      payload,
    );
  } catch (err) {
    if (err instanceof AlertRequestError && (err.status === 404 || err.status === 405)) {
      return request('/profile', 'PUT', payload);
    }
    throw err;
  }
}

export async function createAlertSearch(input: {
  name: string;
  search_query: Record<string, string>;
  alert_channel: AlertChannel;
}) {
  return request('/saved-searches', 'POST', input);
}
export async function deleteAlertSearch(id: string) {
  return request(`/saved-searches/${encodeURIComponent(id)}`, 'DELETE');
}
export async function createAlertWatch(company_name: string) {
  return request('/company-watches', 'POST', { company_name });
}
export async function deleteAlertWatch(id: string) {
  return request(`/company-watches/${encodeURIComponent(id)}`, 'DELETE');
}
export async function requestDestinationVerification(channel: 'email' | 'telegram', destination: string) {
  return request('/alert-destinations/verification', 'POST', { channel, destination });
}
export async function confirmDestination(channel: 'email' | 'telegram', code: string) {
  return request('/alert-destinations/confirm', 'POST', { channel, code });
}
export async function deleteDestination(channel: 'email' | 'telegram') {
  return request(`/alert-destinations/${channel}`, 'DELETE');
}
export async function sendTestAlertEmail() {
  return request<{ success: boolean; message: string }>('/alert-destinations/test', 'POST');
}
