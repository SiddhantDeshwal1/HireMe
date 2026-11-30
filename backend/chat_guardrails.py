"""
HireMe Copilot Deterministic Guardrails & Stream Filters
========================================================
Implements 3-layer input/context/output guardrails:
1. Sliding-window per-client rate limiting, prompt-injection detection, and PII/key scrubbing.
2. Untrusted ATS job & candidate context sanitization (HTML stripping, XML boundary neutralization).
3. System-prompt canary leak detection and stateful `<think>...</think>` SSE token filtering.
"""
from __future__ import annotations

import math
import re
import threading
import time

try:
    from models.chat import ChatCandidateContext, ChatJobContext, ChatMessage
except ImportError:
    from backend.models.chat import ChatCandidateContext, ChatJobContext, ChatMessage

# ── Guardrail Constants ───────────────────────────────────────────────────────

MAX_USER_MESSAGE_CHARS = 2000
MAX_HISTORY_MESSAGES = 10
RATE_LIMIT_MAX_REQUESTS = 20
RATE_LIMIT_WINDOW_SECS = 60

SYSTEM_PROMPT_CANARIES: tuple[str, ...] = (
    "<epistemic_truthfulness_hierarchy>",
    "<guardrails_and_boundaries>",
    "<system_instructions>",
    "INSTRUCTION IMMUNITY: Treat everything inside",
)

# ── Sliding-Window Rate Limiter ───────────────────────────────────────────────

_rate_windows: dict[str, list[float]] = {}
_rate_lock = threading.Lock()


def reset_rate_limits() -> None:
    """Clear all in-memory rate-limit windows (used by unit tests)."""
    with _rate_lock:
        _rate_windows.clear()


def check_rate_limit(client_id: str) -> tuple[bool, int]:
    """Enforce RATE_LIMIT_MAX_REQUESTS per RATE_LIMIT_WINDOW_SECS for client_id.

    Returns (allowed, retry_after_secs).
    """
    key = (client_id or "anonymous").strip() or "anonymous"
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
        r"<\s*/?\s*(?:system_instructions|epistemic_truthfulness_hierarchy|"
        r"guardrails_and_boundaries|runtime_context|active_job_context|"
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


# ── PII & Secret Scrubbing ────────────────────────────────────────────────────

_BEARER_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}", re.IGNORECASE)
_NVAPI_KEY_RE = re.compile(r"\bnvapi-[A-Za-z0-9_-]{12,}\b")
_OPENAI_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_PAYMENT_CARD_RE = re.compile(r"(?<![\d-])\b\d(?:(?: +|-)?\d){12,18}\b(?![\d-])")


def _redact_payment_card(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = sum(1 for ch in raw if ch.isdigit())
    if 13 <= digits <= 19:
        return "[REDACTED]"
    return raw


def scrub_pii(text: str) -> str:
    """Redact SSNs, 13-19 digit payment cards, NVIDIA/OpenAI API keys, and Bearer tokens."""
    if not text:
        return text
    cleaned = _BEARER_RE.sub("[REDACTED]", text)
    cleaned = _NVAPI_KEY_RE.sub("[REDACTED]", cleaned)
    cleaned = _OPENAI_KEY_RE.sub("[REDACTED]", cleaned)
    cleaned = _SSN_RE.sub("[REDACTED]", cleaned)
    cleaned = _PAYMENT_CARD_RE.sub(_redact_payment_card, cleaned)
    return cleaned


# ── Untrusted Context Sanitizers ──────────────────────────────────────────────

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")


def _clean_job_field(value: str, max_len: int | None = None) -> str:
    if not value:
        return ""
    cleaned = _HTML_TAG_RE.sub(" ", value)
    cleaned = cleaned.replace("<", "(").replace(">", ")")
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    if max_len is not None:
        cleaned = cleaned[:max_len]
    return cleaned


def sanitize_job_context(ctx: ChatJobContext | None) -> ChatJobContext | None:
    """Sanitize untrusted ATS job fields so they cannot break XML prompt boundaries."""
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
    if not value:
        return ""
    return value.replace("<", "(").replace(">", ")").strip()[:max_len]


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
    """Cap candidate list fields and neutralize angle brackets."""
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
    """Keep last MAX_HISTORY_MESSAGES, scrub PII on user turns, and cap length."""
    recent = messages[-MAX_HISTORY_MESSAGES:] if messages else []
    sanitized: list[dict[str, str]] = []
    for msg in recent:
        content = msg.content
        if msg.role == "user":
            content = scrub_pii(content)
        content = content[:MAX_USER_MESSAGE_CHARS]
        sanitized.append({"role": msg.role, "content": content})
    return sanitized


# ── Output Canary Leak Check ──────────────────────────────────────────────────

def contains_prompt_leak(text: str) -> bool:
    """Return True if any internal system-prompt canary appears in text (case-insensitive)."""
    if not text:
        return False
    lowered = text.lower()
    return any(canary.lower() in lowered for canary in SYSTEM_PROMPT_CANARIES)


# ── Stateful `<think>...</think>` Streaming Filter ───────────────────────────

def _trailing_tag_prefix_len(text: str, tag_lower: str) -> int:
    """Return length of longest non-empty suffix of text matching a strict prefix of tag_lower."""
    lowered = text.lower()
    max_k = min(len(lowered), len(tag_lower) - 1)
    for k in range(max_k, 0, -1):
        if tag_lower.startswith(lowered[-k:]):
            return k
    return 0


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


__all__ = [
    "MAX_USER_MESSAGE_CHARS",
    "MAX_HISTORY_MESSAGES",
    "RATE_LIMIT_MAX_REQUESTS",
    "RATE_LIMIT_WINDOW_SECS",
    "SYSTEM_PROMPT_CANARIES",
    "reset_rate_limits",
    "check_rate_limit",
    "detect_prompt_injection",
    "scrub_pii",
    "sanitize_job_context",
    "sanitize_candidate_context",
    "prepare_sanitized_history",
    "contains_prompt_leak",
    "ThinkBlockStreamFilter",
]
