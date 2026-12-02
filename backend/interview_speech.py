"""
HireMe AI Interview Phase 4: Speech Gateway, Streaming ASR/TTS & Audio Privacy
============================================================================
Provides:
  1. Speech service configuration & readiness status (`get_speech_status()`).
  2. Ephemeral single-use speech token minting & atomic verification (60s TTL,
     strict `mic_consent` check, optional NVIDIA ephemeral token with safe
     backend WebSocket gateway proxy fallback so long-lived keys never touch browsers).
  3. Consent-gated Fernet-encrypted optional audio storage (`store_encrypted_audio`,
     `read_decrypted_audio`, `delete_audio_file_safely`) with dedicated
     `INTERVIEW_ENCRYPTION_KEY` (never reusing `JWT_SECRET`).
  4. Streaming ASR/TTS & Barge-In Session Coordinator (`SpeechSessionCoordinator`,
     `process_transcript_chunk`, `synthesize_tts_stream`, `trigger_barge_in`,
     `handle_speech_gateway_fallback`) enforcing 1x free replay per turn,
     `<0.55` low-ASR non-penalizing clarification/unscored fluency, immediate
     barge-in cancellation, and safe `speech_fallback` transitions.
"""
from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Dict, List, Optional, Tuple, Union

import httpx
from cryptography.fernet import Fernet, InvalidToken

try:
    import auth
    import database
    import interview_db
    from interview_store import InterviewSessionStore, interview_store
    from models.interview import InterviewState
except ImportError:
    from backend import auth
    from backend import database
    from backend import interview_db
    from backend.interview_store import InterviewSessionStore, interview_store
    from backend.models.interview import InterviewState

log = logging.getLogger(__name__)

# ── Constants ─────────────────────────────────────────────────────────────────

SPEECH_TOKEN_TTL_SECONDS = 60
LOW_ASR_CONFIDENCE_THRESHOLD = 0.55
MIN_PLAYBACK_SPEED = 0.75
MAX_PLAYBACK_SPEED = 1.5
VALID_SPEECH_MODES = frozenset({"asr", "tts", "asr_tts"})
RETENTION_POLICY_DAYS: Dict[str, int] = {
    "7d": 7,
    "30d": 30,
}

AUDIO_MEDIA_DIR = Path(__file__).resolve().parent / "media" / "interview_audio"

_PLACEHOLDER_KEYS = frozenset({
    "your_api_key_here",
    "nvapi-your-key-here",
    "nvapi-...",
    "nvapi-xxx",
    "changeme",
    "replace_me",
    "your-nvidia-api-key",
    "your_encryption_key_here",
})

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


# ── 1. Configuration & Readiness Status ───────────────────────────────────────

def _clean_env_secret(name: str) -> str:
    val = os.getenv(name, "").strip()
    if not val or val.lower() in _PLACEHOLDER_KEYS:
        return ""
    return val


def get_nvidia_asr_base_url() -> str:
    """Return configured NVIDIA ASR base URL, or empty string if unset."""
    return os.getenv("NVIDIA_ASR_BASE_URL", "").strip().rstrip("/")


def get_nvidia_tts_base_url() -> str:
    """Return configured NVIDIA TTS base URL, or empty string if unset."""
    return os.getenv("NVIDIA_TTS_BASE_URL", "").strip().rstrip("/")


def get_nvidia_speech_api_key() -> str:
    """Return NVIDIA speech API key, falling back to NVIDIA_LLM_API_KEY / NVIDIA_API_KEY."""
    for env_name in ("NVIDIA_SPEECH_API_KEY", "NVIDIA_LLM_API_KEY", "NVIDIA_API_KEY"):
        val = _clean_env_secret(env_name)
        if val:
            return val
    return ""


def _get_raw_encryption_key() -> str:
    """Read dedicated INTERVIEW_ENCRYPTION_KEY (never falls back to JWT_SECRET)."""
    return _clean_env_secret("INTERVIEW_ENCRYPTION_KEY")


