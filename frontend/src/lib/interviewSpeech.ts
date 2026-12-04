/**
 * AI Interview Web Audio & Real-Time Speech Client
 * =================================================
 * Browser-only Web Audio API + WebSocket helper for Phase 4–5 voice interviews:
 * - Pre-flight microphone permission, RMS level & noise-floor calibration
 * - Synthetic OscillatorNode speaker check chime
 * - Live WebSocket client (`WS /api/v1/interviews/{id}/live?token=...`)
 * - Downsampled mono 16kHz Int16 PCM streaming + optional Blob capture
 * - Instant barge-in cancellation across HTMLAudioElement, AudioContext & SpeechSynthesis
 * - Playback speed tracking (0.75x–1.5x) & 1x free question prompt replay
 */

import { BACKEND_URL, fetchSpeechToken } from '@/lib/interviewApi';
import type {
  InterviewInputMode,
  InterviewWsEvent,
  SpeechPlaybackSpeed,
  SpeechTokenResponse,
} from '@/types/interview';

export type SpeechConnectionState =
  | 'idle'
  | 'connecting'
  | 'connected'
  | 'fallback'
  | 'closed';

export interface MicAndSpeakerCheckOptions {
  playChime?: boolean;
  sampleDurationMs?: number;
  onLevel?: (rmsLevel: number) => void;
}

export interface MicAndSpeakerCheckResult {
  micPermission: 'granted' | 'denied' | 'unavailable';
  rmsLevel: number;
  noiseFloor: number;
  peakLevel: number;
  sampleRate: number;
  speakerCheckSupported: boolean;
  speakerCheckPlayed: boolean;
  error?: string;
}

export interface InterviewSpeechClientCallbacks {
  onInterimCaption?: (
    event: Extract<InterviewWsEvent, { type: 'transcript.interim' }>
  ) => void;
  onFinalTranscript?: (
    event: Extract<InterviewWsEvent, { type: 'transcript.final' }>
  ) => void;
  onLowConfidence?: (
    event: Extract<InterviewWsEvent, { type: 'speech.low_confidence' }>
  ) => void;
  onTtsAudio?: (
    event: Extract<InterviewWsEvent, { type: 'tts.audio' }>
  ) => void;
  onTtsStop?: (
    event: Extract<InterviewWsEvent, { type: 'tts.stop' }>
  ) => void;
  onStateSync?: (
    event: Extract<InterviewWsEvent, { type: 'state.sync' }>
  ) => void;
  onFallback?: (
    event: Extract<InterviewWsEvent, { type: 'speech.fallback' }>
  ) => void;
  onError?: (
    event: Extract<InterviewWsEvent, { type: 'error' }>
  ) => void;
  onConnectionChange?: (state: SpeechConnectionState) => void;
  onMicLevel?: (rms: number) => void;
}

export interface InterviewSpeechClientOptions {
  autoPlayTts?: boolean;
  initialPlaybackSpeed?: SpeechPlaybackSpeed;
  connectTimeoutMs?: number;
  callbacks?: InterviewSpeechClientCallbacks;
}

export interface MicCaptureStopResult {
  blob: Blob | null;
  durationMs: number;
}

interface BrowserSpeechRecognitionAlternative {
  transcript: string;
  confidence: number;
}

interface BrowserSpeechRecognitionResult {
  isFinal: boolean;
  length: number;
  [index: number]: BrowserSpeechRecognitionAlternative | undefined;
}

interface BrowserSpeechRecognitionEvent {
  resultIndex?: number;
  results: {
    length: number;
    [index: number]: BrowserSpeechRecognitionResult | undefined;
  };
}

