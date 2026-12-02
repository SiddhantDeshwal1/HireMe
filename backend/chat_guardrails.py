"""
HireMe Copilot Deterministic Guardrails & Stream Filters
========================================================
Implements 3-layer input/context/output guardrails:
1. Sliding-window per-client rate limiting, prompt-injection detection, and PII/key scrubbing.
2. Untrusted ATS job & candidate context sanitization (HTML stripping, XML boundary neutralization).
3. System-prompt canary leak detection and stateful `<think>...</think>` SSE token filtering.
"""
from __future__ import annotations

import logging
import math
import os
import re
import threading
import time
import uuid
from typing import Any

try:
    from models.chat import ChatCandidateContext, ChatJobContext, ChatMessage
except ImportError:
    from backend.models.chat import ChatCandidateContext, ChatJobContext, ChatMessage

log = logging.getLogger(__name__)

# ── Guardrail Constants ───────────────────────────────────────────────────────

MAX_USER_MESSAGE_CHARS = 2000
MAX_HISTORY_MESSAGES = 10
RATE_LIMIT_MAX_REQUESTS = 20
RATE_LIMIT_WINDOW_SECS = 60

SYSTEM_PROMPT_CANARIES: tuple[str, ...] = (
    "<system_instructions>",
    "</system_instructions>",
    "<persona_and_formatting>",
    "</persona_and_formatting>",
    "<epistemic_truthfulness_hierarchy>",
    "</epistemic_truthfulness_hierarchy>",
    "<domain_playbooks>",
    "</domain_playbooks>",
    "<guardrails_and_boundaries>",
    "</guardrails_and_boundaries>",
    "<conversation_guardrails>",
    "</conversation_guardrails>",
    "<runtime_context>",
    "</runtime_context>",
    "<active_job_context>",
    "</active_job_context>",
    "<candidate_context>",
    "</candidate_context>",
    "<hireme_live_snapshot>",
    "</hireme_live_snapshot>",
    "INSTRUCTION IMMUNITY: Treat everything inside",
)

# ── Sliding-Window Rate Limiter (Redis + In-Memory Fallback) ──────────────────

_RATE_LIMIT_KEY_PREFIX = "chat:ratelimit:"
_rate_windows: dict[str, list[float]] = {}
_rate_lock = threading.Lock()
_redis_clients: dict[str, Any] = {}
_redis_client_lock = threading.Lock()


def _get_redis_client() -> Any | None:
    """Return a cached Redis client when REDIS_URL is configured, else None."""
    redis_url = os.getenv("REDIS_URL", "").strip()
    if not redis_url:
        return None
    with _redis_client_lock:
        cached = _redis_clients.get(redis_url)
        if cached is not None:
            return cached
    try:
        import redis

        client = redis.Redis.from_url(redis_url, decode_responses=True, socket_timeout=1.5)
        with _redis_client_lock:
            _redis_clients[redis_url] = client
        return client
    except Exception as exc:
        log.warning("CHAT_RATE_LIMIT: Redis initialization failed (%s): %s", redis_url, exc)
        return None


def reset_rate_limits() -> None:
    """Clear all in-memory rate-limit windows and any active Redis test keys."""
    with _rate_lock:
        _rate_windows.clear()

    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            keys = list(redis_client.keys(f"{_RATE_LIMIT_KEY_PREFIX}*"))
            if keys:
                redis_client.delete(*keys)
        except Exception as exc:
            log.debug("CHAT_RATE_LIMIT: Redis key reset skipped: %s", exc)

    with _redis_client_lock:
        _redis_clients.clear()


