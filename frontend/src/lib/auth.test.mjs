import test, { beforeEach, after } from 'node:test';
import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { existsSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcDir = path.resolve(__dirname, '..');

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.startsWith('@/')) {
      const base = path.join(srcDir, specifier.slice(2));
      for (const candidate of [
        `${base}.ts`,
        `${base}.tsx`,
        `${base}.mts`,
        `${base}.js`,
        `${base}.mjs`,
        path.join(base, 'index.ts'),
      ]) {
        if (existsSync(candidate)) {
          return nextResolve(pathToFileURL(candidate).href, context);
        }
      }
    }
    return nextResolve(specifier, context);
  },
});

const {
  authenticateAccount,
  authHeaders,
  clearAccessToken,
  getAccessToken,
  restoreSession,
} = await import('./auth.ts');
const { resolveBackendUrl } = await import('./backendUrl.ts');

const originalFetch = globalThis.fetch;
const originalWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
const stored = new Map();
const tokenKey = 'hireme_access_token_v1';
const user = {
  id: 'user-jules', username: 'jules', name: 'Jules', email: 'jules@example.test',
  role: 'user', onboardingCompleted: true,
};
const response = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { 'Content-Type': 'application/json' },
});

Object.defineProperty(globalThis, 'window', { configurable: true, value: {} });
Object.defineProperty(globalThis, 'localStorage', { configurable: true, value: {
  getItem: key => stored.get(key) ?? null,
  setItem: (key, value) => stored.set(key, String(value)),
  removeItem: key => stored.delete(key),
} });

beforeEach(() => {
  clearAccessToken();
  stored.clear();
  globalThis.fetch = async () => { throw new Error('Unexpected fetch: tests never use the network.'); };
});

after(() => {
  clearAccessToken();
  globalThis.fetch = originalFetch;
  if (originalWindow) Object.defineProperty(globalThis, 'window', originalWindow);
  else delete globalThis.window;
  if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage);
  else delete globalThis.localStorage;
});

test('invalid credentials reject without a token or an implicit registration request', async () => {
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    return response({ detail: 'Invalid username or password.' }, 401);
  };
  await assert.rejects(authenticateAccount('login', 'Jules', 'wrong password'), /Invalid username or password/);
  assert.equal(requests.length, 1);
  assert.ok(requests[0].url.endsWith('/api/v1/auth/login'));
  assert.equal(getAccessToken(), null);
  assert.equal(stored.has(tokenKey), false);
  assert.deepEqual(authHeaders(), {});
});

test('an offline sign-in rejects after retry and creates no local identity token', async () => {
  let attempts = 0;
  globalThis.fetch = async () => { attempts++; throw new TypeError('Failed to fetch'); };
  await assert.rejects(authenticateAccount('login', 'admin', 'admin'), /Could not reach the sign-in service/);
  assert.equal(attempts, 2);
  assert.equal(getAccessToken(), null);
  assert.equal(stored.size, 0);
});

test('authenticateAccount retries once on transient network error and succeeds on the second attempt', async () => {
  let attempts = 0;
  globalThis.fetch = async () => {
    attempts++;
    if (attempts === 1) {
      throw new TypeError('Failed to fetch');
    }
    return response({ accessToken: 'recovered-token', user });
  };
  const result = await authenticateAccount('login', 'jules', 'password');
  assert.deepEqual(result, user);
  assert.equal(attempts, 2);
  assert.equal(getAccessToken(), 'recovered-token');
  assert.equal(stored.get(tokenKey), 'recovered-token');
});

test('authenticateAccount does not retry on HTTP 401', async () => {
  let attempts = 0;
  globalThis.fetch = async () => {
    attempts++;
    return response({ detail: 'Invalid username or password.' }, 401);
  };
  await assert.rejects(
    authenticateAccount('login', 'jules', 'wrong-password'),
    /Invalid username or password\./,
  );
  assert.equal(attempts, 1);
  assert.equal(getAccessToken(), null);
  assert.equal(stored.has(tokenKey), false);
});

