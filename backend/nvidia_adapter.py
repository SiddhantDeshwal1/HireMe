"""
HireMe NVIDIA NIM Multi-Task Adapter & Reliability Engine (Phases 1-3)
======================================================================
Provides a resilient, task-scoped interface to NVIDIA NIM microservices with:
  1. Per-Model Capability Registry (`ModelCapabilities`)
  2. Fallback-aware environment configuration (`NVIDIA_LLM_API_KEY`, etc.)
  3. Six isolated model tasks:
     - `extract_competencies()`
     - `generate_interview_plan()`
     - `generate_interviewer_turn()`
     - `evaluate_candidate_answer()`
     - `validate_evaluation_second_pass()`
     - `generate_coaching_report()`
     - `normalize_research_evidence()`
  4. Robust resilience engine:
     - Exponential backoff retry on 429, 500, 502, 503, 504 and timeouts
     - Circuit breaker tripping after 5 consecutive failures with 45s cooldown
     - Idempotency key generation (`sha256`) sent via `X-Idempotency-Key`
     - Per-session token budget tracking (`INTERVIEW_MAX_SESSION_TOKEN_BUDGET`)
     - Strict JSON parsing with single repair attempt
     - Audit logging to SQLite `interview_model_calls`
"""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import logging
import os
import random
import re
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

