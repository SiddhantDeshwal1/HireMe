"""
HireMe NVIDIA NIM Streaming & Completion Agent
==============================================
Provides low-latency SSE streaming and synchronous completions backed by
NVIDIA NIM (`nvidia/nemotron-3-ultra-550b-a55b`), deterministic SQLite company
compensation snapshots, and layered input/output guardrails.
"""
from __future__ import annotations

import json
import logging
import os
import re
from collections.abc import AsyncIterator
from typing import Any

import httpx
from fastapi import HTTPException

from app.db import database
from app.core.cache import cache
from app.ai.guardrails.chat_guardrails import (
    OutputGuardrailStreamFilter,
    contains_prompt_leak,
    detect_prompt_injection,
    prepare_sanitized_history,
    sanitize_candidate_context,
    sanitize_job_context,
    scan_history_for_injection,
    scrub_pii,
)
from app.ai.prompts.chat_prompts import (
    INJECTION_REFUSAL_MESSAGE,
    PROMPT_LEAK_FALLBACK_MESSAGE,
    UNCONFIGURED_KEY_MESSAGE,
    build_system_prompt,
)
from app.db.database import get_available_companies, get_company_compensation_summary
from app.models.chat import (
    ChatCandidateContext,
    ChatJobContext,
    ChatMessage,
    ChatRequest,
    ChatStatusResponse,
)

log = logging.getLogger(__name__)

DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
LOCKED_NVIDIA_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
LOCKED_REASONING_EFFORT = "medium"
DEFAULT_NVIDIA_MODEL = LOCKED_NVIDIA_MODEL
DEFAULT_NVIDIA_MAX_TOKENS = 2048
DEFAULT_NVIDIA_TEMPERATURE = 0.35

_PLACEHOLDER_KEYS = frozenset({
    "your_api_key_here",
    "nvapi-your-key-here",
    "nvapi-...",
    "nvapi-xxx",
    "changeme",
    "replace_me",
    "your-nvidia-api-key",
})


# ── Dynamic Environment Configuration Helpers ─────────────────────────────────

def _get_api_key() -> str:
    return os.getenv("NVIDIA_API_KEY", "").strip()


def _get_base_url() -> str:
    raw = os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip().rstrip("/")
    return raw or DEFAULT_NVIDIA_BASE_URL


def _get_model() -> str:
    # Hard-locked: only Nemotron 3 Ultra 550B may be accessed.
    return LOCKED_NVIDIA_MODEL


def _get_reasoning_effort() -> str:
    # Hard-locked: medium reasoning effort.
    return LOCKED_REASONING_EFFORT


def _get_max_tokens() -> int:
    raw = os.getenv("NVIDIA_MAX_TOKENS", str(DEFAULT_NVIDIA_MAX_TOKENS)).strip()
    try:
        val = int(raw)
        return val if val > 0 else DEFAULT_NVIDIA_MAX_TOKENS
    except ValueError:
        return DEFAULT_NVIDIA_MAX_TOKENS


def _get_temperature() -> float:
    raw = os.getenv("NVIDIA_TEMPERATURE", str(DEFAULT_NVIDIA_TEMPERATURE)).strip()
    try:
        val = float(raw)
        return max(0.0, min(2.0, val))
    except ValueError:
        return DEFAULT_NVIDIA_TEMPERATURE


def is_nvidia_configured() -> bool:
    """Return True iff NVIDIA_API_KEY is non-empty and not a placeholder value."""
    key = _get_api_key()
    if not key:
        return False
    key_lower = key.lower()
    if key_lower in _PLACEHOLDER_KEYS or "your_api_key" in key_lower or "your-key" in key_lower:
        return False
    return True


def get_chat_status() -> dict[str, Any]:
    """Return NVIDIA NIM configuration status matching ChatStatusResponse."""
    return {
        "configured": is_nvidia_configured(),
        "provider": "nvidia-nim",
        "model": _get_model(),
        "baseUrl": _get_base_url(),
        "streamingSupported": True,
    }


# ── Deterministic Live SQLite Company Snapshot (<2ms, 60s cached) ─────────────