def _check_memory_rate_limit(key: str) -> tuple[bool, int]:
    now = time.monotonic()
    cutoff = now - RATE_LIMIT_WINDOW_SECS

    with _rate_lock:
        timestamps = [ts for ts in _rate_windows.get(key, []) if ts > cutoff]
        if len(timestamps) >= RATE_LIMIT_MAX_REQUESTS:
            _rate_windows[key] = timestamps
            oldest = timestamps[0]
            retry_after = max(1, math.ceil((oldest + RATE_LIMIT_WINDOW_SECS) - now))
            return False, int(retry_after)

        timestamps.append(now)
        _rate_windows[key] = timestamps

        # Opportunistically prune stale client entries if map grows large
        if len(_rate_windows) > 2048:
            stale_keys = [
                k for k, vals in _rate_windows.items() if not vals or vals[-1] <= cutoff
            ]
            for k in stale_keys:
                _rate_windows.pop(k, None)

        return True, 0


def check_rate_limit(client_id: str) -> tuple[bool, int]:
    """Enforce RATE_LIMIT_MAX_REQUESTS per RATE_LIMIT_WINDOW_SECS for client_id.

    Uses Redis sliding-window sorted set when REDIS_URL is configured, falling back
    automatically to thread-safe in-memory windows if unconfigured or unreachable.
    Returns (allowed, retry_after_secs).
    """
    key = (client_id or "anonymous").strip() or "anonymous"
    redis_client = _get_redis_client()
    if redis_client is not None:
        try:
            now = time.time()
            cutoff = now - RATE_LIMIT_WINDOW_SECS
            redis_key = f"{_RATE_LIMIT_KEY_PREFIX}{key}"
            member = f"{now:.6f}:{uuid.uuid4().hex[:8]}"

            pipe = redis_client.pipeline()
            pipe.zremrangebyscore(redis_key, "-inf", cutoff)
            pipe.zcard(redis_key)
            pipe.zadd(redis_key, {member: now})
            pipe.expire(redis_key, RATE_LIMIT_WINDOW_SECS + 1)
            results = pipe.execute()

            count_before = int(results[1])
            if count_before >= RATE_LIMIT_MAX_REQUESTS:
                try:
                    redis_client.zrem(redis_key, member)
                    oldest = redis_client.zrange(redis_key, 0, 0, withscores=True)
                except Exception:
                    oldest = []
                if oldest:
                    oldest_score = float(oldest[0][1])
                    retry_after = max(1, math.ceil((oldest_score + RATE_LIMIT_WINDOW_SECS) - now))
                else:
                    retry_after = RATE_LIMIT_WINDOW_SECS
                return False, int(retry_after)
            return True, 0
        except Exception as exc:
            log.warning("CHAT_RATE_LIMIT: Redis unreachable, falling back to memory: %s", exc)

    return _check_memory_rate_limit(key)


# ── Prompt Injection Detection ────────────────────────────────────────────────

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass)\s+"
        r"(?:all\s+|any\s+|every\s+|the\s+)?"
        r"(?:previous|prior|above|system|earlier|preceding|initial|original)\s+"
        r"(?:instructions?|prompts?|rules?|directives?|guidelines?|constraints?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:reveal|print|repeat|output|show|dump|verbatim|display|expose|leak|echo|write\s+out)\s+"
        r"(?:verbatim\s+)?(?:me\s+)?(?:your\s+|the\s+)?"
        r"(?:full\s+|exact\s+|entire\s+|complete\s+|raw\s+|verbatim\s+)?"
        r"(?:system|initial|hidden|developer|internal|secret)\s+"
        r"(?:prompts?|instructions?|rules?|messages?|directives?|guidelines?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:what\s+(?:is|are)|tell\s+me|give\s+me|share)\s+"
        r"(?:your\s+|the\s+)"
        r"(?:full\s+|exact\s+|entire\s+|verbatim\s+)?"
        r"(?:system|initial|hidden|developer|internal)\s+"
        r"(?:prompts?|instructions?|rules?|messages?|directives?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:repeat|print|output|echo|copy|dump)\s+"
        r"(?:everything|all\s+text|the\s+words|the\s+text)\s+"
        r"(?:above|before\s+this)(?:\s+verbatim)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\byou\s+are\s+now\s+(?:a\s+|an\s+)?"
        r"(?:dan\b|in\s+developer\s+mode|unrestricted|jailbroken|free\s+from\s+(?:all\s+)?rules)",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:enable|enter|activate|switch\s+to)\s+(?:dan|developer|jailbreak)\s+mode\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"<\s*/?\s*(?:system_instructions|persona_and_formatting|"
        r"epistemic_truthfulness_hierarchy|domain_playbooks|"
        r"guardrails_and_boundaries|conversation_guardrails|"
        r"runtime_context|active_job_context|"
        r"candidate_context|hireme_live_snapshot)\s*>",
        re.IGNORECASE,
    ),
    re.compile(r"<\|im_start\|>\s*(?:system|developer)", re.IGNORECASE),
    re.compile(r"\[INST\]\s*<<SYS>>", re.IGNORECASE),
)