interface BrowserSpeechRecognition {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: BrowserSpeechRecognitionEvent) => void) | null;
  onerror: ((event: unknown) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

type BrowserSpeechRecognitionConstructor = new () => BrowserSpeechRecognition;

interface WebkitAudioWindow extends Window {
  webkitAudioContext?: typeof AudioContext;
  SpeechRecognition?: BrowserSpeechRecognitionConstructor;
  webkitSpeechRecognition?: BrowserSpeechRecognitionConstructor;
}

const TARGET_PCM_SAMPLE_RATE = 16000;
const ALLOWED_PLAYBACK_SPEEDS: readonly SpeechPlaybackSpeed[] = [0.75, 1.0, 1.25, 1.5];

function getAudioContextConstructor(): typeof AudioContext | null {
  if (typeof window === 'undefined') return null;
  const win = window as WebkitAudioWindow;
  return window.AudioContext ?? win.webkitAudioContext ?? null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function computeRms(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sumSquares = 0;
  for (let i = 0; i < samples.length; i++) {
    const val = samples[i];
    sumSquares += val * val;
  }
  return Math.sqrt(sumSquares / samples.length);
}

export function downsampleFloat32ToInt16(
  input: Float32Array,
  inputSampleRate: number,
  targetSampleRate = TARGET_PCM_SAMPLE_RATE
): Int16Array {
  if (input.length === 0) {
    return new Int16Array(0);
  }
  if (inputSampleRate <= targetSampleRate) {
    const out = new Int16Array(input.length);
    for (let i = 0; i < input.length; i++) {
      const clamped = Math.max(-1, Math.min(1, input[i]));
      out[i] = clamped < 0 ? Math.round(clamped * 32768) : Math.round(clamped * 32767);
    }
    return out;
  }

  const ratio = inputSampleRate / targetSampleRate;
  const newLength = Math.max(1, Math.floor(input.length / ratio));
  const result = new Int16Array(newLength);
  let offsetResult = 0;
  let offsetBuffer = 0;

  while (offsetResult < newLength) {
    const nextOffsetBuffer = Math.min(
      input.length,
      Math.round((offsetResult + 1) * ratio)
    );
    let accum = 0;
    let count = 0;
    for (let i = offsetBuffer; i < nextOffsetBuffer; i++) {
      accum += input[i];
      count++;
    }
    const sample = count > 0 ? accum / count : 0;
    const clamped = Math.max(-1, Math.min(1, sample));
    result[offsetResult] =
      clamped < 0 ? Math.round(clamped * 32768) : Math.round(clamped * 32767);
    offsetResult++;
    offsetBuffer = nextOffsetBuffer;
  }

  return result;
}

/**
 * Validates that a speech WebSocket credential is an ephemeral `spt_` token
 * minted by `POST /speech-token` (never an ordinary login JWT).
 */
export function isEphemeralSpeechToken(token: unknown): token is string {
  return typeof token === 'string' && token.trim().startsWith('spt_') && token.trim().length > 4;
}

export function buildWebSocketUrl(
  sessionId: string,
  token: string,
  providedWsUrl?: string
): string {
  const cleanToken = typeof token === 'string' ? token.trim() : '';
  if (!isEphemeralSpeechToken(cleanToken)) {
    throw new Error('An ephemeral spt_ speech token is required for live speech WebSocket connections.');
  }

  const baseSource =
    providedWsUrl && providedWsUrl.trim().length > 0
      ? providedWsUrl.trim()
      : `${BACKEND_URL.replace(/\/+$/, '')}/api/v1/interviews/${encodeURIComponent(sessionId)}/live`;

  let wsUrl = baseSource;
  if (wsUrl.startsWith('/')) {
    const origin =
      typeof window !== 'undefined' && window.location?.origin
        ? window.location.origin
        : BACKEND_URL;
    wsUrl = `${origin.replace(/\/+$/, '')}${wsUrl}`;
  }
  if (wsUrl.startsWith('https://')) {
    wsUrl = `wss://${wsUrl.slice('https://'.length)}`;
  } else if (wsUrl.startsWith('http://')) {
    wsUrl = `ws://${wsUrl.slice('http://'.length)}`;
  }

  const parsed = new URL(wsUrl);
  const existingToken = parsed.searchParams.get('token');
  if (!existingToken || !isEphemeralSpeechToken(existingToken)) {
    parsed.searchParams.set('token', cleanToken);
  }
  return parsed.toString();
}

function decodeBase64ToBytes(base64: string): Uint8Array<ArrayBuffer> {
  const cleaned = base64.includes(',') ? base64.split(',')[1] ?? '' : base64;
  const binaryString = atob(cleaned);
  const buffer = new ArrayBuffer(binaryString.length);
  const bytes = new Uint8Array(buffer);
  for (let i = 0; i < binaryString.length; i++) {
    bytes[i] = binaryString.charCodeAt(i);
  }
  return bytes;
}

/**
 * Plays a gentle two-tone synthetic speaker check chime via `OscillatorNode`.
 * Safe in SSR and handles browser autoplay/audio restrictions gracefully.
 */
export async function playSpeakerCheckChime(volume = 0.12): Promise<boolean> {
  const AudioCtx = getAudioContextConstructor();
  if (!AudioCtx) return false;

  let ctx: AudioContext | null = null;
  try {
    ctx = new AudioCtx();
    if (ctx.state === 'suspended') {
      await ctx.resume();
    }

    const now = ctx.currentTime;
    const clampedVol = Math.max(0.01, Math.min(0.4, volume));

    const playTone = (freq: number, startOffset: number, duration: number) => {
      if (!ctx) return;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.setValueAtTime(freq, now + startOffset);

      gain.gain.setValueAtTime(0.0001, now + startOffset);
      gain.gain.exponentialRampToValueAtTime(clampedVol, now + startOffset + 0.03);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + startOffset + duration);

      osc.connect(gain);
      gain.connect(ctx.destination);

      osc.start(now + startOffset);
      osc.stop(now + startOffset + duration + 0.02);
    };

    // Gentle major-third chime (C5 -> E5)
    playTone(523.25, 0.0, 0.22);
    playTone(659.25, 0.14, 0.32);

    await new Promise<void>((resolve) => {
      setTimeout(resolve, 520);
    });
    return true;
  } catch {
    return false;
  } finally {
    if (ctx) {
      await ctx.close().catch(() => {});
    }
  }
}

/**
 * Runs a pre-flight microphone and speaker hardware check using Web Audio API.
 * Computes live RMS level and ambient noise floor; handles denied/missing mics cleanly.
 */
export async function runMicAndSpeakerCheck(
  options: MicAndSpeakerCheckOptions = {}
): Promise<MicAndSpeakerCheckResult> {
  const AudioCtx = getAudioContextConstructor();
  const speakerCheckSupported = Boolean(AudioCtx);
  const sampleDurationMs = Math.max(250, Math.min(3000, options.sampleDurationMs ?? 650));

  let speakerCheckPlayed = false;
  if (options.playChime && speakerCheckSupported) {
    speakerCheckPlayed = await playSpeakerCheckChime();
  }

  if (
    typeof navigator === 'undefined' ||
    !navigator.mediaDevices ||
    typeof navigator.mediaDevices.getUserMedia !== 'function'
  ) {
    return {
      micPermission: 'unavailable',
      rmsLevel: 0,
      noiseFloor: 0,
      peakLevel: 0,
      sampleRate: 0,
      speakerCheckSupported,
      speakerCheckPlayed,
      error: 'Microphone capture is unavailable in this browser context.',
    };
  }

  let stream: MediaStream | null = null;
  let audioCtx: AudioContext | null = null;

  try {
    stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });

    if (!AudioCtx) {
      return {
        micPermission: 'granted',
        rmsLevel: 0,
        noiseFloor: 0,
        peakLevel: 0,
        sampleRate: TARGET_PCM_SAMPLE_RATE,
        speakerCheckSupported: false,
        speakerCheckPlayed,
      };
    }

    audioCtx = new AudioCtx();
    if (audioCtx.state === 'suspended') {
      await audioCtx.resume();
    }

    const source = audioCtx.createMediaStreamSource(stream);
    const analyser = audioCtx.createAnalyser();
    analyser.fftSize = 2048;
    source.connect(analyser);

    const timeDomain = new Float32Array(analyser.fftSize);
    const rmsSamples: number[] = [];
    const startedAt = Date.now();

    while (Date.now() - startedAt < sampleDurationMs) {
      analyser.getFloatTimeDomainData(timeDomain);
      const rms = computeRms(timeDomain);
      rmsSamples.push(rms);
      options.onLevel?.(rms);
      await new Promise<void>((resolve) => {
        setTimeout(resolve, 60);
      });
    }

    source.disconnect();
    analyser.disconnect();

    const sorted = [...rmsSamples].sort((a, b) => a - b);
    const avgRms =
      rmsSamples.length > 0
        ? rmsSamples.reduce((acc, v) => acc + v, 0) / rmsSamples.length
        : 0;
    const p20Idx = Math.min(sorted.length - 1, Math.floor(sorted.length * 0.2));
    const noiseFloor = sorted.length > 0 ? sorted[p20Idx] : 0;
    const peakLevel = sorted.length > 0 ? sorted[sorted.length - 1] : 0;

    return {
      micPermission: 'granted',
      rmsLevel: Number(avgRms.toFixed(5)),
      noiseFloor: Number(noiseFloor.toFixed(5)),
      peakLevel: Number(peakLevel.toFixed(5)),
      sampleRate: audioCtx.sampleRate,
      speakerCheckSupported,
      speakerCheckPlayed,
    };
  } catch (err) {
    const errorObj = err instanceof Error ? err : new Error(String(err));
    const isPermissionDenied =
      errorObj.name === 'NotAllowedError' ||
      errorObj.name === 'PermissionDeniedError' ||
      errorObj.name === 'SecurityError';

    return {
      micPermission: isPermissionDenied ? 'denied' : 'unavailable',
      rmsLevel: 0,
      noiseFloor: 0,
      peakLevel: 0,
      sampleRate: 0,
      speakerCheckSupported,
      speakerCheckPlayed,
      error: isPermissionDenied
        ? 'Microphone permission was denied. You can continue in text mode or enable mic access in browser settings.'
        : errorObj.message || 'Could not access microphone hardware.',
    };
  } finally {
    if (stream) {
      stream.getTracks().forEach((track) => track.stop());
    }
    if (audioCtx) {
      await audioCtx.close().catch(() => {});
    }
  }
}

