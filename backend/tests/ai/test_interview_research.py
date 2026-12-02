"""
Unit & Integration Tests for Phase 5-6 External Research & 2-Minute Prep Worker
==============================================================================
Validates:
  1. 8 canonical search queries & 12-18m -> 36m date window expansion when <3 credible results.
  2. Exact credibility scoring weights (0.25/0.20/0.15/0.10/0.05/0.10/0.10/0.05) & labels (High/Medium/Low/Generated).
  3. `date_kind` tracking (`publication`, `claimed_interview`, `search_engine`, `unknown`).
  4. SSRF protections in BraveSearchDiscoveryAdapter & EmployerCareersAdapter (`chrome120`).
  5. MediumLinkDiscoveryAdapter & LeetCodeLinkDiscoveryAdapter strict no-scrape compliance.
  6. LicensedRedditAdapter missing-credentials skip vs active OAuth + rate limits + `no_model_training` LLM prose guard.
  7. `content_hash` and URL deduplication.
  8. Generalized question pattern extraction & 24h `(company, role, level, date_bucket)` caching.
  9. Retention expiry purge (`interview_source_evidence` + `interview_audio_assets` disk file deletion) & immediate removal.
 10. `run_two_minute_prep_pipeline` 5 progressive stages, SSE events, degraded fallback, and Non-Mutation Invariant for already-asked turns.
"""
from __future__ import annotations

import asyncio
import copy
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

import pytest

from app.core.cache import cache
from app.db.database import create_user, get_connection
from app.db import interview_db
from app.ai.interview.fallbacks import generate_fallback_plan
from app.ai.interview.prep_worker import (
    PREP_STAGES,
    merge_plan_without_mutating_asked,
    run_two_minute_prep_pipeline,
)
from app.ai.interview.research import (
    BraveSearchDiscoveryAdapter,
    CREDIBILITY_WEIGHTS,
    EmployerCareersAdapter,
    LeetCodeLinkDiscoveryAdapter,
    LicensedRedditAdapter,
    MediumLinkDiscoveryAdapter,
    SearchProvider,
    classify_and_parse_dates,
    compute_content_hash,
    compute_credibility_score,
    deduplicate_evidence,
    discover_company_leetcode_problems,
    extract_generalized_patterns,
    generate_search_queries,
    mark_source_evidence_removed,
    normalize_leetcode_problem_url,
    purge_expired_interview_assets_and_evidence,
    run_company_interview_research,
)
from app.db.interview_store import interview_store
from app.models.interview import CreateInterviewRequest, InterviewSession, InterviewState, TurnState
from app.ai.providers.nvidia_adapter import NvidiaAdapter, normalize_leetcode_problem_entry


# ── Helpers & Fixtures ────────────────────────────────────────────────────────

def _create_user_and_session(
    company: str = "Acme Cloud",
    role: str = "Senior Backend Engineer",
    mode: str = "full_mock",
    state: str = "researching",
) -> tuple[str, str]:
    interview_db.init_interview_tables()
    username = f"res_user_{uuid.uuid4().hex[:8]}"
    create_user(username=username, password_hash="hash", email=f"{username}@example.com")
    sess = interview_db.create_session(
        username=username,
        data={
            "interview_mode": mode,
            "duration_minutes": 45,
            "difficulty": "realistic",
            "input_mode": "text",
        },
    )
    if state and state != "created":
        interview_db.update_session_state(sess["id"], username, state=state)
    return username, sess["id"]