test('resolveBackendUrl rewrites localhost to window.location.hostname on a non-localhost hostname', () => {
  const previousBackendEnv = process.env.NEXT_PUBLIC_BACKEND_URL;
  process.env.NEXT_PUBLIC_BACKEND_URL = 'http://localhost:8000';
  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: { location: { hostname: '10.243.18.60' } },
  });
  try {
    assert.equal(resolveBackendUrl(), 'http://10.243.18.60:8000');
  } finally {
    Object.defineProperty(globalThis, 'window', { configurable: true, value: {} });
    if (previousBackendEnv === undefined) {
      delete process.env.NEXT_PUBLIC_BACKEND_URL;
    } else {
      process.env.NEXT_PUBLIC_BACKEND_URL = previousBackendEnv;
    }
  }
});

test('successful login stores the server token and sends a normalized username without changing the password', async () => {
  let request;
  globalThis.fetch = async (url, options) => {
    request = { url, options };
    return response({ accessToken: 'server-issued-token', user });
  };
  assert.deepEqual(await authenticateAccount('login', '  JuLeS  ', ' pass Word '), user);
  assert.ok(request.url.endsWith('/api/v1/auth/login'));
  assert.equal(request.options.method, 'POST');
  assert.equal(request.options.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(request.options.body), { username: 'jules', password: ' pass Word ' });
  assert.ok(request.options.signal instanceof AbortSignal);
  assert.equal(stored.get(tokenKey), 'server-issued-token');
  assert.equal(getAccessToken(), 'server-issued-token');
  assert.deepEqual(authHeaders(), { Authorization: 'Bearer server-issued-token' });
});

test('registration requires an explicit register mode and uses only the register endpoint', async () => {
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push({ url, options });
    return response({ accessToken: 'new-account-token', user }, 201);
  };
  assert.deepEqual(await authenticateAccount('register', ' JuLeS ', 'new password'), user);
  assert.equal(requests.length, 1);
  assert.ok(requests[0].url.endsWith('/api/v1/auth/register'));
  assert.deepEqual(JSON.parse(requests[0].options.body), { username: 'jules', password: 'new password' });
  assert.equal(getAccessToken(), 'new-account-token');
});

test('an incomplete success response is rejected before any token is saved', async () => {
  for (const body of [{ user }, { accessToken: 'unusable-token' }, { accessToken: 'unusable-token', user: {} }]) {
    globalThis.fetch = async () => response(body);
    await assert.rejects(authenticateAccount('login', 'jules', 'password'), /incomplete response/);
    assert.equal(getAccessToken(), null);
    assert.equal(stored.has(tokenKey), false);
  }
});

test('a session without a token is treated as signed out without fetching', async () => {
  let attempts = 0;
  globalThis.fetch = async () => { attempts++; throw new Error('Must not request without a token'); };
  assert.equal(await restoreSession(), null);
  assert.equal(attempts, 0);
});

test('restoring a stored token requests the authenticated user with a Bearer header', async () => {
  stored.set(tokenKey, 'restored-token');
  let request;
  globalThis.fetch = async (url, options) => {
    request = { url, options };
    return response({ user });
  };
  assert.deepEqual(await restoreSession(), user);
  assert.ok(request.url.endsWith('/api/v1/auth/me'));
  assert.deepEqual(request.options.headers, { Authorization: 'Bearer restored-token' });
});

test('restore 401 clears both the in-memory and persisted authentication token', async () => {
  globalThis.fetch = async () => response({ accessToken: 'expired-token', user });
  await authenticateAccount('login', 'jules', 'password');
  globalThis.fetch = async () => response({ detail: 'Session expired' }, 401);
  assert.equal(await restoreSession(), null);
  assert.equal(getAccessToken(), null);
  assert.equal(stored.has(tokenKey), false);
  assert.deepEqual(authHeaders(), {});
});

test('a temporary restore failure reports an error without deleting a valid stored token', async () => {
  stored.set(tokenKey, 'existing-token');
  globalThis.fetch = async () => response({ detail: 'Temporarily unavailable' }, 503);
  await assert.rejects(restoreSession(), /Could not restore your session/);
  assert.equal(stored.get(tokenKey), 'existing-token');
});