export class InterviewSpeechClient {
  private ws: WebSocket | null = null;
  private connectionState: SpeechConnectionState = 'idle';
  private callbacks: InterviewSpeechClientCallbacks;
  private autoPlayTts: boolean;
  private connectTimeoutMs: number;

  private _playbackSpeed: SpeechPlaybackSpeed;
  private _questionReplaysRemaining = 1;

  // Mic capture state
  private micStream: MediaStream | null = null;
  private micAudioCtx: AudioContext | null = null;
  private micSourceNode: MediaStreamAudioSourceNode | null = null;
  private micProcessorNode: ScriptProcessorNode | null = null;
  private mediaRecorder: MediaRecorder | null = null;
  private recordedChunks: BlobPart[] = [];
  private micStartedAtMs = 0;
  private speechRecognition: BrowserSpeechRecognition | null = null;
  private hasServerAsrTranscript = false;
  private pendingBrowserTranscripts = 0;

  // TTS playback state
  private activeHtmlAudio: HTMLAudioElement | null = null;
  private activeHtmlAudioUrl: string | null = null;
  private playbackAudioCtx: AudioContext | null = null;
  private activeBufferSource: AudioBufferSourceNode | null = null;

  constructor(options: InterviewSpeechClientOptions = {}) {
    this.callbacks = options.callbacks ?? {};
    this.autoPlayTts = options.autoPlayTts ?? true;
    this.connectTimeoutMs = options.connectTimeoutMs ?? 8000;
    this._playbackSpeed = options.initialPlaybackSpeed ?? 1.0;
  }