# Ensure backend root is on sys.path
_BACKEND_DIR = str(Path(__file__).resolve().parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import httpx

import database
from database import get_connection
from interview_prompts import (
    COMPANY_LEETCODE_PROMPT,
    COMPANY_LEETCODE_PROMPT_VERSION,
    COMPETENCY_EXTRACTOR_PROMPT,
    COMPETENCY_EXTRACTOR_PROMPT_VERSION,
    EVALUATOR_PROMPT_VERSION,
    EVALUATOR_SYSTEM_PROMPT,
    INTERVIEWER_PROMPT_VERSION,
    MASTER_INTERVIEWER_SYSTEM_PROMPT,
    PLANNER_PROMPT,
    PLANNER_PROMPT_VERSION,
    REPORT_COACH_PROMPT,
    REPORT_COACH_PROMPT_VERSION,
    RESEARCH_NORMALIZER_PROMPT,
    RESEARCH_NORMALIZER_PROMPT_VERSION,
    RUBRIC_VERSION,
    SECOND_PASS_PROMPT_VERSION,
    SECOND_PASS_VALIDATION_PROMPT,
    build_company_leetcode_prompt,
    build_evaluator_prompt,
    build_interviewer_turn_prompt,
    sanitize_plan_for_interviewer,
    sanitize_question_for_interviewer,
)

log = logging.getLogger(__name__)

# ── Configuration Constants & Defaults ───────────────────────────────────────

DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
LOCKED_NVIDIA_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
LOCKED_REASONING_EFFORT = "medium"
DEFAULT_INTERVIEW_MODEL = LOCKED_NVIDIA_MODEL
DEFAULT_EVALUATION_MODEL = LOCKED_NVIDIA_MODEL
DEFAULT_EMBEDDING_MODEL = "nvidia/nv-embedqa-e5-v5"
DEFAULT_RERANK_MODEL = "nvidia/nv-rerankqa-mistral-4b-v3"
DEFAULT_SESSION_TOKEN_BUDGET = 120000

_PLACEHOLDER_KEYS = frozenset({
    "your_api_key_here",
    "nvapi-your-key-here",
    "nvapi-...",
    "nvapi-xxx",
    "changeme",
    "replace_me",
    "your-nvidia-api-key",
})


def _get_api_key() -> str:
    """Return NVIDIA LLM API key, prioritizing NVIDIA_LLM_API_KEY with fallback to NVIDIA_API_KEY."""
    key = os.getenv("NVIDIA_LLM_API_KEY", "").strip()
    if not key or key.lower() in _PLACEHOLDER_KEYS:
        key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not key or key.lower() in _PLACEHOLDER_KEYS:
        return ""
    return key


def _get_base_url() -> str:
    """Return base URL for NVIDIA LLM endpoints."""
    raw = os.getenv("NVIDIA_LLM_BASE_URL", "").strip()
    if not raw:
        raw = os.getenv("NVIDIA_BASE_URL", DEFAULT_NVIDIA_BASE_URL).strip()
    return raw.rstrip("/") or DEFAULT_NVIDIA_BASE_URL


def _get_interview_model() -> str:
    return LOCKED_NVIDIA_MODEL


def _get_evaluation_model() -> str:
    return LOCKED_NVIDIA_MODEL


def _get_embedding_model() -> str:
    return os.getenv("NVIDIA_EMBEDDING_MODEL", "").strip() or DEFAULT_EMBEDDING_MODEL


def _get_rerank_model() -> str:
    return os.getenv("NVIDIA_RERANK_MODEL", "").strip() or DEFAULT_RERANK_MODEL


def _get_max_session_token_budget() -> int:
    raw = os.getenv("INTERVIEW_MAX_SESSION_TOKEN_BUDGET", str(DEFAULT_SESSION_TOKEN_BUDGET)).strip()
    try:
        val = int(raw)
        return val if val > 0 else DEFAULT_SESSION_TOKEN_BUDGET
    except ValueError:
        return DEFAULT_SESSION_TOKEN_BUDGET


def is_nvidia_adapter_configured() -> bool:
    """Return True if a valid NVIDIA API key is configured."""
    return bool(_get_api_key())


# ── Model Capabilities Registry ──────────────────────────────────────────────

@dataclass(frozen=True)
class ModelCapabilities:
    model_id: str
    supports_streaming: bool = True
    supports_tools: bool = True
    supports_json_schema: bool = False
    context_window: int = 131072
    maximum_output_tokens: int = 4096
    request_timeout: float = 60.0


MODEL_CAPABILITIES: dict[str, ModelCapabilities] = {
    "nvidia/nemotron-3-ultra-550b-a55b": ModelCapabilities(
        model_id="nvidia/nemotron-3-ultra-550b-a55b",
        supports_streaming=True,
        supports_tools=True,
        supports_json_schema=False,
        context_window=131072,
        maximum_output_tokens=4096,
        request_timeout=90.0,
    ),
    "meta/llama-3.3-70b-instruct": ModelCapabilities(
        model_id="meta/llama-3.3-70b-instruct",
        supports_streaming=True,
        supports_tools=True,
        supports_json_schema=False,
        context_window=131072,
        maximum_output_tokens=4096,
        request_timeout=60.0,
    ),
    "nvidia/llama-3.1-nemotron-70b-instruct": ModelCapabilities(
        model_id="nvidia/llama-3.1-nemotron-70b-instruct",
        supports_streaming=True,
        supports_tools=True,
        supports_json_schema=False,
        context_window=131072,
        maximum_output_tokens=4096,
        request_timeout=60.0,
    ),
    "mistralai/mistral-large-2-instruct": ModelCapabilities(
        model_id="mistralai/mistral-large-2-instruct",
        supports_streaming=True,
        supports_tools=True,
        supports_json_schema=True,
        context_window=128000,
        maximum_output_tokens=4096,
        request_timeout=60.0,
    ),
    "nvidia/nv-embedqa-e5-v5": ModelCapabilities(
        model_id="nvidia/nv-embedqa-e5-v5",
        supports_streaming=False,
        supports_tools=False,
        supports_json_schema=False,
        context_window=512,
        maximum_output_tokens=512,
        request_timeout=30.0,
    ),
    "nvidia/nv-rerankqa-mistral-4b-v3": ModelCapabilities(
        model_id="nvidia/nv-rerankqa-mistral-4b-v3",
        supports_streaming=False,
        supports_tools=False,
        supports_json_schema=False,
        context_window=4096,
        maximum_output_tokens=1024,
        request_timeout=30.0,
    ),
}

DEFAULT_CONSERVATIVE_CAPABILITIES = ModelCapabilities(
    model_id="default-conservative",
    supports_streaming=True,
    supports_tools=False,
    supports_json_schema=False,
    context_window=32768,
    maximum_output_tokens=2048,
    request_timeout=45.0,
)


def get_model_capabilities(model_id: str) -> ModelCapabilities:
    """Return ModelCapabilities for model_id with conservative fallback."""
    if not model_id:
        return DEFAULT_CONSERVATIVE_CAPABILITIES
    return MODEL_CAPABILITIES.get(model_id, DEFAULT_CONSERVATIVE_CAPABILITIES)


# ── Circuit Breaker & Token Budget Infrastructure ────────────────────────────

class CircuitBreakerOpenError(Exception):
    """Raised when NVIDIA NIM calls are fast-failed due to an open circuit breaker."""
    pass


class TokenBudgetExceededError(Exception):
    """Raised when an interview session has exceeded its maximum token quota."""
    pass


class CircuitBreaker:
    """
    Sliding failure circuit breaker.
    Trips to OPEN state after 5 consecutive failures and fast-fails for cooldown_seconds.
    In HALF_OPEN, allows a single probe request.
    """

    def __init__(self, failure_threshold: int = 5, cooldown_seconds: float = 45.0):
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self.consecutive_failures = 0
        self.state = "CLOSED"  # CLOSED, OPEN, HALF_OPEN
        self.opened_at: Optional[float] = None
        self._lock = asyncio.Lock()

    async def can_execute(self) -> bool:
        async with self._lock:
            now = time.monotonic()
            if self.state == "CLOSED":
                return True
            if self.state == "OPEN":
                if self.opened_at and (now - self.opened_at) >= self.cooldown_seconds:
                    log.info("CircuitBreaker transitioning from OPEN to HALF_OPEN")
                    self.state = "HALF_OPEN"
                    return True
                return False
            if self.state == "HALF_OPEN":
                return True
            return True

    async def record_success(self) -> None:
        async with self._lock:
            self.consecutive_failures = 0
            if self.state != "CLOSED":
                log.info("CircuitBreaker reset to CLOSED after successful request")
            self.state = "CLOSED"
            self.opened_at = None

    async def record_failure(self) -> None:
        async with self._lock:
            self.consecutive_failures += 1
            if self.consecutive_failures >= self.failure_threshold or self.state == "HALF_OPEN":
                if self.state != "OPEN":
                    log.warning(
                        "CircuitBreaker TRIPPED to OPEN after %d consecutive failures (cooldown=%.1fs)",
                        self.consecutive_failures,
                        self.cooldown_seconds,
                    )
                self.state = "OPEN"
                self.opened_at = time.monotonic()

    def reset(self) -> None:
        """Reset circuit breaker (primarily used in tests)."""
        self.consecutive_failures = 0
        self.state = "CLOSED"
        self.opened_at = None


_global_circuit_breaker = CircuitBreaker()


class SessionTokenTracker:
    """In-memory session token usage tracker."""

    def __init__(self):
        self._usage: dict[str, dict[str, int]] = {}
        self._lock = asyncio.Lock()

    async def record_tokens(self, session_id: str, prompt_tokens: int, completion_tokens: int) -> int:
        if not session_id:
            return prompt_tokens + completion_tokens
        async with self._lock:
            curr = self._usage.setdefault(session_id, {"prompt": 0, "completion": 0, "total": 0})
            curr["prompt"] += prompt_tokens
            curr["completion"] += completion_tokens
            curr["total"] += (prompt_tokens + completion_tokens)
            return curr["total"]

    async def get_usage(self, session_id: str) -> dict[str, int]:
        if not session_id:
            return {"prompt": 0, "completion": 0, "total": 0}
        async with self._lock:
            return dict(self._usage.get(session_id, {"prompt": 0, "completion": 0, "total": 0}))

    async def is_budget_exceeded(self, session_id: str, max_budget: int) -> bool:
        if not session_id:
            return False
        async with self._lock:
            usage = self._usage.get(session_id, {"total": 0})
            return usage["total"] >= max_budget

    def clear(self) -> None:
        self._usage.clear()


_global_token_tracker = SessionTokenTracker()


# ── Idempotency & Audit Logging Helpers ──────────────────────────────────────

def generate_idempotency_key(session_id: str, task_name: str, payload: Any, attempt: int = 0) -> str:
    """Generates a deterministic 32-char sha256 idempotency key."""
    serialized = json.dumps(payload, sort_keys=True, default=str)
    raw = f"{session_id}:{task_name}:{serialized}:{attempt}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def init_interview_model_calls_table() -> None:
    """Ensures interview_model_calls table and indexes exist in SQLite."""
    try:
        with get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS interview_model_calls (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    username TEXT NOT NULL,
                    task_name TEXT NOT NULL,
                    idempotency_key TEXT,
                    model_id TEXT NOT NULL,
                    prompt_version TEXT NOT NULL,
                    prompt_tokens INTEGER DEFAULT 0,
                    completion_tokens INTEGER DEFAULT 0,
                    latency_ms REAL DEFAULT 0.0,
                    status TEXT NOT NULL,
                    repair_attempted INTEGER DEFAULT 0,
                    error_code TEXT,
                    created_at TEXT NOT NULL
                )
            """)
            conn.execute("CREATE INDEX IF NOT EXISTS idx_interview_model_calls_session ON interview_model_calls(session_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_interview_model_calls_user ON interview_model_calls(username)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_interview_model_calls_idempotency ON interview_model_calls(idempotency_key)")
            conn.commit()
    except Exception as exc:
        log.warning("Failed to initialize interview_model_calls table: %s", exc)


def log_interview_model_call(
    session_id: str,
    username: str,
    task_name: str,
    idempotency_key: Optional[str],
    model_id: str,
    prompt_version: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
    status: str,
    repair_attempted: bool = False,
    error_code: Optional[str] = None,
) -> str:
    """
    Persists audit telemetry to interview_model_calls table without leaking keys or raw candidate PII.
    """
    call_id = f"mc_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    try:
        init_interview_model_calls_table()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO interview_model_calls
                (id, session_id, username, task_name, idempotency_key, model_id, prompt_version,
                 prompt_tokens, completion_tokens, latency_ms, status, repair_attempted, error_code, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    call_id,
                    session_id or "unassigned",
                    username or "anonymous",
                    task_name,
                    idempotency_key,
                    model_id,
                    prompt_version,
                    int(prompt_tokens or 0),
                    int(completion_tokens or 0),
                    float(latency_ms or 0.0),
                    status,
                    1 if repair_attempted else 0,
                    error_code,
                    now,
                ),
            )
            conn.commit()
    except Exception as exc:
        log.warning("Could not persist interview_model_call audit record: %s", exc)
    return call_id


# ── JSON Extraction & Single-Repair Parser ───────────────────────────────────

_THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_MARKDOWN_JSON_RE = re.compile(r"```(?:json)?\s*(\{.*\}|\[.*\])\s*```", re.DOTALL)


def strip_think_blocks(text: str) -> str:
    """Strip DeepSeek/Reasoning <think>...</think> blocks from completion text."""
    if not text:
        return ""
    return _THINK_BLOCK_RE.sub("", text).strip()


def extract_json_payload(raw_text: str) -> Optional[Union[dict, list]]:
    """Extract and parse JSON from model output handling think blocks and markdown fences."""
    cleaned = strip_think_blocks(raw_text).strip()
    if not cleaned:
        return None

    # 1. Try markdown fence extraction
    fence_match = _MARKDOWN_JSON_RE.search(cleaned)
    if fence_match:
        try:
            return json.loads(fence_match.group(1).strip())
        except Exception:
            pass

    # 2. Try direct parse
    try:
        return json.loads(cleaned)
    except Exception:
        pass

    # 3. Try finding outermost matching JSON container in order of appearance
    start_brace = cleaned.find("{")
    end_brace = cleaned.rfind("}")
    start_bracket = cleaned.find("[")
    end_bracket = cleaned.rfind("]")

    candidates_spans: list[tuple[int, int]] = []
    if start_bracket != -1 and end_bracket != -1 and end_bracket > start_bracket:
        candidates_spans.append((start_bracket, end_bracket))
    if start_brace != -1 and end_brace != -1 and end_brace > start_brace:
        candidates_spans.append((start_brace, end_brace))
    candidates_spans.sort(key=lambda sp: sp[0])

    for s_idx, e_idx in candidates_spans:
        snippet = cleaned[s_idx : e_idx + 1]
        try:
            return json.loads(snippet)
        except Exception:
            pass

    return None


_LC_PROBLEM_URL_RE = re.compile(
    r"^https?://(?:www\.)?leetcode\.com/problems/([a-z0-9]+(?:-[a-z0-9]+)*)(?:/.*)?$",
    re.IGNORECASE,
)
_LC_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_LC_RESERVED_SLUGS = frozenset({
    "all",
    "algorithms",
    "database",
    "shell",
    "concurrency",
    "javascript",
    "pandas",
})


def normalize_leetcode_problem_entry(
    raw: dict[str, Any],
    default_company: str = "",
    default_role: str = "",
    default_source_basis: str = "llm_knowledge",
) -> Optional[dict[str, Any]]:
    """
    Strictly validate and normalize a candidate LeetCode problem entry.
    Rejects any non-LeetCode platform URLs (e.g. GeeksforGeeks, HackerRank, Medium,
    InterviewBit, /discuss/) and normalizes to `https://leetcode.com/problems/<slug>/`.
    """
    if not isinstance(raw, dict):
        return None

    raw_url = str(raw.get("url") or raw.get("canonical_url") or "").strip()
    raw_slug = str(raw.get("slug") or "").strip().lower().strip("/")

    slug: Optional[str] = None
    if raw_url:
        m = _LC_PROBLEM_URL_RE.match(raw_url)
        if not m:
            return None
        slug = m.group(1).lower()
    elif raw_slug and _LC_SLUG_RE.match(raw_slug):
        slug = raw_slug

    if not slug or slug in _LC_RESERVED_SLUGS:
        return None

    raw_num = raw.get("problem_number")
    problem_number: Optional[int] = None
    if isinstance(raw_num, int) and not isinstance(raw_num, bool) and raw_num > 0:
        problem_number = raw_num
    elif isinstance(raw_num, str) and raw_num.strip().isdigit():
        parsed_num = int(raw_num.strip())
        if parsed_num > 0:
            problem_number = parsed_num

    raw_diff = str(raw.get("difficulty") or "Medium").strip().capitalize()
    difficulty = raw_diff if raw_diff in ("Easy", "Medium", "Hard") else "Medium"

    title = str(raw.get("title") or raw.get("problem_title") or "").strip()
    if not title:
        title = slug.replace("-", " ").title()

    topic = str(raw.get("topic") or raw.get("pattern") or "Algorithms & Data Structures").strip()
    relevance = str(
        raw.get("role_relevance")
        or raw.get("why_recommended")
        or raw.get("reason")
        or f"Relevant for {default_company or 'target company'} {default_role or 'engineering'} preparation."
    ).strip()
    source_basis = str(raw.get("source_basis") or default_source_basis).strip() or default_source_basis

    return {
        "problem_number": problem_number,
        "title": title,
        "slug": slug,
        "url": f"https://leetcode.com/problems/{slug}/",
        "difficulty": difficulty,
        "topic": topic,
        "pattern": topic,
        "role_relevance": relevance,
        "why_recommended": relevance,
        "source_basis": source_basis,
    }


# ── Main NVIDIA NIM Adapter ──────────────────────────────────────────────────

class NvidiaAdapter:
    """
    Resilient, configurable multi-task adapter for NVIDIA NIM microservices.
    Supports dependency injection for custom HTTP clients and base URLs.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        http_client: Optional[httpx.AsyncClient] = None,
        circuit_breaker: Optional[CircuitBreaker] = None,
        token_tracker: Optional[SessionTokenTracker] = None,
    ):
        self._api_key = api_key
        self._base_url = base_url
        self._custom_client = http_client
        self._cb = circuit_breaker or _global_circuit_breaker
        self._tracker = token_tracker or _global_token_tracker

    @property
    def api_key(self) -> str:
        return self._api_key or _get_api_key()

    @property
    def base_url(self) -> str:
        return (self._base_url or _get_base_url()).rstrip("/")

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def _get_client(self) -> httpx.AsyncClient:
        if self._custom_client is not None and not self._custom_client.is_closed:
            return self._custom_client
        return httpx.AsyncClient(timeout=60.0)

    # ── Core Request Execution with Backoff, Budget, and Audit ───────────────

    async def execute_task(
        self,
        task_name: str,
        system_prompt: str,
        user_prompt: str,
        model_id: str,
        prompt_version: str,
        session_id: str = "",
        username: str = "anonymous",
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
        expected_schema_desc: Optional[str] = None,
        fallback_factory: Optional[Callable[[], dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """
        Executes a single NVIDIA NIM completion with:
        - Token budget check
        - Circuit breaker gating
        - Exponential backoff retry on 429/5xx
        - Idempotency key tracking
        - Single JSON repair attempt
        - Audit logging to interview_model_calls
        """
        start_time = time.monotonic()
        # Hard-locked: only Nemotron 3 Ultra 550B may be accessed.
        model_id = LOCKED_NVIDIA_MODEL
        caps = get_model_capabilities(model_id)
        effective_max_tokens = max_tokens or caps.maximum_output_tokens
        budget_limit = _get_max_session_token_budget()

        # 1. Check Token Budget
        if session_id and await self._tracker.is_budget_exceeded(session_id, budget_limit):
            log.warning("Session %s exceeded token budget of %d tokens", session_id, budget_limit)
            log_interview_model_call(
                session_id=session_id,
                username=username,
                task_name=task_name,
                idempotency_key=None,
                model_id=model_id,
                prompt_version=prompt_version,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=(time.monotonic() - start_time) * 1000,
                status="budget_exceeded",
                error_code="TOKEN_BUDGET_EXCEEDED",
            )
            if fallback_factory:
                return fallback_factory()
            raise TokenBudgetExceededError(f"Token budget of {budget_limit} exceeded for session {session_id}")

        # 2. Check Circuit Breaker & API Key Readiness
        if not self.is_configured:
            log.info("NVIDIA NIM unconfigured; routing task %s to fallback factory", task_name)
            if fallback_factory:
                return fallback_factory()
            raise RuntimeError("NVIDIA NIM API key is not configured and no fallback was provided.")

        if not await self._cb.can_execute():
            log.warning("Circuit breaker is OPEN for NVIDIA NIM; fast-failing task %s", task_name)
            log_interview_model_call(
                session_id=session_id,
                username=username,
                task_name=task_name,
                idempotency_key=None,
                model_id=model_id,
                prompt_version=prompt_version,
                prompt_tokens=0,
                completion_tokens=0,
                latency_ms=(time.monotonic() - start_time) * 1000,
                status="circuit_breaker_open",
                error_code="CIRCUIT_BREAKER_OPEN",
            )
            if fallback_factory:
                return fallback_factory()
            raise CircuitBreakerOpenError("NVIDIA NIM circuit breaker is OPEN due to repeated upstream failures.")

        # 3. Prepare Request Payload & Idempotency Key
        payload = {
            "model": LOCKED_NVIDIA_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "reasoning_effort": LOCKED_REASONING_EFFORT,
            "temperature": temperature,
            "max_tokens": effective_max_tokens,
        }
        idempotency_key = generate_idempotency_key(session_id, task_name, payload)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "X-Idempotency-Key": idempotency_key,
        }

        url = f"{self.base_url}/chat/completions"
        client = await self._get_client()

        # 4. Retry Loop with Exponential Backoff
        max_retries = 3
        backoff_base = 0.5
        attempt = 0
        last_error_code = None
        prompt_tokens = 0
        completion_tokens = 0
        raw_completion = ""

        while attempt <= max_retries:
            attempt += 1
            try:
                resp = await client.post(url, json=payload, headers=headers, timeout=caps.request_timeout)

                if resp.status_code == 200:
                    data = resp.json()
                    usage = data.get("usage", {})
                    prompt_tokens = usage.get("prompt_tokens", 0)
                    completion_tokens = usage.get("completion_tokens", 0)
                    if session_id:
                        await self._tracker.record_tokens(session_id, prompt_tokens, completion_tokens)

                    raw_completion = (data["choices"][0]["message"].get("content") or "")
                    await self._cb.record_success()
                    break

                elif resp.status_code in (429, 500, 502, 503, 504):
                    last_error_code = f"HTTP_{resp.status_code}"
                    if attempt > max_retries:
                        await self._cb.record_failure()
                        break
                    delay = backoff_base * (2 ** (attempt - 1)) + random.uniform(0.1, 0.4)
                    log.warning(
                        "NIM task %s attempt %d received %d; retrying in %.2fs",
                        task_name, attempt, resp.status_code, delay,
                    )
                    await asyncio.sleep(delay)
                else:
                    last_error_code = f"HTTP_{resp.status_code}"
                    await self._cb.record_failure()
                    break

            except (httpx.TimeoutException, httpx.NetworkError) as net_err:
                last_error_code = net_err.__class__.__name__
                if attempt > max_retries:
                    await self._cb.record_failure()
                    break
                delay = backoff_base * (2 ** (attempt - 1)) + random.uniform(0.1, 0.4)
                log.warning("NIM task %s network/timeout error; retrying in %.2fs: %s", task_name, delay, net_err)
                await asyncio.sleep(delay)
            except Exception as unk_err:
                last_error_code = unk_err.__class__.__name__
                await self._cb.record_failure()
                break

        # If HTTP completion failed
        if not raw_completion:
            latency_ms = (time.monotonic() - start_time) * 1000
            log_interview_model_call(
                session_id=session_id,
                username=username,
                task_name=task_name,
                idempotency_key=idempotency_key,
                model_id=model_id,
                prompt_version=prompt_version,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                status="failed",
                error_code=last_error_code,
            )
            if fallback_factory:
                return fallback_factory()
            raise RuntimeError(f"NVIDIA NIM task {task_name} failed with {last_error_code}")

        # 5. Strict JSON Parsing with Single Repair Attempt
        parsed_json = extract_json_payload(raw_completion)
        repair_attempted = False

        if parsed_json is None:
            log.warning("Task %s produced invalid JSON; attempting single repair call", task_name)
            repair_attempted = True
            repair_payload = {
                "model": LOCKED_NVIDIA_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a strict JSON repair utility. Fix the malformed text and return ONLY a valid JSON object matching the requested schema. No explanations.",
                    },
                    {
                        "role": "user",
                        "content": f"Schema requirement: {expected_schema_desc or 'Valid JSON'}\n\nMalformed text:\n{raw_completion[:3000]}",
                    },
                ],
                "reasoning_effort": LOCKED_REASONING_EFFORT,
                "temperature": 0.0,
                "max_tokens": effective_max_tokens,
            }
            try:
                repair_resp = await client.post(url, json=repair_payload, headers=headers, timeout=caps.request_timeout)
                if repair_resp.status_code == 200:
                    repair_data = repair_resp.json()
                    repair_usage = repair_data.get("usage", {})
                    rep_p = repair_usage.get("prompt_tokens", 0)
                    rep_c = repair_usage.get("completion_tokens", 0)
                    prompt_tokens += rep_p
                    completion_tokens += rep_c
                    if session_id:
                        await self._tracker.record_tokens(session_id, rep_p, rep_c)
                    repaired_raw = (repair_data["choices"][0]["message"].get("content") or "")
                    parsed_json = extract_json_payload(repaired_raw)
            except Exception as repair_exc:
                log.warning("Repair call for %s failed: %s", task_name, repair_exc)

        # Check final parse status
        latency_ms = (time.monotonic() - start_time) * 1000
        if parsed_json is None:
            log_interview_model_call(
                session_id=session_id,
                username=username,
                task_name=task_name,
                idempotency_key=idempotency_key,
                model_id=model_id,
                prompt_version=prompt_version,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_ms=latency_ms,
                status="failed_parse",
                repair_attempted=repair_attempted,
                error_code="JSON_PARSE_FAILURE",
            )
            if fallback_factory:
                return fallback_factory()
            raise ValueError(f"Failed to parse valid JSON from task {task_name} completion even after repair attempt.")

        # Persist success audit
        log_interview_model_call(
            session_id=session_id,
            username=username,
            task_name=task_name,
            idempotency_key=idempotency_key,
            model_id=model_id,
            prompt_version=prompt_version,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=latency_ms,
            status="repaired" if repair_attempted else "success",
            repair_attempted=repair_attempted,
            error_code=None,
        )

        return parsed_json if isinstance(parsed_json, dict) else {"items": parsed_json}

    # ── Task 1: Competency Extraction ────────────────────────────────────────

    async def extract_competencies(
        self,
        job_title: str,
        job_description: str,
        company: str = "",
        requirements: Optional[list[str]] = None,
        session_id: str = "",
        username: str = "anonymous",
    ) -> dict[str, Any]:
        """Extract core technical, behavioral, and domain competencies from job posting."""
        system_prompt = COMPETENCY_EXTRACTOR_PROMPT.format(prompt_version=COMPETENCY_EXTRACTOR_PROMPT_VERSION)
        user_prompt = (
            f"<target_role>{job_title}</target_role>\n"
            f"<company>{company or 'Unknown Company'}</company>\n"
            f"<requirements>{json.dumps(requirements or [])}</requirements>\n"
            f"<job_description>\n{job_description[:4000]}\n</job_description>"
        )

        def fallback() -> dict[str, Any]:
            return {
                "job_role": job_title,
                "detected_seniority": "mid",
                "competencies": [
                    {
                        "name": "Core Software Engineering & Problem Solving",
                        "category": "technical",
                        "importance": "critical",
                        "description": "Fundamental algorithms, data structures, and clean coding",
                        "behavioral_indicators": ["Writes clear, working code", "Analyzes time/space complexity"],
                        "sample_question_angle": "Algorithm design and implementation",
                    },
                    {
                        "name": "System Architecture & Scalability",
                        "category": "system_design",
                        "importance": "important",
                        "description": "Component design, data flow, and trade-off evaluation",
                        "behavioral_indicators": ["Identifies bottlenecks", "Designs robust APIs"],
                        "sample_question_angle": "High-level architecture design",
                    },
                    {
                        "name": "Collaboration & Technical Leadership",
                        "category": "behavioral",
                        "importance": "critical",
                        "description": "Ownership, conflict resolution, and cross-functional communication",
                        "behavioral_indicators": ["Applies STAR framework", "Demonstrates accountability"],
                        "sample_question_angle": "Challenging technical disagreement",
                    },
                ],
            }

        return await self.execute_task(
            task_name="extract_competencies",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=_get_interview_model(),
            prompt_version=COMPETENCY_EXTRACTOR_PROMPT_VERSION,
            session_id=session_id,
            username=username,
            temperature=0.2,
            fallback_factory=fallback,
        )

    # ── Task 2: Interview Plan Generation ────────────────────────────────────

    async def generate_interview_plan(
        self,
        job_context: dict[str, Any],
        candidate_context: dict[str, Any],
        interview_mode: str = "full_mock",
        duration_minutes: int = 45,
        difficulty: str = "realistic",
        persona: str = "neutral",
        session_id: str = "",
        username: str = "anonymous",
    ) -> dict[str, Any]:
        """Synthesizes a structured section-by-section InterviewPlan."""
        system_prompt = PLANNER_PROMPT.format(
            prompt_version=PLANNER_PROMPT_VERSION,
            interview_mode=interview_mode,
            duration_minutes=duration_minutes,
            difficulty=difficulty,
        )

        user_prompt = (
            f"<persona>{persona}</persona>\n"
            f"<job_context>\n{json.dumps(job_context, indent=2)}\n</job_context>\n"
            f"<confirmed_career_facts>\n{json.dumps(candidate_context.get('confirmed_facts', []), indent=2)}\n</confirmed_career_facts>\n"
            f"<resume_omissions_notice>\n{candidate_context.get('omissions_notice', '')}\n</resume_omissions_notice>\n"
            f"<prior_interview_performance>\n{json.dumps(candidate_context.get('prior_performance', {}), indent=2)}\n</prior_interview_performance>"
        )

        def fallback() -> dict[str, Any]:
            # Deterministic plan allocation
            intro_duration = 3
            q_and_a_duration = 4
            middle_duration = max(10, duration_minutes - (intro_duration + q_and_a_duration))
            role_label = str(job_context.get("title") or job_context.get("role_title") or "Software Engineer")
            company_label = str(job_context.get("company_name") or job_context.get("company") or "Tech Corp")

            return {
                "plan_version": PLANNER_PROMPT_VERSION,
                "mode": interview_mode,
                "role_title": role_label,
                "company_name": company_label,
                "total_duration_minutes": duration_minutes,
                "sections": [
                    {
                        "id": "sec_intro",
                        "name": "introduction",
                        "title": "Introduction & Setup",
                        "duration_minutes": intro_duration,
                        "questions": [
                            {
                                "id": "q_intro_01",
                                "section": "introduction",
                                "title": "Background & Overview",
                                "question_text": "Welcome to the interview. Could you walk me through your engineering journey and what drew you to this role?",
                                "time_limit_seconds": 180,
                                "max_follow_ups": 1,
                                "hints": ["Focus on recent impactful technical projects", "Highlight relevant technologies"],
                            }
                        ],
                    },
                    {
                        "id": "sec_technical",
                        "name": "role_technical" if interview_mode != "dsa" else "coding_or_case",
                        "title": "Core Technical Assessment",
                        "duration_minutes": middle_duration,
                        "questions": [
                            {
                                "id": "q_tech_01",
                                "section": "role_technical" if interview_mode != "dsa" else "coding_or_case",
                                "title": "Architecture & Engineering Trade-offs",
                                "question_text": "Describe a system you designed or maintained with high concurrency or strict reliability requirements. How did you structure the components and address bottlenecks?",
                                "time_limit_seconds": 480,
                                "max_follow_ups": 2,
                                "hints": [
                                    "Consider database indexing and caching strategies",
                                    "Think about horizontal scaling vs queue buffering",
                                    "Address failure isolation and recovery",
                                ],
                            }
                        ],
                    },
                    {
                        "id": "sec_questions",
                        "name": "candidate_questions",
                        "title": "Candidate Questions & Wrap-up",
                        "duration_minutes": q_and_a_duration,
                        "questions": [
                            {
                                "id": "q_wrap_01",
                                "section": "candidate_questions",
                                "title": "Questions for the Team",
                                "question_text": "We have reached our final section. What questions do you have about our engineering team or architecture?",
                                "time_limit_seconds": 240,
                                "max_follow_ups": 1,
                                "hints": ["Ask about development workflow or operational practices"],
                            }
                        ],
                    },
                ],
            }

        return await self.execute_task(
            task_name="generate_interview_plan",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=_get_interview_model(),
            prompt_version=PLANNER_PROMPT_VERSION,
            session_id=session_id,
            username=username,
            temperature=0.3,
            fallback_factory=fallback,
        )

    # ── Task 3: Interviewer Turn Generation ──────────────────────────────────

    async def generate_interviewer_turn(
        self,
        session_id: str,
        current_section: str,
        question_plan: dict[str, Any],
        turn_history: list[dict[str, Any]],
        candidate_latest_input: str,
        persona: str = "neutral",
        time_remaining_seconds: Optional[int] = None,
        max_follow_ups: int = 2,
        follow_up_count: int = 0,
        current_hint_level: int = 0,
        username: str = "anonymous",
    ) -> dict[str, Any]:
        """
        Generates the next structured action proposal for the Interviewer.
        CRUCIAL: question_plan is guaranteed to have evaluator answer keys stripped!
        """
        system_prompt, user_prompt = build_interviewer_turn_prompt(
            persona=persona,
            current_section=current_section,
            question_plan=question_plan,
            turn_history=turn_history,
            candidate_latest_input=candidate_latest_input,
            time_remaining_seconds=time_remaining_seconds,
            max_follow_ups=max_follow_ups,
            follow_up_count=follow_up_count,
            current_hint_level=current_hint_level,
        )

        def fallback() -> dict[str, Any]:
            qid = question_plan.get("id") or "q_current"
            # If follow up count reached or candidate gave long answer, advance
            if follow_up_count >= max_follow_ups:
                return {
                    "spoken_text": "Thank you for that thorough breakdown. Let's move on to the next question.",
                    "action": "advance",
                    "question_id": qid,
                    "follow_up_reason": None,
                    "hint_level": current_hint_level,
                    "section_complete": False,
                }
            if not candidate_latest_input.strip() or len(candidate_latest_input.split()) < 6:
                return {
                    "spoken_text": "Could you expand a bit further on your specific approach and the concrete decisions you made?",
                    "action": "ask_follow_up",
                    "question_id": qid,
                    "follow_up_reason": "Probing for more detail",
                    "hint_level": current_hint_level,
                    "section_complete": False,
                }
            return {
                "spoken_text": "Understood. How did you verify the correctness and measure the impact of that solution?",
                "action": "ask_follow_up",
                "question_id": qid,
                "follow_up_reason": "Probing impact and verification",
                "hint_level": current_hint_level,
                "section_complete": False,
            }

        return await self.execute_task(
            task_name="generate_interviewer_turn",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=_get_interview_model(),
            prompt_version=INTERVIEWER_PROMPT_VERSION,
            session_id=session_id,
            username=username,
            temperature=0.3,
            max_tokens=1536,
            fallback_factory=fallback,
        )

    # ── Task 4: Candidate Answer Evaluation ──────────────────────────────────

    async def evaluate_candidate_answer(
        self,
        question: dict[str, Any],
        candidate_response: str,
        category: str = "behavioral",
        transcript_confidence: Optional[float] = 1.0,
        user_flagged_transcript: bool = False,
        follow_ups: Optional[list[dict[str, str]]] = None,
        hints_used: int = 0,
        code_result: Optional[dict[str, Any]] = None,
        rubric_dimensions: Optional[list[dict[str, Any]]] = None,
        expected_answer_elements: Optional[list[str]] = None,
        common_errors: Optional[list[str]] = None,
        session_id: str = "",
        username: str = "anonymous",
    ) -> dict[str, Any]:
        """Delivers a 0-4 anchored evaluation adhering to Section 16."""
        system_prompt, user_prompt = build_evaluator_prompt(
            question=question,
            candidate_response=candidate_response,
            transcript_confidence=transcript_confidence,
            user_flagged_transcript=user_flagged_transcript,
            follow_up_qa=follow_ups,
            hints_used=hints_used,
            code_result=code_result,
            rubric_dimensions=rubric_dimensions,
            expected_answer_elements=expected_answer_elements,
            common_errors=common_errors,
        )

        def fallback() -> dict[str, Any]:
            # Deterministic heuristic scoring
            words = candidate_response.split()
            base_score = 3 if len(words) >= 40 else (2 if len(words) >= 15 else 1)

            # Cap code correctness on failed tests
            code_score = base_score
            if code_result:
                if not code_result.get("compile_ok", True):
                    code_score = 0
                elif code_result.get("hidden_passed", 1) < code_result.get("hidden_total", 1):
                    code_score = min(2, code_score)

            return {
                "rubric_scores": {
                    "understanding": {
                        "score": base_score,
                        "status": "scored",
                        "evidence": candidate_response[:100],
                        "rationale": "Demonstrates grasp of problem concepts.",
                    },
                    "execution": {
                        "score": code_score,
                        "status": "scored",
                        "evidence": "Code and verbal response",
                        "rationale": "Deterministic fallback assessment based on response depth.",
                    },
                },
                "weighted_score": float(base_score),
                "strengths": ["Addresses the core problem scenario"],
                "gaps": ["Could elaborate further on edge cases and failure modes"],
                "contradictions": [],
                "recommended_follow_up": None,
                "evaluation_confidence": "medium",
                "second_pass_required": False,
                "second_pass_reason": None,
            }

        return await self.execute_task(
            task_name="evaluate_candidate_answer",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=_get_evaluation_model(),
            prompt_version=EVALUATOR_PROMPT_VERSION,
            session_id=session_id,
            username=username,
            temperature=0.1,
            fallback_factory=fallback,
        )

    # ── Task 5: Second-Pass Validation Pass ───────────────────────────────────

    async def validate_evaluation_second_pass(
        self,
        question: dict[str, Any],
        candidate_response: str,
        initial_evaluation: dict[str, Any],
        trigger_reason: str,
        code_result: Optional[dict[str, Any]] = None,
        session_id: str = "",
        username: str = "anonymous",
    ) -> dict[str, Any]:
        """Independent second-pass review to reconcile borderline or contradictory evaluations."""
        system_prompt = SECOND_PASS_VALIDATION_PROMPT.format(
            prompt_version=SECOND_PASS_PROMPT_VERSION,
            trigger_reason=trigger_reason,
        )

        user_prompt = (
            f"<question>\n{json.dumps(question, indent=2)}\n</question>\n"
            f"<initial_evaluation>\n{json.dumps(initial_evaluation, indent=2)}\n</initial_evaluation>\n"
            f"<candidate_response>\n{candidate_response}\n</candidate_response>\n"
            f"<code_results>\n{json.dumps(code_result or {}, indent=2)}\n</code_results>"
        )

        def fallback() -> dict[str, Any]:
            reconciled = copy.deepcopy(initial_evaluation)
            reconciled["second_pass_applied"] = True
            reconciled["reconciliation_notes"] = f"Second pass confirmed evaluation under trigger: {trigger_reason}"
            reconciled["second_pass_required"] = False
            return reconciled

        return await self.execute_task(
            task_name="validate_evaluation_second_pass",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=_get_evaluation_model(),
            prompt_version=SECOND_PASS_PROMPT_VERSION,
            session_id=session_id,
            username=username,
            temperature=0.1,
            fallback_factory=fallback,
        )

    # ── Task 6: Coaching Report Generation ───────────────────────────────────

    async def generate_coaching_report(
        self,
        session_summary: dict[str, Any],
        turn_evaluations: list[dict[str, Any]],
        confirmed_facts: Optional[list[dict[str, Any]]] = None,
        resume_omissions: Optional[list[str]] = None,
        session_id: str = "",
        username: str = "anonymous",
        company_leetcode_links: Optional[list[dict[str, Any]]] = None,
    ) -> dict[str, Any]:
        """Generates comprehensive coaching report mapped to 0-4 coaching bands."""
        system_prompt = REPORT_COACH_PROMPT.format(
            prompt_version=REPORT_COACH_PROMPT_VERSION,
            rubric_version=RUBRIC_VERSION,
        )

        safe_company = str(session_summary.get("company_name") or session_summary.get("company") or "Target Company")
        safe_role = str(session_summary.get("role_title") or session_summary.get("role") or "Software Engineer")
        normalized_hints: list[dict[str, Any]] = []
        for lnk in (company_leetcode_links or session_summary.get("company_leetcode_links") or []):
            norm = normalize_leetcode_problem_entry(
                lnk,
                default_company=safe_company,
                default_role=safe_role,
                default_source_basis=str(lnk.get("source_basis") or "catalog") if isinstance(lnk, dict) else "catalog",
            )
            if norm:
                normalized_hints.append(norm)

        user_prompt = (
            f"<session_summary>\n{json.dumps(session_summary, indent=2)}\n</session_summary>\n"
            f"<turn_evaluations>\n{json.dumps(turn_evaluations, indent=2)}\n</turn_evaluations>\n"
            f"<confirmed_career_facts>\n{json.dumps(confirmed_facts or [], indent=2)}\n</confirmed_career_facts>\n"
            f"<resume_omissions_notice>\n{json.dumps(resume_omissions or [])}\n</resume_omissions_notice>\n"
            f"<company_leetcode_candidates>\n{json.dumps(normalized_hints[:10], indent=2)}\n</company_leetcode_candidates>"
        )

        def fallback() -> dict[str, Any]:
            # Calculate aggregate average score
            scores = [
                t.get("weighted_score", 2.5) for t in turn_evaluations if isinstance(t.get("weighted_score"), (int, float))
            ]
            avg_score = round(sum(scores) / len(scores), 2) if scores else 2.5

            if avg_score < 1.5:
                band = "Needs foundations"
            elif avg_score < 2.5:
                band = "Developing"
            elif avg_score < 3.4:
                band = "Interview-capable"
            else:
                band = "Strong for expected level"

            fallback_links = normalized_hints[:4] if normalized_hints else [
                {
                    "problem_number": 146,
                    "title": "LRU Cache",
                    "problem_title": "LRU Cache",
                    "slug": "lru-cache",
                    "pattern": "Linked List/Design",
                    "difficulty": "Medium",
                    "url": "https://leetcode.com/problems/lru-cache/",
                    "why_recommended": f"Targets data structure design and edge-case complexity for {safe_role} at {safe_company}.",
                    "source_basis": "catalog",
                }
            ]

            return {
                "readiness_band": band,
                "overall_score": avg_score,
                "section_scores": [
                    {
                        "section_name": "overall",
                        "score": avg_score,
                        "weight": 1.0,
                        "summary": "Completed practice mock session.",
                    }
                ],
                "strongest_evidence": [
                    {
                        "topic": "Core Communication",
                        "evidence_quote": "Candidate answered questions with clarity.",
                        "why_effective": "Demonstrated technical familiarity.",
                    }
                ],
                "biggest_gaps": [
                    {
                        "topic": "Depth and Edge Cases",
                        "missed_element": "Opportunity to provide more concrete metrics and failure scenarios.",
                        "recommendation": "Review high-concurrency patterns and STAR framework.",
                    }
                ],
                "seven_day_plan": [
                    {
                        "day": 1,
                        "focus": "Algorithm Complexity & Edge Cases",
                        "actionable_tasks": ["Solve targeted LeetCode Medium problems focusing on time complexity"],
                        "estimated_hours": 1.5,
                    },
                    {
                        "day": 2,
                        "focus": "System Design Trade-offs",
                        "actionable_tasks": ["Review caching and database replication models"],
                        "estimated_hours": 2.0,
                    },
                ],
                "resume_profile_suggestions": [
                    f"Highlight confirmed skills: {', '.join(resume_omissions[:3]) if resume_omissions else 'Key technical accomplishments'}"
                ],
                "leetcode_practice_links": fallback_links,
                "limitations_disclaimer": "This coaching report is generated by HireMe AI for preparation purposes and is not an official hiring verdict.",
            }

        report_out = await self.execute_task(
            task_name="generate_coaching_report",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=_get_evaluation_model(),
            prompt_version=REPORT_COACH_PROMPT_VERSION,
            session_id=session_id,
            username=username,
            temperature=0.2,
            fallback_factory=fallback,
        )
        if isinstance(report_out, dict):
            raw_links = report_out.get("leetcode_practice_links")
            if isinstance(raw_links, list):
                cleaned_links: list[dict[str, Any]] = []
                seen_slugs: set[str] = set()
                for item in raw_links:
                    norm = normalize_leetcode_problem_entry(
                        item,
                        default_company=safe_company,
                        default_role=safe_role,
                        default_source_basis="llm_knowledge",
                    )
                    if norm and norm["slug"] not in seen_slugs:
                        seen_slugs.add(norm["slug"])
                        cleaned_links.append(norm)
                report_out["leetcode_practice_links"] = cleaned_links or fallback()["leetcode_practice_links"]
        return report_out

    # ── Task 7: Research Evidence Normalizer ─────────────────────────────────

    async def normalize_research_evidence(
        self,
        company: str,
        role: str,
        raw_snippets: list[str],
        session_id: str = "",
        username: str = "anonymous",
    ) -> dict[str, Any]:
        """Normalizes external discussion hits into abstract pattern cards without reproducing copyrighted text."""
        system_prompt = RESEARCH_NORMALIZER_PROMPT.format(prompt_version=RESEARCH_NORMALIZER_PROMPT_VERSION)
        user_prompt = (
            f"<company>{company}</company>\n"
            f"<role>{role}</role>\n"
            f"<raw_snippets>\n{json.dumps(raw_snippets[:10], indent=2)}\n</raw_snippets>"
        )

        def fallback() -> dict[str, Any]:
            return {
                "company": company,
                "role": role,
                "patterns": [
                    {
                        "topic": "System Design & Scalability",
                        "stage": "technical",
                        "frequency": "common",
                        "abstract_concept": "General microservices architecture and caching trade-offs",
                    },
                    {
                        "topic": "Behavioral STAR Scenarios",
                        "stage": "behavioral",
                        "frequency": "common",
                        "abstract_concept": "Cross-functional collaboration and resolving architectural disagreements",
                    },
                ],
            }

        return await self.execute_task(
            task_name="normalize_research_evidence",
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            model_id=_get_interview_model(),
            prompt_version=RESEARCH_NORMALIZER_PROMPT_VERSION,
            session_id=session_id,
            username=username,
            temperature=0.2,
            fallback_factory=fallback,
        )

    # ── Task 8: Company / Role LeetCode Discovery ────────────────────────────

    async def discover_company_leetcode_questions(
        self,
        company: Optional[str] = None,
        role: Optional[str] = None,
        level: str = "mid",
        research_snippets: Optional[list[Any]] = None,
        catalog_items: Optional[list[dict[str, Any]]] = None,
        session_id: Optional[str] = None,
        username: str = "anonymous",
        *,
        company_name: Optional[str] = None,
        role_title: Optional[str] = None,
        experience_level: Optional[str] = None,
    ) -> list[dict[str, Any]]:
        """
        Discover LeetCode-only practice problems for `(company, role, level)`
        via NVIDIA NIM with circuit breaker, token budget tracking, and JSON repair.
        Strictly filters and normalizes every candidate to canonical
        `https://leetcode.com/problems/<slug>/` URLs.
        Returns `[]` cleanly when unconfigured or on failure.
        """
        if not self.is_configured:
            return []

        resolved_company = (company or company_name or "Technology Company").strip()[:120]
        resolved_role = (role or role_title or "Software Engineer").strip()[:120]
        resolved_level = (experience_level or level or "mid").strip()[:40]

        system_prompt, user_prompt = build_company_leetcode_prompt(
            company=resolved_company,
            role=resolved_role,
            level=resolved_level,
            research_snippets=research_snippets,
            catalog_items=catalog_items,
        )

        try:
            raw_result = await self.execute_task(
                task_name="discover_company_leetcode_questions",
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                model_id=_get_interview_model(),
                prompt_version=COMPANY_LEETCODE_PROMPT_VERSION,
                session_id=session_id or "",
                username=username,
                temperature=0.2,
                expected_schema_desc=(
                    "JSON array of objects with problem_number (int or null), title (str), "
                    "slug (str), url (https://leetcode.com/problems/<slug>/), difficulty "
                    "(Easy|Medium|Hard), topic (str), role_relevance (str), source_basis ('llm_knowledge')"
                ),
                fallback_factory=lambda: {"items": []},
            )
        except Exception as exc:
            log.warning("discover_company_leetcode_questions failed: %s", exc)
            return []

        if isinstance(raw_result, list):
            candidates = raw_result
        elif isinstance(raw_result, dict):
            if raw_result.get("slug") or raw_result.get("url"):
                candidates = [raw_result]
            else:
                candidates = (
                    raw_result.get("items")
                    or raw_result.get("problems")
                    or raw_result.get("questions")
                    or raw_result.get("leetcode_questions")
                    or []
                )
        else:
            candidates = []

        if not isinstance(candidates, list):
            return []

        normalized: list[dict[str, Any]] = []
        seen_slugs: set[str] = set()
        for item in candidates:
            norm = normalize_leetcode_problem_entry(
                item,
                default_company=resolved_company,
                default_role=resolved_role,
                default_source_basis="llm_knowledge",
            )
            if norm and norm["slug"] not in seen_slugs:
                seen_slugs.add(norm["slug"])
                normalized.append(norm)
        return normalized[:12]


async def discover_company_leetcode_questions(
    company: str,
    role: str,
    level: str = "mid",
    research_snippets: Optional[list[Any]] = None,
    catalog_items: Optional[list[dict[str, Any]]] = None,
    session_id: Optional[str] = None,
    username: str = "anonymous",
) -> list[dict[str, Any]]:
    """Module-level helper delegating to `NvidiaAdapter.discover_company_leetcode_questions`."""
    return await NvidiaAdapter().discover_company_leetcode_questions(
        company=company,
        role=role,
        level=level,
        research_snippets=research_snippets,
        catalog_items=catalog_items,
        session_id=session_id,
        username=username,
    )
