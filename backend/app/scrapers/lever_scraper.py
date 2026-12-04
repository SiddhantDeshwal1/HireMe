"""
Generic Lever ATS Scraper Adapter
=================================
Supports any company hosted on Lever:
- https://jobs.lever.co/<company_token>
- API: https://api.lever.co/v0/postings/<company_token>?mode=json
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from curl_cffi import requests

from app.models.job import JobSource, NormalizedJob, SalaryRange
from app.scrapers.base import BaseScraper, FilterMap, FilterOption, SearchFilters

log = logging.getLogger(__name__)


def extract_lever_company_token(url: str) -> str:
    """Extract company token from a Lever jobs URL."""
    cleaned = url.strip().strip('"').strip("'").strip(",")
    parsed = urlparse(cleaned)
    path_parts = [p for p in parsed.path.split("/") if p]
    if path_parts:
        return path_parts[0]
    return "company"


class LeverJobsScraper(BaseScraper):
    """
    Generic scraper for Lever-hosted career boards.
    Works for any company: figma, netlify, spotify, etc.
    """

    def __init__(self, company_token: str = "figma", site_url: str = "") -> None:
        self.company_token = company_token.lower().strip()
        self.site_name = self.company_token
        self.site_url = site_url or f"https://jobs.lever.co/{self.company_token}"
        self.api_url = f"https://api.lever.co/v0/postings/{self.company_token}?mode=json"
        self.last_error: str | None = None

        self._session = requests.Session(impersonate="chrome120")
        self._session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
            "Accept-Language": "en-US,en;q=0.9",
        })

    def get_filters(self) -> FilterMap:
        return FilterMap(
            categories=[
                FilterOption(id="Engineering", label="Engineering"),
                FilterOption(id="Product", label="Product"),
                FilterOption(id="Design", label="Design"),
                FilterOption(id="Data", label="Data Science & Analytics"),
                FilterOption(id="Operations", label="Operations"),
            ],
            countries=[
                FilterOption(id="United States", label="United States"),
                FilterOption(id="India", label="India"),
                FilterOption(id="United Kingdom", label="United Kingdom"),
                FilterOption(id="Canada", label="Canada"),
            ],
            job_types=[
                FilterOption(id="full-time", label="Full-time"),
                FilterOption(id="contract", label="Contract"),
                FilterOption(id="internship", label="Internship"),
            ],
        )

    def scrape_jobs(self, filters: SearchFilters) -> list[NormalizedJob]:
        self.last_error = None
        limit = max(10, filters.max_pages * 15)
        api_url = f"https://api.lever.co/v0/postings/{self.company_token}?mode=json&limit={limit}"
        log.info("[Lever:%s] Scraping jobs keyword=%r from %s", self.company_token, filters.keyword, api_url)
        try:
            resp = self._session.get(api_url, timeout=25)
            if getattr(resp, "status_code", None) == 404:
                log.warning("[Lever:%s] Board not found (HTTP 404): %s", self.company_token, api_url)
                self.last_error = f"HTTP 404: Board not found ({api_url})"
                return []
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
            if status_code == 404 or "404" in str(exc):
                log.warning("[Lever:%s] Board not found (HTTP 404): %s", self.company_token, exc)
                self.last_error = f"HTTP 404: Board not found ({api_url})"
                return []
            log.error("[Lever:%s] API request failed: %s", self.company_token, exc)
            self.last_error = f"API request failed: {exc}"
            return []

        if not isinstance(data, list):
            log.warning("[Lever:%s] Expected list response, got %s", self.company_token, type(data))
            self.last_error = f"Expected list response, got {type(data).__name__}"
            return []

        log.info("[Lever:%s] Total jobs returned from API: %d", self.company_token, len(data))

        q_lower = (filters.keyword or "").lower()
        jobs: list[NormalizedJob] = []

        for item in data:
            title = item.get("text") or ""
            desc = item.get("descriptionPlain") or item.get("description") or ""
            if q_lower and q_lower not in title.lower() and q_lower not in desc.lower():
                continue
            jobs.append(self._normalize(item))

        return jobs[:limit]

    def _normalize(self, item: dict[str, Any]) -> NormalizedJob:
        job_id = str(item.get("id") or "")
        title = (item.get("text") or "Untitled Position").strip()
        apply_url = item.get("applyUrl") or item.get("hostedUrl") or f"https://jobs.lever.co/{self.company_token}/{job_id}"
        scraped_now = datetime.now(timezone.utc).isoformat()

        # Company metadata
        comp_display = self.company_token.capitalize()
        comp_domain = f"{self.company_token}.com"

        # Categories & location
        categories = item.get("categories") or {}
        loc_name = categories.get("location") or ""
        parts = [p.strip() for p in loc_name.split(",") if p.strip()]
        city = parts[0] if parts else None
        state = parts[1] if len(parts) > 2 else (parts[1] if len(parts) == 2 and len(parts[1]) <= 3 else None)
        country = parts[-1] if parts else "Unknown"

        # Work setup inference
        workplace_type = (categories.get("workplaceType") or "").lower()
        title_lower = title.lower()
        loc_lower = loc_name.lower()

        if workplace_type == "remote" or "remote" in loc_lower or "remote" in title_lower:
            work_setup = "remote"
            is_remote = True
        elif workplace_type == "hybrid" or "hybrid" in loc_lower or "hybrid" in title_lower:
            work_setup = "hybrid"
            is_remote = True
        else:
            work_setup = "on-site"
            is_remote = False

        # Experience level inference
        if any(w in title_lower for w in ("intern", "internship", "co-op", "entry", "associate", "junior")):
            exp_level = "entry"
        elif any(w in title_lower for w in ("staff", "lead", "principal", "director", "head", "vp")):
            exp_level = "lead"
        elif any(w in title_lower for w in ("senior", "sr.", "sr ")):
            exp_level = "senior"
        else:
            exp_level = "mid"

        # Job type inference
        commitment = (categories.get("commitment") or "").lower()
        if "intern" in commitment or "intern" in title_lower:
            job_type = "internship"
        elif "contract" in commitment or "contract" in title_lower:
            job_type = "contract"
        elif "part" in commitment:
            job_type = "part-time"
        else:
            job_type = "full-time"

        # Description construction
        desc_plain = item.get("descriptionPlain") or ""
        desc_html = item.get("description") or ""

        # Construct full markdown from lists if available
        lists = item.get("lists") or []
        extra_md = []
        for lst in lists:
            heading = lst.get("text")
            content = lst.get("content")
            if heading:
                extra_md.append(f"### {heading}\n{content or ''}")

        full_md = desc_plain
        if extra_md:
            full_md = full_md + "\n\n" + "\n\n".join(extra_md)

        # Skills extraction
        text_corpus = (title_lower + " " + full_md.lower())
        skills = []
        common_tech = [
            "Python", "TypeScript", "JavaScript", "Go", "Rust", "Java", "C++",
            "React", "Next.js", "Node.js", "FastAPI", "Django", "GraphQL",
            "AWS", "GCP", "Azure", "Docker", "Kubernetes", "PostgreSQL", "Redis",
            "Distributed Systems", "Kafka", "Machine Learning", "System Design"
        ]
        for tech in common_tech:
            pattern = rf"\b{re.escape(tech.lower())}\b"
            if re.search(pattern, text_corpus):
                skills.append(tech)

        if not skills:
            skills = ["Software Engineering", "Full Stack"]

        # Date posted
        created_at_ms = item.get("createdAt")
        if created_at_ms:
            try:
                posted_at = datetime.fromtimestamp(created_at_ms / 1000.0, timezone.utc).isoformat()
            except Exception:
                posted_at = scraped_now
        else:
            posted_at = scraped_now

        return NormalizedJob(
            id=f"lever-{self.company_token}-{job_id}",
            title=title,
            company_name=comp_display,
            company_domain=comp_domain,
            apply_url=apply_url,
            sources=[JobSource(
                platform="lever",
                url=apply_url,
                source_job_id=job_id,
                scraped_at=scraped_now,
            )],
            posted_at=posted_at,
            description_markdown=full_md or desc_html,
            description_html=desc_html,
            skills=skills,
            salary=SalaryRange(),
            city=city,
            state=state,
            country=country,
            is_remote_eligible=is_remote,
            work_setup=work_setup,
            job_type=job_type,
            experience_level=exp_level,
            raw=item,
        )