def _format_company_summary_line(summary: dict[str, Any]) -> str:
    name = summary["companyName"]
    active = summary["activeCount"]
    disclosed = summary["disclosedCount"]
    min_usd = summary.get("minSalaryUsd")
    max_usd = summary.get("maxSalaryUsd")
    opening_word = "opening" if active == 1 else "openings"

    if disclosed > 0 and (min_usd is not None or max_usd is not None):
        low = min_usd if min_usd is not None else max_usd
        high = max_usd if max_usd is not None else min_usd
        if low is not None and high is not None:
            if abs(high - low) < 1.0:
                return (
                    f"{name}: {active} active {opening_word} on HireMe "
                    f"({disclosed} with disclosed pay at ${low:,.0f} USD/yr)."
                )
            return (
                f"{name}: {active} active {opening_word} on HireMe "
                f"({disclosed} with disclosed pay ranging ${low:,.0f}–${high:,.0f} USD/yr)."
            )
    return f"{name}: {active} active {opening_word} on HireMe (0 with disclosed salary ranges)."


def get_company_live_snapshot(
    latest_user_message: str,
    job_ctx: ChatJobContext | None,
) -> str | None:
    """
    Build a concise 1–2 line factual summary of active HireMe openings and
    disclosed USD salary bounds for up to 2 matched companies (60s cached).
    """
    candidate_companies: list[str] = []
    seen_lower: set[str] = set()

    if job_ctx is not None:
        ctx_comp = (getattr(job_ctx, "companyName", None) or "").strip()
        if ctx_comp:
            candidate_companies.append(ctx_comp)
            seen_lower.add(ctx_comp.lower())

    msg_lower = (latest_user_message or "").lower()
    if msg_lower and len(candidate_companies) < 2:
        db_scope = f"{database.DB_PATH}:{id(get_available_companies)}"
        companies_cache_key = cache.make_key("chat_companies", {"scope": db_scope})
        tracked = cache.get(companies_cache_key)
        if tracked is None:
            tracked = get_available_companies()
            if tracked:
                cache.set(companies_cache_key, tracked, ttl=60)

        for item in tracked or []:
            comp_name = (item.get("name") or "").strip()
            comp_lower = comp_name.lower()
            if len(comp_lower) < 2 or comp_lower in seen_lower:
                continue
            if re.search(rf"(?<![a-z0-9]){re.escape(comp_lower)}(?![a-z0-9])", msg_lower):
                candidate_companies.append(comp_name)
                seen_lower.add(comp_lower)
                if len(candidate_companies) >= 2:
                    break

    if not candidate_companies:
        return None

    summary_scope = f"{database.DB_PATH}:{id(get_company_compensation_summary)}"
    lines: list[str] = []
    seen_canonical: set[str] = set()

    for comp in candidate_companies[:2]:
        comp_cache_key = cache.make_key(
            "chat_comp_summary",
            {"scope": summary_scope, "company": comp.lower()},
        )
        summary = cache.get(comp_cache_key)
        if summary is None:
            summary = get_company_compensation_summary(comp)
            if summary is not None:
                cache.set(comp_cache_key, summary, ttl=60)
        if summary is None:
            continue
        canon_lower = summary["companyName"].lower()
        if canon_lower in seen_canonical:
            continue
        seen_canonical.add(canon_lower)
        lines.append(_format_company_summary_line(summary))

    return "\n".join(lines) if lines else None


# ── SSE & Message Helpers ─────────────────────────────────────────────────────

def _sse_event(payload: dict[str, Any]) -> str:
    """Format a dictionary payload as an SSE data frame."""
    return f"data: {json.dumps(payload)}\n\n"


def _extract_latest_user_message(messages: list[ChatMessage]) -> str:
    for msg in reversed(messages):
        role = getattr(msg, "role", None) if not isinstance(msg, dict) else msg.get("role")
        if role == "user":
            content = getattr(msg, "content", None) if not isinstance(msg, dict) else msg.get("content")
            return content or ""
    if messages:
        last = messages[-1]
        content = getattr(last, "content", None) if not isinstance(last, dict) else last.get("content")
        return content or ""
    return ""


