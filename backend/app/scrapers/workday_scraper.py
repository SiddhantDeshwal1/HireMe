"""
Generic Workday Jobs ATS Scraper Adapter
========================================
Supports any company hosted on Workday:
- https://<tenant>.wdX.myworkdayjobs.com/<site>
- CXS API: POST https://<host>/wday/cxs/<tenant>/<site>/jobs
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from curl_cffi import requests

from app.models.job import JobSource, NormalizedJob, SalaryRange
from app.scrapers.base import BaseScraper, FilterMap, FilterOption, SearchFilters

log = logging.getLogger(__name__)


def parse_workday_url(url: str) -> tuple[str, str, str]:
    """
    Parses a Workday URL into (host, tenant, site_slug).
    Example: https://adobe.wd5.myworkdayjobs.com/en-US/external_experienced
    Returns: ('adobe.wd5.myworkdayjobs.com', 'adobe', 'external_experienced')
    """
    cleaned = url.strip().strip('"').strip("'").strip(",")
    parsed = urlparse(cleaned)
    host = parsed.netloc.lower()

    # Tenant is usually the first subdomain (e.g. 'adobe' in 'adobe.wd5.myworkdayjobs.com')
    tenant = host.split(".")[0] if "." in host else "company"

    # Path parts
    parts = [p for p in parsed.path.split("/") if p]
    # Filter out language tags like en-US, es, fr
    site_parts = [p for p in parts if not re.match(r"^[a-z]{2}(-[A-Z]{2})?$", p)]
    site_slug = site_parts[0] if site_parts else "careers"

    return host, tenant, site_slug


class WorkdayJobsScraper(BaseScraper):
    """
    Generic scraper for Workday-hosted career portals.
    Interacts with Workday's client CXS search endpoint.
    """

    def __init__(self, site_url: str = "https://adobe.wd5.myworkdayjobs.com/external_experienced") -> None:
        self.site_url = site_url
        self.host, self.tenant, self.site_slug = parse_workday_url(site_url)
        self.site_name = f"workday_{self.tenant}"
        self.cxs_url = f"https://{self.host}/wday/cxs/{self.tenant}/{self.site_slug}/jobs"

        self._session = requests.Session(impersonate="chrome120")
        self._session.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Origin": f"https://{self.host}",
            "Referer": self.site_url,
        })

    def get_filters(self) -> FilterMap:
        return FilterMap(
            categories=[
                FilterOption(id="Engineering", label="Engineering"),
                FilterOption(id="Software Development", label="Software Development"),
                FilterOption(id="Information Technology", label="Information Technology"),
            ],
            countries=[
                FilterOption(id="USA", label="United States"),
                FilterOption(id="IND", label="India"),
            ],
            job_types=[
                FilterOption(id="full-time", label="Full-time"),
            ],
        )

    def scrape_jobs(self, filters: SearchFilters) -> list[NormalizedJob]:
        log.info("[Workday:%s] Querying CXS endpoint %s keyword=%r", self.tenant, self.cxs_url, filters.keyword)
        limit = 20
        max_offset = max(limit, (filters.max_pages or 1) * limit)
        offset = 0
        jobs: list[NormalizedJob] = []
        query = filters.keyword or ""

        while offset < max_offset:
            payload = {
                "appliedFacets": {},
                "limit": limit,
                "offset": offset,
                "searchText": query,
            }

            try:
                resp = self._session.post(self.cxs_url, json=payload, timeout=20)
                resp.raise_for_status()
                data = resp.json() if hasattr(resp, "json") else {}
            except Exception as exc:
                log.error("[Workday:%s] CXS request failed at offset %d: %s", self.tenant, offset, exc)
                break

            if not isinstance(data, dict):
                break

            postings = data.get("jobPostings", [])
            log.info("[Workday:%s] Found %d postings at offset %d", self.tenant, len(postings), offset)

            if not postings:
                break

            for item in postings:
                jobs.append(self._normalize(item))

            total = data.get("total", 0)
            offset += limit
            if total and offset >= total:
                break
            if len(postings) < limit:
                break

        return jobs

    def _normalize(self, item: dict[str, Any]) -> NormalizedJob:
        title = (item.get("title") or "Untitled Position").strip()
        ext_path = item.get("externalPath") or ""
        apply_url = f"https://{self.host}/{self.site_slug}{ext_path}" if ext_path else self.site_url

        bullet_fields = item.get("bulletFields") or []
        job_req_id = bullet_fields[0] if bullet_fields else re.sub(r"[^a-zA-Z0-9]", "", ext_path[-10:])
        scraped_now = datetime.now(timezone.utc).isoformat()

        # Company metadata
        comp_name = self.tenant.capitalize()
        comp_domain = f"{self.tenant}.com"

        # Location
        loc_text = item.get("locationsText") or ""
        parts = [p.strip() for p in loc_text.split(",") if p.strip()]
        city = parts[0] if parts else None
        state = parts[1] if len(parts) > 2 else (parts[1] if len(parts) == 2 and len(parts[1]) <= 3 else None)
        country = parts[-1] if parts else "Unknown"

        # Work setup inference
        title_lower = title.lower()
        loc_lower = loc_text.lower()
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
        if any(w in title_lower for w in ("intern", "entry", "associate", "junior", "university")):
            exp_level = "entry"
        elif any(w in title_lower for w in ("staff", "lead", "principal", "director", "head", "vp")):
            exp_level = "lead"
        elif any(w in title_lower for w in ("senior", "sr.", "sr ")):
            exp_level = "senior"
        else:
            exp_level = "mid"

        # Skills inference
        skills = []
        for tech in ["Java", "Python", "C++", "Go", "TypeScript", "React", "AWS", "Cloud", "Distributed Systems", "SQL"]:
            if tech.lower() in title_lower:
                skills.append(tech)
        if not skills:
            skills = ["Software Engineering", "Enterprise Systems"]

        # Date posted estimation
        posted_on_text = (item.get("postedOn") or "").lower()
        posted_at = scraped_now
        m_days = re.search(r"(\d+)\s+days?\s+ago", posted_on_text)
        if m_days:
            days = int(m_days.group(1))
            posted_at = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        elif "yesterday" in posted_on_text:
            posted_at = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()

        return NormalizedJob(
            id=f"wd-{self.tenant}-{re.sub(r'[^a-zA-Z0-9]', '', str(job_req_id))[:12]}",
            title=title,
            company_name=comp_name,
            company_domain=comp_domain,
            apply_url=apply_url,
            sources=[JobSource(
                platform="workday",
                url=apply_url,
                source_job_id=str(job_req_id),
                scraped_at=scraped_now,
            )],
            posted_at=posted_at,
            description_markdown=f"### {title}\n\n**Company:** {comp_name}\n**Location:** {loc_text}\n**Job ID:** {job_req_id}\n\nApply directly via {comp_name}'s official Workday portal.",
            description_html=f"<h3>{title}</h3><p>Location: {loc_text}</p>",
            skills=skills,
            salary=SalaryRange(),
            city=city,
            state=state,
            country=country,
            is_remote_eligible=is_remote,
            work_setup=work_setup,
            job_type="full-time",
            experience_level=exp_level,
            raw=item,
        )