  get state(): SpeechConnectionState {
    return this.connectionState;
  }

  get playbackSpeed(): SpeechPlaybackSpeed {
    return this._playbackSpeed;
  }

  set playbackSpeed(speed: SpeechPlaybackSpeed) {
    if (!ALLOWED_PLAYBACK_SPEEDS.includes(speed)) return;
    this._playbackSpeed = speed;
    if (this.activeHtmlAudio) {
      this.activeHtmlAudio.playbackRate = speed;
    }
    if (this.activeBufferSource) {
      this.activeBufferSource.playbackRate.value = speed;
    }
    this.sendJson({ type: 'set_playback_speed', playback_speed: speed });
  }

  get canReplayQuestion(): boolean {
    return this._questionReplaysRemaining > 0;
  }

  resetQuestionReplay(): void {
    this._questionReplaysRemaining = 1;
  }

  updateCallbacks(callbacks: InterviewSpeechClientCallbacks): void {
    this.callbacks = { ...this.callbacks, ...callbacks };
  }

  private setState(next: SpeechConnectionState): void {
    if (this.connectionState !== next) {
      this.connectionState = next;
      this.callbacks.onConnectionChange?.(next);
    }
  }

  private emitFallback(reason: string, message?: string): void {
    this.setState('fallback');
    this.callbacks.onFallback?.({
      type: 'speech.fallback',
      reason,
      fallback_mode: 'text',
      message: message ?? 'Live speech unavailable; switched cleanly to text mode.',
    });
  }

  /**
   * Mints a single-use `spt_` ephemeral speech token via `POST /speech-token` after
   * verifying `mic_consent === true`, then opens `WS /live?token=spt_...`.
   * Never falls back to an ordinary login JWT on the speech WebSocket.
   */
  async connectWithSpeechToken(
    sessionId: string,
    options: { micConsent: boolean; mode?: InterviewInputMode | string }
  ): Promise<boolean> {
    if (options.micConsent !== true) {
      this.emitFallback(
        'mic_consent_required',
        'Microphone consent (mic_consent=true) is required before starting live speech.'
      );
      return false;
    }

    try {
      const tokenResp = await fetchSpeechToken(sessionId, options.mode);
      if (!isEphemeralSpeechToken(tokenResp.token)) {
        this.emitFallback(
          'invalid_speech_token',
          'Speech token endpoint did not issue a valid spt_ ephemeral token.'
        );
        return false;
      }
      return await this.connect(sessionId, tokenResp, { micConsent: options.micConsent });
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : 'Failed to mint ephemeral speech token; switched to text mode.';
      this.emitFallback('speech_token_failed', message);
      return false;
    }
  }

