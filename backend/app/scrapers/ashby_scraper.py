"""Published Ashby boards, using the documented public Job Postings API."""
from __future__ import annotations

import hashlib
import logging
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

from curl_cffi import requests
from app.models.job import JobSource, NormalizedJob, SalaryRange
from app.scrapers.base import BaseScraper, FilterMap, SearchFilters
from app.services.skill_extractor import extract_skills_from_text

log = logging.getLogger(__name__)


def extract_ashby_board(url: str) -> str:
    parts = [p for p in urlparse(url).path.split('/') if p]
    if len(parts) >= 3 and parts[:2] == ['posting-api', 'job-board']:
        token = parts[2]
    else:
        token = parts[0] if parts else ''
    if not re.fullmatch(r'[A-Za-z0-9_-]+', token):
        raise ValueError('An Ashby board name is required.')
    return token


class AshbyJobsScraper(BaseScraper):
    def __init__(self, company_token: str, site_url: str = ''):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', company_token):
            raise ValueError('Invalid Ashby board name.')
        self.company_token = company_token
        self.site_name = company_token
        self.site_url = site_url or f'https://jobs.ashbyhq.com/{company_token}'
        self.api_url = f'https://api.ashbyhq.com/posting-api/job-board/{quote(company_token)}?includeCompensation=true'
        self._session = requests.Session(impersonate='chrome120')

    def get_filters(self) -> FilterMap:
        return FilterMap()

    def scrape_jobs(self, filters: SearchFilters) -> list[NormalizedJob]:
        # The public board endpoint returns all published listings in one response.
        response = self._session.get(self.api_url, timeout=25)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload.get('jobs'), list):
            raise ValueError('Ashby response is missing its jobs list.')
        result = []
        for item in payload['jobs']:
            if not isinstance(item, dict) or item.get('isListed') is not True:
                continue
            if not item.get('title') or not item.get('jobUrl'):
                continue
            corpus = f"{item['title']} {item.get('descriptionPlain', '')}".lower()
            if filters.keyword and filters.keyword.lower() not in corpus:
                continue
            result.append(self._normalize(item))
        return result

    def _normalize(self, item: dict) -> NormalizedJob:
        now = datetime.now(timezone.utc).isoformat()
        url = item.get('applyUrl') or item['jobUrl']
        source_id = urlparse(item['jobUrl']).path.rstrip('/').split('/')[-1]
        source_id = source_id or hashlib.sha256(item['jobUrl'].encode()).hexdigest()[:24]
        address = (item.get('address') or {}).get('postalAddress') or {}
        setup = {'Remote': 'remote', 'Hybrid': 'hybrid', 'OnSite': 'on-site'}.get(item.get('workplaceType'), 'unknown')
        salary = SalaryRange(currency='', interval='unknown')
        components = (item.get('compensation') or {}).get('summaryComponents') or []
        salary_components = [c for c in components if c.get('compensationType') == 'Salary']
        # Never combine geographic tiers or equity/bonus into a base salary range.
        if len(salary_components) == 1:
            component = salary_components[0]
            salary = SalaryRange(
                min=component.get('minValue'), max=component.get('maxValue'),
                currency=component.get('currencyCode') or '',
                interval={'1 YEAR': 'yearly', '1 MONTH': 'monthly', '1 HOUR': 'hourly', '1 WEEK': 'weekly'}.get(component.get('interval'), 'unknown'),
            )
        title = item['title']
        lower = title.lower()
        level = 'entry' if re.search(r'\b(intern|junior|graduate|entry)\b', lower) else 'senior' if re.search(r'\b(senior|sr)\b', lower) else 'lead' if re.search(r'\b(lead|principal|staff|director)\b', lower) else 'mid'
        locations = [{'city': address.get('addressLocality'), 'state': address.get('addressRegion'), 'country': address.get('addressCountry')}]
        for secondary in item.get('secondaryLocations') or []:
            a = secondary.get('address') or {}
            locations.append({'city': a.get('addressLocality'), 'state': a.get('addressRegion'), 'country': a.get('addressCountry')})
        return NormalizedJob(
            id=f'ashby-{self.company_token}-{source_id}', title=title,
            company_name=self.company_token, company_domain='',
            apply_url=url, posted_at=item.get('publishedAt') or now,
            description_markdown=item.get('descriptionPlain') or '',
            description_html=item.get('descriptionHtml') or '',
            skills=extract_skills_from_text(f"{title} {item.get('descriptionPlain') or ''}"),
            city=address.get('addressLocality'), state=address.get('addressRegion'),
            country=address.get('addressCountry') or 'Unknown', locations=locations,
            work_setup=setup, is_remote_eligible=setup in ('remote', 'hybrid'),
            job_type={'FullTime': 'full-time', 'PartTime': 'part-time', 'Intern': 'internship', 'Contract': 'contract', 'Temporary': 'temporary'}.get(item.get('employmentType'), 'unknown'),
            experience_level=level, salary=salary,
            sources=[JobSource(platform='ashby', url=item['jobUrl'], source_job_id=source_id, scraped_at=now)],
            raw=item,
        )
