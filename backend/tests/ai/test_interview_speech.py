"""
Comprehensive Test Suite for Phase 4 Speech Gateway & Audio Privacy
=================================================================
Covers:
  1. Speech configuration & `get_speech_status()` (including API key fallback & no secret leaks).
  2. Ephemeral 60s single-use speech tokens: consent rejection, expiry, replay block,
     cross-session block, and NVIDIA ephemeral / gateway proxy fallback.
  3. Fernet encrypted optional audio storage: missing-key rejection, JWT_SECRET
     isolation, recording_consent & retention policy gating, encrypt/decrypt round-trip,
     ownership & expiry enforcement, and safe file deletion.
  4. `SpeechSessionCoordinator`: 0.75-1.5 speed clamping, 1x free replay per turn,
     immediate barge-in cancellation during TTS streaming, `<0.55` low-ASR
     non-penalizing clarification & unscored fluency, and `speech_fallback`
     transition preserving transcript segments.
"""
from __future__ import annotations

import asyncio
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import AsyncIterator

import pytest
from cryptography.fernet import Fernet

from app.core import auth
from app.db import database
from app.db import interview_db
from app.ai.interview import speech as interview_speech
from app.ai.interview.speech import (
    LOW_ASR_CONFIDENCE_THRESHOLD,
    SPEECH_TOKEN_TTL_SECONDS,
    SpeechSessionCoordinator,
    consume_ephemeral_speech_token,
    delete_audio_file_safely,
    get_speech_status,
    handle_speech_gateway_fallback,
    has_active_mic_consent,
    is_audio_encryption_configured,
    mint_ephemeral_speech_token,
    process_transcript_chunk,
    read_decrypted_audio,
    store_encrypted_audio,
    synthesize_tts_stream,
    trigger_barge_in,
)
from app.db.interview_store import InterviewSessionStore
from app.models.interview import InterviewSession, InterviewState


@pytest.fixture
def speech_users():
    u1 = f"speech_u1_{uuid.uuid4().hex[:6]}"
    u2 = f"speech_u2_{uuid.uuid4().hex[:6]}"
    database.create_user(username=u1, password_hash="hash1", email=f"{u1}@example.com")
    database.create_user(username=u2, password_hash="hash2", email=f"{u2}@example.com")
    return u1, u2


@pytest.fixture
def isolated_audio_dir(tmp_path, monkeypatch):
    audio_dir = tmp_path / "interview_audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(interview_speech, "AUDIO_MEDIA_DIR", audio_dir)
    return audio_dir


def _create_session_and_turn(username: str, *, mic_consent: bool = False, recording_consent: bool = False, retention: str = "none"):
    sess = interview_db.create_session(
        username=username,
        data={
            "interview_mode": "behavioral",
            "duration_minutes": 30,
            "difficulty": "realistic",
            "input_mode": "voice" if mic_consent else "text",
            "voice_enabled": mic_consent,
        },
    )
    interview_db.save_consent(
        session_id=sess["id"],
        username=username,
        consent_data={
            "mic_consent": mic_consent,
            "recording_consent": recording_consent,
            "audio_retention_policy": retention,
            "transcript_retention_policy": "session",
        },
    )
    turn = interview_db.record_turn(
        session_id=sess["id"],
        username=username,
        turn_data={
            "question_id": "q_1",
            "turn_index": 0,
            "section_name": "behavioral",
            "spoken_text": "Tell me about a time you resolved a production outage.",
        },
    )
    return sess, turn


# ── 1. Configuration & Status ─────────────────────────────────────────────────