def _get_fernet() -> Fernet:
    """Construct a Fernet cipher from INTERVIEW_ENCRYPTION_KEY, refusing JWT_SECRET reuse."""
    raw_key = _get_raw_encryption_key()
    if not raw_key:
        raise RuntimeError("Audio encryption key not configured")

    jwt_secret = getattr(auth, "JWT_SECRET", "") or ""
    if jwt_secret and raw_key == jwt_secret:
        raise RuntimeError("Audio encryption key must not reuse JWT_SECRET")

    try:
        return Fernet(raw_key.encode("utf-8"))
    except Exception as exc:
        raise RuntimeError("Audio encryption key is invalid") from exc


def is_audio_encryption_configured() -> bool:
    """Return True only if INTERVIEW_ENCRYPTION_KEY is configured, distinct from JWT_SECRET, and valid."""
    try:
        _get_fernet()
        return True
    except RuntimeError:
        return False


def get_speech_status() -> Dict[str, Any]:
    """Report configuration status for NVIDIA ASR/TTS and encrypted audio retention."""
    asr_url = get_nvidia_asr_base_url()
    tts_url = get_nvidia_tts_base_url()
    api_key = get_nvidia_speech_api_key()

    asr_configured = bool(asr_url and api_key)
    tts_configured = bool(tts_url and api_key)
    encryption_configured = is_audio_encryption_configured()

    if asr_configured and tts_configured:
        gateway_mode = "nvidia_asr_tts"
    elif asr_configured or tts_configured:
        gateway_mode = "nvidia_partial"
    else:
        gateway_mode = "text_fallback"

    return {
        "asr_configured": asr_configured,
        "tts_configured": tts_configured,
        "speech_api_key_configured": bool(api_key),
        "asr_base_url": asr_url or None,
        "tts_base_url": tts_url or None,
        "audio_encryption_configured": encryption_configured,
        "encrypted_audio_retention_enabled": encryption_configured,
        "gateway_mode": gateway_mode,
        "low_asr_confidence_threshold": LOW_ASR_CONFIDENCE_THRESHOLD,
        "token_ttl_seconds": SPEECH_TOKEN_TTL_SECONDS,
    }


# ── 2. Ephemeral Speech Token Service (60s Single-Use TTL) ────────────────────

def _request_nvidia_ephemeral_token(
    asr_base_url: str,
    api_key: str,
    session_id: str,
    mode: str,
    ttl_seconds: int,
) -> Optional[Dict[str, Any]]:
    """
    Attempt to mint an ephemeral WebSocket token from NVIDIA speech gateway.
    Returns None on error or if endpoint does not issue a distinct ephemeral token,
    triggering graceful fallback to backend WebSocket gateway proxy mode.
    """
    endpoint = f"{asr_base_url}/tokens"
    try:
        resp = httpx.post(
            endpoint,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "session_id": session_id,
                "mode": mode,
                "ttl_seconds": ttl_seconds,
            },
            timeout=2.0,
        )
        if resp.status_code >= 400:
            return None
        data = resp.json()
        if not isinstance(data, dict):
            return None
        ephemeral_token = data.get("token") or data.get("ephemeral_token")
        # Never allow the long-lived API key to be returned to the browser.
        if not isinstance(ephemeral_token, str) or not ephemeral_token.strip() or ephemeral_token.strip() == api_key:
            return None
        return {
            "nvidia_ephemeral_token": ephemeral_token.strip(),
            "ws_url": str(data.get("ws_url") or asr_base_url),
        }
    except Exception as exc:
        log.debug("NVIDIA ephemeral speech token request unavailable (%s); using gateway proxy mode.", exc)
        return None


def _store_token_record(
    store: InterviewSessionStore,
    token: str,
    record: Dict[str, Any],
    ttl_seconds: float,
) -> None:
    """Persist ephemeral token in Redis (when active) and in-memory store."""
    redis_client = getattr(store, "_redis", None)
    if redis_client is not None:
        try:
            key = f"interview:speech_token:{token}"
            redis_client.set(key, json.dumps(record), ex=max(1, int(math.ceil(ttl_seconds))))
            return
        except Exception as exc:
            log.warning("Speech token Redis store failed; falling back to memory: %s", exc)

    now = time.time()
    with store._memory_lock:
        if not hasattr(store, "_speech_tokens"):
            store._speech_tokens = {}
        # Opportunistically purge expired tokens
        expired = [k for k, v in store._speech_tokens.items() if now >= float(v.get("exp", 0))]
        for k in expired:
            store._speech_tokens.pop(k, None)
        store._speech_tokens[token] = record


