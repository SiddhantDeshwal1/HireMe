"""
Generic Greenhouse ATS Scraper Adapter
======================================
Supports any company hosted on Greenhouse:
- https://boards.greenhouse.io/<company_token>
- https://boards-api.greenhouse.io/v1/boards/<company_token>/jobs?content=true
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from curl_cffi import requests

try:
    import httpx
    HTTPStatusError = httpx.HTTPStatusError
except (ImportError, AttributeError):
    class HTTPStatusError(Exception):  # type: ignore[no-redef]
        response: Any

from app.models.job import JobSource, NormalizedJob, SalaryRange
from app.scrapers.base import BaseScraper, FilterMap, FilterOption, SearchFilters

log = logging.getLogger(__name__)
logger = log


def extract_greenhouse_company_token(url: str) -> str:
    """Extract company token from a Greenhouse board URL."""
    cleaned = url.strip().strip('"').strip("'").strip(",")
    parsed = urlparse(cleaned)
    path_parts = [p for p in parsed.path.split("/") if p]
    if "boards" in path_parts:
        idx = path_parts.index("boards")
        if idx + 1 < len(path_parts):
            return path_parts[idx + 1]
    if path_parts:
        return path_parts[0]
    return "company"


class GreenhouseJobsScraper(BaseScraper):
    """
    Generic scraper for Greenhouse-hosted career boards.
    Works for any company token: stripe, figma, airbnb, rubrik, etc.
    """

    def __init__(self, company_token: str = "rubrik", site_url: str = "") -> None:
        self.company_token = company_token.lower().strip()
        self.site_name = self.company_token
        self.site_url = site_url or f"https://boards.greenhouse.io/{self.company_token}"
        self.api_url = f"https://boards-api.greenhouse.io/v1/boards/{self.company_token}/jobs?content=true"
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
                FilterOption(id="Product", label="Product Management"),
                FilterOption(id="Design", label="Design"),
                FilterOption(id="Data", label="Data & Analytics"),
                FilterOption(id="Security", label="Security"),
            ],
            countries=[
                FilterOption(id="United States", label="United States"),
                FilterOption(id="India", label="India"),
                FilterOption(id="United Kingdom", label="United Kingdom"),
                FilterOption(id="Canada", label="Canada"),
            ],
            job_types=[
                FilterOption(id="full-time", label="Full-time"),
                FilterOption(id="internship", label="Internship"),
            ],
        )

    def scrape_jobs(self, filters: SearchFilters) -> list[NormalizedJob]:
        self.last_error = None
        logger.info("[Greenhouse:%s] Scraping jobs keyword=%r", self.company_token, filters.keyword)
        try:
            resp = self._session.get(self.api_url, timeout=20)
            if resp.status_code == 404:
                logger.warning("[Greenhouse:%s] Board not found (HTTP 404): %s", self.company_token, self.api_url)
                self.last_error = f"HTTP 404: Board not found ({self.api_url})"
                return []
            resp.raise_for_status()
            data = resp.json()
        except HTTPStatusError as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code == 404:
                logger.warning("[Greenhouse:%s] Board not found (HTTP 404): %s", self.company_token, exc)
                self.last_error = f"HTTP 404: Board not found ({self.api_url})"
                return []
            logger.error("[Greenhouse:%s] API request failed: %s", self.company_token, exc)
            self.last_error = f"API request failed: {exc}"
            return []
        except Exception as exc:
            # Handle curl_cffi HTTPError, generic HTTP 404, or other client errors gracefully
            response = getattr(exc, "response", None)
            status_code = getattr(response, "status_code", None)
            if status_code == 404 or "404" in str(exc):
                logger.warning("[Greenhouse:%s] Board not found (HTTP 404): %s", self.company_token, exc)
                self.last_error = f"HTTP 404: Board not found ({self.api_url})"
                return []
            logger.error("[Greenhouse:%s] API request failed: %s", self.company_token, exc)
            self.last_error = f"API request failed: {exc}"
            return []

        if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
            logger.warning("[Greenhouse:%s] Unexpected API response format", self.company_token)
            self.last_error = "Unexpected response format from Greenhouse API"
            return []

        raw_jobs = data.get("jobs", [])
        log.info("[Greenhouse:%s] Total jobs returned from API: %d", self.company_token, len(raw_jobs))

        q_lower = (filters.keyword or "").lower()
        jobs: list[NormalizedJob] = []

        for item in raw_jobs:
            title = item.get("title") or ""
            content = item.get("content") or ""
            if q_lower and q_lower not in title.lower() and q_lower not in content.lower():
                continue
            jobs.append(self._normalize(item))

        limit = max(10, filters.max_pages * 15)
        return jobs[:limit]

    def _normalize(self, item: dict[str, Any]) -> NormalizedJob:
        job_id = str(item.get("id") or "")
        title = (item.get("title") or "Untitled Position").strip()
        apply_url = item.get("absolute_url") or f"https://boards.greenhouse.io/{self.company_token}/jobs/{job_id}"
        scraped_now = datetime.now(timezone.utc).isoformat()

        # Company metadata
        comp_display = self.company_token.capitalize()
        comp_domain = f"{self.company_token}.com"

        # Location extraction
        loc_obj = item.get("location") or {}
        loc_name = loc_obj.get("name") if isinstance(loc_obj, dict) else str(loc_obj)
        parts = [p.strip() for p in (loc_name or "").split(",") if p.strip()]
        city = parts[0] if parts else None
        state = parts[1] if len(parts) > 2 else (parts[1] if len(parts) == 2 and len(parts[1]) <= 3 else None)
        country = parts[-1] if parts else "Unknown"

        # Work setup inference
        title_lower = title.lower()
        loc_lower = (loc_name or "").lower()
        if "remote" in loc_lower or "remote" in title_lower:
            work_setup = "remote"
            is_remote = True
        elif "hybrid" in loc_lower or "hybrid" in title_lower:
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
        if "intern" in title_lower:
            job_type = "internship"
        elif "contract" in title_lower:
            job_type = "contract"
        else:
            job_type = "full-time"

        # Skills extraction from content + title
        content_html = item.get("content") or ""
        text_corpus = (title_lower + " " + content_html.lower())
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

        posted_at = item.get("updated_at") or scraped_now

        return NormalizedJob(
            id=f"gh-{self.company_token}-{job_id}",
            title=title,
            company_name=comp_display,
            company_domain=comp_domain,
            apply_url=apply_url,
            sources=[JobSource(
                platform="greenhouse",
                url=apply_url,
                source_job_id=job_id,
                scraped_at=scraped_now,
            )],
            posted_at=posted_at,
            description_markdown=content_html,
            description_html=content_html,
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
