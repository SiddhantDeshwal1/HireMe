"""
HireMe AI Interview External Research & Source Normalization Engine (Phase 5)
=============================================================================
Compliant, multi-source interview research pipeline with:
  1. Approved Source Hierarchy & Adapters:
     - `SearchProvider` abstraction + `BraveSearchDiscoveryAdapter` (SSRF-safe, never scrapes Google SERP)
     - `EmployerCareersAdapter` (official employer career/engineering pages via `curl_cffi` chrome120 + `safe_source_url`)
     - `LicensedRedditAdapter` (OAuth client-credentials ONLY when credentials + descriptive User-Agent are set;
       rate-limit aware, records post/comment IDs, attribution, retention_expiry, marks `no_model_training`,
       withholds raw prose from LLMs unless permitted)
     - `MediumLinkDiscoveryAdapter` (Brave snippet link discovery only — NEVER scrapes Medium)
     - `LeetCodeLinkDiscoveryAdapter` (Brave Discuss link discovery only — NEVER scrapes problem statements/solutions/tags)
  2. Query Builder & Dynamic Date Window Expansion:
     - 8 canonical query patterns via `generate_search_queries()`
     - Searches 12-18 months first; automatically expands to 36 months when <3 credible results found
     - Tracks `date_kind` (`publication`, `claimed_interview`, `search_engine`, `unknown`)
  3. Normalization, Generalized Pattern Extraction & Weighted Credibility Scoring:
     - Deduplication by canonical URL and `content_hash`
     - Exact credibility weights:
       exact_company (0.25) + role_match (0.20) + recency (0.15) + stage_identified (0.10)
       + geo_match (0.05) + first_person (0.10) + corroboration (0.10) + source_reliability (0.05)
     - Confidence labels: `High`, `Medium`, `Low`, `Generated`
     - Generalized pattern cards via `NvidiaAdapter.normalize_research_evidence` with deterministic fallback
  4. 24-Hour Caching & Retention / Removal Governance:
     - Caches bundle by `(company, role, level, date_bucket)` for 24 hours
     - Persists rows via `interview_db.save_source_evidence`
     - `purge_expired_interview_assets_and_evidence()` & `mark_source_evidence_removed()`
"""
from __future__ import annotations

import asyncio
import hashlib
import html
import inspect
import logging
import os
import re
import sys
import time
import uuid
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Ensure backend root is on sys.path (matching interview_context.py / nvidia_adapter.py)
_BACKEND_DIR = str(Path(__file__).resolve().parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

from curl_cffi import requests as curl_requests

from cache import cache
from database import get_connection
import interview_db
try:
    from interview_dsa_catalog import (
        DSA_CATALOG_PROBLEMS,
        _ROLE_TOPIC_HINTS,
        get_catalog_leetcode_entries,
    )
except ImportError:
    from backend.interview_dsa_catalog import (
        DSA_CATALOG_PROBLEMS,
        _ROLE_TOPIC_HINTS,
        get_catalog_leetcode_entries,
    )
from nvidia_adapter import (
    NvidiaAdapter,
    is_nvidia_adapter_configured,
    normalize_leetcode_problem_entry,
)
from research import safe_source_url

log = logging.getLogger(__name__)

# ── Constants & Scoring Weights ───────────────────────────────────────────────

BRAVE_SEARCH_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"
REDDIT_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
REDDIT_SEARCH_URL = "https://oauth.reddit.com/search"

RESEARCH_CACHE_TTL_SECONDS = 86400  # 24 hours
PRIMARY_WINDOW_MONTHS = 18
EXPANDED_WINDOW_MONTHS = 36
MIN_CREDIBLE_RESULTS = 3
CREDIBLE_SCORE_THRESHOLD = 0.35
DEFAULT_EVIDENCE_RETENTION_DAYS = 30
DEFAULT_REDDIT_RETENTION_DAYS = 30

CREDIBILITY_WEIGHTS: Dict[str, float] = {
    "exact_company": 0.25,
    "role_match": 0.20,
    "recency": 0.15,
    "stage_identified": 0.10,
    "geo_match": 0.05,
    "first_person": 0.10,
    "corroboration": 0.10,
    "source_reliability": 0.05,
}

SOURCE_RELIABILITY_SCORES: Dict[str, float] = {
    "employer_careers": 1.0,
    "leetcode_problem_link": 0.8,
    "licensed_reddit": 0.7,
    "leetcode_discuss_link": 0.7,
    "medium_link": 0.5,
    "web": 0.5,
    "generated": 0.2,
}

_SOURCE_PRIORITY: Dict[str, int] = {
    "employer_careers": 5,
    "licensed_reddit": 4,
    "leetcode_problem_link": 3,
    "leetcode_discuss_link": 3,
    "medium_link": 2,
    "web": 1,
    "generated": 0,
}

_LEETCODE_PROBLEM_URL_RE = re.compile(
    r"^https://(?:www\.)?leetcode\.com/problems/([a-z0-9]+(?:-[a-z0-9]+)*)(?:/.*)?$",
    re.I,
)
_LEETCODE_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_LEETCODE_INLINE_URL_RE = re.compile(
    r"https://(?:www\.)?leetcode\.com/problems/([a-z0-9]+(?:-[a-z0-9]+)*)(?:/[^\s)\"'>]*)?",
    re.I,
)
_RESERVED_LC_PROBLEM_SLUGS = frozenset({
    "all",
    "algorithms",
    "database",
    "shell",
    "concurrency",
    "javascript",
    "pandas",
})

_TRACKING_QUERY_PARAMS = frozenset({
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "fbclid",
    "gclid",
    "ref",
    "source",
})

_STAGE_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("system_design", re.compile(r"\bsystem\s*design\b|\barchitecture\s+round\b|\bhld\b|\blld\b", re.I)),
    ("online_assessment", re.compile(r"\bonline\s+assessment\b|\boa\b|\bhackerrank\b|\bcodesignal\b", re.I)),
    ("phone_screen", re.compile(r"\bphone\s*screen\b|\brecruiter\s+screen\b|\binitial\s+screen\b", re.I)),
    ("coding", re.compile(r"\bcoding\s+round\b|\bdsa\b|\balgorithm(?:s)?\b|\blive\s+coding\b|\btechnical\s+screen\b", re.I)),
    ("hiring_manager", re.compile(r"\bhiring\s+manager\b|\bhm\s+round\b", re.I)),
    ("behavioral", re.compile(r"\bbehavioral\b|\bleadership\s+principles\b|\bstar\s+method\b|\bculture\s+fit\b", re.I)),
    ("onsite", re.compile(r"\bonsite\b|\bvirtual\s+onsite\b|\binterview\s+loop\b|\bfinal\s+round\b", re.I)),
    ("technical", re.compile(r"\btechnical\s+interview\b|\btechnical\s+round\b|\bdeep\s+dive\b", re.I)),
]

_FIRST_PERSON_RE = re.compile(
    r"\b(?:i\s+(?:interviewed|had|applied|was\s+asked|received|cleared|completed|recently\s+gave)|"
    r"my\s+(?:interview|onsite|phone\s+screen|experience|loop)|"
    r"they\s+asked\s+me|asked\s+me\s+to)\b",
    re.I,
)

_ROLE_SYNONYM_GROUPS: List[frozenset[str]] = [
    frozenset({"software engineer", "swe", "sde", "software developer", "backend engineer", "full stack engineer", "fullstack engineer", "frontend engineer", "platform engineer"}),
    frozenset({"data scientist", "machine learning engineer", "ml engineer", "applied scientist", "ai engineer"}),
    frozenset({"devops engineer", "site reliability engineer", "sre", "infrastructure engineer", "cloud engineer"}),
    frozenset({"product manager", "pm", "technical product manager", "tpm"}),
    frozenset({"engineering manager", "em", "tech lead", "staff engineer", "principal engineer"}),
    frozenset({"account executive", "sales", "business development", "bdr", "sdr"}),
]

_MONTH_NAME_MAP = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6,
    "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

_CLAIMED_DATE_MONTH_YEAR_RE = re.compile(
    r"\b(?:interview(?:ed)?\s+(?:in|around|on)\s+|round\s+(?:in|on)\s+)?"
    r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+(20\d{2})\b",
    re.I,
)
_CLAIMED_DATE_ISO_RE = re.compile(r"\b(20\d{2})-(0[1-9]|1[0-2])(?:-(0[1-9]|[12]\d|3[01]))?\b")
_RELATIVE_AGE_RE = re.compile(r"\b(\d+)\s+(hour|day|week|month|year)s?\s+ago\b", re.I)


# ── Sanitization, URL & Date Helpers ─────────────────────────────────────────

def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_dt(value: Optional[str]) -> Optional[datetime]:
    if not value or not isinstance(value, str):
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def sanitize_research_text(text: Any, max_len: int = 400) -> str:
    """Clean untrusted external text, neutralize XML tags, and bound length."""
    if text is None:
        return ""
    raw = html.unescape(str(text))
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = re.sub(r"\s+", " ", raw).strip()
    raw = raw.replace("<", "(").replace(">", ")")
    if len(raw) > max_len:
        raw = raw[: max_len - 3].rstrip() + "..."
    return raw


def _sanitize_query_term(term: str, max_len: int = 80) -> str:
    cleaned = re.sub(r'["\r\n<>`\\]', " ", str(term or ""))
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:max_len]


def canonicalize_url(url: Optional[str]) -> Optional[str]:
    """Validate via SSRF `safe_source_url` and normalize tracking parameters."""
    safe = safe_source_url(url)
    if not safe:
        return None
    try:
        parts = urlsplit(safe)
        host = (parts.hostname or "").lower()
        netloc = f"{host}:{parts.port}" if parts.port else host
        path = parts.path.rstrip("/") or "/"
        filtered_qs = [
            (k, v)
            for k, v in parse_qsl(parts.query, keep_blank_values=False)
            if k.lower() not in _TRACKING_QUERY_PARAMS and not k.lower().startswith("utm_")
        ]
        query = urlencode(sorted(filtered_qs))
        return urlunsplit(("https", netloc, path, query, ""))
    except ValueError:
        return None


