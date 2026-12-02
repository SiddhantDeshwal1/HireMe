"""
Rubrik Careers Scraper Adapter
==============================
Source: https://www.rubrik.com/company/careers/departments/
API: https://boards-api.greenhouse.io/v1/boards/rubrik/jobs?content=true

Uses the generic GreenhouseJobsScraper under the hood.
"""
from __future__ import annotations

from app.scrapers.greenhouse_scraper import GreenhouseJobsScraper


class RubrikJobsScraper(GreenhouseJobsScraper):
    site_name = "rubrik"
    site_url = "https://www.rubrik.com/company/careers/departments/"

    def __init__(self) -> None:
        super().__init__(company_token="rubrik", site_url=self.site_url)