def has_active_mic_consent(session_id: str, username: str) -> bool:
    """Return True only when mic_consent=True and consent has not been revoked."""
    if not session_id or not username:
        return False
    consent = interview_db.get_consent(session_id, username)
    return bool(
        consent
        and consent.get("revoked_at") is None
        and bool(consent.get("mic_consent", False))
    )


def mint_ephemeral_speech_token(
    session_id: str,
    username: str,
    mode: str = "asr_tts",
    *,
    ttl_seconds: float = SPEECH_TOKEN_TTL_SECONDS,
    store: Optional[InterviewSessionStore] = None,
) -> Dict[str, Any]:
    """
    Mint a 60-second single-use speech token bound to (session_id, username).
    Strictly requires `mic_consent=True` (and non-revoked consent).
    Long-lived NVIDIA API keys are never exposed in the returned payload.
    """
    if mode not in VALID_SPEECH_MODES:
        raise ValueError(f"Unsupported speech mode '{mode}'. Expected one of: {sorted(VALID_SPEECH_MODES)}")
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive")

    if not has_active_mic_consent(session_id, username):
        raise PermissionError("Microphone consent (mic_consent=True) is required to mint a speech token.")

    active_store = store or interview_store
    token = f"spt_{secrets.token_urlsafe(32)}"
    now = time.time()
    exp = now + float(ttl_seconds)

    asr_url = get_nvidia_asr_base_url()
    api_key = get_nvidia_speech_api_key()
    transport = "gateway_proxy"
    ws_url = f"/api/v1/interviews/{session_id}/speech/ws"
    nvidia_ephemeral_token: Optional[str] = None

    if asr_url and api_key:
        nvidia_res = _request_nvidia_ephemeral_token(
            asr_base_url=asr_url,
            api_key=api_key,
            session_id=session_id,
            mode=mode,
            ttl_seconds=max(1, int(math.ceil(ttl_seconds))),
        )
        if nvidia_res:
            transport = "nvidia_ephemeral"
            ws_url = nvidia_res["ws_url"]
            nvidia_ephemeral_token = nvidia_res["nvidia_ephemeral_token"]

    record: Dict[str, Any] = {
        "token": token,
        "session_id": session_id,
        "username": username,
        "mode": mode,
        "iat": now,
        "exp": exp,
        "used": False,
        "transport": transport,
    }
    _store_token_record(active_store, token, record, ttl_seconds=ttl_seconds)

    return {
        "token": token,
        "session_id": session_id,
        "username": username,
        "mode": mode,
        "ttl_seconds": ttl_seconds,
        "expires_at": exp,
        "single_use": True,
        "transport": transport,
        "gateway_proxy": transport == "gateway_proxy",
        "ws_url": ws_url,
        "nvidia_ephemeral_token": nvidia_ephemeral_token,
    }


