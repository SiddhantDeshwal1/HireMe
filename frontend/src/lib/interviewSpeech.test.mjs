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

const { clearAccessToken } = await import('./auth.ts');
const { BACKEND_URL, fetchSpeechToken, InterviewApiError } = await import('./interviewApi.ts');
const {
  InterviewSpeechClient,
  buildWebSocketUrl,
  isEphemeralSpeechToken,
} = await import('./interviewSpeech.ts');

const originalFetch = globalThis.fetch;
const originalWindow = Object.getOwnPropertyDescriptor(globalThis, 'window');
const originalStorage = Object.getOwnPropertyDescriptor(globalThis, 'localStorage');
const originalWebSocket = Object.getOwnPropertyDescriptor(globalThis, 'WebSocket');

const stored = new Map();
const tokenKey = 'hireme_access_token_v1';
let constructedSockets = [];

class MockWebSocket {
  static CONNECTING = 0;
  static OPEN = 1;
  static CLOSING = 2;
  static CLOSED = 3;

  constructor(url) {
    this.url = url;
    this.readyState = MockWebSocket.CONNECTING;
    this.binaryType = 'blob';
    this.sent = [];
    constructedSockets.push(this);
    queueMicrotask(() => {
      if (this.readyState === MockWebSocket.CONNECTING) {
        this.readyState = MockWebSocket.OPEN;
        this.onopen?.({});
      }
    });
  }

  send(data) {
    this.sent.push(data);
  }

  close(code = 1000, reason = '') {
    this.readyState = MockWebSocket.CLOSED;
    this.onclose?.({ code, reason });
  }
}

const jsonResponse = (body, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });

Object.defineProperty(globalThis, 'window', {
  configurable: true,
  value: { location: { origin: 'http://localhost:3000' } },
});
Object.defineProperty(globalThis, 'localStorage', {
  configurable: true,
  value: {
    getItem: (key) => stored.get(key) ?? null,
    setItem: (key, value) => stored.set(key, String(value)),
    removeItem: (key) => stored.delete(key),
  },
});
Object.defineProperty(globalThis, 'WebSocket', {
  configurable: true,
  value: MockWebSocket,
});

beforeEach(() => {
  clearAccessToken();
  stored.clear();
  stored.set(tokenKey, 'eyJhbGciOiJIUzI1NiJ9.login_jwt_must_never_reach_ws');
  constructedSockets = [];
  globalThis.fetch = async () => {
    throw new Error('Unexpected fetch call in interviewSpeech test');
  };
});

after(() => {
  clearAccessToken();
  globalThis.fetch = originalFetch;
  if (originalWindow) Object.defineProperty(globalThis, 'window', originalWindow);
  else delete globalThis.window;
  if (originalStorage) Object.defineProperty(globalThis, 'localStorage', originalStorage);
  else delete globalThis.localStorage;
  if (originalWebSocket) Object.defineProperty(globalThis, 'WebSocket', originalWebSocket);
  else delete globalThis.WebSocket;
});

test('isEphemeralSpeechToken and buildWebSocketUrl require an spt_ token and reject login JWTs', () => {
  assert.equal(isEphemeralSpeechToken('spt_abc123'), true);
  assert.equal(isEphemeralSpeechToken('eyJhbGciOiJIUzI1NiJ9.jwt'), false);
  assert.equal(isEphemeralSpeechToken('spt_'), false);
  assert.equal(isEphemeralSpeechToken(''), false);

  const wsUrl = buildWebSocketUrl('sess-1', 'spt_ephemeral_xyz', '/api/v1/interviews/sess-1/speech/ws');
  assert.equal(wsUrl, 'ws://localhost:3000/api/v1/interviews/sess-1/speech/ws?token=spt_ephemeral_xyz');

  const replacedJwtUrl = buildWebSocketUrl(
    'sess-1',
    'spt_ephemeral_xyz',
    'https://api.example.com/api/v1/interviews/sess-1/live?token=eyJ.bad.jwt'
  );
  assert.equal(
    replacedJwtUrl,
    'wss://api.example.com/api/v1/interviews/sess-1/live?token=spt_ephemeral_xyz'
  );

  assert.throws(
    () => buildWebSocketUrl('sess-1', 'eyJhbGciOiJIUzI1NiJ9.login_jwt'),
    /ephemeral spt_ speech token/i
  );
});