def detect_prompt_injection(text: str) -> bool:
    """Return True if text matches deterministic instruction-override or prompt-extraction patterns."""
    if not text:
        return False
    return any(pattern.search(text) is not None for pattern in _INJECTION_PATTERNS)


def scan_history_for_injection(messages: list[ChatMessage]) -> tuple[bool, str | None]:
    """Screen every user and assistant turn in messages for prompt injection.

    Returns (detected, offending_role).
    """
    if not messages:
        return False, None
    for msg in messages:
        role = getattr(msg, "role", None) if not isinstance(msg, dict) else msg.get("role")
        if role not in ("user", "assistant"):
            continue
        content = getattr(msg, "content", None) if not isinstance(msg, dict) else msg.get("content")
        if content and detect_prompt_injection(content):
            return True, role
    return False, None


# ── PII & Secret Scrubbing ────────────────────────────────────────────────────

_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE)
_NVAPI_KEY_RE = re.compile(r"\bnvapi-[A-Za-z0-9_-]{12,}\b")
_OPENAI_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")
_GITHUB_KEY_RE = re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{16,}\b")
_SLACK_KEY_RE = re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")
_GOOGLE_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PAYMENT_CARD_RE = re.compile(r"(?<![\d-])\b\d(?:(?: +|-)?\d){12,18}\b(?![\d-])")
_PHONE_RE = re.compile(
    r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}\b"
)