def _map_upstream_status_error(status_code: int) -> tuple[str, str]:
    if status_code in (401, 403):
        return (
            "invalid_api_key",
            "NVIDIA NIM rejected the configured API key (HTTP 401/403). Please verify NVIDIA_API_KEY in .env.",
        )
    if status_code == 429:
        return (
            "upstream_rate_limit",
            "NVIDIA NIM rate limit reached. Please wait a moment and try again.",
        )
    return (
        "upstream_error",
        f"NVIDIA NIM service returned HTTP {status_code}. Please try again shortly.",
    )


# ── Streaming & Non-Streaming NVIDIA NIM Orchestration ────────────────────────

async def stream_nvidia_chat(
    req: ChatRequest,
    client_id: str = "anonymous",
) -> AsyncIterator[str]:
    """Stream chat completion tokens from NVIDIA NIM as SSE frames."""
    last_msg = _extract_latest_user_message(req.messages)

    # 1. Pre-flight prompt injection screen across full message history (zero API tokens spent)
    history_injected, offending_role = scan_history_for_injection(req.messages)
    if history_injected or detect_prompt_injection(last_msg):
        log.info(
            "Blocked prompt injection attempt on stream endpoint (client=%s, role=%s)",
            client_id,
            offending_role or "user",
        )
        yield _sse_event({"type": "token", "content": INJECTION_REFUSAL_MESSAGE})
        yield _sse_event({"type": "done"})
        return

    # 2. Verify NVIDIA NIM API key readiness
    if not is_nvidia_configured():
        yield _sse_event({
            "type": "error",
            "code": "missing_api_key",
            "message": UNCONFIGURED_KEY_MESSAGE,
        })
        return

    # 3. Sanitize context & assemble grounded system prompt + history
    effective_job_ctx = sanitize_job_context(req.jobContext) if req.includeJobContext else None
    effective_cand_ctx: ChatCandidateContext | None = sanitize_candidate_context(req.candidateContext)
    snapshot = get_company_live_snapshot(last_msg, effective_job_ctx)
    sys_prompt = build_system_prompt(effective_job_ctx, effective_cand_ctx, snapshot)
    history = prepare_sanitized_history(req.messages)

    api_key = _get_api_key()
    base_url = _get_base_url()
    model = _get_model()
    max_tokens = _get_max_tokens()
    temp = _get_temperature()

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "text/event-stream",
        "Content-Type": "application/json",
    }
    body = {
        "model": model,
        "messages": [{"role": "system", "content": sys_prompt}, *history],
        "reasoning_effort": _get_reasoning_effort(),
        "temperature": temp,
        "top_p": 0.9,
        "max_tokens": max_tokens,
        "stream": True,
    }

    output_filter = OutputGuardrailStreamFilter()
    accumulated = ""

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
            async with client.stream(
                "POST",
                f"{base_url}/chat/completions",
                headers=headers,
                json=body,
            ) as response:
                if response.status_code != 200:
                    code, message = _map_upstream_status_error(response.status_code)
                    log.warning(
                        "NVIDIA NIM non-200 stream response status=%d code=%s (client=%s)",
                        response.status_code,
                        code,
                        client_id,
                    )
                    yield _sse_event({"type": "error", "code": code, "message": message})
                    return

                async for raw_line in response.aiter_lines():
                    line = raw_line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break

                    try:
                        chunk_json = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue

                    choices = chunk_json.get("choices")
                    if not choices or not isinstance(choices, list):
                        continue
                    delta = choices[0].get("delta") or {}
                    piece = delta.get("content")
                    if not piece:
                        continue

                    safe_chunk = output_filter.feed(piece)
                    if output_filter.prompt_leak_blocked:
                        log.warning("Blocked system prompt leak during stream (client=%s)", client_id)
                        yield _sse_event({
                            "type": "error",
                            "code": "prompt_leak_blocked",
                            "message": PROMPT_LEAK_FALLBACK_MESSAGE,
                        })
                        return
                    if not safe_chunk:
                        continue

                    accumulated += safe_chunk
                    if contains_prompt_leak(accumulated):
                        log.warning("Blocked system prompt leak during stream (client=%s)", client_id)
                        yield _sse_event({
                            "type": "error",
                            "code": "prompt_leak_blocked",
                            "message": PROMPT_LEAK_FALLBACK_MESSAGE,
                        })
                        return

                    yield _sse_event({"type": "token", "content": safe_chunk})

        tail = output_filter.flush()
        if output_filter.prompt_leak_blocked:
            log.warning("Blocked system prompt leak on stream flush (client=%s)", client_id)
            yield _sse_event({
                "type": "error",
                "code": "prompt_leak_blocked",
                "message": PROMPT_LEAK_FALLBACK_MESSAGE,
            })
            return
        if tail:
            accumulated += tail
            if contains_prompt_leak(accumulated):
                log.warning("Blocked system prompt leak on stream flush (client=%s)", client_id)
                yield _sse_event({
                    "type": "error",
                    "code": "prompt_leak_blocked",
                    "message": PROMPT_LEAK_FALLBACK_MESSAGE,
                })
                return
            yield _sse_event({"type": "token", "content": tail})

        yield _sse_event({"type": "done"})

    except httpx.HTTPError as exc:
        log.warning("NVIDIA NIM HTTP transport error during stream (client=%s): %s", client_id, exc)
        yield _sse_event({
            "type": "error",
            "code": "upstream_error",
            "message": "Unable to reach NVIDIA NIM right now. Please try again shortly.",
        })