test('fetchSpeechToken rejects non-spt_ tokens returned by the server', async () => {
  globalThis.fetch = async () =>
    jsonResponse({
      token: 'eyJhbGciOiJIUzI1NiJ9.not_ephemeral',
      ws_url: '/api/v1/interviews/sess-1/live',
    });

  await assert.rejects(fetchSpeechToken('sess-1', 'voice'), (err) => {
    assert.ok(err instanceof InterviewApiError);
    assert.match(err.message, /spt_/);
    return true;
  });
});

test('connectWithSpeechToken enforces mic_consent before minting POST /speech-token or opening WS /live', async () => {
  let fetchCount = 0;
  const fallbacks = [];
  globalThis.fetch = async () => {
    fetchCount++;
    return jsonResponse({ token: 'spt_should_not_be_minted' });
  };

  const client = new InterviewSpeechClient({
    callbacks: {
      onFallback: (evt) => fallbacks.push(evt),
    },
  });

  const ok = await client.connectWithSpeechToken('sess-no-consent', {
    micConsent: false,
    mode: 'voice',
  });

  assert.equal(ok, false);
  assert.equal(fetchCount, 0, 'Must not mint speech token when mic_consent is false');
  assert.equal(constructedSockets.length, 0, 'Must not open WebSocket when mic_consent is false');
  assert.equal(client.state, 'fallback');
  assert.equal(fallbacks[0]?.reason, 'mic_consent_required');
});

test('connectWithSpeechToken mints spt_ token via POST /speech-token and opens WS /live with spt_ token only', async () => {
  let mintRequest = null;
  globalThis.fetch = async (url, options) => {
    mintRequest = {
      url,
      method: options?.method,
      headers: options?.headers,
      body: JSON.parse(options?.body ?? '{}'),
    };
    return jsonResponse({
      token: 'spt_minted_single_use_token',
      ws_url: '/api/v1/interviews/sess-voice/live',
      asr_ws_url: '/api/v1/interviews/sess-voice/live',
      tts_supported: true,
      expires_in_seconds: 60,
      mode: 'asr_tts',
    });
  };

  const client = new InterviewSpeechClient();
  const connected = await client.connectWithSpeechToken('sess-voice', {
    micConsent: true,
    mode: 'voice',
  });

  assert.equal(connected, true);
  assert.equal(client.state, 'connected');
  assert.ok(mintRequest.url.endsWith('/api/v1/interviews/sess-voice/speech-token'));
  assert.equal(mintRequest.method, 'POST');
  assert.equal(
    mintRequest.headers.Authorization,
    'Bearer eyJhbGciOiJIUzI1NiJ9.login_jwt_must_never_reach_ws'
  );
  assert.deepEqual(mintRequest.body, { mode: 'voice' });

  assert.equal(constructedSockets.length, 1);
  const wsUrl = new URL(constructedSockets[0].url);
  assert.equal(wsUrl.pathname, '/api/v1/interviews/sess-voice/live');
  assert.equal(wsUrl.searchParams.get('token'), 'spt_minted_single_use_token');
  assert.equal(
    constructedSockets[0].url.includes('login_jwt_must_never_reach_ws'),
    false,
    'Login JWT must never appear on the speech WebSocket URL'
  );

  await client.disconnect();
});

test('connect refuses ordinary login JWTs and transitions cleanly to fallback without opening WebSocket', async () => {
  const fallbacks = [];
  const client = new InterviewSpeechClient({
    callbacks: {
      onFallback: (evt) => fallbacks.push(evt),
    },
  });

  const ok = await client.connect('sess-1', {
    token: 'eyJhbGciOiJIUzI1NiJ9.login_jwt',
    ws_url: '/api/v1/interviews/sess-1/live',
  });

  assert.equal(ok, false);
  assert.equal(constructedSockets.length, 0);
  assert.equal(client.state, 'fallback');
  assert.equal(fallbacks[0]?.reason, 'invalid_speech_token');
});