def compute_content_hash(title: str, excerpt: str, url: str = "") -> str:
    """Deterministic SHA-256 hash over normalized text content for deduplication."""
    norm = re.sub(r"\s+", " ", f"{title or ''} {excerpt or ''}").strip().lower()
    if not norm:
        norm = (url or "").strip().lower()
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:32]


def detect_interview_stage(text: str) -> Optional[str]:
    """Identify the interview round/stage mentioned in text, if any."""
    if not text:
        return None
    for stage_name, pattern in _STAGE_PATTERNS:
        if pattern.search(text):
            return stage_name
    return None


def build_brave_freshness_range(months: int, now: Optional[datetime] = None) -> str:
    """Build Brave Search `freshness` date-range string `YYYY-MM-DDtoYYYY-MM-DD`."""
    ref = now or _utc_now()
    days = max(1, round(months * 30.4375))
    start = (ref - timedelta(days=days)).date().isoformat()
    end = ref.date().isoformat()
    return f"{start}to{end}"


def _parse_relative_age(age_text: str, now: Optional[datetime] = None) -> Optional[str]:
    if not age_text:
        return None
    dt = _parse_iso_dt(age_text)
    if dt is not None:
        return dt.isoformat()
    m = _RELATIVE_AGE_RE.search(age_text)
    if not m:
        return None
    qty = int(m.group(1))
    unit = m.group(2).lower()
    ref = now or _utc_now()
    days_map = {"hour": qty / 24.0, "day": qty, "week": qty * 7, "month": qty * 30.4375, "year": qty * 365.25}
    return (ref - timedelta(days=days_map.get(unit, qty))).isoformat()


def classify_and_parse_dates(
    raw_item: Dict[str, Any],
    now: Optional[datetime] = None,
) -> Tuple[Optional[str], Optional[str], str]:
    """
    Extract publication and claimed interview dates and classify `date_kind` as:
    `publication` | `claimed_interview` | `search_engine` | `unknown`.
    """
    pub_raw = raw_item.get("published_at") or raw_item.get("meta_published_at")
    if not pub_raw and raw_item.get("created_utc") is not None:
        try:
            pub_raw = datetime.fromtimestamp(float(raw_item["created_utc"]), tz=timezone.utc).isoformat()
        except (TypeError, ValueError, OSError):
            pub_raw = None

    published_dt = _parse_iso_dt(pub_raw) if isinstance(pub_raw, str) else None
    published_at = published_dt.isoformat() if published_dt else None

    claimed_raw = raw_item.get("claimed_interview_at")
    claimed_dt = _parse_iso_dt(claimed_raw) if isinstance(claimed_raw, str) else None
    claimed_interview_at = claimed_dt.isoformat() if claimed_dt else None

    text_blob = f"{raw_item.get('title') or ''} {raw_item.get('short_excerpt') or raw_item.get('description') or ''}"
    if not claimed_interview_at:
        m_my = _CLAIMED_DATE_MONTH_YEAR_RE.search(text_blob)
        if m_my:
            month_num = _MONTH_NAME_MAP.get(m_my.group(1).lower())
            year_num = int(m_my.group(2))
            if month_num:
                claimed_interview_at = datetime(year_num, month_num, 15, tzinfo=timezone.utc).isoformat()
        else:
            m_iso = _CLAIMED_DATE_ISO_RE.search(text_blob)
            if m_iso:
                yr = int(m_iso.group(1))
                mo = int(m_iso.group(2))
                dy = int(m_iso.group(3) or 15)
                try:
                    claimed_interview_at = datetime(yr, mo, dy, tzinfo=timezone.utc).isoformat()
                except ValueError:
                    pass

    search_age_raw = raw_item.get("page_age") or raw_item.get("age")
    search_age_iso = _parse_relative_age(str(search_age_raw), now=now) if search_age_raw else None

    if published_at:
        date_kind = "publication"
    elif claimed_interview_at:
        date_kind = "claimed_interview"
    elif search_age_iso:
        published_at = search_age_iso
        date_kind = "search_engine"
    else:
        date_kind = "unknown"

    return published_at, claimed_interview_at, date_kind


# ── Query Builder ─────────────────────────────────────────────────────────────

def generate_search_queries(
    company: str,
    role: str,
    location: str = "",
    year: int = 2026,
) -> List[str]:
    """
    Build the 8 canonical interview-research discovery queries covering:
      1. "[company]" "[role]" interview experience [year]
      2. "[company]" "[role]" technical interview
      3. "[company]" "[role]" coding round
      4. "[company]" "[role]" system design
      5. site:reddit.com "[company]" "[role]" interview
      6. site:medium.com "[company]" "[role]" interview
      7. site:leetcode.com/discuss "[company]" "[role]" interview
      8. "[company]" "[location]" interview process (falls back to role when location empty)
    """
    c = _sanitize_query_term(company) or "Technology Company"
    r = _sanitize_query_term(role) or "Software Engineer"
    loc = _sanitize_query_term(location)

    loc_query = (
        f'"{c}" "{loc}" interview process'
        if loc
        else f'"{c}" "{r}" interview process'
    )

    return [
        f'"{c}" "{r}" interview experience {int(year)}',
        f'"{c}" "{r}" technical interview',
        f'"{c}" "{r}" coding round',
        f'"{c}" "{r}" system design',
        f'site:reddit.com "{c}" "{r}" interview',
        f'site:medium.com "{c}" "{r}" interview',
        f'site:leetcode.com/discuss "{c}" "{r}" interview',
        loc_query,
    ]


# ── HTML Text Extractor (for EmployerCareersAdapter) ──────────────────────────

class _SafeHTMLMetadataParser(HTMLParser):
    """Lightweight stdlib HTML parser extracting title, meta dates, and visible text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_title = False
        self.title_parts: List[str] = []
        self.text_parts: List[str] = []
        self.published_at: Optional[str] = None

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg"):
            self._skip_depth += 1
            return
        if t == "title":
            self._in_title = True
        elif t == "meta":
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            meta_key = (attr_map.get("property") or attr_map.get("name") or attr_map.get("itemprop") or "").lower()
            if meta_key in ("article:published_time", "og:updated_time", "datepublished", "pubdate", "date"):
                content = attr_map.get("content", "").strip()
                if content and not self.published_at:
                    self.published_at = content
        elif t == "time" and not self.published_at:
            attr_map = {k.lower(): (v or "") for k, v in attrs}
            dt_val = attr_map.get("datetime", "").strip()
            if dt_val:
                self.published_at = dt_val

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style", "noscript", "svg") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif t == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
        else:
            self.text_parts.append(data)


# ── Approved Source Adapters ──────────────────────────────────────────────────

class SearchProvider(ABC):
    """Abstract discovery search provider interface."""

    @abstractmethod
    async def search(
        self,
        query: str,
        count: int = 10,
        freshness: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Execute a discovery query and return normalized metadata hits."""


