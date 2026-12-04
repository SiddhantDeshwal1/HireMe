import type { AuthUser } from '@/types/job';
import { resolveBackendUrl } from '@/lib/backendUrl';

const TOKEN_KEY = 'hireme_access_token_v1';
const AUTH_TIMEOUT_MS = 15000;
const AUTH_RETRY_DELAY_MS = 300;
let sessionToken: string | null = null;

function getApiBase(): string {
  return `${resolveBackendUrl()}/api/v1`;
}

export function getAccessToken(): string | null {
  if (typeof window === 'undefined') return null;
  try {
    return sessionToken ?? localStorage.getItem(TOKEN_KEY);
  } catch {
    return sessionToken;
  }
}

export function clearAccessToken(): void {
  sessionToken = null;
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {}
}

export function authHeaders(): Record<string, string> {
  const token = getAccessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function restoreSession(): Promise<AuthUser | null> {
  if (!getAccessToken()) return null;
  const response = await fetch(`${getApiBase()}/auth/me`, {
    headers: authHeaders(),
    signal: AbortSignal.timeout(5000),
  });
  if (response.status === 401) {
    clearAccessToken();
    return null;
  }
  if (!response.ok) throw new Error('Could not restore your session. Sign in again.');
  const body = await response.json();
  return body.user as AuthUser;
}

export async function authenticateAccount(
  mode: 'login' | 'register',
  username: string,
  password: string,
): Promise<AuthUser> {
  const url = `${getApiBase()}/auth/${mode}`;
  const payload = JSON.stringify({ username: username.trim().toLowerCase(), password });

  let response: Response | undefined;
  let lastError: unknown;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: payload,
        signal: AbortSignal.timeout(AUTH_TIMEOUT_MS),
      });
      break;
    } catch (err) {
      lastError = err;
      if (attempt === 0) {
        await new Promise((resolve) => setTimeout(resolve, AUTH_RETRY_DELAY_MS));
      }
    }
  }

  if (!response) {
    const isTimeout =
      lastError instanceof Error &&
      (lastError.name === 'TimeoutError' || lastError.name === 'AbortError');
    throw new Error(
      isTimeout
        ? 'Could not reach the sign-in service in time. Please try again.'
        : 'Could not reach the sign-in service. Check your connection and try again.',
    );
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Could not sign in. Please try again.');
  }
  const body = await response.json();
  if (!body.accessToken || !body.user?.username) {
    throw new Error('The sign-in service returned an incomplete response. Please try again.');
  }
  sessionToken = body.accessToken;
  try {
    localStorage.setItem(TOKEN_KEY, body.accessToken);
  } catch {}
  return body.user as AuthUser;
}