def consume_ephemeral_speech_token(
    token: str,
    session_id: str,
    *,
    store: Optional[InterviewSessionStore] = None,
) -> Optional[Dict[str, Any]]:
    """
    Atomically verify and consume a single-use speech token for `session_id`.
    Returns the token metadata dict on first valid use, or None if missing,
    expired, already used, or bound to a different session.
    """
    if not token or not session_id or not str(token).startswith("spt_"):
        return None

    active_store = store or interview_store
    now = time.time()

    redis_client = getattr(active_store, "_redis", None)
    if redis_client is not None:
        key = f"interview:speech_token:{token}"
        try:
            for _ in range(5):
                with redis_client.pipeline() as pipe:
                    try:
                        pipe.watch(key)
                        raw = pipe.get(key)
                        if raw is None:
                            pipe.unwatch()
                            return None
                        data = json.loads(raw)
                        if now >= float(data.get("exp", 0)):
                            pipe.multi()
                            pipe.delete(key)
                            pipe.execute()
                            return None
                        if data.get("used") or data.get("session_id") != session_id:
                            pipe.unwatch()
                            return None
                        data["used"] = True
                        data["consumed_at"] = now
                        ttl_rem = max(1, int(math.ceil(float(data["exp"]) - now)))
                        pipe.multi()
                        pipe.set(key, json.dumps(data), ex=ttl_rem)
                        pipe.execute()
                        return data
                    except Exception as watch_exc:
                        # Retry on WatchError; fall back to memory if Redis fails
                        if watch_exc.__class__.__name__ == "WatchError":
                            continue
                        raise
        except Exception as exc:
            log.warning("Speech token Redis consume failed; checking memory store: %s", exc)

    with active_store._memory_lock:
        tokens = getattr(active_store, "_speech_tokens", None)
        if not tokens:
            return None
        entry = tokens.get(token)
        if entry is None:
            return None
        if now >= float(entry.get("exp", 0)):
            tokens.pop(token, None)
            return None
        if entry.get("used"):
            return None
        if entry.get("session_id") != session_id:
            return None

        entry["used"] = True
        entry["consumed_at"] = now
        return dict(entry)


# ── 3. Encrypted Optional Audio Storage (Fernet) ──────────────────────────────

def _validate_session_dir_component(session_id: str) -> str:
    if not session_id or not _SESSION_ID_RE.fullmatch(session_id):
        raise ValueError("Invalid session_id for audio storage path.")
    return session_id


def delete_audio_file_safely(blob_path: Union[str, Path, None]) -> bool:
    """Safely delete an encrypted audio file on disk without allowing directory traversal."""
    if not blob_path:
        return False
    try:
        raw_path = Path(blob_path)
        if ".." in raw_path.parts:
            log.warning("Refusing audio file deletion with traversal segment: %s", blob_path)
            return False
        if not raw_path.exists() or not raw_path.is_file():
            return False
        raw_path.unlink()

        # Clean up empty session folder if inside AUDIO_MEDIA_DIR
        try:
            resolved_parent = raw_path.resolve().parent
            media_root = AUDIO_MEDIA_DIR.resolve()
            if resolved_parent != media_root and resolved_parent.is_relative_to(media_root):
                if not any(resolved_parent.iterdir()):
                    resolved_parent.rmdir()
        except OSError:
            pass
        return True
    except OSError as exc:
        log.warning("Failed to delete encrypted audio file %s: %s", blob_path, exc)
        return False


def store_encrypted_audio(
    session_id: str,
    username: str,
    turn_id: Optional[str],
    audio_bytes: bytes,
    mime_type: str = "audio/webm",
    duration_ms: int = 0,
) -> Dict[str, Any]:
    """
    Encrypt audio bytes with Fernet (INTERVIEW_ENCRYPTION_KEY) and persist
    under `backend/media/interview_audio/<session_id>/` when explicitly consented.
    Disabled by default unless recording_consent=True AND audio_retention_policy != 'none'.
    """
    fernet = _get_fernet()

    if not isinstance(audio_bytes, (bytes, bytearray)) or len(audio_bytes) == 0:
        raise ValueError("audio_bytes must be non-empty bytes")

    consent = interview_db.get_consent(session_id, username)
    if (
        not consent
        or consent.get("revoked_at") is not None
        or consent.get("recording_consent") is not True
    ):
        raise PermissionError("Explicit recording_consent=True is required to store audio.")

    policy = str(consent.get("audio_retention_policy") or "none").strip().lower()
    if policy == "none" or policy not in RETENTION_POLICY_DAYS:
        raise PermissionError("audio_retention_policy must be '7d' or '30d' (not 'none') to store audio.")

    safe_session_id = _validate_session_dir_component(session_id)
    asset_id = f"aud_{uuid.uuid4().hex[:10]}"
    media_root = AUDIO_MEDIA_DIR.resolve()
    session_dir = (media_root / safe_session_id).resolve()
    if not session_dir.is_relative_to(media_root):
        raise ValueError("Resolved audio directory escaped AUDIO_MEDIA_DIR.")

    session_dir.mkdir(parents=True, exist_ok=True)
    blob_path = (session_dir / f"{asset_id}.enc").resolve()
    if not blob_path.is_relative_to(session_dir):
        raise ValueError("Resolved audio blob path escaped session directory.")

    ciphertext = fernet.encrypt(bytes(audio_bytes))
    blob_path.write_bytes(ciphertext)

    retention_expiry = (
        datetime.now(timezone.utc) + timedelta(days=RETENTION_POLICY_DAYS[policy])
    ).isoformat()

    try:
        saved = interview_db.save_audio_asset(
            session_id=session_id,
            username=username,
            asset_data={
                "id": asset_id,
                "turn_id": turn_id,
                "encrypted_blob_path": str(blob_path),
                "mime_type": mime_type or "audio/webm",
                "duration_ms": max(0, int(duration_ms)),
                "encryption_key_id": "primary",
                "retention_expiry": retention_expiry,
            },
        )
        return saved
    except Exception:
        delete_audio_file_safely(blob_path)
        raise