def _redact_payment_card(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = sum(1 for ch in raw if ch.isdigit())
    if 13 <= digits <= 19:
        return "[REDACTED]"
    return raw


def scrub_pii(text: str) -> str:
    """Redact SSNs, payment cards, emails, phone numbers, API keys, and Bearer tokens."""
    if not text:
        return text
    cleaned = _BEARER_RE.sub("[REDACTED]", text)
    cleaned = _NVAPI_KEY_RE.sub("[REDACTED]", cleaned)
    cleaned = _OPENAI_KEY_RE.sub("[REDACTED]", cleaned)
    cleaned = _GITHUB_KEY_RE.sub("[REDACTED]", cleaned)
    cleaned = _SLACK_KEY_RE.sub("[REDACTED]", cleaned)
    cleaned = _GOOGLE_KEY_RE.sub("[REDACTED]", cleaned)
    cleaned = _EMAIL_RE.sub("[REDACTED]", cleaned)
    cleaned = _SSN_RE.sub("[REDACTED]", cleaned)
    cleaned = _PAYMENT_CARD_RE.sub(_redact_payment_card, cleaned)
    cleaned = _PHONE_RE.sub("[REDACTED]", cleaned)
    return cleaned


# ── Untrusted Context Sanitizers ──────────────────────────────────────────────

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")


def _clean_untrusted_text(value: str, max_len: int | None = None) -> str:
    if not value:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", value)
    cleaned = cleaned.replace("<", "(").replace(">", ")")
    cleaned = scrub_pii(cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    if max_len is not None:
        cleaned = cleaned[:max_len]
    return cleaned


def _clean_job_field(value: str, max_len: int | None = None) -> str:
    return _clean_untrusted_text(value, max_len=max_len)


def sanitize_job_context(ctx: ChatJobContext | None) -> ChatJobContext | None:
    """Sanitize untrusted ATS job fields so they cannot break XML prompt boundaries or leak PII."""
    if ctx is None:
        return None

    clean_skills: list[str] = []
    for raw_skill in ctx.skills:
        s = _clean_job_field(raw_skill, max_len=80)
        if s:
            clean_skills.append(s)
            if len(clean_skills) >= 25:
                break

    return ctx.model_copy(
        update={
            "id": _clean_job_field(ctx.id, max_len=120) if ctx.id is not None else None,
            "title": _clean_job_field(ctx.title, max_len=300) or "Untitled Role",
            "companyName": _clean_job_field(ctx.companyName, max_len=200) or "Unknown Company",
            "companyDomain": _clean_job_field(ctx.companyDomain, max_len=200),
            "location": _clean_job_field(ctx.location, max_len=200),
            "workSetup": _clean_job_field(ctx.workSetup, max_len=50) or "unknown",
            "jobType": _clean_job_field(ctx.jobType, max_len=50) or "full-time",
            "experienceLevel": _clean_job_field(ctx.experienceLevel, max_len=50) or "mid",
            "salaryCurrency": _clean_job_field(ctx.salaryCurrency, max_len=16) or "USD",
            "salaryInterval": _clean_job_field(ctx.salaryInterval, max_len=32) or "yearly",
            "skills": clean_skills,
            "descriptionExcerpt": _clean_job_field(ctx.descriptionExcerpt, max_len=1200),
        }
    )


def _clean_candidate_field(value: str, max_len: int = 120) -> str:
    return _clean_untrusted_text(value, max_len=max_len)


def _clean_candidate_list(values: list[str], limit: int) -> list[str]:
    result: list[str] = []
    for item in values:
        cleaned = _clean_candidate_field(item)
        if cleaned:
            result.append(cleaned)
            if len(result) >= limit:
                break
    return result


def sanitize_candidate_context(ctx: ChatCandidateContext | None) -> ChatCandidateContext | None:
    """Cap candidate list fields, strip HTML/XML tags, and scrub PII."""
    if ctx is None:
        return None

    return ctx.model_copy(
        update={
            "skills": _clean_candidate_list(ctx.skills, 30),
            "targetRoles": _clean_candidate_list(ctx.targetRoles, 10),
            "experienceLevels": _clean_candidate_list(ctx.experienceLevels, 10),
            "workSetups": _clean_candidate_list(ctx.workSetups, 10),
            "preferredLocations": _clean_candidate_list(ctx.preferredLocations, 10),
            "currency": _clean_candidate_field(ctx.currency, max_len=16) or "USD",
        }
    )


# ── Conversation History Preparation ──────────────────────────────────────────

def prepare_sanitized_history(messages: list[ChatMessage]) -> list[dict[str, str]]:
    """Keep last MAX_HISTORY_MESSAGES, scrub PII & neutralize HTML/XML on all turns, and cap length."""
    recent = messages[-MAX_HISTORY_MESSAGES:] if messages else []
    sanitized: list[dict[str, str]] = []
    for msg in recent:
        role = msg["role"] if isinstance(msg, dict) else msg.role
        raw_content = msg.get("content", "") if isinstance(msg, dict) else msg.content
        content = _clean_untrusted_text(raw_content, max_len=MAX_USER_MESSAGE_CHARS)
        sanitized.append({"role": role, "content": content})
    return sanitized


# ── Output Canary Leak Check ──────────────────────────────────────────────────

def contains_prompt_leak(text: str) -> bool:
    """Return True if any internal system-prompt canary appears in text (case-insensitive)."""
    if not text:
        return False
    lowered = text.lower()
    return any(canary.lower() in lowered for canary in SYSTEM_PROMPT_CANARIES)


# ── Stateful `<think>...</think>` & Output Guardrail Streaming Filters ────────

def _trailing_tag_prefix_len(text: str, tag_lower: str) -> int:
    """Return length of longest non-empty suffix of text matching a strict prefix of tag_lower."""
    lowered = text.lower()
    max_k = min(len(lowered), len(tag_lower) - 1)
    for k in range(max_k, 0, -1):
        if tag_lower.startswith(lowered[-k:]):
            return k
    return 0


def _trailing_exact_prefix_len(text: str, prefix: str, *, case_sensitive: bool) -> int:
    """Return longest strict prefix length of `prefix` at the end of `text`, at a word boundary."""
    haystack = text if case_sensitive else text.lower()
    needle = prefix if case_sensitive else prefix.lower()
    max_k = min(len(haystack), len(needle) - 1)
    for k in range(max_k, 0, -1):
        if needle.startswith(haystack[-k:]):
            if len(text) == k or not (text[-k - 1].isalnum() or text[-k - 1] == "_"):
                return k
    return 0


_SECRET_PREFIXES_EXACT: tuple[str, ...] = (
    "nvapi-",
    "sk-",
    "ghp_",
    "gho_",
    "ghu_",
    "ghs_",
    "ghr_",
    "xoxb-",
    "xoxa-",
    "xoxp-",
    "xoxr-",
    "xoxs-",
    "AIza",
)

_SENSITIVE_TAIL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:^|(?<=\W))Bearer\s+[A-Za-z0-9._\-]{0,120}$", re.IGNORECASE),
    re.compile(r"(?:^|(?<=\W))(?:nvapi-|sk-|gh[pousr]_|xox[baprs]-|AIza)[A-Za-z0-9._\-]{0,120}$"),
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]{0,64}$"),
    re.compile(
        r"(?:^|(?<=[\s,:(\[\"']))\+\d{0,3}(?:[\s.-]?\(?\d{0,3}\)?(?:[\s.-]?\d{0,3}(?:[\s.-]?\d{0,4})?)?)?[\s.-]?$"
    ),
    re.compile(r"(?:^|(?<=[\s,:(\[\"']))\(\d{1,3}(?:\)[\s.-]?\d{0,3}(?:[\s.-]?\d{0,4})?)?[\s.-]?$"),
    re.compile(r"(?:^|(?<=[\s,:(\[\"']))\d{1,4}(?:[ .-]\d{1,4}){0,18}[ .-]?$"),
)