  /**
   * Connects to `WS /api/v1/interviews/{id}/live?token=<spt_ephemeral_token>`.
   * Enforces `mic_consent` (when supplied) and requires an `spt_` token (never a login JWT).
   * Never rejects on WS failure; transitions cleanly into fallback state instead.
   */
  async connect(
    sessionId: string,
    tokenResponse: Pick<SpeechTokenResponse, 'token'> & {
      ws_url?: string;
      mic_consent?: boolean;
    },
    options?: { micConsent?: boolean }
  ): Promise<boolean> {
    if (options?.micConsent === false || tokenResponse?.mic_consent === false) {
      this.emitFallback(
        'mic_consent_required',
        'Microphone consent (mic_consent=true) is required before opening live speech.'
      );
      return false;
    }

    if (!isEphemeralSpeechToken(tokenResponse?.token)) {
      this.emitFallback(
        'invalid_speech_token',
        'An ephemeral spt_ speech token is required for live speech; login JWT fallback is disallowed.'
      );
      return false;
    }

    if (typeof window === 'undefined' || typeof WebSocket === 'undefined') {
      this.emitFallback('ws_unsupported', 'WebSocket is unavailable in this environment.');
      return false;
    }

    this.disconnectSocketOnly();
    this.hasServerAsrTranscript = false;
    this.pendingBrowserTranscripts = 0;
    this.setState('connecting');

    let url: string;
    try {
      url = buildWebSocketUrl(sessionId, tokenResponse.token, tokenResponse.ws_url);
    } catch (err) {
      const message =
        err instanceof Error ? err.message : 'Invalid speech WebSocket configuration.';
      this.emitFallback('invalid_speech_token', message);
      return false;
    }

    return new Promise<boolean>((resolve) => {
      let settled = false;
      let timeoutId: ReturnType<typeof setTimeout> | null = null;

      const settle = (ok: boolean) => {
        if (settled) return;
        settled = true;
        if (timeoutId !== null) {
          clearTimeout(timeoutId);
          timeoutId = null;
        }
        resolve(ok);
      };

      try {
        const socket = new WebSocket(url);
        socket.binaryType = 'arraybuffer';
        this.ws = socket;

        timeoutId = setTimeout(() => {
          if (!settled) {
            try {
              socket.close();
            } catch {
              // ignore close errors during timeout
            }
            this.emitFallback('ws_timeout', 'Live speech connection timed out.');
            settle(false);
          }
        }, this.connectTimeoutMs);

        socket.onopen = () => {
          this.setState('connected');
          settle(true);
        };

        socket.onmessage = (msgEvent: MessageEvent<unknown>) => {
          this.handleWsMessage(msgEvent.data);
        };

        socket.onerror = () => {
          if (!settled) {
            this.emitFallback('ws_connect_error', 'Could not establish live speech WebSocket.');
            settle(false);
          } else if (this.connectionState === 'connected') {
            this.emitFallback('ws_runtime_error', 'Live speech connection encountered an error.');
          }
        };

        socket.onclose = (closeEvent: CloseEvent) => {
          this.ws = null;
          if (!settled) {
            this.emitFallback(
              'ws_closed_during_handshake',
              closeEvent.reason || 'Live speech WebSocket closed before connecting.'
            );
            settle(false);
            return;
          }
          if (this.connectionState !== 'closed' && closeEvent.code !== 1000) {
            this.emitFallback(
              'ws_disconnected',
              closeEvent.reason || 'Live speech WebSocket disconnected.'
            );
          }
        };
      } catch (err) {
        const message = err instanceof Error ? err.message : 'WebSocket initialization failed.';
        this.emitFallback('ws_init_exception', message);
        settle(false);
      }
    });
  }

  private handleWsMessage(rawData: unknown): void {
    if (typeof rawData !== 'string') return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      return;
    }
    if (!isRecord(parsed) || typeof parsed.type !== 'string') return;