class BraveSearchDiscoveryAdapter(SearchProvider):
    """
    Brave Search API discovery adapter.
    Reuses `safe_source_url` SSRF protections and NEVER scrapes Google SERP.
    """

    def __init__(self, api_key: Optional[str] = None, timeout: float = 10.0) -> None:
        self._explicit_api_key = api_key
        self.timeout = timeout
        self.last_status: str = "idle"

    @property
    def api_key(self) -> str:
        if self._explicit_api_key is not None:
            return self._explicit_api_key.strip()
        return os.getenv("BRAVE_SEARCH_API_KEY", "").strip()

    @property
    def is_configured(self) -> bool:
        return bool(self.api_key)

    def _sync_search(
        self,
        query: str,
        count: int,
        freshness: Optional[str],
    ) -> List[Dict[str, Any]]:
        key = self.api_key
        if not key:
            self.last_status = "skipped_unconfigured"
            return []

        endpoint = safe_source_url(BRAVE_SEARCH_ENDPOINT)
        if not endpoint:
            self.last_status = "invalid_endpoint"
            return []

        params: Dict[str, Any] = {
            "q": query[:350],
            "count": max(1, min(20, int(count))),
            "search_lang": "en",
        }
        if freshness:
            params["freshness"] = freshness

        with curl_requests.Session() as session:
            resp = session.get(
                endpoint,
                headers={"X-Subscription-Token": key, "Accept": "application/json"},
                params=params,
                timeout=self.timeout,
                allow_redirects=False,
            )

        if resp.status_code != 200:
            self.last_status = f"http_{resp.status_code}"
            raise ValueError(f"Brave Search request failed with HTTP {resp.status_code}")

        payload = resp.json()
        raw_hits = (payload.get("web") or {}).get("results") or []
        if not isinstance(raw_hits, list):
            self.last_status = "invalid_payload"
            return []

        results: List[Dict[str, Any]] = []
        for hit in raw_hits[:count]:
            if not isinstance(hit, dict):
                continue
            url = canonicalize_url(hit.get("url"))
            if not url:
                continue
            title = sanitize_research_text(hit.get("title") or url, max_len=200)
            snippet = sanitize_research_text(hit.get("description") or "", max_len=350)
            if not snippet and isinstance(hit.get("extra_snippets"), list) and hit["extra_snippets"]:
                snippet = sanitize_research_text(hit["extra_snippets"][0], max_len=350)
            results.append(
                {
                    "url": url,
                    "title": title,
                    "description": snippet,
                    "page_age": hit.get("page_age"),
                    "age": hit.get("age"),
                    "provider": "brave_search",
                    "source_type": "web",
                    "usage_permission": "discovery_only",
                }
            )
        self.last_status = "ok"
        return results

    async def search(
        self,
        query: str,
        count: int = 10,
        freshness: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if not self.is_configured:
            self.last_status = "skipped_unconfigured"
            return []
        try:
            return await asyncio.to_thread(self._sync_search, query, count, freshness)
        except Exception as exc:
            log.warning("BraveSearchDiscoveryAdapter query failed (%s): %s", query[:60], exc)
            self.last_status = "error"
            return []


class EmployerCareersAdapter:
    """
    Safely fetches and parses official employer career/engineering pages using
    `curl_cffi` (`impersonate="chrome120"`) and `safe_source_url` SSRF guards.
    """

    def __init__(self, timeout: float = 10.0) -> None:
        self.timeout = timeout

    def _sync_fetch(self, url: str, company: str = "", role: str = "") -> Optional[Dict[str, Any]]:
        safe_url = canonicalize_url(url)
        if not safe_url:
            return None

        with curl_requests.Session() as session:
            resp = session.get(
                safe_url,
                impersonate="chrome120",
                timeout=self.timeout,
                allow_redirects=False,
            )

        if resp.status_code != 200:
            return None

        html_body = resp.text if isinstance(resp.text, str) else ""
        if not html_body:
            return None

        parser = _SafeHTMLMetadataParser()
        parser.feed(html_body[:200000])
        title = sanitize_research_text(" ".join(parser.title_parts) or safe_url, max_len=200)
        excerpt = sanitize_research_text(" ".join(parser.text_parts), max_len=400)
        published_at, claimed_at, date_kind = classify_and_parse_dates(
            {
                "title": title,
                "short_excerpt": excerpt,
                "published_at": parser.published_at,
            }
        )
        host = urlsplit(safe_url).hostname or "employer"
        return {
            "source_id": f"emp_{compute_content_hash(title, excerpt, safe_url)[:12]}",
            "provider": "employer_careers",
            "source_type": "employer_careers",
            "url": safe_url,
            "title": title,
            "author_or_community": host,
            "published_at": published_at,
            "claimed_interview_at": claimed_at,
            "date_kind": date_kind,
            "company": company or None,
            "role": role or None,
            "short_excerpt": excerpt,
            "usage_permission": "approved_public",
            "no_model_training": False,
        }

    async def fetch_url(
        self,
        url: str,
        company: str = "",
        role: str = "",
    ) -> Optional[Dict[str, Any]]:
        try:
            return await asyncio.to_thread(self._sync_fetch, url, company, role)
        except Exception as exc:
            log.warning("EmployerCareersAdapter failed for %s: %s", url, exc)
            return None


class LicensedRedditAdapter:
    """
    Licensed Reddit Data API adapter.
    Active ONLY when `REDDIT_CLIENT_ID`, `REDDIT_CLIENT_SECRET`, and a descriptive
    `REDDIT_USER_AGENT` are configured. Honors OAuth rate limits, records post/comment IDs,
    attribution, `retention_expiry`, marks `no_model_training`, and avoids exposing raw
    Reddit prose to LLMs unless explicitly permitted.
    """

    _GENERIC_USER_AGENTS = ("mozilla/", "curl/", "python-requests", "python-urllib", "httpx")

    def __init__(
        self,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        user_agent: Optional[str] = None,
        retention_days: int = DEFAULT_REDDIT_RETENTION_DAYS,
        allow_llm_prose: Optional[bool] = None,
        timeout: float = 10.0,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._user_agent = user_agent
        self.retention_days = max(1, int(retention_days))
        self._allow_llm_prose = allow_llm_prose
        self.timeout = timeout

        self._access_token: Optional[str] = None
        self._token_expires_at: float = 0.0
        self._rate_limit_remaining: Optional[float] = None
        self._rate_limit_reset_at: float = 0.0
        self.last_status: str = "idle"

    @property
    def client_id(self) -> str:
        return (self._client_id if self._client_id is not None else os.getenv("REDDIT_CLIENT_ID", "")).strip()

    @property
    def client_secret(self) -> str:
        return (self._client_secret if self._client_secret is not None else os.getenv("REDDIT_CLIENT_SECRET", "")).strip()

    @property
    def user_agent(self) -> str:
        return (self._user_agent if self._user_agent is not None else os.getenv("REDDIT_USER_AGENT", "")).strip()

    @property
    def allow_llm_prose(self) -> bool:
        if self._allow_llm_prose is not None:
            return bool(self._allow_llm_prose)
        return os.getenv("REDDIT_ALLOW_LLM_PROSE", "").strip().lower() in ("1", "true", "yes")

    @classmethod
    def is_descriptive_user_agent(cls, ua: str) -> bool:
        val = (ua or "").strip()
        if len(val) < 8:
            return False
        low = val.lower()
        return not any(low.startswith(prefix) for prefix in cls._GENERIC_USER_AGENTS)

    def is_configured(self) -> bool:
        return bool(
            self.client_id
            and self.client_secret
            and self.is_descriptive_user_agent(self.user_agent)
        )

    def _authenticate_sync(self) -> Optional[str]:
        now = time.time()
        if self._access_token and now < self._token_expires_at - 30:
            return self._access_token

        token_url = safe_source_url(REDDIT_TOKEN_URL)
        if not token_url:
            return None

        with curl_requests.Session() as session:
            resp = session.post(
                token_url,
                auth=(self.client_id, self.client_secret),
                data={"grant_type": "client_credentials"},
                headers={"User-Agent": self.user_agent},
                timeout=self.timeout,
                allow_redirects=False,
            )

        if resp.status_code != 200:
            self.last_status = f"oauth_http_{resp.status_code}"
            raise ValueError(f"Reddit OAuth failed with HTTP {resp.status_code}")

        payload = resp.json()
        token = payload.get("access_token")
        if not token:
            self.last_status = "oauth_missing_token"
            return None
        expires_in = int(payload.get("expires_in", 3600))
        self._access_token = str(token)
        self._token_expires_at = now + max(60, expires_in)
        return self._access_token

    def _update_rate_limit(self, headers: Any) -> None:
        if not headers:
            return
        norm_headers = {str(k).lower(): str(v) for k, v in dict(headers).items()}
        rem = norm_headers.get("x-ratelimit-remaining")
        rst = norm_headers.get("x-ratelimit-reset")
        try:
            if rem is not None:
                self._rate_limit_remaining = float(rem)
            if rst is not None:
                self._rate_limit_reset_at = time.time() + max(0.0, float(rst))
        except ValueError:
            pass

    def _sync_search(
        self,
        company: str,
        role: str,
        limit: int = 10,
        time_filter: str = "year",
    ) -> List[Dict[str, Any]]:
        if not self.is_configured():
            self.last_status = "skipped_unconfigured"
            return []

        now_ts = time.time()
        if (
            self._rate_limit_remaining is not None
            and self._rate_limit_remaining < 1.0
            and now_ts < self._rate_limit_reset_at
        ):
            self.last_status = "rate_limited"
            log.info("LicensedRedditAdapter honoring active rate limit window.")
            return []

        token = self._authenticate_sync()
        if not token:
            return []

        search_url = safe_source_url(REDDIT_SEARCH_URL)
        if not search_url:
            return []

        query = f'"{_sanitize_query_term(company)}" "{_sanitize_query_term(role)}" interview'
        with curl_requests.Session() as session:
            resp = session.get(
                search_url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "User-Agent": self.user_agent,
                },
                params={
                    "q": query[:250],
                    "sort": "relevance",
                    "t": time_filter,
                    "limit": max(1, min(25, int(limit))),
                    "type": "link",
                },
                timeout=self.timeout,
                allow_redirects=False,
            )

        self._update_rate_limit(getattr(resp, "headers", None))

        if resp.status_code == 429:
            self.last_status = "rate_limited"
            return []
        if resp.status_code != 200:
            self.last_status = f"http_{resp.status_code}"
            raise ValueError(f"Reddit API search failed with HTTP {resp.status_code}")

        payload = resp.json()
        children = ((payload.get("data") or {}).get("children")) or []
        now_dt = _utc_now()
        retention_expiry = (now_dt + timedelta(days=self.retention_days)).isoformat()

        results: List[Dict[str, Any]] = []
        for child in children[:limit]:
            if not isinstance(child, dict):
                continue
            kind = str(child.get("kind") or "t3")
            data = child.get("data") or {}
            if not isinstance(data, dict):
                continue

            post_id = str(data.get("name") or (f"{kind}_{data.get('id')}" if data.get("id") else ""))
            if not post_id:
                continue

            permalink = str(data.get("permalink") or "")
            raw_url = data.get("url")
            if permalink.startswith("/"):
                raw_url = f"https://www.reddit.com{permalink}"
            safe_url = canonicalize_url(raw_url)
            if not safe_url:
                continue

            subreddit = sanitize_research_text(data.get("subreddit_name_prefixed") or f"r/{data.get('subreddit', 'cscareerquestions')}", max_len=64)
            author = sanitize_research_text(data.get("author") or "reddit_user", max_len=64)
            attribution = f"{subreddit} (u/{author})" if author else subreddit

            title = sanitize_research_text(data.get("title") or "", max_len=200)
            raw_prose = sanitize_research_text(data.get("selftext") or data.get("body") or "", max_len=350)
            published_at, claimed_at, date_kind = classify_and_parse_dates(
                {
                    "title": title,
                    "short_excerpt": raw_prose,
                    "created_utc": data.get("created_utc"),
                },
                now=now_dt,
            )

            # Avoid storing or exposing raw Reddit prose to LLMs unless explicitly permitted
            safe_excerpt = raw_prose if self.allow_llm_prose else f"Licensed Reddit post {post_id} in {subreddit}: {title}"[:350]

            results.append(
                {
                    "source_id": f"reddit:{post_id}",
                    "reddit_post_id": post_id if kind == "t3" else None,
                    "reddit_comment_id": post_id if kind == "t1" else None,
                    "provider": "licensed_reddit",
                    "source_type": "licensed_reddit",
                    "url": safe_url,
                    "title": title,
                    "author_or_community": attribution,
                    "published_at": published_at,
                    "claimed_interview_at": claimed_at,
                    "date_kind": date_kind,
                    "company": company,
                    "role": role,
                    "short_excerpt": safe_excerpt,
                    "raw_prose": raw_prose if self.allow_llm_prose else None,
                    "retention_expiry": retention_expiry,
                    "usage_permission": "no_model_training",
                    "no_model_training": True,
                }
            )

        self.last_status = "ok"
        return results

    async def search(
        self,
        company: str,
        role: str,
        limit: int = 10,
        time_filter: str = "year",
    ) -> List[Dict[str, Any]]:
        if not self.is_configured():
            self.last_status = "skipped_unconfigured"
            return []
        try:
            return await asyncio.to_thread(self._sync_search, company, role, limit, time_filter)
        except Exception as exc:
            log.warning("LicensedRedditAdapter search failed: %s", exc)
            self.last_status = "error"
            return []


class MediumLinkDiscoveryAdapter:
    """
    Discovers Medium URLs strictly via Brave Search snippets.
    NEVER scrapes medium.com or reproduces full articles; stores title, URL, date,
    and bounded snippet with outbound link attribution.
    """

    def __init__(self, search_provider: SearchProvider) -> None:
        self.search_provider = search_provider

    @staticmethod
    def _is_medium_url(url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return host == "medium.com" or host.endswith(".medium.com")

    async def discover(
        self,
        company: str,
        role: str,
        freshness: Optional[str] = None,
        count: int = 5,
    ) -> List[Dict[str, Any]]:
        query = f'site:medium.com "{_sanitize_query_term(company)}" "{_sanitize_query_term(role)}" interview'
        hits = await self.search_provider.search(query, count=count, freshness=freshness)
        results: List[Dict[str, Any]] = []
        for hit in hits:
            url = canonicalize_url(hit.get("url"))
            if not url or not self._is_medium_url(url):
                continue
            title = sanitize_research_text(hit.get("title") or url, max_len=180)
            snippet = sanitize_research_text(hit.get("description") or "", max_len=280)
            published_at, claimed_at, date_kind = classify_and_parse_dates(hit)
            host = urlsplit(url).hostname or "medium.com"
            results.append(
                {
                    "source_id": f"medium_{compute_content_hash(title, snippet, url)[:12]}",
                    "provider": "medium_discovery",
                    "source_type": "medium_link",
                    "url": url,
                    "title": title,
                    "author_or_community": f"Medium ({host}) — outbound link",
                    "published_at": published_at,
                    "claimed_interview_at": claimed_at,
                    "date_kind": date_kind,
                    "company": company,
                    "role": role,
                    "short_excerpt": snippet,
                    "usage_permission": "discovery_only",
                    "no_model_training": False,
                }
            )
        return results


def _normalize_leetcode_problem_url(url: Optional[str]) -> Optional[Tuple[str, str]]:
    """
    Strictly validate and canonicalize a LeetCode problem URL to
    `(slug, 'https://leetcode.com/problems/<slug>/')`.
    Rejects non-LeetCode platforms, /discuss/ URLs, reserved slugs, and SSRF-unsafe URLs.
    """
    if not url or not isinstance(url, str):
        return None
    raw = url.strip()
    # Allow http://leetcode.com/... during normalization if safe_source_url blocks http?
    # Keep SSRF safety: require https:// (consistent with safe_source_url).
    safe = safe_source_url(raw)
    if not safe:
        return None
    parsed = urlsplit(safe)
    host = (parsed.hostname or "").lower()
    if host not in ("leetcode.com", "www.leetcode.com"):
        return None
    m = re.match(r"^/problems/([a-z0-9]+(?:-[a-z0-9]+)*)(?:/.*)?$", parsed.path or "", re.IGNORECASE)
    if not m:
        return None
    slug = m.group(1).lower()
    if slug in _RESERVED_LC_PROBLEM_SLUGS or not _LEETCODE_SLUG_RE.match(slug):
        return None
    return slug, f"https://leetcode.com/problems/{slug}/"


normalize_leetcode_problem_url = _normalize_leetcode_problem_url


def _extract_lc_number_and_title(title: str, desc: str, slug: str) -> Tuple[Optional[int], str, str]:
    """Extract problem_number, clean title, and difficulty from search result title/snippet."""
    raw_title = (title or "").strip()
    raw_desc = (desc or "").strip()
    combined = f"{raw_title} {raw_desc}"

    num: Optional[int] = None
    m_lead = re.match(r"^\s*(\d{1,4})\s*\.\s+(.+)$", raw_title)
    if m_lead:
        num = int(m_lead.group(1))
        clean_title = m_lead.group(2).strip()
    else:
        clean_title = raw_title
        m_ref = re.search(r"\b(?:LeetCode|LC)\s*#?\s*(\d{1,4})\b", combined, re.IGNORECASE)
        if not m_ref:
            m_ref = re.search(r"(?:^|\s)#(\d{1,4})\b", combined)
        if m_ref:
            num = int(m_ref.group(1))

    clean_title = re.sub(r"\s*[-|–]\s*LeetCode.*$", "", clean_title, flags=re.IGNORECASE).strip()
    if not clean_title or clean_title.lower() in ("leetcode", "problem", "problems"):
        clean_title = slug.replace("-", " ").title()

    diff = "Medium"
    m_diff = re.search(r"\b(Easy|Medium|Hard)\b", combined, re.IGNORECASE)
    if m_diff:
        diff = m_diff.group(1).capitalize()

    return num, clean_title, diff


class LeetCodeLinkDiscoveryAdapter:
    """
    Discovers public LeetCode Discuss and LeetCode problem URLs via Brave Search
    as links and generalized pattern hints only. NEVER scrapes problem statements,
    solutions, or premium company tags.
    """

    def __init__(self, search_provider: SearchProvider) -> None:
        self.search_provider = search_provider

    @staticmethod
    def _is_public_discuss_url(url: str) -> bool:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        path = (parsed.path or "").lower()
        return (host == "leetcode.com" or host.endswith(".leetcode.com")) and path.startswith("/discuss")

    @staticmethod
    def _is_problem_url(url: str) -> bool:
        return _normalize_leetcode_problem_url(url) is not None

    @staticmethod
    def extract_inline_problem_urls(text: str) -> List[Tuple[str, str]]:
        """Extract all canonical `(slug, url)` LeetCode problem links embedded in text."""
        found: List[Tuple[str, str]] = []
        seen: set[str] = set()
        for match in _LEETCODE_INLINE_URL_RE.finditer(text or ""):
            norm = _normalize_leetcode_problem_url(match.group(0))
            if norm and norm[0] not in seen:
                seen.add(norm[0])
                found.append(norm)
        return found

    async def discover_problems(
        self,
        company: str,
        role: str,
        freshness: Optional[str] = None,
        count: int = 8,
        include_discuss_inline: bool = True,
    ) -> List[Dict[str, Any]]:
        """
        Discover canonical `https://leetcode.com/problems/<slug>/` links via Brave Search,
        querying both `site:leetcode.com/problems` and (optionally) `site:leetcode.com/discuss`
        for inline problem links and problem numbers mentioned in titles/snippets.
        """
        c = _sanitize_query_term(company) or "Software"
        r = _sanitize_query_term(role)
        queries: List[str] = [f'site:leetcode.com/problems "{c}" "{r}"'.strip()]
        if include_discuss_inline:
            queries.append(f'site:leetcode.com/discuss "{c}" "{r}"'.strip())
        if r:
            queries.append(f'site:leetcode.com/problems "{c}"')

        results: List[Dict[str, Any]] = []
        seen_slugs: set[str] = set()
        for idx, query in enumerate(queries):
            if idx >= 2 and len(results) >= 2:
                break
            hits = await self.search_provider.search(query, count=count, freshness=freshness)
            for hit in hits:
                raw_title = sanitize_research_text(hit.get("title") or "", max_len=180)
                raw_desc = sanitize_research_text(hit.get("description") or "", max_len=280)
                published_at, claimed_at, date_kind = classify_and_parse_dates(hit)

                candidate_norms: List[Tuple[str, str]] = []
                direct_norm = _normalize_leetcode_problem_url(hit.get("url"))
                if direct_norm:
                    candidate_norms.append(direct_norm)
                elif "site:leetcode.com/discuss" in query or self._is_public_discuss_url(str(hit.get("url") or "")):
                    candidate_norms.extend(self.extract_inline_problem_urls(f"{raw_title} {raw_desc}"))

                for slug, canonical_problem_url in candidate_norms:
                    if slug in seen_slugs:
                        continue
                    seen_slugs.add(slug)
                    num, clean_title, difficulty = _extract_lc_number_and_title(raw_title, raw_desc, slug)
                    if not direct_norm:
                        clean_title = slug.replace("-", " ").title()
                        if len(candidate_norms) > 1:
                            # Avoid falsely assigning a single mentioned LC # to multiple inline slugs
                            num = None
                    hint_summary = f"LeetCode problem link for {c} {r or 'engineering'}: {clean_title}"[:240]
                    results.append(
                        {
                            "source_id": f"lcp_{compute_content_hash(clean_title, slug, canonical_problem_url)[:12]}",
                            "provider": "leetcode_discovery",
                            "source_type": "leetcode_problem_link",
                            "url": canonical_problem_url,
                            "slug": slug,
                            "problem_number": num,
                            "difficulty": difficulty,
                            "title": clean_title,
                            "author_or_community": "LeetCode Problems (public link)",
                            "published_at": published_at,
                            "claimed_interview_at": claimed_at,
                            "date_kind": date_kind,
                            "company": company,
                            "role": role,
                            "interview_stage": "coding",
                            "short_excerpt": raw_desc or hint_summary,
                            "usage_permission": "discovery_only",
                            "no_model_training": False,
                            "verified_via": "web_search",
                            "source_basis": "web_search",
                        }
                    )
        return results

    async def discover(
        self,
        company: str,
        role: str,
        freshness: Optional[str] = None,
        count: int = 5,
        include_problems: bool = False,
    ) -> List[Dict[str, Any]]:
        query = f'site:leetcode.com/discuss "{_sanitize_query_term(company)}" "{_sanitize_query_term(role)}" interview'
        hits = await self.search_provider.search(query, count=count, freshness=freshness)
        results: List[Dict[str, Any]] = []
        for hit in hits:
            url = canonicalize_url(hit.get("url"))
            if not url or not self._is_public_discuss_url(url):
                continue
            title = sanitize_research_text(hit.get("title") or "LeetCode Discuss Thread", max_len=180)
            raw_desc = sanitize_research_text(hit.get("description") or "", max_len=240)
            stage = detect_interview_stage(f"{title} {raw_desc}") or "coding"
            hint_summary = f"Public LeetCode Discuss link ({stage} pattern hint): {title}"[:240]
            published_at, claimed_at, date_kind = classify_and_parse_dates(hit)
            results.append(
                {
                    "source_id": f"lc_{compute_content_hash(title, hint_summary, url)[:12]}",
                    "provider": "leetcode_discovery",
                    "source_type": "leetcode_discuss_link",
                    "url": url,
                    "title": title,
                    "author_or_community": "LeetCode Discuss (public link)",
                    "published_at": published_at,
                    "claimed_interview_at": claimed_at,
                    "date_kind": date_kind,
                    "company": company,
                    "role": role,
                    "interview_stage": stage,
                    "short_excerpt": hint_summary,
                    "usage_permission": "discovery_only",
                    "no_model_training": False,
                }
            )

        if include_problems:
            prob_items = await self.discover_problems(
                company=company,
                role=role,
                freshness=freshness,
                count=count,
            )
            results.extend(prob_items)

        return results


async def discover_company_leetcode_problems(
    company: str,
    role: str,
    level: str = "",
    research_snippets: Optional[List[Any]] = None,
    catalog_items: Optional[List[Dict[str, Any]]] = None,
    session_id: Optional[str] = None,
    username: str = "anonymous",
    search_provider: Optional[SearchProvider] = None,
    adapter: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """
    Discover and cross-verify LeetCode-only problem links for `(company, role, level)`:
      1) Brave Search (`site:leetcode.com/problems` & `site:leetcode.com/discuss`) when configured
      2) NVIDIA NIM `discover_company_leetcode_questions()` when configured
      3) Cross-verification against `DSA_CATALOG_PROBLEMS` / `question_source_links` (`verified_via: "catalog"`),
         Brave Search (`verified_via: "web_search"`), and validated LLM suggestions (`verified_via: "llm_suggested"`).

    Strictly filters and normalizes every entry to `https://leetcode.com/problems/<slug>/`.
    """
    safe_company = (company or "Tech Corp").strip() or "Tech Corp"
    safe_role = (role or "Software Engineer").strip() or "Software Engineer"
    safe_level = (level or "mid").strip() or "mid"

    # 1. Build verified catalog lookup index by canonical slug
    catalog_entries = get_catalog_leetcode_entries()
    catalog_by_slug: Dict[str, Dict[str, Any]] = {e["slug"]: dict(e) for e in catalog_entries}
    for extra in (catalog_items or []):
        if not isinstance(extra, dict):
            continue
        links = extra.get("canonical_practice_links") or extra.get("source_links") or []
        if isinstance(links, list) and links:
            for lnk in links:
                if not isinstance(lnk, dict):
                    continue
                norm = _normalize_leetcode_problem_url(lnk.get("canonical_url") or lnk.get("url"))
                if norm:
                    slug, url = norm
                    catalog_by_slug.setdefault(
                        slug,
                        {
                            "problem_id": extra.get("problem_id"),
                            "problem_number": lnk.get("problem_number"),
                            "title": extra.get("title") or slug.replace("-", " ").title(),
                            "slug": slug,
                            "url": url,
                            "difficulty": str(lnk.get("difficulty") or extra.get("difficulty") or "Medium").capitalize(),
                            "topic": extra.get("topic") or "Algorithms & Data Structures",
                            "source_basis": "catalog",
                            "verified_via": "catalog",
                        },
                    )
        else:
            norm = _normalize_leetcode_problem_url(extra.get("url") or extra.get("canonical_url"))
            if norm:
                slug, url = norm
                catalog_by_slug.setdefault(
                    slug,
                    {
                        "problem_id": extra.get("problem_id"),
                        "problem_number": extra.get("problem_number"),
                        "title": extra.get("title") or slug.replace("-", " ").title(),
                        "slug": slug,
                        "url": url,
                        "difficulty": str(extra.get("difficulty") or "Medium").capitalize(),
                        "topic": extra.get("topic") or "Algorithms & Data Structures",
                        "source_basis": "catalog",
                        "verified_via": "catalog",
                    },
                )

    # 2. Extract inline LeetCode problem links from provided research snippets
    web_by_slug: Dict[str, Dict[str, Any]] = {}
    for sn in (research_snippets or []):
        if isinstance(sn, dict):
            if sn.get("no_model_training") or sn.get("usage_permission") == "no_model_training":
                continue
            cand_urls: List[Tuple[str, str]] = []
            direct = _normalize_leetcode_problem_url(sn.get("url"))
            if direct:
                cand_urls.append(direct)
            txt = f"{sn.get('title') or ''} {sn.get('short_excerpt') or sn.get('description') or ''}"
            cand_urls.extend(LeetCodeLinkDiscoveryAdapter.extract_inline_problem_urls(txt))
            for slug, canon_url in cand_urls:
                if slug not in web_by_slug:
                    num, clean_title, diff = _extract_lc_number_and_title(
                        str(sn.get("title") or ""),
                        str(sn.get("short_excerpt") or sn.get("description") or ""),
                        slug,
                    )
                    if not direct:
                        clean_title = slug.replace("-", " ").title()
                    web_by_slug[slug] = {
                        "problem_number": sn.get("problem_number") or num,
                        "title": clean_title,
                        "slug": slug,
                        "url": canon_url,
                        "difficulty": str(sn.get("difficulty") or diff).capitalize(),
                        "topic": str(sn.get("topic") or "Algorithms & Data Structures"),
                        "role_relevance": f"Referenced in {safe_company} {safe_role} interview research.",
                        "source_basis": "web_search",
                        "verified_via": "web_search",
                    }
        elif isinstance(sn, str):
            for slug, canon_url in LeetCodeLinkDiscoveryAdapter.extract_inline_problem_urls(sn):
                if slug not in web_by_slug:
                    num, clean_title, diff = _extract_lc_number_and_title("", sn, slug)
                    web_by_slug[slug] = {
                        "problem_number": num,
                        "title": clean_title,
                        "slug": slug,
                        "url": canon_url,
                        "difficulty": diff,
                        "topic": "Algorithms & Data Structures",
                        "role_relevance": f"Referenced in {safe_company} {safe_role} interview research.",
                        "source_basis": "web_search",
                        "verified_via": "web_search",
                    }

    # 3. Query Brave Search (when configured or custom search_provider injected)
    brave_configured = bool(os.getenv("BRAVE_SEARCH_API_KEY", "").strip())
    if search_provider is not None or brave_configured:
        sp = search_provider or BraveSearchDiscoveryAdapter()
        lc_adapter = LeetCodeLinkDiscoveryAdapter(sp)
        try:
            discovered_web = await lc_adapter.discover_problems(
                company=safe_company,
                role=safe_role,
                count=8,
                include_discuss_inline=True,
            )
            for item in discovered_web:
                norm = _normalize_leetcode_problem_url(item.get("url"))
                if not norm:
                    continue
                slug, canon_url = norm
                if slug not in web_by_slug:
                    web_by_slug[slug] = {
                        "problem_number": item.get("problem_number"),
                        "title": item.get("title") or slug.replace("-", " ").title(),
                        "slug": slug,
                        "url": canon_url,
                        "difficulty": str(item.get("difficulty") or "Medium").capitalize(),
                        "topic": "Algorithms & Data Structures",
                        "role_relevance": f"Discovered via public LeetCode search for {safe_company} {safe_role}.",
                        "source_basis": "web_search",
                        "verified_via": "web_search",
                    }
        except Exception as exc:
            log.warning("LeetCode Brave Search discovery failed: %s", exc)

    # 4. Query NVIDIA NIM LLM discovery when configured
    llm_items: List[Dict[str, Any]] = []
    should_call_llm = False
    target_adapter = adapter
    if target_adapter is not None:
        is_conf = getattr(target_adapter, "is_configured", False)
        fn = getattr(target_adapter, "discover_company_leetcode_questions", None)
        if isinstance(is_conf, bool) and is_conf and inspect.iscoroutinefunction(fn):
            should_call_llm = True
    elif is_nvidia_adapter_configured():
        target_adapter = NvidiaAdapter()
        should_call_llm = True

    if should_call_llm and target_adapter is not None:
        try:
            raw_llm = await target_adapter.discover_company_leetcode_questions(
                company=safe_company,
                role=safe_role,
                level=safe_level,
                research_snippets=research_snippets,
                catalog_items=catalog_entries,
                session_id=session_id,
                username=username,
            )
            for raw in raw_llm or []:
                norm_item = normalize_leetcode_problem_entry(
                    raw,
                    default_company=safe_company,
                    default_role=safe_role,
                    default_source_basis="llm_knowledge",
                )
                if norm_item and _normalize_leetcode_problem_url(norm_item.get("url")):
                    llm_items.append(norm_item)
        except Exception as exc:
            log.warning("LLM company LeetCode discovery failed: %s", exc)

    # 5. Cross-verify and merge (catalog > web_search > llm_suggested)
    merged_by_slug: Dict[str, Dict[str, Any]] = {}

    def _merge_entry(entry: Dict[str, Any], origin: str) -> None:
        norm = _normalize_leetcode_problem_url(entry.get("url"))
        if not norm:
            return
        slug, canon_url = norm
        cat_match = catalog_by_slug.get(slug)
        web_match = web_by_slug.get(slug)

        if cat_match is not None:
            verified_via = "catalog"
            source_basis = "catalog" if origin == "catalog" else origin
        elif web_match is not None:
            verified_via = "web_search"
            source_basis = "web_search"
        else:
            verified_via = "llm_suggested"
            source_basis = str(entry.get("source_basis") or "llm_knowledge")

        num = (
            (cat_match or {}).get("problem_number")
            or entry.get("problem_number")
            or (web_match or {}).get("problem_number")
        )
        title = (
            (cat_match or {}).get("title")
            or entry.get("title")
            or (web_match or {}).get("title")
            or slug.replace("-", " ").title()
        )
        diff = str(
            (cat_match or {}).get("difficulty")
            or entry.get("difficulty")
            or (web_match or {}).get("difficulty")
            or "Medium"
        ).strip().capitalize()
        if diff not in ("Easy", "Medium", "Hard"):
            diff = "Medium"
        topic = str(
            entry.get("topic")
            or (cat_match or {}).get("topic")
            or "Algorithms & Data Structures"
        ).strip()
        role_rel = str(
            entry.get("role_relevance")
            or entry.get("why_recommended")
            or f"Aligned with {safe_company} {safe_role} ({safe_level}) algorithmic preparation."
        ).strip()

        existing = merged_by_slug.get(slug)
        if existing is None:
            merged_by_slug[slug] = {
                "problem_number": num,
                "title": title,
                "slug": slug,
                "url": canon_url,
                "difficulty": diff,
                "topic": topic,
                "role_relevance": role_rel,
                "source_basis": source_basis,
                "verified_via": verified_via,
                "company": safe_company,
                "role": safe_role,
            }
        else:
            # Upgrade verification / fill missing metadata
            rank = {"catalog": 3, "web_search": 2, "llm_suggested": 1}
            if rank.get(verified_via, 0) > rank.get(existing.get("verified_via", ""), 0):
                existing["verified_via"] = verified_via
            if existing.get("problem_number") is None and num is not None:
                existing["problem_number"] = num
            if existing.get("topic") == "Algorithms & Data Structures" and topic != "Algorithms & Data Structures":
                existing["topic"] = topic

    for web_it in web_by_slug.values():
        _merge_entry(web_it, "web_search")

    for llm_it in llm_items:
        _merge_entry(llm_it, "llm_knowledge")

    # 6. Supplement with role/company-calibrated verified catalog items if fewer than 4
    if len(merged_by_slug) < 4:
        role_tokens = [tok for tok in re.split(r"[^a-z0-9]+", safe_role.lower()) if tok]
        boosted_topics: set[str] = set()
        for tok in role_tokens:
            for t_name in _ROLE_TOPIC_HINTS.get(tok, []):
                boosted_topics.add(t_name.lower())
        comp_low = safe_company.lower()

        def _cat_rank(entry: Dict[str, Any]) -> Tuple[float, int, str]:
            score = 0.0
            if entry.get("topic", "").lower() in boosted_topics:
                score += 3.0
            role_tags = {str(t).lower() for t in entry.get("role_tags", [])}
            comp_tags = {str(t).lower() for t in entry.get("company_pattern_tags", [])}
            score += 1.5 * sum(1 for tok in role_tokens if tok in role_tags or tok in comp_tags)
            if comp_low in comp_tags:
                score += 2.0
            if safe_level.lower() in ("senior", "staff", "principal", "lead") and entry.get("difficulty") in ("Medium", "Hard"):
                score += 1.0
            elif safe_level.lower() in ("junior", "entry", "intern", "new_grad") and entry.get("difficulty") in ("Easy", "Medium"):
                score += 1.0
            return (-score, int(entry.get("problem_number") or 9999), entry["slug"])

        for cat_entry in sorted(catalog_entries, key=_cat_rank):
            if len(merged_by_slug) >= 6:
                break
            if cat_entry["slug"] in merged_by_slug:
                continue
            enriched = dict(cat_entry)
            enriched["role_relevance"] = (
                f"Role-matched {cat_entry['topic']} practice for {safe_role} at {safe_company}."
            )
            _merge_entry(enriched, "catalog")

    return list(merged_by_slug.values())[:8]


# ── Credibility Scoring, Deduplication & Pattern Normalization ────────────────

def _company_matches(text: str, company: str) -> bool:
    c = (company or "").strip().lower()
    if not c or c in ("company", "tech corp", "unknown", "unknown company"):
        return False
    low = (text or "").lower()
    if len(c) <= 3:
        return bool(re.search(rf"\b{re.escape(c)}\b", low))
    return c in low


def _role_match_factor(text: str, role: str) -> float:
    r = (role or "").strip().lower()
    if not r:
        return 0.0
    low = (text or "").lower()
    if r in low:
        return 1.0
    for group in _ROLE_SYNONYM_GROUPS:
        if any(term in r for term in group) and any(term in low for term in group):
            return 0.6
    role_tokens = [tok for tok in re.findall(r"[a-z0-9]+", r) if len(tok) >= 3 and tok not in {"senior", "junior", "staff", "lead"}]
    if role_tokens and any(tok in low for tok in role_tokens):
        return 0.5
    return 0.0


def _recency_factor(
    published_at: Optional[str],
    claimed_interview_at: Optional[str],
    now: Optional[datetime] = None,
) -> float:
    ref = now or _utc_now()
    dt = _parse_iso_dt(claimed_interview_at) or _parse_iso_dt(published_at)
    if dt is None:
        return 0.25
    age_days = max(0.0, (ref - dt).total_seconds() / 86400.0)
    if age_days <= 183:  # ~6 months
        return 1.0
    if age_days <= 366:  # ~12 months
        return 0.85
    if age_days <= 548:  # ~18 months
        return 0.70
    if age_days <= 1096:  # ~36 months
        return 0.40
    return 0.10


def _geo_match_factor(text: str, location: str, item_location: Optional[str] = None) -> float:
    loc = (location or "").strip().lower()
    if not loc or loc == "remote":
        return 1.0 if (item_location or "").strip().lower() == "remote" or "remote" in (text or "").lower() else 0.0
    haystack = f"{text or ''} {item_location or ''}".lower()
    loc_parts = [p.strip() for p in re.split(r"[,/|-]+", loc) if len(p.strip()) >= 2]
    return 1.0 if any(part in haystack for part in loc_parts) else 0.0


def _confidence_label_for_score(score: float, source_type: str = "web") -> str:
    if source_type == "generated":
        return "Generated"
    if score >= 0.70:
        return "High"
    if score >= 0.45:
        return "Medium"
    return "Low"


def compute_credibility_score(
    item: Dict[str, Any],
    company: str,
    role: str,
    location: str = "",
    corroboration_count: int = 0,
    now: Optional[datetime] = None,
) -> Tuple[float, str, Dict[str, float]]:
    """
    Compute weighted credibility score using exact weights:
      exact_company (0.25) + role_match (0.20) + recency (0.15) + stage_identified (0.10)
      + geo_match (0.05) + first_person (0.10) + corroboration (0.10) + source_reliability (0.05)
    Returns (score, confidence_label, breakdown).
    """
    title = str(item.get("title") or "")
    excerpt = str(item.get("short_excerpt") or item.get("description") or "")
    url = str(item.get("url") or "")
    text_blob = f"{title} {excerpt} {url} {item.get('company') or ''} {item.get('role') or ''}"

    exact_company_factor = 1.0 if _company_matches(text_blob, company) else 0.0
    role_factor = _role_match_factor(text_blob, role)
    recency_factor = _recency_factor(item.get("published_at"), item.get("claimed_interview_at"), now=now)
    stage = item.get("interview_stage") or detect_interview_stage(text_blob)
    stage_factor = 1.0 if stage else 0.0
    geo_factor = _geo_match_factor(text_blob, location, item.get("location"))
    first_person_factor = 1.0 if (item.get("first_person") or _FIRST_PERSON_RE.search(text_blob)) else 0.0
    corroboration_factor = min(1.0, max(0, int(corroboration_count)) / 2.0)

    source_type = str(item.get("source_type") or "web")
    reliability_factor = SOURCE_RELIABILITY_SCORES.get(source_type, 0.5)

    breakdown = {
        "exact_company": round(exact_company_factor * CREDIBILITY_WEIGHTS["exact_company"], 4),
        "role_match": round(role_factor * CREDIBILITY_WEIGHTS["role_match"], 4),
        "recency": round(recency_factor * CREDIBILITY_WEIGHTS["recency"], 4),
        "stage_identified": round(stage_factor * CREDIBILITY_WEIGHTS["stage_identified"], 4),
        "geo_match": round(geo_factor * CREDIBILITY_WEIGHTS["geo_match"], 4),
        "first_person": round(first_person_factor * CREDIBILITY_WEIGHTS["first_person"], 4),
        "corroboration": round(corroboration_factor * CREDIBILITY_WEIGHTS["corroboration"], 4),
        "source_reliability": round(reliability_factor * CREDIBILITY_WEIGHTS["source_reliability"], 4),
    }

    total = round(min(1.0, max(0.0, sum(breakdown.values()))), 4)
    label = _confidence_label_for_score(total, source_type=source_type)
    return total, label, breakdown


def deduplicate_evidence(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Deduplicate evidence items by canonical URL and `content_hash`, keeping highest-priority item."""
    by_url: Dict[str, Dict[str, Any]] = {}
    ordered_keys: List[str] = []

    def _priority_tuple(entry: Dict[str, Any]) -> Tuple[int, float]:
        st = str(entry.get("source_type") or "web")
        return (_SOURCE_PRIORITY.get(st, 1), float(entry.get("confidence_score", 0.0)))

    for raw in items:
        item = dict(raw)
        url = canonicalize_url(item.get("url"))
        if not url:
            continue
        item["url"] = url
        title = str(item.get("title") or "")
        excerpt = str(item.get("short_excerpt") or item.get("description") or "")
        item["content_hash"] = item.get("content_hash") or compute_content_hash(title, excerpt, url)

        existing = by_url.get(url)
        if existing is None or _priority_tuple(item) > _priority_tuple(existing):
            if existing is None:
                ordered_keys.append(url)
            by_url[url] = item

    seen_hashes: Dict[str, Dict[str, Any]] = {}
    deduped: List[Dict[str, Any]] = []
    for url in ordered_keys:
        item = by_url[url]
        chash = item["content_hash"]
        prev = seen_hashes.get(chash)
        if prev is None:
            seen_hashes[chash] = item
            deduped.append(item)
        elif _priority_tuple(item) > _priority_tuple(prev):
            idx = deduped.index(prev)
            deduped[idx] = item
            seen_hashes[chash] = item

    return deduped


def score_and_rank_evidence(
    items: List[Dict[str, Any]],
    company: str,
    role: str,
    location: str = "",
    now: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Normalize, deduplicate, compute cross-source corroboration, and score evidence items."""
    deduped = deduplicate_evidence(items)

    # Group independent domains per detected stage (or general company match) for corroboration
    domain_by_stage: Dict[str, set[str]] = {}
    all_domains: set[str] = set()
    for item in deduped:
        host = (urlsplit(item["url"]).hostname or "").lower()
        if host:
            all_domains.add(host)
        text = f"{item.get('title') or ''} {item.get('short_excerpt') or ''}"
        stage = item.get("interview_stage") or detect_interview_stage(text) or "general"
        item["interview_stage"] = stage if stage != "general" else item.get("interview_stage")
        domain_by_stage.setdefault(stage, set()).add(host)

    scored: List[Dict[str, Any]] = []
    for item in deduped:
        host = (urlsplit(item["url"]).hostname or "").lower()
        stage_key = item.get("interview_stage") or "general"
        peer_domains = domain_by_stage.get(stage_key, set()) - {host}
        if not peer_domains:
            peer_domains = all_domains - {host}
        corroboration_count = len(peer_domains)

        score, label, breakdown = compute_credibility_score(
            item=item,
            company=company,
            role=role,
            location=location,
            corroboration_count=corroboration_count,
            now=now,
        )
        enriched = dict(item)
        enriched["confidence_score"] = score
        enriched["confidence_label"] = label
        enriched["score_breakdown"] = breakdown
        enriched["company"] = enriched.get("company") or company
        enriched["role"] = enriched.get("role") or role
        enriched["location"] = enriched.get("location") or (location or None)
        enriched.setdefault("retrieved_at", (now or _utc_now()).isoformat())
        enriched.setdefault(
            "retention_expiry",
            ((now or _utc_now()) + timedelta(days=DEFAULT_EVIDENCE_RETENTION_DAYS)).isoformat(),
        )
        enriched.setdefault("removal_status", "active")
        scored.append(enriched)

    scored.sort(key=lambda x: float(x.get("confidence_score", 0.0)), reverse=True)
    return scored


# ── Generalized Pattern Extraction ────────────────────────────────────────────

_DETERMINISTIC_PATTERN_RULES: List[Tuple[re.Pattern[str], str, str, str, str]] = [
    (
        re.compile(r"\b(kafka|rabbitmq|sqs|pubsub|queue|messaging|event[- ]driven|notification)\b", re.I),
        "system_design",
        "messaging",
        "Distributed Messaging & Event Streaming",
        "Asynchronous event pipelines, delivery guarantees, backpressure, and consumer scaling trade-offs.",
    ),
    (
        re.compile(r"\b(cache|redis|memcached|sharding|database|sql|nosql|storage|throughput|scale)\b", re.I),
        "system_design",
        "distributed_storage",
        "Scalable Storage & Caching Architecture",
        "Data partitioning, read/write amplification, cache invalidation, and consistency trade-offs.",
    ),
    (
        re.compile(r"\b(graph|bfs|dfs|tree|dp|dynamic programming|sliding window|two pointer|lru|heap|trie)\b", re.I),
        "coding",
        "algorithms_data_structures",
        "Core Algorithms & Data Structures",
        "Time/space complexity optimization, boundary handling, and structured problem decomposition.",
    ),
    (
        re.compile(r"\b(behavioral|leadership|conflict|ownership|star|culture|disagreement)\b", re.I),
        "behavioral",
        "leadership_collaboration",
        "Ownership & Cross-Functional Collaboration",
        "Structured STAR storytelling around technical disagreements, ambiguity, and measurable outcomes.",
    ),
]


def _prepare_snippets_for_llm(
    items: List[Dict[str, Any]],
    allow_reddit_llm_prose: bool = False,
) -> List[str]:
    """
    Build sanitized metadata/snippet strings for `NvidiaAdapter.normalize_research_evidence`.
    Strictly withholds raw Reddit prose for `no_model_training` items unless explicitly permitted.
    """
    snippets: List[str] = []
    for item in items[:10]:
        if item.get("no_model_training") or item.get("usage_permission") == "no_model_training":
            if not allow_reddit_llm_prose:
                # Only pass non-prose structural metadata tags (never raw Reddit body)
                stage = item.get("interview_stage") or "general"
                snippets.append(f"[metadata-only] community={item.get('author_or_community', 'reddit')} stage={stage}")
                continue
        title = sanitize_research_text(item.get("title") or "", max_len=140)
        excerpt = sanitize_research_text(item.get("short_excerpt") or "", max_len=200)
        stage = item.get("interview_stage") or "unknown"
        snippets.append(f"[{item.get('source_type', 'web')} | stage={stage}] {title}: {excerpt}")
    return snippets


def _slugify_topic(topic: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", (topic or "general").lower()).strip("_")
    return slug[:40] or "general"


async def extract_generalized_patterns(
    company: str,
    role: str,
    level: str,
    items: List[Dict[str, Any]],
    session_id: str = "",
    username: str = "anonymous",
    allow_reddit_llm_prose: bool = False,
) -> List[Dict[str, Any]]:
    """
    Extract generalized question/topic patterns (e.g. `system_design / messaging / senior`)
    via `NvidiaAdapter.normalize_research_evidence` with deterministic fallback, without
    reproducing verbatim third-party proprietary questions.
    """
    norm_level = (level or "mid").strip().lower() or "mid"
    source_ids = [str(it.get("source_id")) for it in items if it.get("source_id")]
    best_conf = items[0].get("confidence_label", "Generated") if items else "Generated"

    llm_snippets = _prepare_snippets_for_llm(items, allow_reddit_llm_prose=allow_reddit_llm_prose)
    patterns: List[Dict[str, Any]] = []

    if llm_snippets and is_nvidia_adapter_configured():
        try:
            adapter = NvidiaAdapter()
            norm_res = await adapter.normalize_research_evidence(
                company=company,
                role=role,
                raw_snippets=llm_snippets,
                session_id=session_id,
                username=username,
            )
            raw_patterns = norm_res.get("patterns") if isinstance(norm_res, dict) else None
            if isinstance(raw_patterns, list):
                for p in raw_patterns[:6]:
                    if not isinstance(p, dict):
                        continue
                    stage = _slugify_topic(str(p.get("stage") or "technical"))
                    topic_name = sanitize_research_text(p.get("topic") or "Technical Assessment", max_len=120)
                    topic_slug = _slugify_topic(topic_name)
                    patterns.append(
                        {
                            "pattern_tag": f"{stage} / {topic_slug} / {norm_level}",
                            "topic": topic_name,
                            "stage": stage,
                            "level": norm_level,
                            "frequency": str(p.get("frequency") or "common"),
                            "abstract_concept": sanitize_research_text(
                                p.get("abstract_concept") or "Generalized technical trade-off discussion",
                                max_len=240,
                            ),
                            "source_ids": source_ids[:5],
                            "confidence_label": best_conf,
                        }
                    )
        except Exception as exc:
            log.warning("NvidiaAdapter.normalize_research_evidence failed, using deterministic patterns: %s", exc)

    if not patterns:
        combined_text = " ".join(
            f"{it.get('title') or ''} {it.get('short_excerpt') or ''} {it.get('interview_stage') or ''}"
            for it in items
        )
        for regex, stage, topic_slug, topic_title, concept in _DETERMINISTIC_PATTERN_RULES:
            if regex.search(combined_text):
                patterns.append(
                    {
                        "pattern_tag": f"{stage} / {topic_slug} / {norm_level}",
                        "topic": topic_title,
                        "stage": stage,
                        "level": norm_level,
                        "frequency": "common",
                        "abstract_concept": concept,
                        "source_ids": source_ids[:5],
                        "confidence_label": best_conf if items else "Generated",
                    }
                )

    if not patterns:
        patterns = [
            {
                "pattern_tag": f"system_design / architecture_tradeoffs / {norm_level}",
                "topic": "System Architecture & Reliability",
                "stage": "system_design",
                "level": norm_level,
                "frequency": "common",
                "abstract_concept": f"Generalized {role} architecture, API design, and failure-mode trade-offs.",
                "source_ids": source_ids[:5],
                "confidence_label": best_conf if items else "Generated",
            },
            {
                "pattern_tag": f"coding / problem_solving / {norm_level}",
                "topic": "Algorithmic Problem Solving",
                "stage": "coding",
                "level": norm_level,
                "frequency": "common",
                "abstract_concept": "Data structures, complexity analysis, and edge-case testing.",
                "source_ids": source_ids[:5],
                "confidence_label": best_conf if items else "Generated",
            },
        ]

    return patterns


# ── Context Extraction & Research Runner ──────────────────────────────────────

def _extract_context_params(context: Any) -> Dict[str, Any]:
    if isinstance(context, dict):
        return {
            "company": str(context.get("company") or context.get("company_name") or "Tech Corp"),
            "role": str(context.get("role") or context.get("role_title") or context.get("title") or "Software Engineer"),
            "level": str(context.get("level") or context.get("experience_level") or "mid"),
            "location": str(context.get("location") or ""),
            "employer_urls": list(context.get("employer_urls") or []),
            "year": int(context.get("year") or _utc_now().year),
        }
    job = getattr(context, "job", None)
    return {
        "company": str(getattr(job, "company_name", "Tech Corp") or "Tech Corp"),
        "role": str(getattr(job, "title", "Software Engineer") or "Software Engineer"),
        "level": str(getattr(job, "experience_level", "mid") or "mid"),
        "location": str(getattr(job, "location", "") or ""),
        "employer_urls": list(getattr(job, "employer_urls", []) or []) if hasattr(job, "employer_urls") else [],
        "year": _utc_now().year,
    }


def _make_research_cache_key(company: str, role: str, level: str, date_bucket: str) -> str:
    return cache.make_key(
        "interview_research",
        {
            "company": company.strip().lower(),
            "role": role.strip().lower(),
            "level": level.strip().lower(),
            "date_bucket": date_bucket,
        },
    )


async def _collect_window_evidence(
    company: str,
    role: str,
    location: str,
    year: int,
    months: int,
    employer_urls: List[str],
    search_provider: SearchProvider,
    reddit_adapter: LicensedRedditAdapter,
    employer_adapter: EmployerCareersAdapter,
    medium_adapter: MediumLinkDiscoveryAdapter,
    leetcode_adapter: LeetCodeLinkDiscoveryAdapter,
    now: datetime,
) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    freshness = build_brave_freshness_range(months, now=now)
    queries = generate_search_queries(company=company, role=role, location=location, year=year)

    raw_items: List[Dict[str, Any]] = []
    adapter_statuses: Dict[str, str] = {}

    # 1. Official employer careers / engineering pages (if URLs known)
    for emp_url in employer_urls[:3]:
        emp_item = await employer_adapter.fetch_url(emp_url, company=company, role=role)
        if emp_item:
            raw_items.append(emp_item)
    adapter_statuses["employer_careers"] = "ok" if employer_urls else "no_urls"

    # 2. Brave web discovery across general + site-scoped queries
    # Queries 0-3 + 7 are general/location web queries; 4 is reddit discovery, 5 is medium, 6 is leetcode
    general_queries = [queries[0], queries[1], queries[2], queries[3], queries[4], queries[7]]
    for q in general_queries:
        hits = await search_provider.search(q, count=5, freshness=freshness)
        for h in hits:
            url = h.get("url") or ""
            host = (urlsplit(url).hostname or "").lower()
            pub_at, claimed_at, date_kind = classify_and_parse_dates(h, now=now)
            raw_items.append(
                {
                    "source_id": f"web_{compute_content_hash(h.get('title', ''), h.get('description', ''), url)[:12]}",
                    "provider": h.get("provider", "brave_search"),
                    "source_type": "web",
                    "url": url,
                    "title": h.get("title", ""),
                    "author_or_community": host or "web",
                    "published_at": pub_at,
                    "claimed_interview_at": claimed_at,
                    "date_kind": date_kind,
                    "company": company,
                    "role": role,
                    "short_excerpt": h.get("description", ""),
                    "usage_permission": "discovery_only",
                    "no_model_training": False,
                }
            )
    adapter_statuses["brave_search"] = getattr(search_provider, "last_status", "ok")

    # 3. Medium link discovery (snippets only)
    medium_hits = await medium_adapter.discover(company=company, role=role, freshness=freshness, count=5)
    raw_items.extend(medium_hits)
    adapter_statuses["medium_discovery"] = "ok"

    # 4. LeetCode Discuss link discovery (links/pattern hints only)
    lc_hits = await leetcode_adapter.discover(
        company=company,
        role=role,
        freshness=freshness,
        count=5,
        include_problems=bool(os.getenv("BRAVE_SEARCH_API_KEY", "").strip()),
    )
    raw_items.extend(lc_hits)
    adapter_statuses["leetcode_discovery"] = "ok"

    # 5. Licensed Reddit Data API (skipped gracefully unless all credentials & descriptive UA set)
    reddit_time = "year" if months <= 18 else "all"
    reddit_hits = await reddit_adapter.search(company=company, role=role, limit=5, time_filter=reddit_time)
    raw_items.extend(reddit_hits)
    adapter_statuses["licensed_reddit"] = reddit_adapter.last_status

    scored = score_and_rank_evidence(raw_items, company=company, role=role, location=location, now=now)
    return scored, adapter_statuses


def _persist_evidence_rows(
    session_id: str,
    username: str,
    evidence_items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    if not evidence_items:
        return []
    db_payloads = []
    for item in evidence_items:
        db_payloads.append(
            {
                "id": item.get("id") or f"evi_{uuid.uuid4().hex[:10]}",
                "source_id": item.get("source_id") or f"src_{uuid.uuid4().hex[:10]}",
                "provider": item.get("provider", "brave_search"),
                "source_type": item.get("source_type", "web"),
                "url": item.get("url"),
                "title": item.get("title"),
                "author_or_community": item.get("author_or_community"),
                "published_at": item.get("published_at"),
                "claimed_interview_at": item.get("claimed_interview_at"),
                "date_kind": item.get("date_kind", "unknown"),
                "company": item.get("company"),
                "role": item.get("role"),
                "location": item.get("location"),
                "interview_stage": item.get("interview_stage"),
                "short_excerpt": item.get("short_excerpt"),
                "content_hash": item.get("content_hash"),
                "confidence_score": float(item.get("confidence_score", 0.5)),
                "confidence_label": item.get("confidence_label", "Generated"),
                "retrieved_at": item.get("retrieved_at") or _utc_now().isoformat(),
                "retention_expiry": item.get("retention_expiry"),
                "usage_permission": item.get("usage_permission", "discovery_only"),
                "removal_status": item.get("removal_status", "active"),
            }
        )
    return interview_db.save_source_evidence(session_id, username, db_payloads)


async def run_company_interview_research(
    session_id: str,
    username: str,
    context: Any,
    force_refresh: bool = False,
    search_provider: Optional[SearchProvider] = None,
    reddit_adapter: Optional[LicensedRedditAdapter] = None,
    employer_adapter: Optional[EmployerCareersAdapter] = None,
) -> Dict[str, Any]:
    """
    Execute compliant external interview research for `(company, role, level)`:
      - Checks 24h cache by `(company, role, level, date_bucket)` unless `force_refresh=True`
      - Runs 12-18 month search first; expands to 36 months if `<3` credible results
      - Deduplicates, weights credibility, extracts generalized question patterns
      - Persists `interview_source_evidence` rows via `interview_db.save_source_evidence`
    """
    params = _extract_context_params(context)
    company = params["company"]
    role = params["role"]
    level = params["level"]
    location = params["location"]
    year = params["year"]
    employer_urls = params["employer_urls"]

    now = _utc_now()
    date_bucket = now.strftime("%Y-%m-%d")
    cache_key = _make_research_cache_key(company, role, level, date_bucket)

    if not force_refresh:
        cached = cache.get(cache_key)
        if isinstance(cached, dict):
            persisted = _persist_evidence_rows(session_id, username, cached.get("evidence_items", []))
            return {
                **cached,
                "session_id": session_id,
                "cache_hit": True,
                "persisted_count": len(persisted),
            }

    sp = search_provider or BraveSearchDiscoveryAdapter()
    ra = reddit_adapter or LicensedRedditAdapter()
    ea = employer_adapter or EmployerCareersAdapter()
    ma = MediumLinkDiscoveryAdapter(sp)
    la = LeetCodeLinkDiscoveryAdapter(sp)

    # Primary 12-18 month window
    scored_18m, statuses_18m = await _collect_window_evidence(
        company=company,
        role=role,
        location=location,
        year=year,
        months=PRIMARY_WINDOW_MONTHS,
        employer_urls=employer_urls,
        search_provider=sp,
        reddit_adapter=ra,
        employer_adapter=ea,
        medium_adapter=ma,
        leetcode_adapter=la,
        now=now,
    )

    credible_18m = [it for it in scored_18m if float(it.get("confidence_score", 0.0)) >= CREDIBLE_SCORE_THRESHOLD]
    expanded_to_36m = False
    final_items = scored_18m
    final_statuses = statuses_18m
    date_window_months = PRIMARY_WINDOW_MONTHS

    if len(credible_18m) < MIN_CREDIBLE_RESULTS:
        expanded_to_36m = True
        date_window_months = EXPANDED_WINDOW_MONTHS
        scored_36m, statuses_36m = await _collect_window_evidence(
            company=company,
            role=role,
            location=location,
            year=year,
            months=EXPANDED_WINDOW_MONTHS,
            employer_urls=employer_urls,
            search_provider=sp,
            reddit_adapter=ra,
            employer_adapter=ea,
            medium_adapter=ma,
            leetcode_adapter=la,
            now=now,
        )
        final_items = score_and_rank_evidence(
            scored_18m + scored_36m,
            company=company,
            role=role,
            location=location,
            now=now,
        )
        final_statuses = statuses_36m

    patterns = await extract_generalized_patterns(
        company=company,
        role=role,
        level=level,
        items=final_items,
        session_id=session_id,
        username=username,
        allow_reddit_llm_prose=ra.allow_llm_prose,
    )

    persisted = _persist_evidence_rows(session_id, username, final_items)

    bundle = {
        "session_id": session_id,
        "company": company,
        "role": role,
        "level": level,
        "location": location,
        "date_bucket": date_bucket,
        "date_window_months": date_window_months,
        "expanded_to_36m": expanded_to_36m,
        "evidence_items": final_items,
        "patterns": patterns,
        "adapter_statuses": final_statuses,
        "credible_count": len([it for it in final_items if float(it.get("confidence_score", 0.0)) >= CREDIBLE_SCORE_THRESHOLD]),
        "cache_hit": False,
        "persisted_count": len(persisted),
    }

    cache.set(cache_key, bundle, ttl=RESEARCH_CACHE_TTL_SECONDS)
    return bundle


# ── Retention Expiry Cleanup & Immediate Removal ──────────────────────────────

def purge_expired_interview_assets_and_evidence(
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Purge expired `interview_source_evidence` rows and soft-delete expired
    `interview_audio_assets` rows while deleting encrypted audio files from disk.
    """
    interview_db.init_interview_tables()
    ref = now or _utc_now()
    ref_iso = ref.isoformat()

    purged_evidence_ids: List[str] = []
    purged_audio_ids: List[str] = []
    deleted_files: List[str] = []

    with get_connection() as conn:
        ev_rows = conn.execute(
            "SELECT id, retention_expiry FROM interview_source_evidence WHERE retention_expiry IS NOT NULL"
        ).fetchall()
        for row in ev_rows:
            exp_dt = _parse_iso_dt(row["retention_expiry"])
            if exp_dt is not None and exp_dt <= ref:
                purged_evidence_ids.append(row["id"])

        for eid in purged_evidence_ids:
            conn.execute("DELETE FROM interview_source_evidence WHERE id = ?", (eid,))

        audio_rows = conn.execute(
            "SELECT id, encrypted_blob_path, retention_expiry FROM interview_audio_assets "
            "WHERE retention_expiry IS NOT NULL AND deleted_at IS NULL"
        ).fetchall()
        for row in audio_rows:
            exp_dt = _parse_iso_dt(row["retention_expiry"])
            if exp_dt is not None and exp_dt <= ref:
                purged_audio_ids.append(row["id"])
                blob_path = str(row["encrypted_blob_path"] or "").strip()
                if blob_path:
                    try:
                        p = Path(blob_path)
                        if p.exists() and p.is_file():
                            p.unlink()
                            deleted_files.append(str(p))
                    except OSError as exc:
                        log.warning("Failed to delete expired audio blob %s: %s", blob_path, exc)
                conn.execute(
                    "UPDATE interview_audio_assets SET deleted_at = ? WHERE id = ?",
                    (ref_iso, row["id"]),
                )
        conn.commit()

    return {
        "purged_evidence_count": len(purged_evidence_ids),
        "purged_audio_count": len(purged_audio_ids),
        "deleted_files": deleted_files,
    }


def mark_source_evidence_removed(
    session_id: str,
    source_id: str,
    username: str,
) -> bool:
    """
    Immediately honor a curator/source removal request for an account-scoped session.
    Marks `removal_status = 'removed'` and scrubs stored excerpt/title.
    """
    interview_db.init_interview_tables()
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE interview_source_evidence
            SET removal_status = 'removed',
                short_excerpt = NULL,
                title = '[Removed]'
            WHERE session_id = ? AND username = ? AND (source_id = ? OR id = ?)
            """,
            (session_id, username, source_id, source_id),
        )
        conn.commit()
        return cur.rowcount > 0