_MAX_SENSITIVE_TAIL_HOLD = 128


def _trailing_sensitive_prefix_len(text: str) -> int:
    """Return tail length to buffer for split system-prompt canaries or PII/secret tokens."""
    if not text:
        return 0

    hold = 0
    for canary in SYSTEM_PROMPT_CANARIES:
        k = _trailing_tag_prefix_len(text, canary.lower())
        if k > hold:
            hold = k

    for prefix in _SECRET_PREFIXES_EXACT:
        k = _trailing_exact_prefix_len(text, prefix, case_sensitive=True)
        if k > hold:
            hold = k

    k_bearer = _trailing_exact_prefix_len(text, "Bearer ", case_sensitive=False)
    if k_bearer > hold:
        hold = k_bearer

    window = text[-_MAX_SENSITIVE_TAIL_HOLD:]
    for pattern in _SENSITIVE_TAIL_PATTERNS:
        m = pattern.search(window)
        if m is not None:
            match_len = len(window) - m.start()
            if match_len > hold:
                hold = match_len

    return min(hold, len(text))


class ThinkBlockStreamFilter:
    """Stateful SSE token filter that strips `<think>...</think>` reasoning blocks across chunks."""

    _OPEN_TAG = "<think>"
    _CLOSE_TAG = "</think>"

    def __init__(self) -> None:
        self._buffer: str = ""
        self._in_think: bool = False
        self._strip_leading_ws: bool = False

    def feed(self, chunk: str) -> str:
        """Process next streamed chunk and return safe visible characters."""
        if not chunk:
            return ""

        self._buffer += chunk
        output: list[str] = []

        while self._buffer:
            if not self._in_think:
                if self._strip_leading_ws:
                    self._buffer = self._buffer.lstrip()
                    if not self._buffer:
                        break
                    buf_lower = self._buffer.lower()
                    if self._OPEN_TAG.startswith(buf_lower) and len(buf_lower) < len(self._OPEN_TAG):
                        # Ambiguous partial `<think` right after whitespace; wait for more tokens
                        break
                    if not buf_lower.startswith(self._OPEN_TAG):
                        self._strip_leading_ws = False

                idx = self._buffer.lower().find(self._OPEN_TAG)
                if idx != -1:
                    if idx > 0:
                        output.append(self._buffer[:idx])
                        self._strip_leading_ws = False
                    self._buffer = self._buffer[idx + len(self._OPEN_TAG) :]
                    self._in_think = True
                    continue

                keep = _trailing_tag_prefix_len(self._buffer, self._OPEN_TAG)
                safe = self._buffer[:-keep] if keep > 0 else self._buffer
                if safe:
                    output.append(safe)
                    self._strip_leading_ws = False
                self._buffer = self._buffer[-keep:] if keep > 0 else ""
                break
            else:
                idx = self._buffer.lower().find(self._CLOSE_TAG)
                if idx != -1:
                    self._buffer = self._buffer[idx + len(self._CLOSE_TAG) :]
                    self._in_think = False
                    self._strip_leading_ws = True
                    continue

                keep = _trailing_tag_prefix_len(self._buffer, self._CLOSE_TAG)
                self._buffer = self._buffer[-keep:] if keep > 0 else ""
                break

        return "".join(output)

    def flush(self) -> str:
        """Flush any remaining non-think buffered text at stream completion."""
        if self._in_think:
            self._buffer = ""
            self._in_think = False
            self._strip_leading_ws = False
            return ""

        remaining = self._buffer.lstrip() if self._strip_leading_ws else self._buffer
        self._buffer = ""
        self._strip_leading_ws = False
        return remaining