def read_decrypted_audio(
    asset_id: str,
    session_id: str,
    username: str,
) -> Tuple[bytes, str]:
    """
    Verify username ownership, deletion state, and retention expiry, then
    decrypt and return `(audio_bytes, mime_type)` for an encrypted audio asset.
    """
    interview_db.init_interview_tables()
    conn = database.get_connection()
    row = conn.execute(
        "SELECT * FROM interview_audio_assets WHERE id = ? AND session_id = ?",
        (asset_id, session_id),
    ).fetchone()

    if row is None:
        raise FileNotFoundError(f"Audio asset '{asset_id}' not found for session '{session_id}'.")

    asset = dict(row)
    if asset.get("username") != username:
        raise PermissionError("Access denied: audio asset belongs to a different user.")

    if asset.get("deleted_at") is not None:
        raise FileNotFoundError(f"Audio asset '{asset_id}' has been deleted.")

    retention_expiry = asset.get("retention_expiry")
    if retention_expiry:
        try:
            expiry_dt = datetime.fromisoformat(str(retention_expiry))
            if expiry_dt.tzinfo is None:
                expiry_dt = expiry_dt.replace(tzinfo=timezone.utc)
            if expiry_dt <= datetime.now(timezone.utc):
                delete_audio_file_safely(asset.get("encrypted_blob_path"))
                raise PermissionError(f"Audio asset '{asset_id}' retention period has expired.")
        except ValueError:
            pass

    fernet = _get_fernet()
    blob_path_str = asset.get("encrypted_blob_path") or ""
    blob_path = Path(blob_path_str)
    if not blob_path_str or not blob_path.exists() or not blob_path.is_file():
        raise FileNotFoundError(f"Encrypted audio file missing for asset '{asset_id}'.")

    ciphertext = blob_path.read_bytes()
    try:
        plaintext = fernet.decrypt(ciphertext)
    except InvalidToken as exc:
        raise RuntimeError(f"Failed to decrypt audio asset '{asset_id}'.") from exc

    return plaintext, str(asset.get("mime_type") or "audio/webm")


# ── 4. Streaming ASR / TTS & Barge-In Session Coordinator ─────────────────────

def _clamp_playback_speed(speed: float) -> float:
    val = float(speed)
    if math.isnan(val) or math.isinf(val):
        return 1.0
    return max(MIN_PLAYBACK_SPEED, min(MAX_PLAYBACK_SPEED, val))