async def complete_nvidia_chat(
    req: ChatRequest,
    client_id: str = "anonymous",
) -> dict[str, Any]:
    """Execute a synchronous (non-streaming) NVIDIA NIM chat completion."""
    last_msg = _extract_latest_user_message(req.messages)
    model = _get_model()

    history_injected, offending_role = scan_history_for_injection(req.messages)
    if history_injected or detect_prompt_injection(last_msg):
        log.info(
            "Blocked prompt injection attempt on chat endpoint (client=%s, role=%s)",
            client_id,
            offending_role or "user",
        )
        return {
            "reply": INJECTION_REFUSAL_MESSAGE,
            "model": model,
            "configured": is_nvidia_configured(),
            "blocked": True,
        }

    if not is_nvidia_configured():
        raise HTTPException(status_code=503, detail=UNCONFIGURED_KEY_MESSAGE)

    effective_job_ctx = sanitize_job_context(req.jobContext) if req.includeJobContext else None
    effective_cand_ctx: ChatCandidateContext | None = sanitize_candidate_context(req.candidateContext)
    snapshot = get_company_live_snapshot(last_msg, effective_job_ctx)
    sys_prompt = build_system_prompt(effective_job_ctx, effective_cand_ctx, snapshot)
    history = prepare_sanitized_history(req.messages)

    api_key = _get_api_key()
    base_url = _get_base_url()
    max_tokens = _get_max_tokens()
    temp = _get_temperature()

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }
    body = {
        "model": model,
        "messages": [{"role": "system", "content": sys_prompt}, *history],
        "reasoning_effort": _get_reasoning_effort(),
        "temperature": temp,
        "top_p": 0.9,
        "max_tokens": max_tokens,
        "stream": False,
    }

    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0, connect=10.0)) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json=body,
            )
    except httpx.HTTPError as exc:
        log.warning("NVIDIA NIM HTTP error on non-stream completion (client=%s): %s", client_id, exc)
        raise HTTPException(
            status_code=502,
            detail="Unable to reach NVIDIA NIM right now. Please try again shortly.",
        ) from exc

    if response.status_code != 200:
        _, message = _map_upstream_status_error(response.status_code)
        http_status = 429 if response.status_code == 429 else 502
        raise HTTPException(status_code=http_status, detail=message)

    data = response.json()
    choices = data.get("choices") or []
    raw_reply = ""
    if choices and isinstance(choices, list):
        msg_obj = choices[0].get("message") or {}
        raw_reply = msg_obj.get("content") or ""

    output_filter = OutputGuardrailStreamFilter()
    filtered = output_filter.feed(raw_reply) + output_filter.flush()
    clean_reply = scrub_pii(filtered.strip())

    if output_filter.prompt_leak_blocked or contains_prompt_leak(clean_reply):
        log.warning("Substituted fallback for potential prompt leak (client=%s)", client_id)
        clean_reply = PROMPT_LEAK_FALLBACK_MESSAGE

    return {
        "reply": clean_reply,
        "model": model,
        "configured": True,
        "blocked": False,
    }