def test_speech_status_and_key_fallbacks(monkeypatch):
    for var in (
        "NVIDIA_ASR_BASE_URL",
        "NVIDIA_TTS_BASE_URL",
        "NVIDIA_SPEECH_API_KEY",
        "NVIDIA_LLM_API_KEY",
        "NVIDIA_API_KEY",
        "INTERVIEW_ENCRYPTION_KEY",
    ):
        monkeypatch.delenv(var, raising=False)

    status = get_speech_status()
    assert status["asr_configured"] is False
    assert status["tts_configured"] is False
    assert status["speech_api_key_configured"] is False
    assert status["audio_encryption_configured"] is False
    assert status["gateway_mode"] == "text_fallback"
    assert is_audio_encryption_configured() is False

    # Fallback from NVIDIA_SPEECH_API_KEY -> NVIDIA_LLM_API_KEY -> NVIDIA_API_KEY
    monkeypatch.setenv("NVIDIA_ASR_BASE_URL", "https://asr.nvidia.example/v1/")
    monkeypatch.setenv("NVIDIA_TTS_BASE_URL", "https://tts.nvidia.example/v1/")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-fallback-test-key")
    fernet_key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("INTERVIEW_ENCRYPTION_KEY", fernet_key)

    status = get_speech_status()
    assert status["asr_configured"] is True
    assert status["tts_configured"] is True
    assert status["speech_api_key_configured"] is True
    assert status["asr_base_url"] == "https://asr.nvidia.example/v1"
    assert status["tts_base_url"] == "https://tts.nvidia.example/v1"
    assert status["audio_encryption_configured"] is True
    assert status["gateway_mode"] == "nvidia_asr_tts"
    # Secrets must never appear in status payload
    assert "nvapi-fallback-test-key" not in str(status)
    assert fernet_key not in str(status)


def test_encryption_never_reuses_jwt_secret(monkeypatch):
    monkeypatch.delenv("INTERVIEW_ENCRYPTION_KEY", raising=False)
    assert is_audio_encryption_configured() is False

    # Even if INTERVIEW_ENCRYPTION_KEY is explicitly set to JWT_SECRET, reject it.
    monkeypatch.setenv("INTERVIEW_ENCRYPTION_KEY", auth.JWT_SECRET)
    assert is_audio_encryption_configured() is False
    with pytest.raises(RuntimeError, match="JWT_SECRET"):
        store_encrypted_audio("sess_jwt_test", "any_user", None, b"audio-bytes")


# ── 2. Ephemeral Speech Token Service (60s Single-Use TTL) ────────────────────