class SpeechSessionCoordinator:
    """
    Manages per-WebSocket connection speech state:
      - `tts_active`: whether interviewer TTS audio is currently streaming
      - `barge_in_requested`: set immediately when candidate interrupts
      - `playback_speed`: clamped within [0.75, 1.5]
      - `replay_used_turns`: enforces 1 free question replay per turn without penalty
      - `captions_enabled`: always supports synchronized live captions (default True)
    """

    def __init__(
        self,
        session_id: str,
        username: str = "",
        playback_speed: float = 1.0,
        captions_enabled: bool = True,
    ) -> None:
        self.session_id = session_id
        self.username = username
        self.tts_active: bool = False
        self.barge_in_requested: bool = False
        self.playback_speed: float = _clamp_playback_speed(playback_speed)
        self.replay_used_turns: set[str] = set()
        self.captions_enabled: bool = bool(captions_enabled)
        self.fallback_active: bool = False
        self.fallback_reason: Optional[str] = None
        self._cancel_event: asyncio.Event = asyncio.Event()
        self._segment_counters: Dict[str, int] = {}

    def set_playback_speed(self, speed: float) -> float:
        """Clamp and update TTS playback speed in [0.75, 1.5]."""
        self.playback_speed = _clamp_playback_speed(speed)
        return self.playback_speed

    def can_replay_turn(self, turn_id: str) -> bool:
        """Return True if the turn still has its 1 free replay available."""
        return bool(turn_id) and turn_id not in self.replay_used_turns

    def consume_free_replay(self, turn_id: str) -> Dict[str, Any]:
        """
        Allow at most 1 free interviewer-question replay per turn without penalty.
        Subsequent requests for the same turn_id are rejected cleanly.
        """
        if not turn_id:
            raise ValueError("turn_id is required")

        if turn_id in self.replay_used_turns:
            return {
                "allowed": False,
                "penalty": False,
                "turn_id": turn_id,
                "free_replay_remaining": 0,
                "reason": "free_replay_already_used",
            }

        self.replay_used_turns.add(turn_id)
        return {
            "allowed": True,
            "penalty": False,
            "turn_id": turn_id,
            "free_replay_remaining": 0,
            "reason": "free_replay_granted",
        }

    def request_barge_in(self) -> None:
        """Signal immediate cancellation of any active TTS output."""
        self.barge_in_requested = True
        self.tts_active = False
        self._cancel_event.set()

    def reset_barge_in(self) -> None:
        """Reset barge-in flags before starting a fresh TTS turn."""
        self.barge_in_requested = False
        self._cancel_event.clear()

    def next_segment_index(self, turn_id: str) -> int:
        idx = self._segment_counters.get(turn_id, 0)
        self._segment_counters[turn_id] = idx + 1
        return idx

    def to_status_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "tts_active": self.tts_active,
            "barge_in_requested": self.barge_in_requested,
            "playback_speed": self.playback_speed,
            "replay_used_turns": sorted(self.replay_used_turns),
            "captions_enabled": self.captions_enabled,
            "fallback_active": self.fallback_active,
            "fallback_reason": self.fallback_reason,
        }


def trigger_barge_in(coordinator: SpeechSessionCoordinator) -> Dict[str, Any]:
    """Immediately interrupt any active TTS stream on the coordinator."""
    coordinator.request_barge_in()
    return {
        "session_id": coordinator.session_id,
        "barge_in_requested": coordinator.barge_in_requested,
        "tts_active": coordinator.tts_active,
    }


def process_transcript_chunk(
    session_id: str,
    username: str,
    turn_id: str,
    raw_text: str,
    confidence: float,
    is_final: bool,
    start_ms: int = 0,
    end_ms: int = 0,
    *,
    speaker: str = "candidate",
    segment_index: Optional[int] = None,
    coordinator: Optional[SpeechSessionCoordinator] = None,
) -> Dict[str, Any]:
    """
    Persist an interim or final ASR transcript segment via `interview_db.record_answer_segment`.
    When `confidence < 0.55`, flags a low-ASR condition for non-penalizing
    clarification and unscored fluency (never penalizing the candidate).
    """
    conf_val = max(0.0, min(1.0, float(confidence)))
    if segment_index is None:
        if coordinator is not None:
            seg_idx = coordinator.next_segment_index(turn_id)
        else:
            existing = interview_db.list_answer_segments(turn_id, session_id, username)
            seg_idx = len(existing)
    else:
        seg_idx = int(segment_index)

    segment_payload = {
        "segment_index": seg_idx,
        "speaker": speaker,
        "raw_text": raw_text,
        "confidence": conf_val,
        "start_ms": int(start_ms),
        "end_ms": int(end_ms),
        "is_final": bool(is_final),
    }
    saved_segment = interview_db.record_answer_segment(
        session_id=session_id,
        turn_id=turn_id,
        username=username,
        segment_data=segment_payload,
    )

    low_asr = conf_val < LOW_ASR_CONFIDENCE_THRESHOLD
    clarification_prompt: Optional[str] = None
    if low_asr:
        clarification_prompt = (
            "Audio transcription confidence was low — could you please repeat or clarify "
            "that point? No scoring penalty will be applied."
        )
        if is_final:
            interview_db.update_turn(
                turn_id=turn_id,
                session_id=session_id,
                username=username,
                update_data={
                    "transcript_confidence": conf_val,
                    "transcription_flagged_by_user": True,
                },
            )

    return {
        "segment": saved_segment,
        "session_id": session_id,
        "turn_id": turn_id,
        "segment_index": seg_idx,
        "raw_text": raw_text,
        "confidence": conf_val,
        "is_final": bool(is_final),
        "low_asr_confidence": low_asr,
        "requires_clarification": low_asr,
        "unscored_fluency": low_asr,
        "penalty_applied": False,
        "clarification_prompt": clarification_prompt,
    }


