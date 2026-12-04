const DEFAULT_BACKEND_URL = 'http://localhost:8000';

/**
 * Resolve the backend base URL for browser and SSR contexts.
 * If NEXT_PUBLIC_BACKEND_URL points to localhost/127.0.0.1 while the browser
 * is loaded from another hostname (e.g. LAN IP), rewrite the host to match
 * window.location.hostname on the configured backend port.
 */
export function resolveBackendUrl(): string {
  const configured = (process.env.NEXT_PUBLIC_BACKEND_URL ?? DEFAULT_BACKEND_URL).replace(/\/+$/, '');
  if (typeof window === 'undefined' || !window.location?.hostname) {
    return configured;
  }

  try {
    const parsed = new URL(configured);
    const browserHost = window.location.hostname;
    const isConfiguredLocal = parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1';
    if (isConfiguredLocal && browserHost && parsed.hostname !== browserHost) {
      parsed.hostname = browserHost;
      return parsed.toString().replace(/\/+$/, '');
    }
  } catch {
    // Keep configured string if URL parsing fails
  }
  return configured;
}
