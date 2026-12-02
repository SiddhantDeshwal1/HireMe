"""
End-to-End Integration Tests for HireMe AI Interview Simulator (Phases 4-7)
===========================================================================
Exercises FastAPI `TestClient` against `main.app` with isolated SQLite DB &
authenticated users (`alice`, `bob`, and an `admin` account):
  1. Speech Token & WebSocket `/live` Flow (Phase 4):
     - Consent gating on `POST /{id}/speech-token` (403 without mic_consent)
     - Single-use 60s ephemeral token connects to `WS /api/v1/interviews/{id}/live`
     - Rejects token reuse on second connect (4401) & cross-account user (4403)
     - Low-confidence (`0.40`) `transcript.partial` / `transcript.final` persists
       segments & emits non-penalizing flags; `barge_in` stops TTS cleanly;
       `speech.fallback` transitions session to `speech_fallback` preserving segments
  2. Encrypted Audio Consent & Retention (Phase 4):
     - `POST /{id}/audio` rejected (403) without `recording_consent=True`
     - Rejected (503) without `INTERVIEW_ENCRYPTION_KEY`
     - Valid consent + Fernet key -> 201, `.enc` ciphertext does not contain plaintext,
       owner downloads decrypted original via `GET /{id}/audio/{asset_id}`,
       non-owner gets 404, revoking consent (`PATCH /{id}/consent`) or
       `DELETE /{id}?scope=audio` deletes blob & prevents retrieval
  3. External Research Sources & 2-Min Non-Mutating Prep (Phases 5 & 6):
     - `GET /{id}/sources` returns normalized sources with `confidence_label`
     - `POST /{id}/sources/{source_id}/remove` removes & scrubs source excerpt
     - `GET /{id}/report` includes non-removed sources and hides removed ones
     - 2-min prep checkpoint never mutates already-asked questions after `/start`
       and turn submission
  4. Longitudinal Analytics & Admin Calibration (Phase 7):
     - Normal user gets 403 on `GET /calibration` & `POST /{id}/turns/{turn_id}/human-review`
     - Admin submits human review (`0-4`) and loads `GET /calibration` verifying
       `review_count`, `mean_absolute_error`, and `<20` sample disclaimer
     - Owner loads `GET /analytics` & `POST /analytics/opt-out`, verifying opt-out
       excludes account from aggregate cohorts and returns `<20` disclaimer safely
"""
from __future__ import annotations

import asyncio
import copy
import uuid
from pathlib import Path
from typing import Any, Dict

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.db import database
from app.ai.interview import calibration as interview_calibration
from app.db import interview_db
from app.ai.interview import prep_worker as interview_prep_worker
from app.ai.interview import speech as interview_speech
from app import main
from app.services.applications import SAMPLE_SIZE_THRESHOLD
from app.ai.interview.calibration import INSUFFICIENT_SAMPLE_DISCLAIMER
from app.db.interview_store import interview_store
from app.models.interview import InterviewState


# ── Helpers & Fixtures ────────────────────────────────────────────────────────

def _auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _register_user(client: TestClient, prefix: str, *, role: str = "user") -> dict[str, str]:
    username = f"{prefix}_{uuid.uuid4().hex[:8]}"
    password = f"pw-{uuid.uuid4().hex[:10]}"
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "password": password,
            "email": f"{username}@example.com",
            "name": prefix.capitalize(),
        },
    )
    assert reg.status_code == 201, reg.text

    if role == "admin":
        conn = database.get_connection()
        with conn:
            conn.execute("UPDATE users SET role = 'admin' WHERE username = ?", (username,))

    login = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
    )
    assert login.status_code == 200, login.text
    return {
        "username": username,
        "password": password,
        "token": login.json()["accessToken"],
        "role": role,
    }


