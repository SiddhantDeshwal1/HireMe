"""
Scraper registry — maps site hostnames and ATS patterns to their adapter classes.
"""
from __future__ import annotations

from urllib.parse import urlparse

from app.scrapers.base import BaseScraper
from app.scrapers.ashby_scraper import AshbyJobsScraper, extract_ashby_board
from app.scrapers.amazon_scraper import AmazonJobsScraper
from app.scrapers.microsoft_scraper import MicrosoftJobsScraper
from app.scrapers.netflix_scraper import NetflixJobsScraper
from app.scrapers.rubrik_scraper import RubrikJobsScraper
from app.scrapers.google_scraper import GoogleJobsScraper
from app.scrapers.meta_scraper import MetaJobsScraper
from app.scrapers.uber_scraper import UberJobsScraper
from app.scrapers.greenhouse_scraper import GreenhouseJobsScraper, extract_greenhouse_company_token
from app.scrapers.lever_scraper import LeverJobsScraper, extract_lever_company_token
from app.scrapers.workday_scraper import WorkdayJobsScraper, parse_workday_url

REGISTRY: dict[str, type[BaseScraper]] = {
    # Amazon
    "www.amazon.jobs": AmazonJobsScraper,
    "amazon.jobs": AmazonJobsScraper,
    # Microsoft
    "apply.careers.microsoft.com": MicrosoftJobsScraper,
    "careers.microsoft.com": MicrosoftJobsScraper,
    # Netflix
    "explore.jobs.netflix.net": NetflixJobsScraper,
    "jobs.netflix.com": NetflixJobsScraper,
    # Rubrik
    "www.rubrik.com": RubrikJobsScraper,
    "rubrik.com": RubrikJobsScraper,
    # Google
    "www.google.com": GoogleJobsScraper,
    "careers.google.com": GoogleJobsScraper,
    # Meta
    "www.metacareers.com": MetaJobsScraper,
    "metacareers.com": MetaJobsScraper,
    # Uber
    "jobs.uber.com": UberJobsScraper,
    "www.uber.com": UberJobsScraper,
}


def is_supported_career_url(url: str) -> bool:
    """Check if a URL can be handled by an existing or generic scraper adapter."""
    cleaned = url.strip().strip('"').strip("'").strip(",")
    if not cleaned.startswith("http://") and not cleaned.startswith("https://"):
        cleaned = f"https://{cleaned}"
    host = urlparse(cleaned).hostname or ""

    if host in REGISTRY:
        return True
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards-api.greenhouse.io", "jobs.lever.co", "jobs.eu.lever.co", "api.lever.co", "api.eu.lever.co", "jobs.ashbyhq.com", "api.ashbyhq.com"} or host.endswith(".myworkdayjobs.com"):
        return True
    return False


def get_scraper_for_url(url: str) -> BaseScraper | None:
    """
    Return an initialized scraper instance for the given URL, or None.
    Supports fixed hostnames as well as dynamic ATS patterns:
    - Greenhouse: boards.greenhouse.io/<company>
    - Lever: jobs.lever.co/<company>
    - Workday: *.myworkdayjobs.com/*
    """
    cleaned = url.strip().strip('"').strip("'").strip(",")
    if not cleaned.startswith("http://") and not cleaned.startswith("https://"):
        cleaned = f"https://{cleaned}"

    host = urlparse(cleaned).hostname or ""

    if host in {"jobs.ashbyhq.com", "api.ashbyhq.com"}:
        try:
            return AshbyJobsScraper(extract_ashby_board(cleaned), cleaned)
        except ValueError:
            return None

    # 1. Exact fixed registry matches
    cls = REGISTRY.get(host)
    if cls is not None:
        return cls()

    # 2. Generic Greenhouse Board
    if host in {"boards.greenhouse.io", "job-boards.greenhouse.io", "boards-api.greenhouse.io"}:
        token = extract_greenhouse_company_token(cleaned)
        return GreenhouseJobsScraper(company_token=token, site_url=cleaned)

    # 3. Generic Lever Board
    if host in {"jobs.lever.co", "jobs.eu.lever.co", "api.lever.co", "api.eu.lever.co"}:
        token = extract_lever_company_token(cleaned)
        return LeverJobsScraper(company_token=token, site_url=cleaned)

    # 4. Generic Workday Board
    if host.endswith(".myworkdayjobs.com"):
        return WorkdayJobsScraper(site_url=cleaned)

    return None


__all__ = [
    "BaseScraper",
    "AshbyJobsScraper",
    "AmazonJobsScraper",
    "MicrosoftJobsScraper",
    "NetflixJobsScraper",
    "RubrikJobsScraper",
    "GoogleJobsScraper",
    "MetaJobsScraper",
    "UberJobsScraper",
    "GreenhouseJobsScraper",
    "LeverJobsScraper",
    "WorkdayJobsScraper",
    "REGISTRY",
    "get_scraper_for_url",
    "is_supported_career_url",
    "extract_greenhouse_company_token",
    "extract_lever_company_token",
    "parse_workday_url",
]