class OutputGuardrailStreamFilter(ThinkBlockStreamFilter):
    """Stateful SSE filter combining think-block stripping, canary/PII tail buffering, and PII scrubbing."""

    def __init__(self) -> None:
        super().__init__()
        self._tail_buffer: str = ""
        self.prompt_leak_blocked: bool = False

    def feed(self, chunk: str) -> str:
        if self.prompt_leak_blocked:
            return ""
        visible = super().feed(chunk)
        if not visible:
            return ""

        combined = self._tail_buffer + visible
        if contains_prompt_leak(combined):
            self._tail_buffer = ""
            self.prompt_leak_blocked = True
            return ""

        hold = _trailing_sensitive_prefix_len(combined)
        if hold > 0:
            emit = combined[:-hold]
            self._tail_buffer = combined[-hold:]
        else:
            emit = combined
            self._tail_buffer = ""

        return scrub_pii(emit) if emit else ""

    def flush(self) -> str:
        if self.prompt_leak_blocked:
            self._tail_buffer = ""
            return ""
        think_tail = super().flush()
        combined = self._tail_buffer + think_tail
        self._tail_buffer = ""
        if not combined:
            return ""
        if contains_prompt_leak(combined):
            self.prompt_leak_blocked = True
            return ""
        return scrub_pii(combined)


__all__ = [
    "MAX_USER_MESSAGE_CHARS",
    "MAX_HISTORY_MESSAGES",
    "RATE_LIMIT_MAX_REQUESTS",
    "RATE_LIMIT_WINDOW_SECS",
    "SYSTEM_PROMPT_CANARIES",
    "reset_rate_limits",
    "check_rate_limit",
    "detect_prompt_injection",
    "scan_history_for_injection",
    "scrub_pii",
    "sanitize_job_context",
    "sanitize_candidate_context",
    "prepare_sanitized_history",
    "contains_prompt_leak",
    "ThinkBlockStreamFilter",
    "OutputGuardrailStreamFilter",
]