def _create_session(
    client: TestClient,
    token: str,
    *,
    mode: str = "behavioral",
    input_mode: str = "text",
    mic_consent: bool = False,
    recording_consent: bool = False,
    audio_retention_policy: str = "none",
    role_title: str = "Senior Backend Engineer",
    company_name: str = "Stripe",
) -> dict[str, Any]:
    resp = client.post(
        "/api/v1/interviews",
        headers=_auth_headers(token),
        json={
            "interview_mode": mode,
            "duration_minutes": 30,
            "difficulty": "realistic",
            "input_mode": input_mode,
            "persona": "neutral",
            "role_title": role_title,
            "company_name": company_name,
            "mic_consent": mic_consent,
            "recording_consent": recording_consent,
            "audio_retention_policy": audio_retention_policy,
            "transcript_retention_policy": "session",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.fixture(autouse=True)
def _isolate_interview_env(monkeypatch, tmp_path):
    """Run E2E tests deterministically offline with isolated audio directory."""
    monkeypatch.delenv("NVIDIA_LLM_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_ASR_BASE_URL", raising=False)
    monkeypatch.delenv("NVIDIA_TTS_BASE_URL", raising=False)
    monkeypatch.delenv("NVIDIA_SPEECH_API_KEY", raising=False)
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)

    audio_dir = tmp_path / "interview_audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(interview_speech, "AUDIO_MEDIA_DIR", audio_dir)

    interview_db.init_interview_tables()
    interview_calibration.init_calibration_tables()
    return audio_dir


@pytest.fixture
def client() -> TestClient:
    return TestClient(main.app)


@pytest.fixture
def users(client: TestClient):
    alice = _register_user(client, "alice")
    bob = _register_user(client, "bob")
    admin = _register_user(client, "admin", role="admin")
    return {"alice": alice, "bob": bob, "admin": admin}


# ── 1. Speech Token & WebSocket /live Flow (Phase 4) ──────────────────────────

class TestSpeechTokenAndLiveWebSocket:

    def test_speech_token_consent_single_use_and_cross_account_rejection(self, client: TestClient, users):
        alice = users["alice"]
        bob = users["bob"]
        alice_headers = _auth_headers(alice["token"])
        bob_headers = _auth_headers(bob["token"])

        # Create session with mic_consent=False
        sess = _create_session(client, alice["token"], input_mode="voice", mic_consent=False)
        sid = sess["session_id"]

        # 1. Minting speech token rejected (403) when mic_consent=False
        denied = client.post(
            f"/api/v1/interviews/{sid}/speech-token",
            headers=alice_headers,
            json={"mode": "asr_tts"},
        )
        assert denied.status_code == 403, denied.text

        # Cross-account user cannot mint speech token for Alice's session
        bob_mint = client.post(
            f"/api/v1/interviews/{sid}/speech-token",
            headers=bob_headers,
            json={"mode": "asr_tts"},
        )
        assert bob_mint.status_code == 404

        # Grant mic_consent=True via PATCH /{id}/consent
        consent_resp = client.patch(
            f"/api/v1/interviews/{sid}/consent",
            headers=alice_headers,
            json={"mic_consent": True, "recording_consent": False, "audio_retention_policy": "none"},
        )
        assert consent_resp.status_code == 200, consent_resp.text
        assert consent_resp.json()["mic_consent"] is True

        # 2. Mint speech token succeeds with valid consent
        minted_resp = client.post(
            f"/api/v1/interviews/{sid}/speech-token",
            headers=alice_headers,
            json={"mode": "asr_tts"},
        )
        assert minted_resp.status_code == 200, minted_resp.text
        minted = minted_resp.json()
        ephemeral_token = minted["token"]
        assert ephemeral_token.startswith("spt_")
        assert minted["expires_in_seconds"] == 60
        assert minted["single_use"] is True
        assert f"/api/v1/interviews/{sid}/" in minted["ws_url"]

        # 3. Single-use token connects cleanly to WS /api/v1/interviews/{id}/live
        with client.websocket_connect(f"/api/v1/interviews/{sid}/live?token={ephemeral_token}") as ws:
            sync_frame = ws.receive_json()
            assert sync_frame["type"] == "state.sync"
            assert sync_frame["session_id"] == sid

        # 4. Reusing the same single-use token is rejected with 4401
        with pytest.raises(WebSocketDisconnect) as reuse_exc:
            with client.websocket_connect(f"/api/v1/interviews/{sid}/live?token={ephemeral_token}") as ws:
                ws.receive_json()
        assert reuse_exc.value.code == 4401

        # 5. Ordinary JWTs (both owner and cross-account) are rejected with 4401 on /live and /speech/ws
        for ws_path in (f"/api/v1/interviews/{sid}/live", f"/api/v1/interviews/{sid}/speech/ws"):
            for jwt_tok in (alice["token"], bob["token"]):
                with pytest.raises(WebSocketDisconnect) as jwt_exc:
                    with client.websocket_connect(f"{ws_path}?token={jwt_tok}") as ws:
                        ws.receive_json()
                assert jwt_exc.value.code == 4401

        # 6. Cross-session ephemeral token (minted for Bob's own session) rejected on Alice's session with 4401
        bob_sess = _create_session(client, bob["token"], input_mode="voice", mic_consent=True)
        bob_spt = client.post(
            f"/api/v1/interviews/{bob_sess['session_id']}/speech-token",
            headers=bob_headers,
            json={"mode": "asr_tts"},
        ).json()["token"]
        with pytest.raises(WebSocketDisconnect) as cross_spt_exc:
            with client.websocket_connect(f"/api/v1/interviews/{sid}/speech/ws?token={bob_spt}") as ws:
                ws.receive_json()
        assert cross_spt_exc.value.code == 4401

        # 7. Consent revoked AFTER minting an spt_ token -> rejected at accept time with 4403
        fresh_spt = client.post(
            f"/api/v1/interviews/{sid}/speech-token",
            headers=alice_headers,
            json={"mode": "asr_tts"},
        ).json()["token"]
        revoke_resp = client.patch(
            f"/api/v1/interviews/{sid}/consent",
            headers=alice_headers,
            json={"mic_consent": False, "revoke": True},
        )
        assert revoke_resp.status_code == 200
        with pytest.raises(WebSocketDisconnect) as revoked_exc:
            with client.websocket_connect(f"/api/v1/interviews/{sid}/speech/ws?token={fresh_spt}") as ws:
                ws.receive_json()
        assert revoked_exc.value.code == 4403

    def test_ws_mid_session_consent_revocation_blocks_audio_and_transcripts(self, client: TestClient, users):
        alice = users["alice"]
        alice_headers = _auth_headers(alice["token"])

        sess = _create_session(client, alice["token"], input_mode="voice", mic_consent=True)
        sid = sess["session_id"]
        start_resp = client.post(f"/api/v1/interviews/{sid}/start", headers=alice_headers)
        assert start_resp.status_code == 200
        turn_id = start_resp.json()["current_turn"]["turn_id"]

        # 1. Revoke mid-session before audio.start -> error + 4403 close
        spt1 = client.post(
            f"/api/v1/interviews/{sid}/speech-token",
            headers=alice_headers,
            json={"mode": "asr_tts"},
        ).json()["token"]
        with client.websocket_connect(f"/api/v1/interviews/{sid}/speech/ws?token={spt1}") as ws:
            assert ws.receive_json()["type"] == "state.sync"
            ws.send_json({"type": "audio.start", "turn_id": turn_id})
            assert ws.receive_json()["type"] == "audio.started"

            # Revoke mic consent mid-session
            client.patch(
                f"/api/v1/interviews/{sid}/consent",
                headers=alice_headers,
                json={"mic_consent": False, "revoke": True},
            )
            ws.send_json({"type": "mic.start", "turn_id": turn_id})
            err = ws.receive_json()
            assert err["type"] == "error"
            assert err["code"] == "consent_revoked"
            with pytest.raises(WebSocketDisconnect) as close_exc:
                ws.receive_json()
            assert close_exc.value.code == 4403

        # 2. Re-grant mic consent, connect, revoke mid-session, then send binary audio & transcript.final -> blocked
        for frame_action in ("bytes", "transcript.partial", "transcript.final"):
            client.patch(
                f"/api/v1/interviews/{sid}/consent",
                headers=alice_headers,
                json={"mic_consent": True, "recording_consent": False, "audio_retention_policy": "none"},
            )
            spt_i = client.post(
                f"/api/v1/interviews/{sid}/speech-token",
                headers=alice_headers,
                json={"mode": "asr_tts"},
            ).json()["token"]
            with client.websocket_connect(f"/api/v1/interviews/{sid}/live?token={spt_i}") as ws:
                assert ws.receive_json()["type"] == "state.sync"
                client.patch(
                    f"/api/v1/interviews/{sid}/consent",
                    headers=alice_headers,
                    json={"mic_consent": False, "revoke": True},
                )
                if frame_action == "bytes":
                    ws.send_bytes(b"PCM_AUDIO_CHUNK")
                else:
                    ws.send_json({"type": frame_action, "turn_id": turn_id, "text": "blocked text", "confidence": 0.9})
                err = ws.receive_json()
                assert err["type"] == "error"
                assert err["code"] == "consent_revoked"
                with pytest.raises(WebSocketDisconnect) as close_exc:
                    ws.receive_json()
                assert close_exc.value.code == 4403

        assert interview_db.list_answer_segments(turn_id, sid, alice["username"]) == []

    def test_ws_live_low_confidence_barge_in_and_speech_fallback(self, client: TestClient, users):
        alice = users["alice"]
        alice_headers = _auth_headers(alice["token"])

        sess = _create_session(client, alice["token"], input_mode="voice", mic_consent=True)
        sid = sess["session_id"]

        # Start session so an active turn exists
        start_resp = client.post(f"/api/v1/interviews/{sid}/start", headers=alice_headers)
        assert start_resp.status_code == 200, start_resp.text
        active_turn_id = start_resp.json()["current_turn"]["turn_id"]

        minted = client.post(
            f"/api/v1/interviews/{sid}/speech-token",
            headers=alice_headers,
            json={"mode": "asr_tts"},
        ).json()

        with client.websocket_connect(f"/api/v1/interviews/{sid}/live?token={minted['token']}") as ws:
            sync_msg = ws.receive_json()
            assert sync_msg["type"] == "state.sync"
            assert sync_msg["state"] == InterviewState.INTRODUCTION.value

            # 1. Send partial transcript with low confidence (0.40 < 0.55)
            ws.send_json({
                "type": "transcript.partial",
                "turn_id": active_turn_id,
                "text": "I worked on distributed",
                "confidence": 0.40,
                "start_ms": 0,
                "end_ms": 900,
            })
            interim = ws.receive_json()
            assert interim["type"] == "transcript.interim"
            assert interim["low_confidence"] is True
            assert interim["confidence"] == pytest.approx(0.40)

            low_conf_partial = ws.receive_json()
            assert low_conf_partial["type"] == "speech.low_confidence"
            assert low_conf_partial["requires_clarification"] is True
            assert low_conf_partial["unscored_fluency"] is True
            assert low_conf_partial["penalty_applied"] is False

            # 2. Send final transcript with low confidence (0.40 < 0.55)
            ws.send_json({
                "type": "transcript.final",
                "turn_id": active_turn_id,
                "text": "I worked on distributed payment queues at scale.",
                "confidence": 0.40,
                "start_ms": 0,
                "end_ms": 2200,
            })
            final_ack = ws.receive_json()
            assert final_ack["type"] == "transcript.final"
            assert final_ack["low_confidence"] is True

            low_conf_final = ws.receive_json()
            assert low_conf_final["type"] == "speech.low_confidence"
            assert low_conf_final["requires_clarification"] is True
            assert low_conf_final["unscored_fluency"] is True
            assert low_conf_final["penalty_applied"] is False

            # Verify segments persisted & turn flagged non-penalizing in SQLite
            segments = interview_db.list_answer_segments(active_turn_id, sid, alice["username"])
            assert len(segments) == 2
            assert segments[0]["is_final"] in (0, False)
            assert segments[1]["is_final"] in (1, True)
            assert segments[1]["confidence"] == pytest.approx(0.40)
            turn_row = interview_db.get_turn(active_turn_id, sid, alice["username"])
            assert turn_row is not None
            assert bool(turn_row["transcription_flagged_by_user"]) is True

            # 3. Trigger TTS playback then barge_in cleanly stops TTS
            ws.send_json({
                "type": "tts.play",
                "turn_id": active_turn_id,
                "text": "Could you elaborate on your queue partitioning strategy?",
                "speed": 1.1,
            })
            tts_frame = ws.receive_json()
            assert tts_frame["type"] == "tts.audio"

            ws.send_json({"type": "barge_in", "turn_id": active_turn_id})
            stop_frame = ws.receive_json()
            assert stop_frame["type"] == "tts.stop"
            assert stop_frame["reason"] == "barge_in"
            assert stop_frame["barge_in_requested"] is True
            assert stop_frame["tts_active"] is False

            # 4. Trigger speech.fallback -> transitions session safely preserving segments
            ws.send_json({"type": "speech.fallback", "reason": "mic_hardware_lost"})
            fb_frame = ws.receive_json()
            assert fb_frame["type"] == "speech.fallback"
            assert fb_frame["state"] == InterviewState.SPEECH_FALLBACK.value
            assert fb_frame["fallback_mode"] == "text"
            assert fb_frame["text_mode_active"] is True
            assert fb_frame["transcript_segments_preserved"] is True

        # Verify persisted state & preserved transcript segments after disconnect
        status_after = client.get(f"/api/v1/interviews/{sid}", headers=alice_headers).json()
        assert status_after["state"] == InterviewState.SPEECH_FALLBACK.value
        preserved = interview_db.list_answer_segments(active_turn_id, sid, alice["username"])
        assert len(preserved) == 2


# ── 2. Encrypted Audio Consent & Retention (Phase 4) ──────────────────────────

class TestEncryptedAudioConsentAndRetention:

    def test_audio_consent_key_gating_encryption_and_revocation_deletion(
        self, client: TestClient, users, monkeypatch, _isolate_interview_env
    ):
        alice = users["alice"]
        bob = users["bob"]
        alice_headers = _auth_headers(alice["token"])
        bob_headers = _auth_headers(bob["token"])

        plaintext_audio = b"RIFF-MOCK-WAV-SECRET-PLAINTEXT-AUDIO-BYTES-0123456789"

        # 1. Create session without recording_consent
        sess = _create_session(
            client,
            alice["token"],
            input_mode="voice",
            mic_consent=True,
            recording_consent=False,
            audio_retention_policy="none",
        )
        sid = sess["session_id"]

        # Upload rejected (403) without recording_consent=True
        monkeypatch.delenv("INTERVIEW_ENCRYPTION_KEY", raising=False)
        no_consent_resp = client.post(
            f"/api/v1/interviews/{sid}/audio",
            headers=alice_headers,
            files={"audio": ("turn1.webm", plaintext_audio, "audio/webm")},
            data={"duration_ms": "1400"},
        )
        assert no_consent_resp.status_code == 403, no_consent_resp.text

        # Grant recording_consent=True with 7d retention
        grant_resp = client.patch(
            f"/api/v1/interviews/{sid}/consent",
            headers=alice_headers,
            json={
                "mic_consent": True,
                "recording_consent": True,
                "audio_retention_policy": "7d",
            },
        )
        assert grant_resp.status_code == 200, grant_resp.text

        # 2. Upload rejected (503) when INTERVIEW_ENCRYPTION_KEY is missing
        no_key_resp = client.post(
            f"/api/v1/interviews/{sid}/audio",
            headers=alice_headers,
            files={"audio": ("turn1.webm", plaintext_audio, "audio/webm")},
            data={"duration_ms": "1400"},
        )
        assert no_key_resp.status_code == 503, no_key_resp.text

        # 3. Configure valid Fernet key -> upload succeeds (201) and stores ciphertext
        fernet_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("INTERVIEW_ENCRYPTION_KEY", fernet_key)

        upload_resp = client.post(
            f"/api/v1/interviews/{sid}/audio",
            headers=alice_headers,
            files={"audio": ("turn1.webm", plaintext_audio, "audio/webm")},
            data={"duration_ms": "1400", "mime_type": "audio/webm"},
        )
        assert upload_resp.status_code == 201, upload_resp.text
        uploaded = upload_resp.json()
        asset_id = uploaded["asset_id"]
        blob_path = Path(uploaded["encrypted_blob_path"])
        assert uploaded["encrypted"] is True
        assert uploaded["retention_policy"] == "7d"
        assert blob_path.exists()
        assert blob_path.suffix == ".enc"

        # Ciphertext on disk must NOT contain plaintext bytes
        raw_disk_bytes = blob_path.read_bytes()
        assert plaintext_audio not in raw_disk_bytes
        assert b"SECRET-PLAINTEXT" not in raw_disk_bytes

        # 4. Owner downloads decrypted original; non-owner (`bob`) gets 404
        dl_owner = client.get(f"/api/v1/interviews/{sid}/audio/{asset_id}", headers=alice_headers)
        assert dl_owner.status_code == 200
        assert dl_owner.content == plaintext_audio

        dl_bob = client.get(f"/api/v1/interviews/{sid}/audio/{asset_id}", headers=bob_headers)
        assert dl_bob.status_code == 404

        # 5. Revoking consent via PATCH /{id}/consent deletes blob & blocks retrieval
        revoke_resp = client.patch(
            f"/api/v1/interviews/{sid}/consent",
            headers=alice_headers,
            json={"mic_consent": True, "recording_consent": False, "revoke": True},
        )
        assert revoke_resp.status_code == 200, revoke_resp.text
        assert revoke_resp.json()["audio_deleted"] is True
        assert not blob_path.exists()

        dl_after_revoke = client.get(f"/api/v1/interviews/{sid}/audio/{asset_id}", headers=alice_headers)
        assert dl_after_revoke.status_code == 404

        # 6. Re-enable consent, upload again, then DELETE /{id}?scope=audio wipes blob & keeps session
        client.patch(
            f"/api/v1/interviews/{sid}/consent",
            headers=alice_headers,
            json={"mic_consent": True, "recording_consent": True, "audio_retention_policy": "30d"},
        )
        upload2 = client.post(
            f"/api/v1/interviews/{sid}/audio",
            headers=alice_headers,
            files={"audio": ("turn2.webm", plaintext_audio, "audio/webm")},
            data={"duration_ms": "1800"},
        )
        assert upload2.status_code == 201
        asset2_id = upload2.json()["asset_id"]
        blob2_path = Path(upload2.json()["encrypted_blob_path"])
        assert blob2_path.exists()

        del_audio = client.delete(f"/api/v1/interviews/{sid}?scope=audio", headers=alice_headers)
        assert del_audio.status_code == 200
        assert del_audio.json()["deleted"] is True
        assert not blob2_path.exists()

        assert client.get(f"/api/v1/interviews/{sid}/audio/{asset2_id}", headers=alice_headers).status_code == 404
        # Session itself remains intact
        assert client.get(f"/api/v1/interviews/{sid}", headers=alice_headers).status_code == 200


# ── 3. External Research Sources & 2-Min Non-Mutating Prep (Phases 5 & 6) ─────

class TestExternalSourcesAndNonMutatingPrep:

    def test_sources_listing_removal_scrubbing_and_report_visibility(self, client: TestClient, users, monkeypatch):
        async def _noop_prep(*args, **kwargs):
            return None

        from app.api.v1 import interview as interview_api
        monkeypatch.setattr(interview_api, "run_two_minute_prep_pipeline", _noop_prep)

        alice = users["alice"]
        alice_headers = _auth_headers(alice["token"])

        sess = _create_session(client, alice["token"], mode="behavioral", company_name="Datadog")
        sid = sess["session_id"]

        # Seed two normalized research evidence items for the session
        interview_db.save_source_evidence(
            sid,
            alice["username"],
            [
                {
                    "id": "evi_keep_1",
                    "source_id": "src_keep_1",
                    "provider": "employer_careers",
                    "source_type": "employer_careers",
                    "url": "https://careers.datadoghq.com/engineering-interviews",
                    "title": "Datadog Engineering Interview Guide",
                    "company": "Datadog",
                    "role": "Senior Backend Engineer",
                    "interview_stage": "system_design",
                    "short_excerpt": "Focuses on telemetry ingestion pipelines and reliability trade-offs.",
                    "confidence_score": 0.88,
                    "confidence_label": "High",
                    "usage_permission": "summarization_ok",
                },
                {
                    "id": "evi_drop_2",
                    "source_id": "src_drop_2",
                    "provider": "reddit_oauth",
                    "source_type": "licensed_reddit",
                    "url": "https://www.reddit.com/r/cscareerquestions/comments/xyz999",
                    "title": "Datadog Backend Loop Notes",
                    "company": "Datadog",
                    "role": "Senior Backend Engineer",
                    "interview_stage": "coding",
                    "short_excerpt": "SENSITIVE_EXCERPT_TO_SCRUB_ON_TAKEDOWN",
                    "confidence_score": 0.64,
                    "confidence_label": "Medium",
                    "usage_permission": "discovery_only",
                },
            ],
        )

        # 1. GET /{id}/sources returns both active normalized items with confidence_label
        sources_resp = client.get(f"/api/v1/interviews/{sid}/sources", headers=alice_headers)
        assert sources_resp.status_code == 200, sources_resp.text
        sources_data = sources_resp.json()
        assert sources_data["count"] == 2
        labels_by_id = {s["source_id"]: s["confidence_label"] for s in sources_data["sources"]}
        assert labels_by_id == {"src_keep_1": "High", "src_drop_2": "Medium"}

        # 2. Remove src_drop_2 -> removes from active sources & scrubs excerpt in SQLite
        remove_resp = client.post(
            f"/api/v1/interviews/{sid}/sources/src_drop_2/remove",
            headers=alice_headers,
        )
        assert remove_resp.status_code == 200, remove_resp.text
        assert remove_resp.json()["removal_status"] == "removed"

        # Verify scrubbed in raw DB row
        conn = database.get_connection()
        row = conn.execute(
            "SELECT removal_status, short_excerpt, title FROM interview_source_evidence WHERE session_id = ? AND source_id = ?",
            (sid, "src_drop_2"),
        ).fetchone()
        assert row is not None
        assert row["removal_status"] == "removed"
        assert row["short_excerpt"] is None
        assert row["title"] == "[Removed]"

        # Active list now contains only src_keep_1
        after_sources = client.get(f"/api/v1/interviews/{sid}/sources", headers=alice_headers).json()
        assert [s["source_id"] for s in after_sources["sources"]] == ["src_keep_1"]

        # 3. End interview and verify GET /{id}/report includes src_keep_1 and hides src_drop_2
        end_resp = client.post(f"/api/v1/interviews/{sid}/end", headers=alice_headers)
        assert end_resp.status_code == 200, end_resp.text

        report_resp = client.get(f"/api/v1/interviews/{sid}/report", headers=alice_headers)
        assert report_resp.status_code == 200, report_resp.text
        report = report_resp.json()

        report_source_ids = [s.get("source_id") for s in report.get("sources", [])]
        assert "src_keep_1" in report_source_ids
        assert "src_drop_2" not in report_source_ids
        assert "SENSITIVE_EXCERPT_TO_SCRUB_ON_TAKEDOWN" not in report_resp.text

    def test_two_minute_prep_checkpoint_never_mutates_asked_questions(self, client: TestClient, users):
        alice = users["alice"]
        alice_headers = _auth_headers(alice["token"])

        sess = _create_session(client, alice["token"], mode="full_mock", company_name="Cloudflare")
        sid = sess["session_id"]

        # Start session -> introduction question is asked immediately
        start_resp = client.post(f"/api/v1/interviews/{sid}/start", headers=alice_headers)
        assert start_resp.status_code == 200, start_resp.text
        started = start_resp.json()
        asked_q = copy.deepcopy(started["active_question"])
        asked_q_id = asked_q["id"]

        # Submit an answer to record turn history for the asked question
        ans_resp = client.post(
            f"/api/v1/interviews/{sid}/answers",
            headers=alice_headers,
            json={
                "question_id": asked_q_id,
                "transcript_or_text": (
                    "Over the last 5 years I built edge routing services in Go and Python, "
                    "cutting tail latency by 38% across multi-region POPs."
                ),
            },
        )
        assert ans_resp.status_code == 200, ans_resp.text

        live_before = interview_store.get_session(sid)
        assert live_before is not None and live_before.plan is not None
        plan_snapshot = copy.deepcopy(live_before.plan)
        db_q_before = next(
            q
            for q in interview_db.get_questions(sid, alice["username"], include_evaluator_only=True)
            if q["id"] == asked_q_id
        )

        # Fake research returning rich patterns that would enrich unasked sections
        async def _fake_research(session_id: str, username: str, context: Any) -> Dict[str, Any]:
            return {
                "evidence_items": [
                    {
                        "source_id": "src_cf_1",
                        "confidence_label": "High",
                        "title": "Cloudflare Systems Engineering",
                    }
                ],
                "patterns": [
                    {
                        "stage": "system_design",
                        "topic": "Anycast Edge Caching",
                        "abstract_concept": "Consistent hashing and cache invalidation at global edge POPs.",
                        "confidence_label": "High",
                        "source_ids": ["src_cf_1"],
                    },
                    {
                        "stage": "behavioral",
                        "topic": "Incident Postmortems",
                        "abstract_concept": "Blameless root-cause analysis and SLO error budgets.",
                        "confidence_label": "High",
                        "source_ids": ["src_cf_1"],
                    },
                ],
                "date_window_months": 18,
                "expanded_to_36m": False,
                "cache_hit": False,
                "adapter_statuses": {"brave_search": "ok"},
            }

        prep_result = asyncio.run(
            interview_prep_worker.run_two_minute_prep_pipeline(
                session_id=sid,
                username=alice["username"],
                context={
                    "job": {
                        "title": "Senior Systems Engineer",
                        "company_name": "Cloudflare",
                        "skills": ["Go", "Distributed Systems"],
                    }
                },
                req={"difficulty": "realistic"},
                fallback_plan=plan_snapshot,
                research_fn=_fake_research,
            )
        )

        assert "plan_finalized" in prep_result["stages_completed"]
        assert asked_q_id in prep_result["preserved_question_ids"]

        # Verify asked question in live store and DB was NOT mutated
        live_after = interview_store.get_session(sid)
        assert live_after is not None and live_after.plan is not None
        asked_q_after = next(
            q
            for sec in live_after.plan.sections
            for q in sec.questions
            if q.id == asked_q_id
        )
        assert asked_q_after.question_text == asked_q["question_text"]
        assert asked_q_after.context == asked_q["context"]

        db_q_after = next(
            q
            for q in interview_db.get_questions(sid, alice["username"], include_evaluator_only=True)
            if q["id"] == asked_q_id
        )
        assert db_q_after["prompt_text"] == db_q_before["prompt_text"]
        assert db_q_after["expected_answer_elements"] == db_q_before["expected_answer_elements"]

        # Meanwhile, unasked upcoming sections were enriched with the research pattern
        role_tech_qs = [
            q
            for sec in live_after.plan.sections
            if sec.name == InterviewState.ROLE_TECHNICAL.value
            for q in sec.questions
        ]
        assert any("Anycast Edge Caching" in (q.context or "") for q in role_tech_qs)


# ── 4. Longitudinal Analytics & Admin Calibration (Phase 7) ───────────────────

class TestAnalyticsAndAdminCalibration:

    def test_admin_calibration_and_analytics_opt_out_safeguards(self, client: TestClient, users):
        # Isolate from earlier test files in the session-scoped DB that seed >=20 reviews/sessions.
        conn = database.get_connection()
        with conn:
            conn.execute("DELETE FROM interview_human_reviews")
            conn.execute("DELETE FROM interview_sessions")

        alice = users["alice"]
        admin = users["admin"]
        alice_headers = _auth_headers(alice["token"])
        admin_headers = _auth_headers(admin["token"])

        # Create, start, answer, and end a behavioral interview for Alice
        sess = _create_session(client, alice["token"], mode="behavioral", company_name="Linear")
        sid = sess["session_id"]

        start_resp = client.post(f"/api/v1/interviews/{sid}/start", headers=alice_headers)
        assert start_resp.status_code == 200
        q_id = start_resp.json()["active_question"]["id"]

        ans_resp = client.post(
            f"/api/v1/interviews/{sid}/answers",
            headers=alice_headers,
            json={
                "question_id": q_id,
                "transcript_or_text": (
                    "When our primary Postgres replica lagged by 12 seconds during peak traffic, "
                    "I led the incident response, isolated an unindexed query, added a read-replica circuit "
                    "breaker, and reduced p99 checkout latency from 920ms to 140ms within two hours."
                ),
            },
        )
        assert ans_resp.status_code == 200, ans_resp.text

        turns = interview_db.list_turns(sid, alice["username"])
        assert len(turns) >= 1
        evaluated_turn_id = turns[0]["id"]

        end_resp = client.post(f"/api/v1/interviews/{sid}/end", headers=alice_headers)
        assert end_resp.status_code == 200, end_resp.text

        # 1. Normal user (`alice`) gets 403 on calibration & human-review endpoints
        assert client.get("/api/v1/interviews/calibration", headers=alice_headers).status_code == 403
        assert (
            client.post(
                f"/api/v1/interviews/{sid}/turns/{evaluated_turn_id}/human-review",
                headers=alice_headers,
                json={"human_weighted_score": 3.0},
            ).status_code
            == 403
        )

        # 2. Admin submits 0-4 human review & loads GET /calibration
        review_resp = client.post(
            f"/api/v1/interviews/{sid}/turns/{evaluated_turn_id}/human-review",
            headers=admin_headers,
            json={
                "human_dimension_scores": {
                    "situation_context": 3.5,
                    "candidate_responsibility": 3.5,
                    "specific_actions": 3.0,
                    "measurable_result": 3.5,
                },
                "notes": "Strong ownership and concrete latency metric.",
            },
        )
        assert review_resp.status_code == 200, review_resp.text
        review_body = review_resp.json()
        assert 0.0 <= review_body["human_weighted_score"] <= 4.0
        assert "agreement_delta" in review_body

        cal_resp = client.get("/api/v1/interviews/calibration", headers=admin_headers)
        assert cal_resp.status_code == 200, cal_resp.text
        cal_data = cal_resp.json()
        assert cal_data["review_count"] >= 1
        assert cal_data["mean_absolute_error"] is None
        assert cal_data["sample_size_sufficient"] is False
        alert_codes = {a.get("code") for a in cal_data.get("alerts", [])}
        assert "insufficient_calibration_sample" in alert_codes
        assert str(SAMPLE_SIZE_THRESHOLD) in (cal_data.get("disclaimer") or "")

        # 3. Owner (`alice`) loads GET /analytics before opt-out
        analytics_before = client.get("/api/v1/interviews/analytics", headers=alice_headers)
        assert analytics_before.status_code == 200, analytics_before.text
        ab_data = analytics_before.json()
        assert ab_data["completed_sessions_count"] >= 1
        assert ab_data["analytics_opt_out"] is False
        assert ab_data["aggregate_benchmark"]["sample_size_threshold"] == SAMPLE_SIZE_THRESHOLD
        assert ab_data["aggregate_benchmark"]["total_consented_sessions"] is None
        assert ab_data["aggregate_benchmark"]["sample_size_bucket"] == f"<{SAMPLE_SIZE_THRESHOLD}"
        assert ab_data["aggregate_benchmark"]["sample_size_sufficient"] is False
        assert ab_data["cohort_sample_disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER

        # 4. Owner opts out via POST /analytics/opt-out -> excluded from aggregate cohorts
        opt_out_resp = client.post(
            "/api/v1/interviews/analytics/opt-out",
            headers=alice_headers,
            json={"opt_out": True},
        )
        assert opt_out_resp.status_code == 200, opt_out_resp.text
        assert opt_out_resp.json()["analytics_opt_out"] is True

        analytics_after = client.get("/api/v1/interviews/analytics", headers=alice_headers)
        assert analytics_after.status_code == 200, analytics_after.text
        aa_data = analytics_after.json()
        assert aa_data["analytics_opt_out"] is True
        assert aa_data["aggregate_benchmark"]["excluded_opt_out_users_count"] >= 1
        assert aa_data["aggregate_benchmark"]["total_consented_sessions"] is None
        assert aa_data["aggregate_benchmark"]["comparative_claims_allowed"] is False
        assert aa_data["cohort_sample_disclaimer"] == INSUFFICIENT_SAMPLE_DISCLAIMER