test('connectWithSpeechToken falls back cleanly without using login JWT when POST /speech-token fails', async () => {
  const fallbacks = [];
  globalThis.fetch = async () =>
    jsonResponse({ detail: 'Microphone consent (mic_consent=True) is required to mint a speech token.' }, 403);

  const client = new InterviewSpeechClient({
    callbacks: {
      onFallback: (evt) => fallbacks.push(evt),
    },
  });

  const ok = await client.connectWithSpeechToken('sess-denied', {
    micConsent: true,
    mode: 'voice',
  });

  assert.equal(ok, false);
  assert.equal(constructedSockets.length, 0);
  assert.equal(client.state, 'fallback');
  assert.equal(fallbacks[0]?.reason, 'speech_token_failed');
  assert.match(fallbacks[0]?.message ?? '', /mic_consent/i);
});

test('fetchSpeechToken resolves relative /api/... ws_url and asr_ws_url against BACKEND_URL', async () => {
  globalThis.fetch = async () =>
    jsonResponse({
      token: 'spt_relative_ws_token',
      ws_url: '/api/v1/interviews/sess-rel/speech/ws',
      asr_ws_url: '/api/v1/interviews/sess-rel/live',
      tts_supported: true,
      expires_in_seconds: 60,
      mode: 'voice',
    });

  const expectedWsOrigin = BACKEND_URL.replace(/^http/i, 'ws').replace(/\/+$/, '');
  const resp = await fetchSpeechToken('sess-rel', 'voice');

  assert.equal(resp.ws_url, `${expectedWsOrigin}/api/v1/interviews/sess-rel/speech/ws`);
  assert.equal(resp.asr_ws_url, `${expectedWsOrigin}/api/v1/interviews/sess-rel/live`);
  assert.equal(
    buildWebSocketUrl('sess-rel', resp.token, resp.ws_url),
    `${expectedWsOrigin}/api/v1/interviews/sess-rel/speech/ws?token=spt_relative_ws_token`
  );
});

test('startMicCapture returns false when micConsent is explicitly false', async () => {
  const client = new InterviewSpeechClient();
  const started = await client.startMicCapture({ micConsent: false });
  assert.equal(started, false);
});

test('startMicCapture optionally runs browser SpeechRecognition and forwards transcript.partial/final over WS', async () => {
  const originalNavigator = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  let triggerResult = null;
  let stopped = false;

  class MockSpeechRecognition {
    constructor() {
      this.continuous = false;
      this.interimResults = false;
      this.lang = '';
      this.onresult = null;
      this.onerror = null;
      this.onend = null;
    }
    start() {
      triggerResult = (evt) => this.onresult?.(evt);
    }
    stop() {
      stopped = true;
    }
  }

  Object.defineProperty(globalThis, 'window', {
    configurable: true,
    value: {
      location: { origin: 'http://localhost:3000' },
      SpeechRecognition: MockSpeechRecognition,
    },
  });
  Object.defineProperty(globalThis, 'navigator', {
    configurable: true,
    value: {
      mediaDevices: {
        getUserMedia: async () => ({
          getTracks: () => [{ stop: () => {} }],
        }),
      },
    },
  });

  try {
    const client = new InterviewSpeechClient();
    const connected = await client.connect('sess-sr', {
      token: 'spt_sr_token',
      ws_url: 'ws://localhost:8000/api/v1/interviews/sess-sr/speech/ws',
    });
    assert.equal(connected, true);

    const started = await client.startMicCapture({ micConsent: true });
    assert.equal(started, true);
    assert.ok(triggerResult);

    triggerResult({
      resultIndex: 0,
      results: {
        length: 1,
        0: { isFinal: false, length: 1, 0: { transcript: 'hello world', confidence: 0.8 } },
      },
    });
    triggerResult({
      resultIndex: 0,
      results: {
        length: 1,
        0: { isFinal: true, length: 1, 0: { transcript: 'hello world final', confidence: 0.92 } },
      },
    });

    const sentFrames = constructedSockets[0].sent
      .filter((item) => typeof item === 'string')
      .map((item) => JSON.parse(item));

    assert.ok(sentFrames.some((f) => f.type === 'transcript.partial' && f.text === 'hello world'));
    assert.ok(
      sentFrames.some(
        (f) => f.type === 'transcript.final' && f.text === 'hello world final' && f.confidence === 0.92
      )
    );

    await client.stopMicCapture();
    assert.equal(stopped, true);
    await client.disconnect();
  } finally {
    Object.defineProperty(globalThis, 'window', {
      configurable: true,
      value: { location: { origin: 'http://localhost:3000' } },
    });
    if (originalNavigator) Object.defineProperty(globalThis, 'navigator', originalNavigator);
    else delete globalThis.navigator;
  }
});