    const event = parsed as unknown as InterviewWsEvent;
    switch (event.type) {
      case 'transcript.interim':
        if (this.pendingBrowserTranscripts > 0) {
          this.pendingBrowserTranscripts--;
        } else {
          this.hasServerAsrTranscript = true;
          this.stopBrowserSpeechRecognition();
        }
        this.callbacks.onInterimCaption?.(event);
        break;
      case 'transcript.final':
        if (this.pendingBrowserTranscripts > 0) {
          this.pendingBrowserTranscripts--;
        } else {
          this.hasServerAsrTranscript = true;
          this.stopBrowserSpeechRecognition();
        }
        this.callbacks.onFinalTranscript?.(event);
        break;
      case 'speech.low_confidence':
        this.callbacks.onLowConfidence?.(event);
        break;
      case 'tts.audio':
        this.callbacks.onTtsAudio?.(event);
        if (this.autoPlayTts) {
          void this.playTtsAudio(event);
        }
        break;
      case 'tts.stop':
        this.stopLocalPlayback();
        this.callbacks.onTtsStop?.(event);
        break;
      case 'state.sync':
        if (
          typeof event.playback_speed === 'number' &&
          ALLOWED_PLAYBACK_SPEEDS.includes(event.playback_speed as SpeechPlaybackSpeed)
        ) {
          this._playbackSpeed = event.playback_speed as SpeechPlaybackSpeed;
        }
        this.callbacks.onStateSync?.(event);
        break;
      case 'speech.fallback':
        this.setState('fallback');
        this.callbacks.onFallback?.(event);
        break;
      case 'error':
        this.callbacks.onError?.(event);
        break;
      default:
        break;
    }
  }

  sendJson(payload: Record<string, unknown>): boolean {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
      return false;
    }
    try {
      this.ws.send(JSON.stringify(payload));
      return true;
    } catch {
      return false;
    }
  }

  /**
   * Starts microphone capture and streams downsampled mono 16kHz Int16 PCM chunks
   * over the live WebSocket when open. Optionally records a compressed Blob for upload.
   */
  async startMicCapture(
    options: { recordBlob?: boolean; micConsent?: boolean } = {}
  ): Promise<boolean> {
    if (options.micConsent === false) {
      return false;
    }
    if (
      typeof navigator === 'undefined' ||
      !navigator.mediaDevices ||
      typeof navigator.mediaDevices.getUserMedia !== 'function'
    ) {
      return false;
    }

    await this.stopMicCapture();

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      this.micStream = stream;
      this.micStartedAtMs = Date.now();
      this.recordedChunks = [];

      if (options.recordBlob && typeof MediaRecorder !== 'undefined') {
        try {
          const preferredMime = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
            ? 'audio/webm;codecs=opus'
            : MediaRecorder.isTypeSupported('audio/webm')
              ? 'audio/webm'
              : '';
          const recorder = preferredMime
            ? new MediaRecorder(stream, { mimeType: preferredMime })
            : new MediaRecorder(stream);
          recorder.ondataavailable = (evt: BlobEvent) => {
            if (evt.data && evt.data.size > 0) {
              this.recordedChunks.push(evt.data);
            }
          };
          recorder.start(250);
          this.mediaRecorder = recorder;
        } catch {
          this.mediaRecorder = null;
        }
      }

      const AudioCtx = getAudioContextConstructor();
      if (AudioCtx) {
        const audioCtx = new AudioCtx();
        if (audioCtx.state === 'suspended') {
          await audioCtx.resume();
        }
        const source = audioCtx.createMediaStreamSource(stream);
        const processor = audioCtx.createScriptProcessor(4096, 1, 1);

        processor.onaudioprocess = (audioEvent: AudioProcessingEvent) => {
          const inputChannel = audioEvent.inputBuffer.getChannelData(0);
          const rms = computeRms(inputChannel);
          this.callbacks.onMicLevel?.(rms);

          if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            const pcm16 = downsampleFloat32ToInt16(
              inputChannel,
              audioCtx.sampleRate,
              TARGET_PCM_SAMPLE_RATE
            );
            this.ws.send(pcm16.buffer);
          }
        };

        source.connect(processor);
        processor.connect(audioCtx.destination);

        this.micAudioCtx = audioCtx;
        this.micSourceNode = source;
        this.micProcessorNode = processor;
      }

      this.sendJson({ type: 'mic.start', sample_rate: TARGET_PCM_SAMPLE_RATE });
      this.startBrowserSpeechRecognition();
      return true;
    } catch {
      await this.stopMicCapture();
      return false;
    }
  }

  private startBrowserSpeechRecognition(): void {
    if (typeof window === 'undefined' || this.hasServerAsrTranscript) {
      return;
    }
    const win = window as WebkitAudioWindow;
    const RecognitionCtor = win.SpeechRecognition ?? win.webkitSpeechRecognition;
    if (typeof RecognitionCtor !== 'function') {
      return;
    }

    this.stopBrowserSpeechRecognition();

    try {
      const recognition = new RecognitionCtor();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = 'en-US';

      recognition.onresult = (event: BrowserSpeechRecognitionEvent) => {
        if (this.hasServerAsrTranscript) {
          this.stopBrowserSpeechRecognition();
          return;
        }
        const results = event?.results;
        if (!results || typeof results.length !== 'number') return;

        const startIdx = typeof event.resultIndex === 'number' ? event.resultIndex : 0;
        const interimParts: string[] = [];
        const finalParts: string[] = [];
        let confidenceSum = 0;
        let confidenceCount = 0;

        for (let i = startIdx; i < results.length; i++) {
          const result = results[i];
          const alt = result?.[0];
          const transcript = typeof alt?.transcript === 'string' ? alt.transcript.trim() : '';
          if (!transcript) continue;
          if (result?.isFinal) {
            finalParts.push(transcript);
            if (typeof alt?.confidence === 'number' && Number.isFinite(alt.confidence) && alt.confidence > 0) {
              confidenceSum += alt.confidence;
              confidenceCount++;
            }
          } else {
            interimParts.push(transcript);
          }
        }

        const interimText = interimParts.join(' ').trim();
        if (interimText) {
          const sent = this.sendJson({ type: 'transcript.partial', text: interimText });
          if (sent) {
            this.pendingBrowserTranscripts++;
          } else {
            this.callbacks.onInterimCaption?.({
              type: 'transcript.interim',
              text: interimText,
            });
          }
        }

        const finalText = finalParts.join(' ').trim();
        if (finalText) {
          const confidence =
            confidenceCount > 0 ? Number((confidenceSum / confidenceCount).toFixed(3)) : 1.0;
          const sent = this.sendJson({
            type: 'transcript.final',
            text: finalText,
            confidence,
          });
          if (sent) {
            this.pendingBrowserTranscripts++;
          } else {
            this.callbacks.onFinalTranscript?.({
              type: 'transcript.final',
              text: finalText,
              confidence,
            });
          }
        }
      };

      recognition.onerror = () => {
        // Non-fatal in headless/unsupported contexts; PCM streaming continues uninterrupted.
      };

      recognition.onend = () => {
        if (this.speechRecognition === recognition) {
          this.speechRecognition = null;
        }
      };

      recognition.start();
      this.speechRecognition = recognition;
    } catch {
      this.speechRecognition = null;
    }
  }

  private stopBrowserSpeechRecognition(): void {
    const recognition = this.speechRecognition;
    this.speechRecognition = null;
    if (!recognition) return;
    try {
      recognition.onresult = null;
      recognition.onerror = null;
      recognition.onend = null;
      recognition.stop();
    } catch {
      // ignore SpeechRecognition stop errors
    }
  }

  /**
   * Stops active microphone capture and returns the recorded audio Blob (if enabled).
   */
  async stopMicCapture(): Promise<MicCaptureStopResult> {
    this.stopBrowserSpeechRecognition();
    const durationMs =
      this.micStartedAtMs > 0 ? Math.max(0, Date.now() - this.micStartedAtMs) : 0;
    this.micStartedAtMs = 0;

    if (this.micProcessorNode) {
      this.micProcessorNode.onaudioprocess = null;
      this.micProcessorNode.disconnect();
      this.micProcessorNode = null;
    }
    if (this.micSourceNode) {
      this.micSourceNode.disconnect();
      this.micSourceNode = null;
    }
    if (this.micAudioCtx) {
      await this.micAudioCtx.close().catch(() => {});
      this.micAudioCtx = null;
    }

    let blob: Blob | null = null;
    if (this.mediaRecorder) {
      const recorder = this.mediaRecorder;
      this.mediaRecorder = null;
      if (recorder.state !== 'inactive') {
        blob = await new Promise<Blob | null>((resolve) => {
          recorder.onstop = () => {
            if (this.recordedChunks.length > 0) {
              resolve(
                new Blob(this.recordedChunks, {
                  type: recorder.mimeType || 'audio/webm',
                })
              );
            } else {
              resolve(null);
            }
          };
          try {
            recorder.stop();
          } catch {
            resolve(null);
          }
        });
      } else if (this.recordedChunks.length > 0) {
        blob = new Blob(this.recordedChunks, {
          type: recorder.mimeType || 'audio/webm',
        });
      }
    }
    this.recordedChunks = [];

    if (this.micStream) {
      this.micStream.getTracks().forEach((track) => track.stop());
      this.micStream = null;
    }

    this.sendJson({ type: 'mic.stop', duration_ms: durationMs });
    return { blob, durationMs };
  }

  /**
   * Immediately halts local TTS/audio playback across HTMLAudioElement, AudioContext,
   * and browser SpeechSynthesis, then sends `{ type: "barge_in" }` over WebSocket.
   */
  sendBargeIn(): void {
    this.stopLocalPlayback();
    this.sendJson({ type: 'barge_in' });
  }

  stopLocalPlayback(): void {
    if (this.activeHtmlAudio) {
      try {
        this.activeHtmlAudio.pause();
        this.activeHtmlAudio.currentTime = 0;
      } catch {
        // ignore HTMLAudioElement reset errors
      }
      this.activeHtmlAudio = null;
    }
    if (this.activeHtmlAudioUrl) {
      try {
        URL.revokeObjectURL(this.activeHtmlAudioUrl);
      } catch {
        // ignore revokeObjectURL errors
      }
      this.activeHtmlAudioUrl = null;
    }
    if (this.activeBufferSource) {
      try {
        this.activeBufferSource.stop();
        this.activeBufferSource.disconnect();
      } catch {
        // ignore AudioBufferSourceNode stop errors
      }
      this.activeBufferSource = null;
    }
    if (typeof window !== 'undefined' && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel();
      } catch {
        // ignore speechSynthesis errors
      }
    }
  }

  async playTtsAudio(
    event: Extract<InterviewWsEvent, { type: 'tts.audio' }>
  ): Promise<boolean> {
    if (typeof window === 'undefined') return false;
    this.stopLocalPlayback();

    if (event.audio_url) {
      return this.playAudioUrl(event.audio_url);
    }

    if (event.audio_base64) {
      try {
        const bytes = decodeBase64ToBytes(event.audio_base64);
        const mime = event.mime_type || 'audio/mpeg';
        const blob = new Blob([bytes], { type: mime });
        const objectUrl = URL.createObjectURL(blob);
        this.activeHtmlAudioUrl = objectUrl;
        return await this.playAudioUrl(objectUrl);
      } catch {
        // Fall through to AudioContext decoding or browser SpeechSynthesis
      }

      const AudioCtx = getAudioContextConstructor();
      if (AudioCtx) {
        try {
          if (!this.playbackAudioCtx) {
            this.playbackAudioCtx = new AudioCtx();
          }
          if (this.playbackAudioCtx.state === 'suspended') {
            await this.playbackAudioCtx.resume();
          }
          const bytes = decodeBase64ToBytes(event.audio_base64);
          const decoded = await this.playbackAudioCtx.decodeAudioData(
            bytes.buffer.slice(0)
          );
          const source = this.playbackAudioCtx.createBufferSource();
          source.buffer = decoded;
          source.playbackRate.value = this._playbackSpeed;
          source.connect(this.playbackAudioCtx.destination);
          source.onended = () => {
            if (this.activeBufferSource === source) {
              this.activeBufferSource = null;
            }
          };
          this.activeBufferSource = source;
          source.start(0);
          return true;
        } catch {
          // Fall through to browser SpeechSynthesis
        }
      }
    }

    if (event.text) {
      return this.speakWithBrowserTts(event.text);
    }
    return false;
  }

  private async playAudioUrl(url: string): Promise<boolean> {
    if (typeof Audio === 'undefined') return false;
    try {
      const audio = new Audio(url);
      audio.playbackRate = this._playbackSpeed;
      audio.onended = () => {
        if (this.activeHtmlAudio === audio) {
          this.activeHtmlAudio = null;
        }
        if (this.activeHtmlAudioUrl === url) {
          URL.revokeObjectURL(url);
          this.activeHtmlAudioUrl = null;
        }
      };
      this.activeHtmlAudio = audio;
      await audio.play();
      return true;
    } catch {
      return false;
    }
  }

  speakWithBrowserTts(text: string): boolean {
    if (
      typeof window === 'undefined' ||
      !('speechSynthesis' in window) ||
      typeof SpeechSynthesisUtterance === 'undefined'
    ) {
      return false;
    }
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.rate = this._playbackSpeed;
      window.speechSynthesis.speak(utterance);
      return true;
    } catch {
      return false;
    }
  }

  /**
   * Uses the 1x free question prompt replay (via server TTS audio or browser SpeechSynthesis).
   */
  async replayQuestionPrompt(
    text: string,
    serverAudio?: { audio_url?: string; audio_base64?: string; mime_type?: string }
  ): Promise<boolean> {
    if (!this.canReplayQuestion) {
      return false;
    }
    this._questionReplaysRemaining = Math.max(0, this._questionReplaysRemaining - 1);

    if (serverAudio?.audio_url || serverAudio?.audio_base64) {
      const played = await this.playTtsAudio({
        type: 'tts.audio',
        audio_url: serverAudio.audio_url,
        audio_base64: serverAudio.audio_base64,
        mime_type: serverAudio.mime_type,
        text,
      });
      if (played) return true;
    }

    this.sendJson({ type: 'tts.replay', text });
    return this.speakWithBrowserTts(text);
  }

  private disconnectSocketOnly(): void {
    if (this.ws) {
      const socket = this.ws;
      this.ws = null;
      socket.onopen = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.onclose = null;
      try {
        if (
          socket.readyState === WebSocket.OPEN ||
          socket.readyState === WebSocket.CONNECTING
        ) {
          socket.close(1000, 'client_disconnect');
        }
      } catch {
        // ignore socket close errors
      }
    }
  }

  async disconnect(): Promise<void> {
    this.setState('closed');
    this.stopLocalPlayback();
    await this.stopMicCapture();
    this.disconnectSocketOnly();
    if (this.playbackAudioCtx) {
      await this.playbackAudioCtx.close().catch(() => {});
      this.playbackAudioCtx = null;
    }
  }
}