def test_ephemeral_token_requires_mic_consent(speech_users):
    u1, _ = speech_users
    sess, _ = _create_session_and_turn(u1, mic_consent=False)
    store = InterviewSessionStore()

    with pytest.raises(PermissionError, match="Microphone consent"):
        mint_ephemeral_speech_token(sess["id"], u1, mode="asr_tts", store=store)

    # Grant then revoke consent -> also rejected
    interview_db.save_consent(
        sess["id"],
        u1,
        {
            "mic_consent": True,
            "recording_consent": False,
            "audio_retention_policy": "none",
            "revoked_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    with pytest.raises(PermissionError, match="Microphone consent"):
        mint_ephemeral_speech_token(sess["id"], u1, mode="asr_tts", store=store)


def test_ephemeral_token_single_use_and_cross_session_block(speech_users, monkeypatch):
    u1, _ = speech_users
    sess1, _ = _create_session_and_turn(u1, mic_consent=True)
    sess2, _ = _create_session_and_turn(u1, mic_consent=True)
    store = InterviewSessionStore()

    monkeypatch.delenv("NVIDIA_ASR_BASE_URL", raising=False)
    monkeypatch.delenv("NVIDIA_SPEECH_API_KEY", raising=False)

    minted = mint_ephemeral_speech_token(sess1["id"], u1, mode="asr_tts", store=store)
    assert minted["ttl_seconds"] == SPEECH_TOKEN_TTL_SECONDS == 60
    assert minted["single_use"] is True
    assert minted["gateway_proxy"] is True
    assert minted["transport"] == "gateway_proxy"
    assert minted["nvidia_ephemeral_token"] is None

    token = minted["token"]

    # Cross-session verification must fail
    assert consume_ephemeral_speech_token(token, sess2["id"], store=store) is None

    # First valid consumption succeeds
    consumed = consume_ephemeral_speech_token(token, sess1["id"], store=store)
    assert consumed is not None
    assert consumed["session_id"] == sess1["id"]
    assert consumed["username"] == u1
    assert consumed["used"] is True

    # Replay attempt must be blocked
    assert consume_ephemeral_speech_token(token, sess1["id"], store=store) is None


def test_has_active_mic_consent_and_non_spt_token_rejection(speech_users):
    u1, _ = speech_users
    sess, _ = _create_session_and_turn(u1, mic_consent=False)
    store = InterviewSessionStore()

    assert has_active_mic_consent(sess["id"], u1) is False

    interview_db.save_consent(
        sess["id"],
        u1,
        {"mic_consent": True, "recording_consent": False, "audio_retention_policy": "none"},
    )
    assert has_active_mic_consent(sess["id"], u1) is True

    # Non-spt_ tokens (e.g., ordinary JWTs) must never be accepted by consume_ephemeral_speech_token
    assert consume_ephemeral_speech_token("eyJhbGciOiJIUzI1NiJ9.fake.jwt", sess["id"], store=store) is None

    # Revoking consent flips has_active_mic_consent to False
    interview_db.save_consent(
        sess["id"],
        u1,
        {
            "mic_consent": True,
            "recording_consent": False,
            "audio_retention_policy": "none",
            "revoked_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    assert has_active_mic_consent(sess["id"], u1) is False


def test_ephemeral_token_60s_expiry(speech_users, monkeypatch):
    u1, _ = speech_users
    sess, _ = _create_session_and_turn(u1, mic_consent=True)
    store = InterviewSessionStore()

    fake_now = [1_700_000_000.0]
    monkeypatch.setattr(interview_speech.time, "time", lambda: fake_now[0])

    minted = mint_ephemeral_speech_token(sess["id"], u1, mode="asr", store=store)
    assert minted["expires_at"] == pytest.approx(fake_now[0] + 60.0)

    # Advance clock past 60s TTL -> rejected
    fake_now[0] += 60.1
    assert consume_ephemeral_speech_token(minted["token"], sess["id"], store=store) is None


def test_ephemeral_token_never_exposes_long_lived_nvidia_key(speech_users, monkeypatch):
    u1, _ = speech_users
    sess, _ = _create_session_and_turn(u1, mic_consent=True)
    store = InterviewSessionStore()

    long_lived_key = "nvapi-super-secret-long-lived-key"
    monkeypatch.setenv("NVIDIA_ASR_BASE_URL", "https://asr.nvidia.example/v1")
    monkeypatch.setenv("NVIDIA_SPEECH_API_KEY", long_lived_key)

    # Case 1: Misbehaving/mock endpoint echoes the long-lived key -> discarded, falls back to gateway_proxy
    class _EchoResp:
        status_code = 200
        def json(self):
            return {"token": long_lived_key}

    monkeypatch.setattr(interview_speech.httpx, "post", lambda *a, **kw: _EchoResp())
    minted = mint_ephemeral_speech_token(sess["id"], u1, store=store)
    assert minted["transport"] == "gateway_proxy"
    assert minted["nvidia_ephemeral_token"] is None
    assert long_lived_key not in str(minted)

    # Case 2: Valid short-lived ephemeral token issued by NVIDIA
    class _ValidResp:
        status_code = 200
        def json(self):
            return {"token": "nv_ephemeral_60s_tok", "ws_url": "wss://asr.nvidia.example/ws"}

    monkeypatch.setattr(interview_speech.httpx, "post", lambda *a, **kw: _ValidResp())
    minted_nv = mint_ephemeral_speech_token(sess["id"], u1, store=store)
    assert minted_nv["transport"] == "nvidia_ephemeral"
    assert minted_nv["nvidia_ephemeral_token"] == "nv_ephemeral_60s_tok"
    assert minted_nv["ws_url"] == "wss://asr.nvidia.example/ws"
    assert long_lived_key not in str(minted_nv)


# ── 3. Encrypted Optional Audio Storage (Fernet) ──────────────────────────────

def test_encrypted_audio_missing_key_raises(speech_users, isolated_audio_dir, monkeypatch):
    u1, _ = speech_users
    sess, turn = _create_session_and_turn(u1, mic_consent=True, recording_consent=True, retention="7d")
    monkeypatch.delenv("INTERVIEW_ENCRYPTION_KEY", raising=False)

    assert is_audio_encryption_configured() is False
    with pytest.raises(RuntimeError, match="Audio encryption key not configured"):
        store_encrypted_audio(sess["id"], u1, turn["id"], b"raw-webm-audio-bytes")


def test_encrypted_audio_consent_gating(speech_users, isolated_audio_dir, monkeypatch):
    u1, _ = speech_users
    monkeypatch.setenv("INTERVIEW_ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))

    # recording_consent=False -> rejected
    sess_no_rec, turn1 = _create_session_and_turn(u1, mic_consent=True, recording_consent=False, retention="7d")
    with pytest.raises(PermissionError, match="recording_consent"):
        store_encrypted_audio(sess_no_rec["id"], u1, turn1["id"], b"audio-1")

    # audio_retention_policy='none' -> rejected
    sess_none_pol, turn2 = _create_session_and_turn(u1, mic_consent=True, recording_consent=True, retention="none")
    with pytest.raises(PermissionError, match="audio_retention_policy"):
        store_encrypted_audio(sess_none_pol["id"], u1, turn2["id"], b"audio-2")


def test_encrypted_audio_roundtrip_ownership_expiry_and_deletion(speech_users, isolated_audio_dir, monkeypatch):
    u1, u2 = speech_users
    monkeypatch.setenv("INTERVIEW_ENCRYPTION_KEY", Fernet.generate_key().decode("utf-8"))
    sess, turn = _create_session_and_turn(u1, mic_consent=True, recording_consent=True, retention="30d")

    raw_audio = b"WEBM_HEADER_MOCK_AUDIO_PAYLOAD_1234567890"
    asset = store_encrypted_audio(
        session_id=sess["id"],
        username=u1,
        turn_id=turn["id"],
        audio_bytes=raw_audio,
        mime_type="audio/webm",
        duration_ms=4200,
    )

    blob_path = Path(asset["encrypted_blob_path"])
    assert blob_path.exists()
    assert blob_path.suffix == ".enc"
    assert blob_path.parent == isolated_audio_dir / sess["id"]
    # Stored bytes on disk are Fernet-encrypted, not plaintext
    on_disk = blob_path.read_bytes()
    assert on_disk != raw_audio
    assert raw_audio not in on_disk

    # Retention expiry ~30 days out
    expiry_dt = datetime.fromisoformat(asset["retention_expiry"])
    delta_days = (expiry_dt - datetime.now(timezone.utc)).total_seconds() / 86400.0
    assert 29.5 <= delta_days <= 30.1

    # Owner can decrypt and read
    decrypted, mime = read_decrypted_audio(asset["id"], sess["id"], u1)
    assert decrypted == raw_audio
    assert mime == "audio/webm"

    # Cross-user access blocked
    with pytest.raises(PermissionError, match="different user"):
        read_decrypted_audio(asset["id"], sess["id"], u2)

    # Expired retention_expiry -> PermissionError & safe cleanup
    conn = database.get_connection()
    expired_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    with conn:
        conn.execute(
            "UPDATE interview_audio_assets SET retention_expiry = ? WHERE id = ?",
            (expired_iso, asset["id"]),
        )
    with pytest.raises(PermissionError, match="expired"):
        read_decrypted_audio(asset["id"], sess["id"], u1)
    assert not blob_path.exists()

    # Re-store and verify safe file helper + scoped DB deletion
    asset2 = store_encrypted_audio(sess["id"], u1, turn["id"], b"second-audio-blob", duration_ms=1000)
    blob2 = Path(asset2["encrypted_blob_path"])
    assert blob2.exists()
    assert delete_audio_file_safely(blob2) is True
    assert not blob2.exists()
    assert delete_audio_file_safely(blob2) is False
    assert delete_audio_file_safely("../etc/passwd") is False


# ── 4. Coordinator: Speed, 1x Free Replay, Barge-In, <0.55 ASR, Fallback ──────

def test_coordinator_speed_and_1x_free_replay():
    coord = SpeechSessionCoordinator(session_id="sess_coord_1", username="alice")
    assert coord.captions_enabled is True
    assert coord.playback_speed == 1.0

    # Speed clamped to [0.75, 1.5]
    assert coord.set_playback_speed(0.4) == 0.75
    assert coord.set_playback_speed(2.2) == 1.5
    assert coord.set_playback_speed(1.25) == 1.25

    # 1x free replay per turn without penalty
    assert coord.can_replay_turn("turn_1") is True
    first = coord.consume_free_replay("turn_1")
    assert first["allowed"] is True
    assert first["penalty"] is False
    assert "turn_1" in coord.replay_used_turns

    # Second replay on same turn is rejected
    assert coord.can_replay_turn("turn_1") is False
    second = coord.consume_free_replay("turn_1")
    assert second["allowed"] is False
    assert second["penalty"] is False
    assert second["reason"] == "free_replay_already_used"

    # A different turn still gets its 1 free replay
    other = coord.consume_free_replay("turn_2")
    assert other["allowed"] is True


def test_process_transcript_chunk_low_asr_confidence(speech_users):
    u1, _ = speech_users
    sess, turn = _create_session_and_turn(u1, mic_consent=True)
    coord = SpeechSessionCoordinator(session_id=sess["id"], username=u1)

    # High confidence interim chunk (>= 0.55)
    high_res = process_transcript_chunk(
        session_id=sess["id"],
        username=u1,
        turn_id=turn["id"],
        raw_text="We first isolated the failing shard",
        confidence=0.92,
        is_final=False,
        start_ms=0,
        end_ms=1400,
        coordinator=coord,
    )
    assert high_res["low_asr_confidence"] is False
    assert high_res["requires_clarification"] is False
    assert high_res["unscored_fluency"] is False
    assert high_res["penalty_applied"] is False

    # Low confidence final chunk (< 0.55) -> clarification + unscored fluency, zero penalty
    assert LOW_ASR_CONFIDENCE_THRESHOLD == 0.55
    low_res = process_transcript_chunk(
        session_id=sess["id"],
        username=u1,
        turn_id=turn["id"],
        raw_text="uh maybe mumble cache...",
        confidence=0.41,
        is_final=True,
        start_ms=1400,
        end_ms=2800,
        coordinator=coord,
    )
    assert low_res["low_asr_confidence"] is True
    assert low_res["requires_clarification"] is True
    assert low_res["unscored_fluency"] is True
    assert low_res["penalty_applied"] is False
    assert low_res["clarification_prompt"] is not None

    segments = interview_db.list_answer_segments(turn["id"], sess["id"], u1)
    assert len(segments) == 2
    assert segments[0]["segment_index"] == 0
    assert segments[1]["segment_index"] == 1
    assert segments[1]["confidence"] == pytest.approx(0.41)

    db_turn = interview_db.get_turn(turn["id"], sess["id"], u1)
    assert db_turn is not None
    assert db_turn["transcription_flagged_by_user"] is True
    assert db_turn["transcript_confidence"] == pytest.approx(0.41)


@pytest.mark.anyio
async def test_tts_stream_fallback_and_immediate_barge_in(monkeypatch):
    monkeypatch.delenv("NVIDIA_TTS_BASE_URL", raising=False)
    monkeypatch.delenv("NVIDIA_SPEECH_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_LLM_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)

    coord = SpeechSessionCoordinator(session_id="sess_tts_1", username="alice")

    # 1. Text-only caption fallback when TTS is unconfigured
    fallback_res = await synthesize_tts_stream(
        text="Walk me through your database indexing strategy.",
        speed=1.25,
        coordinator=coord,
    )
    assert fallback_res["fallback_text_only"] is True
    assert fallback_res["captions"] == "Walk me through your database indexing strategy."
    assert fallback_res["speed"] == 1.25
    assert fallback_res["interrupted"] is False
    assert coord.tts_active is False

    # 2. Active TTS streaming interrupted immediately by trigger_barge_in(coord)
    chunk_1_sent = asyncio.Event()

    async def fake_tts_stream(_text: str, _speed: float) -> AsyncIterator[bytes]:
        yield b"AUDIO_CHUNK_1"
        chunk_1_sent.set()
        await asyncio.sleep(5.0)  # Would block without immediate barge-in cancellation
        yield b"AUDIO_CHUNK_2_NEVER_SENT"

    tts_task = asyncio.create_task(
        synthesize_tts_stream(
            text="Explain eventual consistency.",
            speed=1.0,
            coordinator=coord,
            stream_factory=fake_tts_stream,
        )
    )
    await chunk_1_sent.wait()
    assert coord.tts_active is True

    barge_status = trigger_barge_in(coord)
    assert barge_status["barge_in_requested"] is True
    assert barge_status["tts_active"] is False

    result = await asyncio.wait_for(tts_task, timeout=1.0)
    assert result["interrupted"] is True
    assert result["barge_in"] is True
    assert result["audio_chunks"] == [b"AUDIO_CHUNK_1"]
    assert coord.tts_active is False


def test_speech_gateway_fallback_preserves_transcripts(speech_users):
    u1, _ = speech_users
    sess, turn = _create_session_and_turn(u1, mic_consent=True)
    interview_db.update_session_state(sess["id"], u1, state=InterviewState.BEHAVIORAL.value)

    store = InterviewSessionStore()
    store.save_session(
        InterviewSession(
            session_id=sess["id"],
            user_id=u1,
            state=InterviewState.BEHAVIORAL.value,
        )
    )

    coord = SpeechSessionCoordinator(session_id=sess["id"], username=u1)
    process_transcript_chunk(
        session_id=sess["id"],
        username=u1,
        turn_id=turn["id"],
        raw_text="First preserved segment before speech disconnect.",
        confidence=0.88,
        is_final=True,
        coordinator=coord,
    )

    fb = handle_speech_gateway_fallback(
        session_id=sess["id"],
        username=u1,
        reason="ws_gateway_timeout",
        store=store,
        coordinator=coord,
    )
    assert fb["state"] == InterviewState.SPEECH_FALLBACK.value
    assert fb["prior_state"] == InterviewState.BEHAVIORAL.value
    assert fb["text_mode_active"] is True
    assert fb["transcript_segments_preserved"] is True
    assert "speech_fallback" in fb["degraded_flags"]

    # DB state updated safely & segments preserved
    db_sess = interview_db.get_session(sess["id"], u1)
    assert db_sess is not None
    assert db_sess["state"] == InterviewState.SPEECH_FALLBACK.value
    assert db_sess["prior_state"] == InterviewState.BEHAVIORAL.value

    segments = interview_db.list_answer_segments(turn["id"], sess["id"], u1)
    assert len(segments) == 1
    assert segments[0]["raw_text"] == "First preserved segment before speech disconnect."

    # Live store updated + event published
    live = store.get_session(sess["id"])
    assert live is not None
    assert live.state == InterviewState.SPEECH_FALLBACK.value
    events = store.get_event_history(sess["id"])
    assert any(e.event_type == "speech_fallback" for e in events)
    assert coord.fallback_active is True
    assert coord.captions_enabled is True
