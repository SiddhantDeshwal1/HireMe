"""
Scraper registry — maps site hostnames and ATS patterns to their adapter classes.
"""
from __future__ import annotations

from urllib.parse import urlparse

from scrapers.base import BaseScraper
from scrapers.amazon_scraper import AmazonJobsScraper
from scrapers.microsoft_scraper import MicrosoftJobsScraper
from scrapers.netflix_scraper import NetflixJobsScraper
from scrapers.rubrik_scraper import RubrikJobsScraper
from scrapers.google_scraper import GoogleJobsScraper
from scrapers.meta_scraper import MetaJobsScraper
from scrapers.uber_scraper import UberJobsScraper
from scrapers.greenhouse_scraper import GreenhouseJobsScraper, extract_greenhouse_company_token
from scrapers.lever_scraper import LeverJobsScraper, extract_lever_company_token
from scrapers.workday_scraper import WorkdayJobsScraper, parse_workday_url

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
    host = urlparse(cleaned).netloc.lower()

    if host in REGISTRY:
        return True
    if "greenhouse.io" in host or "lever.co" in host or "myworkdayjobs.com" in host:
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

    host = urlparse(cleaned).netloc.lower()

    # 1. Exact fixed registry matches
    cls = REGISTRY.get(host)
    if cls is not None:
        return cls()

    # 2. Generic Greenhouse Board
    if "greenhouse.io" in host:
        token = extract_greenhouse_company_token(cleaned)
        return GreenhouseJobsScraper(company_token=token, site_url=cleaned)

    # 3. Generic Lever Board
    if "lever.co" in host:
        token = extract_lever_company_token(cleaned)
        return LeverJobsScraper(company_token=token, site_url=cleaned)

    # 4. Generic Workday Board
    if "myworkdayjobs.com" in host:
        return WorkdayJobsScraper(site_url=cleaned)

    return None


__all__ = [
    "BaseScraper",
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