async def _iter_nvidia_tts_chunks(
    tts_base_url: str,
    api_key: str,
    text: str,
    speed: float,
    voice: Optional[str],
) -> AsyncIterator[bytes]:
    """Stream synthesized audio bytes from NVIDIA TTS endpoint."""
    endpoint = f"{tts_base_url}/audio/speech"
    payload: Dict[str, Any] = {
        "input": text,
        "speed": speed,
        "response_format": "wav",
    }
    if voice:
        payload["voice"] = voice

    async with httpx.AsyncClient(timeout=15.0) as client:
        async with client.stream(
            "POST",
            endpoint,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
        ) as resp:
            resp.raise_for_status()
            async for chunk in resp.aiter_bytes():
                if chunk:
                    yield chunk


async def synthesize_tts_stream(
    text: str,
    speed: float = 1.0,
    coordinator: Optional[SpeechSessionCoordinator] = None,
    *,
    voice: Optional[str] = None,
    stream_factory: Optional[Callable[[str, float], AsyncIterator[bytes]]] = None,
) -> Dict[str, Any]:
    """
    Synthesize interviewer speech via `NVIDIA_TTS_BASE_URL` when configured, or
    return structured caption/fallback metadata (`fallback_text_only=True`).
    Respects `coordinator.barge_in_requested` immediately at start and mid-stream.
    """
    effective_speed = _clamp_playback_speed(speed)
    if coordinator is not None:
        effective_speed = coordinator.set_playback_speed(speed)
        captions_enabled = coordinator.captions_enabled
    else:
        captions_enabled = True

    if coordinator is not None and coordinator.barge_in_requested:
        coordinator.tts_active = False
        return {
            "interrupted": True,
            "barge_in": True,
            "fallback_text_only": not (bool(get_nvidia_tts_base_url() and get_nvidia_speech_api_key()) or stream_factory is not None),
            "provider": "barge_in_cancelled",
            "text": text,
            "captions": text if captions_enabled else None,
            "speed": effective_speed,
            "audio_chunks": [],
            "mime_type": None,
        }

    tts_url = get_nvidia_tts_base_url()
    api_key = get_nvidia_speech_api_key()
    tts_available = bool(stream_factory is not None or (tts_url and api_key))

    if not tts_available:
        return {
            "interrupted": False,
            "barge_in": False,
            "fallback_text_only": True,
            "provider": "text_captions_fallback",
            "text": text,
            "captions": text if captions_enabled else None,
            "speed": effective_speed,
            "audio_chunks": [],
            "mime_type": None,
        }

    collected_chunks: List[bytes] = []
    interrupted = False

    if coordinator is not None:
        coordinator.tts_active = True

    try:
        iterator = (
            stream_factory(text, effective_speed)
            if stream_factory is not None
            else _iter_nvidia_tts_chunks(tts_url, api_key, text, effective_speed, voice)
        )
        ait = iterator.__aiter__()
        try:
            while True:
                if coordinator is not None and (coordinator.barge_in_requested or coordinator._cancel_event.is_set()):
                    interrupted = True
                    break

                next_task = asyncio.create_task(ait.__anext__())
                if coordinator is not None:
                    cancel_task = asyncio.create_task(coordinator._cancel_event.wait())
                    done, pending = await asyncio.wait(
                        {next_task, cancel_task},
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    for p in pending:
                        p.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)

                    if cancel_task in done or coordinator.barge_in_requested:
                        interrupted = True
                        break
                    try:
                        chunk = next_task.result()
                    except StopAsyncIteration:
                        break
                else:
                    try:
                        chunk = await next_task
                    except StopAsyncIteration:
                        break

                if chunk:
                    collected_chunks.append(chunk)
        finally:
            if hasattr(ait, "aclose"):
                try:
                    await ait.aclose()
                except Exception:
                    pass

        return {
            "interrupted": interrupted,
            "barge_in": interrupted,
            "fallback_text_only": False,
            "provider": "nvidia_tts",
            "text": text,
            "captions": text if captions_enabled else None,
            "speed": effective_speed,
            "audio_chunks": collected_chunks,
            "mime_type": "audio/wav",
        }
    except Exception as exc:
        log.warning("NVIDIA TTS synthesis failed (%s); returning text caption fallback.", exc)
        return {
            "interrupted": bool(coordinator and coordinator.barge_in_requested),
            "barge_in": bool(coordinator and coordinator.barge_in_requested),
            "fallback_text_only": True,
            "provider": "text_captions_fallback",
            "error": str(exc),
            "text": text,
            "captions": text if captions_enabled else None,
            "speed": effective_speed,
            "audio_chunks": collected_chunks,
            "mime_type": None,
        }
    finally:
        if coordinator is not None:
            coordinator.tts_active = False


