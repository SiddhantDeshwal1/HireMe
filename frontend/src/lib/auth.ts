import type { AuthUser } from '@/types/job';

const API_BASE = `${process.env.NEXT_PUBLIC_BACKEND_URL ?? 'http://localhost:8000'}/api/v1`;
const TOKEN_KEY = 'hireme_access_token_v1';
let sessionToken: string | null = null;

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
  const response = await fetch(`${API_BASE}/auth/me`, {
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
  let response: Response;
  try {
    response = await fetch(`${API_BASE}/auth/${mode}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: username.trim().toLowerCase(), password }),
      signal: AbortSignal.timeout(10000),
    });
  } catch {
    throw new Error('Could not reach the sign-in service. Check your connection and try again.');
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