class FakeSearchProvider(SearchProvider):
    """Deterministic fake search provider recording queries and freshness windows."""

    def __init__(self, hits_by_window: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> None:
        self.calls: List[Dict[str, Any]] = []
        self.hits_by_window = hits_by_window or {}
        self.last_status = "ok"

    async def search(
        self,
        query: str,
        count: int = 10,
        freshness: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        self.calls.append({"query": query, "count": count, "freshness": freshness})
        # Determine window length from freshness YYYY-MM-DDtoYYYY-MM-DD
        window_tag = "18m"
        if freshness and "to" in freshness:
            start_s, end_s = freshness.split("to", 1)
            days = (datetime.fromisoformat(end_s) - datetime.fromisoformat(start_s)).days
            if days > 700:
                window_tag = "36m"

        results = []
        for item in self.hits_by_window.get(window_tag, []):
            q_match = item.get("match_query")
            if q_match is None or q_match in query:
                results.append(dict(item))
        return results[:count]


# ── 1. Query Builder & Date Window Expansion ──────────────────────────────────

def test_generate_search_queries_covers_all_eight_canonical_patterns():
    queries = generate_search_queries(
        company="Stripe",
        role="Backend Engineer",
        location="Dublin",
        year=2026,
    )
    assert len(queries) == 8
    assert queries[0] == '"Stripe" "Backend Engineer" interview experience 2026'
    assert '"Stripe" "Backend Engineer" technical interview' in queries
    assert '"Stripe" "Backend Engineer" coding round' in queries
    assert '"Stripe" "Backend Engineer" system design' in queries
    assert 'site:reddit.com "Stripe" "Backend Engineer" interview' in queries
    assert 'site:medium.com "Stripe" "Backend Engineer" interview' in queries
    assert 'site:leetcode.com/discuss "Stripe" "Backend Engineer" interview' in queries
    assert '"Stripe" "Dublin" interview process' in queries

    # Empty location gracefully falls back to role without empty quotes
    queries_no_loc = generate_search_queries("Stripe", "Backend Engineer", location="", year=2026)
    assert len(queries_no_loc) == 8
    assert '""' not in queries_no_loc[7]
    assert '"Stripe" "Backend Engineer" interview process' == queries_no_loc[7]


def test_date_window_expands_from_18m_to_36m_when_fewer_than_3_credible_results():
    cache.invalidate_all()
    username, session_id = _create_user_and_session()
    now_iso = datetime.now(timezone.utc).isoformat()
    old_iso = (datetime.now(timezone.utc) - timedelta(days=800)).isoformat()

    # 18m returns only 1 credible hit (< 3); 36m returns 3 additional hits
    provider = FakeSearchProvider(
        hits_by_window={
            "18m": [
                {
                    "url": "https://engineering.acme.example/interview-guide",
                    "title": "Acme Cloud Senior Backend Engineer technical interview",
                    "description": "I interviewed at Acme Cloud for Senior Backend Engineer coding round.",
                    "published_at": now_iso,
                    "match_query": "interview experience",
                }
            ],
            "36m": [
                {
                    "url": "https://blog.example.org/acme-system-design",
                    "title": "Acme Cloud Senior Backend Engineer system design",
                    "description": "My interview at Acme Cloud covered messaging and distributed storage.",
                    "published_at": old_iso,
                    "match_query": "system design",
                },
                {
                    "url": "https://medium.com/@eng/acme-cloud-backend-interview",
                    "title": "Acme Cloud Senior Backend Engineer Interview",
                    "description": "I interviewed at Acme Cloud in London for the Senior Backend Engineer role.",
                    "published_at": old_iso,
                    "match_query": "site:medium.com",
                },
                {
                    "url": "https://leetcode.com/discuss/interview-experience/12345/acme-cloud",
                    "title": "Acme Cloud | Senior Backend Engineer | Coding Round",
                    "description": "I was asked graph traversal and LRU cache in the coding round.",
                    "published_at": old_iso,
                    "match_query": "site:leetcode.com/discuss",
                },
            ],
        }
    )

    bundle = asyncio.run(
        run_company_interview_research(
            session_id=session_id,
            username=username,
            context={"company": "Acme Cloud", "role": "Senior Backend Engineer", "level": "senior", "location": "London"},
            force_refresh=True,
            search_provider=provider,
            reddit_adapter=LicensedRedditAdapter(client_id="", client_secret="", user_agent=""),
        )
    )

    assert bundle["expanded_to_36m"] is True
    assert bundle["date_window_months"] == 36
    assert len(bundle["evidence_items"]) >= 4
    persisted = interview_db.get_source_evidence(session_id, username)
    assert len(persisted) >= 4


def test_date_window_stays_at_18m_when_at_least_3_credible_results():
    cache.invalidate_all()
    username, session_id = _create_user_and_session()
    now_iso = datetime.now(timezone.utc).isoformat()

    provider = FakeSearchProvider(
        hits_by_window={
            "18m": [
                {
                    "url": "https://eng.acme.example/post1",
                    "title": "Acme Cloud Senior Backend Engineer technical interview",
                    "description": "I interviewed at Acme Cloud for Senior Backend Engineer coding round.",
                    "published_at": now_iso,
                    "match_query": "interview experience",
                },
                {
                    "url": "https://medium.com/@dev/acme-cloud-system-design",
                    "title": "Acme Cloud Senior Backend Engineer system design",
                    "description": "My interview at Acme Cloud covered Kafka messaging.",
                    "published_at": now_iso,
                    "match_query": "site:medium.com",
                },
                {
                    "url": "https://leetcode.com/discuss/interview-experience/999/acme",
                    "title": "Acme Cloud Senior Backend Engineer coding round",
                    "description": "I was asked system design and coding questions at Acme Cloud.",
                    "published_at": now_iso,
                    "match_query": "site:leetcode.com/discuss",
                },
            ],
            "36m": [],
        }
    )

    bundle = asyncio.run(
        run_company_interview_research(
            session_id=session_id,
            username=username,
            context={"company": "Acme Cloud", "role": "Senior Backend Engineer", "level": "senior"},
            force_refresh=True,
            search_provider=provider,
            reddit_adapter=LicensedRedditAdapter(client_id="", client_secret="", user_agent=""),
        )
    )

    assert bundle["expanded_to_36m"] is False
    assert bundle["date_window_months"] == 18
    assert bundle["credible_count"] >= 3


# ── 2. Exact Credibility Weights, Labels & Date Kind ──────────────────────────

def test_exact_credibility_weights_and_confidence_labels():
    assert sum(CREDIBILITY_WEIGHTS.values()) == pytest.approx(1.0)
    assert CREDIBILITY_WEIGHTS == {
        "exact_company": 0.25,
        "role_match": 0.20,
        "recency": 0.15,
        "stage_identified": 0.10,
        "geo_match": 0.05,
        "first_person": 0.10,
        "corroboration": 0.10,
        "source_reliability": 0.05,
    }

    now = datetime(2026, 6, 1, tzinfo=timezone.utc)
    perfect_item = {
        "source_type": "employer_careers",
        "url": "https://careers.acme.com/engineering",
        "title": "Acme Corp Backend Engineer System Design Interview",
        "short_excerpt": "I interviewed at Acme Corp in Bangalore for the Backend Engineer system design round.",
        "published_at": (now - timedelta(days=30)).isoformat(),
        "location": "Bangalore",
    }
    score, label, breakdown = compute_credibility_score(
        perfect_item,
        company="Acme Corp",
        role="Backend Engineer",
        location="Bangalore",
        corroboration_count=2,
        now=now,
    )
    assert score == pytest.approx(1.0)
    assert label == "High"
    assert breakdown["exact_company"] == pytest.approx(0.25)
    assert breakdown["role_match"] == pytest.approx(0.20)
    assert breakdown["recency"] == pytest.approx(0.15)
    assert breakdown["stage_identified"] == pytest.approx(0.10)
    assert breakdown["geo_match"] == pytest.approx(0.05)
    assert breakdown["first_person"] == pytest.approx(0.10)
    assert breakdown["corroboration"] == pytest.approx(0.10)
    assert breakdown["source_reliability"] == pytest.approx(0.05)

    # Medium item (~0.50-0.69)
    med_item = {
        "source_type": "medium_link",
        "url": "https://medium.com/@x/acme-interview",
        "title": "Acme Corp Developer Interview",
        "short_excerpt": "Acme Corp technical interview overview.",
        "published_at": (now - timedelta(days=200)).isoformat(),
    }
    med_score, med_label, _ = compute_credibility_score(
        med_item, company="Acme Corp", role="Backend Engineer", location="London", corroboration_count=0, now=now
    )
    assert 0.45 <= med_score < 0.70
    assert med_label == "Medium"

    # Low item (<0.45)
    low_item = {
        "source_type": "web",
        "url": "https://example.org/misc",
        "title": "General Career Tips",
        "short_excerpt": "Prepare well for interviews.",
    }
    low_score, low_label, _ = compute_credibility_score(
        low_item, company="Acme Corp", role="Backend Engineer", location="London", corroboration_count=0, now=now
    )
    assert low_score < 0.45
    assert low_label == "Low"

    # Generated label
    _, gen_label, _ = compute_credibility_score(
        {"source_type": "generated", "title": "Fallback"}, company="Acme Corp", role="Backend Engineer", now=now
    )
    assert gen_label == "Generated"


def test_date_kind_classification():
    pub_at, claimed_at, kind = classify_and_parse_dates({"published_at": "2026-02-10T00:00:00Z"})
    assert kind == "publication"
    assert pub_at is not None and claimed_at is None

    pub_at2, claimed_at2, kind2 = classify_and_parse_dates(
        {"title": "My interview", "description": "I interviewed in March 2025 for SWE"}
    )
    assert kind2 == "claimed_interview"
    assert claimed_at2 is not None and claimed_at2.startswith("2025-03")

    pub_at3, _, kind3 = classify_and_parse_dates({"title": "Older hit", "page_age": "4 months ago"})
    assert kind3 == "search_engine"
    assert pub_at3 is not None

    _, _, kind4 = classify_and_parse_dates({"title": "Undated hit", "description": "No dates here"})
    assert kind4 == "unknown"


# ── 3. SSRF, Medium/LeetCode No-Scrape & Employer Adapter ────────────────────

def test_employer_careers_adapter_uses_chrome120_and_ssrf_guard():
    adapter = EmployerCareersAdapter()
    # Unsafe URLs blocked before any HTTP call
    with patch("app.ai.interview.research.curl_requests.Session") as mock_sess:
        assert asyncio.run(adapter.fetch_url("http://careers.acme.com")) is None
        assert asyncio.run(adapter.fetch_url("https://127.0.0.1/admin")) is None
        assert asyncio.run(adapter.fetch_url("https://internal.local/jobs")) is None
        mock_sess.assert_not_called()

    # Valid HTTPS URL fetches with impersonate="chrome120"
    resp = MagicMock(status_code=200)
    resp.text = (
        '<html><head><title>Acme Engineering Interview Process</title>'
        '<meta property="article:published_time" content="2026-01-15T10:00:00Z">'
        '<script>evil()</script></head>'
        '<body><p>Our system design and coding rounds evaluate architecture skills.</p></body></html>'
    )
    sess_inst = MagicMock()
    sess_inst.__enter__ = MagicMock(return_value=sess_inst)
    sess_inst.__exit__ = MagicMock(return_value=False)
    sess_inst.get.return_value = resp

    with patch("app.ai.interview.research.curl_requests.Session", return_value=sess_inst):
        item = asyncio.run(adapter.fetch_url("https://careers.acme.com/engineering", company="Acme", role="Backend"))

    assert item is not None
    assert item["provider"] == "employer_careers"
    assert item["date_kind"] == "publication"
    assert "evil()" not in item["short_excerpt"]
    assert "system design" in item["short_excerpt"].lower()
    sess_inst.get.assert_called_once()
    assert sess_inst.get.call_args.kwargs["impersonate"] == "chrome120"
    assert sess_inst.get.call_args.kwargs["allow_redirects"] is False


def test_medium_and_leetcode_adapters_never_scrape_target_sites():
    provider = FakeSearchProvider(
        hits_by_window={
            "18m": [
                {
                    "url": "https://medium.com/@alice/stripe-interview-experience?utm_source=x",
                    "title": "Stripe Backend Interview Experience",
                    "description": "Shared my experience in the system design round.",
                    "age": "2 months ago",
                    "match_query": "site:medium.com",
                },
                {
                    "url": "https://leetcode.com/discuss/interview-experience/7777/stripe-sde",
                    "title": "Stripe SDE Interview Discuss",
                    "description": "Phone screen and coding round pattern discussion.",
                    "age": "1 month ago",
                    "match_query": "site:leetcode.com/discuss",
                },
                {
                    # /problems/ must be rejected (only /discuss allowed)
                    "url": "https://leetcode.com/problems/two-sum/",
                    "title": "Two Sum - LeetCode",
                    "description": "Given an array of integers...",
                    "match_query": "site:leetcode.com/discuss",
                },
            ]
        }
    )

    medium = MediumLinkDiscoveryAdapter(provider)
    leetcode = LeetCodeLinkDiscoveryAdapter(provider)

    with patch("app.ai.interview.research.curl_requests.Session") as http_session:
        med_items = asyncio.run(medium.discover("Stripe", "Backend Engineer"))
        lc_items = asyncio.run(leetcode.discover("Stripe", "Backend Engineer"))
        http_session.assert_not_called()

    assert len(med_items) == 1
    assert med_items[0]["url"] == "https://medium.com/@alice/stripe-interview-experience"
    assert med_items[0]["usage_permission"] == "discovery_only"
    assert "outbound link" in med_items[0]["author_or_community"].lower()

    assert len(lc_items) == 1
    assert lc_items[0]["url"] == "https://leetcode.com/discuss/interview-experience/7777/stripe-sde"
    assert lc_items[0]["usage_permission"] == "discovery_only"
    assert "pattern hint" in lc_items[0]["short_excerpt"].lower()


# ── 4. LicensedRedditAdapter Governance ───────────────────────────────────────

def test_licensed_reddit_skips_when_credentials_missing_or_generic_ua(monkeypatch):
    monkeypatch.delenv("REDDIT_CLIENT_ID", raising=False)
    monkeypatch.delenv("REDDIT_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("REDDIT_USER_AGENT", raising=False)

    adapter = LicensedRedditAdapter()
    assert adapter.is_configured() is False
    with patch("app.ai.interview.research.curl_requests.Session") as http_sess:
        res = asyncio.run(adapter.search("Stripe", "Backend Engineer"))
        http_sess.assert_not_called()
    assert res == []
    assert adapter.last_status == "skipped_unconfigured"

    # Generic browser UA must also be rejected
    bad_ua = LicensedRedditAdapter(client_id="cid", client_secret="csec", user_agent="Mozilla/5.0")
    assert bad_ua.is_configured() is False


def test_licensed_reddit_active_oauth_rate_limits_and_no_model_training(monkeypatch):
    monkeypatch.setenv("NVIDIA_LLM_API_KEY", "nvapi-valid-test-key-12345")
    monkeypatch.delenv("REDDIT_ALLOW_LLM_PROSE", raising=False)

    adapter = LicensedRedditAdapter(
        client_id="cid_123",
        client_secret="csec_456",
        user_agent="linux:hireme-interview-research:v1.0 (by /u/hireme_app)",
        retention_days=14,
    )
    assert adapter.is_configured() is True

    token_resp = MagicMock(status_code=200)
    token_resp.json.return_value = {"access_token": "tok_abc", "expires_in": 3600}

    search_resp = MagicMock(status_code=200)
    search_resp.headers = {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": "60"}
    search_resp.json.return_value = {
        "data": {
            "children": [
                {
                    "kind": "t3",
                    "data": {
                        "id": "abc123",
                        "name": "t3_abc123",
                        "permalink": "/r/cscareerquestions/comments/abc123/stripe_onsite/",
                        "subreddit_name_prefixed": "r/cscareerquestions",
                        "author": "candidate42",
                        "title": "Stripe Senior Backend Onsite Experience",
                        "selftext": "SENSITIVE_RAW_REDDIT_PROSE_SHOULD_NOT_GO_TO_LLM",
                        "created_utc": datetime.now(timezone.utc).timestamp(),
                    },
                }
            ]
        }
    }

    sess_inst = MagicMock()
    sess_inst.__enter__ = MagicMock(return_value=sess_inst)
    sess_inst.__exit__ = MagicMock(return_value=False)
    sess_inst.post.return_value = token_resp
    sess_inst.get.return_value = search_resp

    with patch("app.ai.interview.research.curl_requests.Session", return_value=sess_inst):
        items = asyncio.run(adapter.search("Stripe", "Backend Engineer"))

    assert len(items) == 1
    item = items[0]
    assert item["reddit_post_id"] == "t3_abc123"
    assert item["source_id"] == "reddit:t3_abc123"
    assert "r/cscareerquestions" in item["author_or_community"]
    assert item["retention_expiry"] is not None
    assert item["no_model_training"] is True
    assert item["usage_permission"] == "no_model_training"
    assert "SENSITIVE_RAW_REDDIT_PROSE" not in item["short_excerpt"]

    # Rate limit remaining == 0 blocks subsequent call during reset window
    with patch("app.ai.interview.research.curl_requests.Session", return_value=sess_inst):
        blocked = asyncio.run(adapter.search("Stripe", "Backend Engineer"))
    assert blocked == []
    assert adapter.last_status == "rate_limited"

    # Verify raw Reddit prose is never exposed to NvidiaAdapter.normalize_research_evidence
    captured_snippets: List[str] = []

    async def fake_norm(self, company, role, raw_snippets, session_id="", username="anonymous"):
        captured_snippets.extend(raw_snippets)
        return {"company": company, "role": role, "patterns": []}

    with patch("app.ai.interview.research.NvidiaAdapter.normalize_research_evidence", new=fake_norm):
        asyncio.run(extract_generalized_patterns("Stripe", "Backend Engineer", "senior", items))

    assert len(captured_snippets) == 1
    assert "SENSITIVE_RAW_REDDIT_PROSE" not in captured_snippets[0]
    assert "[metadata-only]" in captured_snippets[0]


# ── 5. Deduplication, 24h Caching & Retention / Removal Governance ────────────

def test_content_hash_and_url_deduplication():
    h1 = compute_content_hash("Stripe System Design", "Messaging queues and Kafka")
    h2 = compute_content_hash("  stripe   system   design ", "Messaging queues and Kafka ")
    assert h1 == h2

    items = [
        {
            "url": "https://medium.com/@a/post?utm_source=twitter",
            "title": "Stripe System Design",
            "short_excerpt": "Messaging queues and Kafka",
            "source_type": "medium_link",
            "confidence_score": 0.5,
        },
        {
            # Same URL after canonicalization -> deduped
            "url": "https://medium.com/@a/post/",
            "title": "Stripe System Design",
            "short_excerpt": "Messaging queues and Kafka",
            "source_type": "medium_link",
            "confidence_score": 0.4,
        },
        {
            # Different URL, identical content_hash, higher-priority source -> replaces first
            "url": "https://careers.stripe.com/blog/system-design",
            "title": "Stripe System Design",
            "short_excerpt": "Messaging queues and Kafka",
            "source_type": "employer_careers",
            "confidence_score": 0.9,
        },
    ]

    deduped = deduplicate_evidence(items)
    assert len(deduped) == 1
    assert deduped[0]["source_type"] == "employer_careers"


def test_24h_research_caching_by_company_role_level_date_bucket():
    cache.invalidate_all()
    u1, s1 = _create_user_and_session()
    u2, s2 = _create_user_and_session()
    now_iso = datetime.now(timezone.utc).isoformat()

    provider = FakeSearchProvider(
        hits_by_window={
            "18m": [
                {
                    "url": "https://eng.acme.example/1",
                    "title": "Acme Cloud Backend Engineer technical interview",
                    "description": "I interviewed at Acme Cloud for Backend Engineer.",
                    "published_at": now_iso,
                    "match_query": "interview experience",
                },
                {
                    "url": "https://medium.com/@dev/acme-2",
                    "title": "Acme Cloud Backend Engineer system design",
                    "description": "My interview at Acme Cloud covered Kafka.",
                    "published_at": now_iso,
                    "match_query": "site:medium.com",
                },
                {
                    "url": "https://leetcode.com/discuss/interview-experience/11/acme",
                    "title": "Acme Cloud Backend Engineer coding round",
                    "description": "Coding round at Acme Cloud.",
                    "published_at": now_iso,
                    "match_query": "site:leetcode.com/discuss",
                },
            ]
        }
    )

    ctx = {"company": "Acme Cloud", "role": "Backend Engineer", "level": "senior"}
    first = asyncio.run(
        run_company_interview_research(
            s1, u1, ctx, search_provider=provider,
            reddit_adapter=LicensedRedditAdapter(client_id="", client_secret="", user_agent=""),
        )
    )
    assert first["cache_hit"] is False
    call_count_after_first = len(provider.calls)
    assert call_count_after_first > 0

    # Second call with same (company, role, level, date_bucket) hits 24h cache without extra search calls
    second = asyncio.run(
        run_company_interview_research(
            s2, u2, ctx, search_provider=provider,
            reddit_adapter=LicensedRedditAdapter(client_id="", client_secret="", user_agent=""),
        )
    )
    assert second["cache_hit"] is True
    assert len(provider.calls) == call_count_after_first
    assert len(interview_db.get_source_evidence(s2, u2)) >= 3


def test_retention_expiry_cleanup_and_immediate_removal(tmp_path):
    username, session_id = _create_user_and_session()
    now = datetime.now(timezone.utc)
    expired_iso = (now - timedelta(hours=2)).isoformat()
    future_iso = (now + timedelta(days=7)).isoformat()

    interview_db.save_source_evidence(
        session_id,
        username,
        [
            {
                "id": "evi_expired",
                "source_id": "reddit:t3_old",
                "provider": "licensed_reddit",
                "source_type": "licensed_reddit",
                "title": "Expired Reddit Post",
                "retention_expiry": expired_iso,
                "usage_permission": "no_model_training",
            },
            {
                "id": "evi_active",
                "source_id": "web:keep",
                "provider": "brave_search",
                "source_type": "web",
                "title": "Active Source",
                "short_excerpt": "Still valid excerpt",
                "retention_expiry": future_iso,
            },
        ],
    )

    expired_audio = tmp_path / "expired_clip.enc"
    expired_audio.write_bytes(b"encrypted-audio-bytes")
    active_audio = tmp_path / "active_clip.enc"
    active_audio.write_bytes(b"active-audio-bytes")

    interview_db.save_audio_asset(
        session_id,
        username,
        {
            "id": "aud_expired",
            "encrypted_blob_path": str(expired_audio),
            "retention_expiry": expired_iso,
        },
    )
    interview_db.save_audio_asset(
        session_id,
        username,
        {
            "id": "aud_active",
            "encrypted_blob_path": str(active_audio),
            "retention_expiry": future_iso,
        },
    )

    purge_res = purge_expired_interview_assets_and_evidence(now=now)
    assert purge_res["purged_evidence_count"] >= 1
    assert purge_res["purged_audio_count"] >= 1
    assert str(expired_audio) in purge_res["deleted_files"]
    assert not expired_audio.exists()
    assert active_audio.exists()

    remaining_ev = interview_db.get_source_evidence(session_id, username)
    assert [e["id"] for e in remaining_ev] == ["evi_active"]
    remaining_aud = interview_db.get_audio_assets(session_id, username)
    assert [a["id"] for a in remaining_aud] == ["aud_active"]

    # Immediate curator/source removal request
    removed = mark_source_evidence_removed(session_id, "web:keep", username)
    assert removed is True
    assert interview_db.get_source_evidence(session_id, username) == []
    with get_connection() as conn:
        row = conn.execute("SELECT removal_status, short_excerpt FROM interview_source_evidence WHERE id = 'evi_active'").fetchone()
        assert row["removal_status"] == "removed"
        assert row["short_excerpt"] is None


# ── 6. 2-Minute Prep Worker & Non-Mutation Invariant ──────────────────────────

def test_two_minute_prep_pipeline_stages_events_and_degraded_handling(monkeypatch):
    monkeypatch.delenv("NVIDIA_LLM_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)

    username, session_id = _create_user_and_session(state="researching")
    plan = generate_fallback_plan(session_id, mode="full_mock", role_title="Backend Engineer", company_name="Acme Cloud")
    live = InterviewSession(
        session_id=session_id,
        user_id=username,
        username=username,
        role_title="Backend Engineer",
        company_name="Acme Cloud",
        mode="full_mock",
        state=InterviewState.RESEARCHING.value,
        plan=plan,
    )
    interview_store.save_session(live)

    async def failing_research(**kwargs):
        raise RuntimeError("Brave API offline")

    context = {
        "job": {
            "title": "Backend Engineer",
            "company_name": "Acme Cloud",
            "location": "Remote",
            "experience_level": "senior",
            "skills": ["Python", "Kafka"],
            "description_excerpt": "Build scalable distributed systems.",
        },
        "candidate": {"confirmed_facts": [{"title": "Distributed Queue", "confirmed": True}]},
    }
    req = CreateInterviewRequest(interview_mode="full_mock", duration_minutes=45, difficulty="realistic")

    result = asyncio.run(
        run_two_minute_prep_pipeline(
            session_id=session_id,
            username=username,
            context=context,
            req=req,
            fallback_plan=plan,
            research_fn=failing_research,
        )
    )

    assert result["stages_completed"] == [s["stage"] for s in PREP_STAGES]
    assert "research_degraded" in result["degraded_flags"]
    assert result["state"] == InterviewState.READY.value

    events = interview_store.get_event_history(session_id)
    progress_stages = [e.data.get("stage") for e in events if e.event_type == "prep.progress"]
    assert progress_stages == [
        "context_loaded",
        "competencies_extracted",
        "research_retrieved",
        "questions_selected",
        "plan_finalized",
    ]
    event_types = [e.event_type for e in events]
    assert "research_degraded" in event_types
    assert "prep.ready" in event_types


def test_two_minute_prep_pipeline_never_mutates_already_asked_turns(monkeypatch):
    monkeypatch.delenv("NVIDIA_LLM_API_KEY", raising=False)
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)

    username, session_id = _create_user_and_session(state="introduction")
    plan = generate_fallback_plan(session_id, mode="full_mock", role_title="Backend Engineer", company_name="Acme Cloud")
    intro_q = copy.deepcopy(plan.sections[0].questions[0])
    resume_q = copy.deepcopy(plan.sections[1].questions[0])

    # Persist initial fallback plan & questions to SQLite
    initial_q_rows = []
    idx = 0
    for sec in plan.sections:
        for q in sec.questions:
            initial_q_rows.append(
                {
                    "id": q.id,
                    "plan_id": plan.plan_id,
                    "section_name": sec.name,
                    "order_index": idx,
                    "question_type": sec.name,
                    "difficulty": "realistic",
                    "prompt_text": q.question_text,
                    "expected_answer_elements": q.expected_key_points,
                    "score_weights": q.rubric,
                    "source_confidence": "Generated",
                }
            )
            idx += 1
    interview_db.save_questions(session_id, username, initial_q_rows)

    # Candidate already started and was asked the introduction question (and resume_discussion turn recorded)
    interview_db.record_turn(
        session_id=session_id,
        username=username,
        turn_data={
            "id": "turn_asked_0",
            "question_id": intro_q.id,
            "turn_index": 0,
            "section_name": "introduction",
            "spoken_text": intro_q.question_text,
            "displayed_text": intro_q.question_text,
        },
    )
    live = InterviewSession(
        session_id=session_id,
        user_id=username,
        username=username,
        role_title="Backend Engineer",
        company_name="Acme Cloud",
        mode="full_mock",
        state=InterviewState.RESUME_DISCUSSION.value,
        plan=plan,
        turns=[
            TurnState(
                turn_id="turn_asked_0",
                turn_index=0,
                section="introduction",
                question_id=intro_q.id,
                interviewer_prompt=intro_q.question_text,
            ),
            TurnState(
                turn_id="turn_asked_1",
                turn_index=1,
                section="resume_discussion",
                question_id=resume_q.id,
                interviewer_prompt=resume_q.question_text,
            ),
        ],
    )
    interview_store.save_session(live)

    async def rich_research(**kwargs):
        return {
            "evidence_items": [
                {
                    "source_id": "src_high_1",
                    "confidence_label": "High",
                    "confidence_score": 0.85,
                }
            ],
            "patterns": [
                {
                    "pattern_tag": "system_design / messaging / senior",
                    "topic": "Distributed Messaging",
                    "stage": "system_design",
                    "level": "senior",
                    "frequency": "common",
                    "abstract_concept": "Event-driven architecture and consumer backpressure.",
                    "source_ids": ["src_high_1"],
                    "confidence_label": "High",
                },
                {
                    "pattern_tag": "coding / algorithms / senior",
                    "topic": "Graph & Cache Design",
                    "stage": "coding",
                    "level": "senior",
                    "frequency": "common",
                    "abstract_concept": "O(1) cache structures and BFS traversal.",
                    "source_ids": ["src_high_1"],
                    "confidence_label": "High",
                },
            ],
            "date_window_months": 18,
            "expanded_to_36m": False,
        }

    req = CreateInterviewRequest(interview_mode="full_mock", duration_minutes=45, difficulty="stretch")
    result = asyncio.run(
        run_two_minute_prep_pipeline(
            session_id=session_id,
            username=username,
            context={"job": {"title": "Backend Engineer", "company_name": "Acme Cloud", "skills": ["Python"]}},
            req=req,
            fallback_plan=plan,
            research_fn=rich_research,
        )
    )

    # Session was already in active interview state — must NOT revert to `ready`
    updated_live = interview_store.get_session(session_id)
    assert updated_live is not None
    assert updated_live.state == InterviewState.RESUME_DISCUSSION.value

    # Asked questions (`introduction` and `resume_discussion`) MUST remain completely unmutated
    assert intro_q.id in result["preserved_question_ids"]
    assert resume_q.id in result["preserved_question_ids"]
    assert updated_live.plan.sections[0].questions[0].model_dump() == intro_q.model_dump()
    assert updated_live.plan.sections[1].questions[0].model_dump() == resume_q.model_dump()

    # Upcoming unasked sections (`role_technical`, `coding_or_case`) WERE enriched with research patterns
    role_tech_q = next(s.questions[0] for s in updated_live.plan.sections if s.name == "role_technical")
    assert role_tech_q.id in result["updated_question_ids"]
    assert role_tech_q.source_confidence == "High"
    assert "Distributed Messaging" in role_tech_q.context

    # Verify SQLite row for asked intro question was never overwritten
    db_questions = {q["id"]: q for q in interview_db.get_questions(session_id, username, include_evaluator_only=True)}
    assert db_questions[intro_q.id]["prompt_text"] == intro_q.question_text
    assert db_questions[intro_q.id]["source_confidence"] == "Generated"
    assert db_questions[role_tech_q.id]["source_confidence"] == "High"


def test_brave_search_adapter_ssrf_and_no_google_serp(monkeypatch):
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "brave-test-key")
    adapter = BraveSearchDiscoveryAdapter()

    resp = MagicMock(status_code=200)
    resp.json.return_value = {
        "web": {
            "results": [
                {
                    "url": "https://engineering.example.com/interviews?utm_source=brave",
                    "title": "Example Engineering Interviews",
                    "description": "Our backend interview covers system design.",
                    "age": "2 months ago",
                },
                {
                    "url": "http://insecure.example.com/interviews",
                    "title": "Insecure",
                    "description": "Should be filtered out.",
                },
                {
                    "url": "https://127.0.0.1/internal",
                    "title": "Localhost SSRF",
                    "description": "Should be filtered out.",
                },
            ]
        }
    }

    sess_inst = MagicMock()
    sess_inst.__enter__ = MagicMock(return_value=sess_inst)
    sess_inst.__exit__ = MagicMock(return_value=False)
    sess_inst.get.return_value = resp

    with patch("app.ai.interview.research.curl_requests.Session", return_value=sess_inst):
        hits = asyncio.run(adapter.search('"Example" "Backend" interview', count=5))

    assert len(hits) == 1
    assert hits[0]["url"] == "https://engineering.example.com/interviews"
    called_url = sess_inst.get.call_args.args[0]
    assert called_url == "https://api.search.brave.com/res/v1/web/search"
    assert "google." not in called_url


def test_generalized_pattern_extraction_via_nvidia_and_model_degraded_pipeline(monkeypatch):
    monkeypatch.setenv("NVIDIA_LLM_API_KEY", "nvapi-valid-test-key-12345")

    async def fake_norm(self, company, role, raw_snippets, session_id="", username="anonymous"):
        return {
            "company": company,
            "role": role,
            "patterns": [
                {
                    "topic": "Messaging",
                    "stage": "system_design",
                    "frequency": "common",
                    "abstract_concept": "Pub/sub delivery guarantees and dead-letter queues.",
                }
            ],
        }

    with patch("app.ai.interview.research.NvidiaAdapter.normalize_research_evidence", new=fake_norm):
        patterns = asyncio.run(
            extract_generalized_patterns(
                company="Acme Cloud",
                role="Backend Engineer",
                level="senior",
                items=[
                    {
                        "source_id": "web_1",
                        "source_type": "web",
                        "title": "Acme Cloud System Design",
                        "short_excerpt": "Kafka messaging pipelines",
                        "interview_stage": "system_design",
                        "confidence_label": "Medium",
                    }
                ],
            )
        )

    assert len(patterns) == 1
    assert patterns[0]["pattern_tag"] == "system_design / messaging / senior"
    assert patterns[0]["confidence_label"] == "Medium"

    # Also verify model_degraded event when NvidiaAdapter.extract_competencies fails
    username, session_id = _create_user_and_session(state="researching")
    plan = generate_fallback_plan(session_id, mode="technical_screening", role_title="Backend Engineer", company_name="Acme")
    interview_store.save_session(
        InterviewSession(
            session_id=session_id,
            user_id=username,
            username=username,
            role_title="Backend Engineer",
            company_name="Acme",
            mode="technical_screening",
            state=InterviewState.RESEARCHING.value,
            plan=plan,
        )
    )

    failing_adapter = MagicMock()

    async def boom(**kwargs):
        raise RuntimeError("NIM timeout")

    failing_adapter.extract_competencies = boom

    async def ok_research(**kwargs):
        return {"evidence_items": [], "patterns": [], "date_window_months": 18, "expanded_to_36m": False}

    res = asyncio.run(
        run_two_minute_prep_pipeline(
            session_id=session_id,
            username=username,
            context={"job": {"title": "Backend Engineer", "company_name": "Acme", "skills": ["Python"]}},
            req={"difficulty": "realistic"},
            fallback_plan=plan,
            adapter=failing_adapter,
            research_fn=ok_research,
        )
    )
    assert "model_degraded" in res["degraded_flags"]
    evt_types = [e.event_type for e in interview_store.get_event_history(session_id)]
    assert "model_degraded" in evt_types
    assert "prep.ready" in evt_types


# ── 7. Company / Role LeetCode-Only Discovery & Verification ─────────────────

def test_leetcode_only_url_filtering_and_normalization():
    # Valid URLs normalize to canonical https://leetcode.com/problems/<slug>/
    assert normalize_leetcode_problem_url("https://leetcode.com/problems/lru-cache") == (
        "lru-cache",
        "https://leetcode.com/problems/lru-cache/",
    )
    assert normalize_leetcode_problem_url("https://www.leetcode.com/problems/Two-Sum/description/") == (
        "two-sum",
        "https://leetcode.com/problems/two-sum/",
    )

    # Non-LeetCode platforms, /discuss/, reserved slugs, and insecure/SSRF URLs MUST be rejected
    rejected = [
        "https://www.geeksforgeeks.org/lru-cache-implementation/",
        "https://www.hackerrank.com/challenges/two-strings/problem",
        "https://www.interviewbit.com/problems/lru-cache/",
        "https://medium.com/@eng/lru-cache-in-python",
        "https://leetcode.com/discuss/interview-question/12345/stripe",
        "https://leetcode.com/problems/algorithms/",
        "https://leetcode.com/problems/all/",
        "http://leetcode.com/problems/two-sum/",
        "https://127.0.0.1/problems/two-sum/",
        "https://evil-leetcode.com/problems/two-sum/",
    ]
    for bad_url in rejected:
        assert normalize_leetcode_problem_url(bad_url) is None, f"Should reject {bad_url}"

    # NvidiaAdapter normalizer must also strictly reject non-LeetCode platforms even when slug is present
    assert normalize_leetcode_problem_entry({
        "problem_number": 146,
        "title": "LRU Cache",
        "slug": "lru-cache",
        "url": "https://www.geeksforgeeks.org/lru-cache/",
    }) is None

    valid_entry = normalize_leetcode_problem_entry({
        "problem_number": 146,
        "title": "LRU Cache",
        "slug": "lru-cache",
        "url": "https://leetcode.com/problems/lru-cache/solutions/",
        "difficulty": "medium",
        "topic": "Linked List/Design",
    })
    assert valid_entry is not None
    assert valid_entry["url"] == "https://leetcode.com/problems/lru-cache/"
    assert valid_entry["problem_number"] == 146
    assert valid_entry["difficulty"] == "Medium"
    assert valid_entry["source_basis"] == "llm_knowledge"


def test_discover_company_leetcode_problems_cross_verification(monkeypatch):
    monkeypatch.setenv("NVIDIA_LLM_API_KEY", "nvapi-valid-test-key-12345")
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)

    provider = FakeSearchProvider(
        hits_by_window={
            "18m": [
                {
                    "url": "https://leetcode.com/problems/design-in-memory-file-system/description/",
                    "title": "588. Design In-Memory File System - LeetCode",
                    "description": "Hard problem frequently discussed for Stripe backend loops.",
                    "match_query": "site:leetcode.com/problems",
                },
                {
                    "url": "https://www.geeksforgeeks.org/design-a-rate-limiter/",
                    "title": "GeeksforGeeks Rate Limiter",
                    "description": "Non-LeetCode site must be filtered out.",
                    "match_query": "site:leetcode.com/problems",
                },
                {
                    "url": "https://leetcode.com/discuss/interview-question/8888/stripe-backend",
                    "title": "Stripe Backend Coding Round (LC #146)",
                    "description": "Asked https://leetcode.com/problems/lru-cache/ and https://leetcode.com/problems/time-based-key-value-store/",
                    "match_query": "site:leetcode.com/discuss",
                },
            ]
        }
    )

    class FakeNIMClient:
        is_closed = False

        async def post(self, url, json=None, headers=None, timeout=None):
            resp = MagicMock(status_code=200)
            resp.json.return_value = {
                "usage": {"prompt_tokens": 120, "completion_tokens": 90},
                "choices": [
                    {
                        "message": {
                            "content": (
                                "```json\n"
                                "[\n"
                                '  {"problem_number": 200, "title": "Number of Islands", "slug": "number-of-islands", '
                                '"url": "https://leetcode.com/problems/number-of-islands/", "difficulty": "Medium", '
                                '"topic": "Graphs", "role_relevance": "Graph traversal for Stripe", "source_basis": "llm_knowledge"},\n'
                                '  {"problem_number": 981, "title": "Time Based Key-Value Store", "slug": "time-based-key-value-store", '
                                '"url": "https://leetcode.com/problems/time-based-key-value-store/", "difficulty": "Medium", '
                                '"topic": "Binary Search / Design", "role_relevance": "Versioned KV store design", "source_basis": "llm_knowledge"},\n'
                                '  {"problem_number": 9999, "title": "Bad Platform", "slug": "bad-prob", '
                                '"url": "https://www.hackerrank.com/challenges/bad-prob", "difficulty": "Medium", '
                                '"topic": "Misc", "role_relevance": "Should be rejected", "source_basis": "llm_knowledge"}\n'
                                "]\n"
                                "```"
                            )
                        }
                    }
                ],
            }
            return resp

    fake_adapter = NvidiaAdapter(api_key="nvapi-valid-test-key-12345", http_client=FakeNIMClient())

    results = asyncio.run(
        discover_company_leetcode_problems(
            company="Stripe",
            role="Senior Backend Engineer",
            level="senior",
            session_id="sess_lc_test_1",
            search_provider=provider,
            adapter=fake_adapter,
        )
    )

    by_slug = {r["slug"]: r for r in results}
    # All returned URLs must be canonical LeetCode-only problem URLs
    assert len(results) >= 4
    assert all(r["url"] == f"https://leetcode.com/problems/{r['slug']}/" for r in results)
    assert all("geeksforgeeks" not in r["url"] and "hackerrank" not in r["url"] for r in results)
    assert "bad-prob" not in by_slug

    # Cross-verification tags:
    # 1) lru-cache & number-of-islands exist in DSA_CATALOG_PROBLEMS -> verified_via == "catalog"
    assert by_slug["lru-cache"]["verified_via"] == "catalog"
    assert by_slug["lru-cache"]["problem_number"] == 146
    assert by_slug["number-of-islands"]["verified_via"] == "catalog"
    assert by_slug["number-of-islands"]["problem_number"] == 200

    # 2) design-in-memory-file-system & time-based-key-value-store found via Brave Search -> verified_via == "web_search"
    assert by_slug["design-in-memory-file-system"]["verified_via"] == "web_search"
    assert by_slug["design-in-memory-file-system"]["problem_number"] == 588
    assert by_slug["time-based-key-value-store"]["verified_via"] == "web_search"
    assert by_slug["time-based-key-value-store"]["problem_number"] == 981


def test_discover_company_leetcode_problems_llm_only_and_prep_worker_persistence(monkeypatch):
    monkeypatch.setenv("NVIDIA_LLM_API_KEY", "nvapi-valid-test-key-12345")
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)

    # Verify LLM-only item (not in catalog, not in web search) is tagged verified_via="llm_suggested"
    fake_adapter = MagicMock(spec=NvidiaAdapter)
    fake_adapter.is_configured = True

    async def fake_llm_discover(**kwargs):
        return [
            {
                "problem_number": 759,
                "title": "Employee Free Time",
                "slug": "employee-free-time",
                "url": "https://leetcode.com/problems/employee-free-time/",
                "difficulty": "Hard",
                "topic": "Intervals",
                "role_relevance": "Calendar interval merging for Stripe scheduling.",
                "source_basis": "llm_knowledge",
            }
        ]

    fake_adapter.discover_company_leetcode_questions = fake_llm_discover

    async def fake_extract_comp(**kwargs):
        return {"competencies": [{"name": "Distributed Systems", "description": "Caching and intervals"}]}

    fake_adapter.extract_competencies = fake_extract_comp

    username, session_id = _create_user_and_session(state="researching")
    plan = generate_fallback_plan(session_id, mode="full_mock", role_title="Backend Engineer", company_name="Stripe")
    asked_intro_q = copy.deepcopy(plan.sections[0].questions[0])
    interview_db.record_turn(
        session_id=session_id,
        username=username,
        turn_data={
            "id": "turn_lc_asked_0",
            "question_id": asked_intro_q.id,
            "turn_index": 0,
            "section_name": "introduction",
            "spoken_text": asked_intro_q.question_text,
            "displayed_text": asked_intro_q.question_text,
        },
    )
    interview_store.save_session(
        InterviewSession(
            session_id=session_id,
            user_id=username,
            username=username,
            role_title="Backend Engineer",
            company_name="Stripe",
            mode="full_mock",
            state=InterviewState.INTRODUCTION.value,
            plan=plan,
            turns=[
                TurnState(
                    turn_id="turn_lc_asked_0",
                    turn_index=0,
                    section="introduction",
                    question_id=asked_intro_q.id,
                    interviewer_prompt=asked_intro_q.question_text,
                )
            ],
        )
    )

    async def ok_research(**kwargs):
        return {"evidence_items": [], "patterns": [], "date_window_months": 18, "expanded_to_36m": False}

    res = asyncio.run(
        run_two_minute_prep_pipeline(
            session_id=session_id,
            username=username,
            context={"job": {"title": "Backend Engineer", "company_name": "Stripe", "experience_level": "senior"}},
            req={"difficulty": "realistic"},
            fallback_plan=plan,
            adapter=fake_adapter,
            research_fn=ok_research,
        )
    )

    assert res["company_leetcode_count"] >= 1
    lc_by_slug = {item["slug"]: item for item in res["company_leetcode_links"]}
    assert lc_by_slug["employee-free-time"]["verified_via"] == "llm_suggested"
    assert lc_by_slug["employee-free-time"]["source_basis"] == "llm_knowledge"

    # Persisted to plan.metadata, live.metadata, and interview_source_evidence
    live_after = interview_store.get_session(session_id)
    assert live_after is not None
    assert live_after.plan.metadata["company_leetcode_links"]
    assert live_after.metadata["company_leetcode_links"]
    # Already-asked intro turn/question must NOT be mutated
    assert live_after.plan.sections[0].questions[0].model_dump() == asked_intro_q.model_dump()

    persisted_ev = interview_db.get_source_evidence(session_id, username)
    lc_ev_urls = [ev["url"] for ev in persisted_ev if ev.get("source_type") == "leetcode_problem_link"]
    assert "https://leetcode.com/problems/employee-free-time/" in lc_ev_urls