def handle_speech_gateway_fallback(
    session_id: str,
    username: str,
    reason: str,
    *,
    store: Optional[InterviewSessionStore] = None,
    coordinator: Optional[SpeechSessionCoordinator] = None,
) -> Dict[str, Any]:
    """
    Transition an interview session cleanly to `speech_fallback` without
    losing any persisted transcript segments or turn history.
    """
    active_store = store or interview_store
    db_sess = interview_db.get_session(session_id, username)

    prior_state: Optional[str] = None
    degraded_flags: List[str] = []
    if db_sess is not None:
        current_state = db_sess.get("state")
        if current_state == InterviewState.SPEECH_FALLBACK.value:
            prior_state = db_sess.get("prior_state")
        else:
            prior_state = current_state

        degraded_flags = list(db_sess.get("degraded_flags") or [])
        if "speech_fallback" not in degraded_flags:
            degraded_flags.append("speech_fallback")

        interview_db.update_session_state(
            session_id=session_id,
            username=username,
            state=InterviewState.SPEECH_FALLBACK.value,
            prior_state=prior_state,
            degraded_flags=degraded_flags,
        )

    live_sess = active_store.get_session(session_id)
    if live_sess is not None:
        if live_sess.state != InterviewState.SPEECH_FALLBACK.value:
            live_sess.previous_state = live_sess.state
        live_sess.state = InterviewState.SPEECH_FALLBACK.value
        live_sess.is_degraded = True
        live_sess.metadata["speech_fallback_reason"] = reason
        active_store.save_session(live_sess)

    active_store.publish_event(
        session_id,
        {
            "event_type": "speech_fallback",
            "data": {
                "state": InterviewState.SPEECH_FALLBACK.value,
                "prior_state": prior_state,
                "reason": reason,
                "text_mode_active": True,
            },
        },
    )

    if coordinator is not None:
        coordinator.fallback_active = True
        coordinator.fallback_reason = reason
        coordinator.tts_active = False
        coordinator.captions_enabled = True

    return {
        "session_id": session_id,
        "state": InterviewState.SPEECH_FALLBACK.value,
        "prior_state": prior_state,
        "reason": reason,
        "text_mode_active": True,
        "transcript_segments_preserved": True,
        "degraded_flags": degraded_flags,
    }
