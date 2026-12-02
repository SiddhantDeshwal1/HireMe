"""
Abstract base class all scraper adapters must implement.
"""
from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from app.models.job import NormalizedJob


@dataclass
class SearchFilters:
    """
    Normalized search filters from the frontend.
    Each scraper translates these into its own site-specific params.
    """
    keyword: str | None = None
    category: str | None = None    # e.g. 'software-development'
    country: str | None = None     # e.g. 'USA'
    work_setup: list[str] = field(default_factory=list)   # ['remote', 'hybrid']
    job_type: list[str] = field(default_factory=list)     # ['full-time']
    experience_level: list[str] = field(default_factory=list)  # ['senior', 'mid']
    date_posted: str = "all"       # '24h' | '7d' | '30d' | 'all'
    min_salary: int = 0
    sort_by: str = "relevant"      # 'relevant' | 'newest' | 'salary'
    max_pages: int = 2
    min_experience: float | None = None
    max_experience: float | None = None
    min_exp: float | None = None
    max_exp: float | None = None
    is_student: bool = False
    graduation_year: int | None = None
    graduation_years: list[int] = field(default_factory=list)
    strict_mode: bool = False
    strict_student_matching: bool = False
    currency: str = "USD"
    include_unmentioned_salary: bool = True
    preferred_locations: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    remote_eligible: bool | None = None

    def __post_init__(self):
        if self.min_exp is None and self.min_experience is not None:
            self.min_exp = self.min_experience
        elif self.min_experience is None and self.min_exp is not None:
            self.min_experience = self.min_exp

        if self.max_exp is None and self.max_experience is not None:
            self.max_exp = self.max_experience
        elif self.max_experience is None and self.max_exp is not None:
            self.max_experience = self.max_exp

        if self.strict_mode:
            self.strict_student_matching = True
        elif self.strict_student_matching:
            self.strict_mode = True

        if self.graduation_year is not None and not self.graduation_years:
            self.graduation_years = [self.graduation_year]

        if self.preferred_locations and not self.locations:
            self.locations = list(self.preferred_locations)
        elif self.locations and not self.preferred_locations:
            self.preferred_locations = list(self.locations)


@dataclass
class FilterOption:
    id: str
    label: str
    count: int = 0


@dataclass
class FilterMap:
    categories: list[FilterOption] = field(default_factory=list)
    countries: list[FilterOption] = field(default_factory=list)
    job_types: list[FilterOption] = field(default_factory=list)


class BaseScraper(ABC):
    """All scraper adapters must subclass this."""

    site_name: str = "unknown"
    site_url: str = ""

    @abstractmethod
    def get_filters(self) -> FilterMap:
        """
        Discover available filter options from the site.
        Called once during onboarding and periodically to refresh.
        """
        ...

    @abstractmethod
    def scrape_jobs(self, filters: SearchFilters) -> list[NormalizedJob]:
        """
        Scrape jobs matching the given filters.
        Returns a flat list of NormalizedJob objects.
        """
        ...
