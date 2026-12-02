from unittest.mock import Mock
import pytest
from app.scrapers.ashby_scraper import AshbyJobsScraper
from app.scrapers import get_scraper_for_url, is_supported_career_url
from app.scrapers.base import SearchFilters


def posting(**changes):
    return dict(title='Sales Associate', isListed=True,
                jobUrl='https://jobs.ashbyhq.com/acme/123',
                descriptionPlain='Work with customers.', employmentType='FullTime',
                workplaceType='Hybrid', isRemote=True,
                address={'postalAddress': {'addressLocality': 'Bengaluru', 'addressCountry': 'India'}},
                **changes)


def test_lists_non_technical_roles_and_ignores_unlisted():
    scraper = AshbyJobsScraper('acme')
    unlisted = posting()
    unlisted['isListed'] = False
    scraper._session.get = Mock(return_value=Mock(json=lambda: {'jobs': [posting(), unlisted]}))
    jobs = scraper.scrape_jobs(SearchFilters(keyword=''))
    assert len(jobs) == 1
    assert jobs[0].title == 'Sales Associate'
    assert jobs[0].work_setup == 'hybrid'
    assert jobs[0].country == 'India'
    assert jobs[0].skills == []
    assert jobs[0].company_domain == ''  # Not an invented employer domain.
    assert 'includeCompensation=true' in scraper.api_url


def test_preserves_salary_without_equity_or_bonus():
    scraper = AshbyJobsScraper('acme')
    item = posting(compensation={'summaryComponents': [
        {'compensationType': 'EquityPercentage', 'minValue': 1, 'maxValue': 2},
        {'compensationType': 'Salary', 'minValue': 1000000, 'maxValue': 1800000, 'currencyCode': 'INR', 'interval': '1 YEAR'},
    ]})
    job = scraper._normalize(item)
    assert job.salary.min == 1000000
    assert job.salary.currency == 'INR'
    assert job.salary.interval == 'yearly'
    assert job.salary.is_disclosed is True


def test_missing_salary_and_location_remain_unknown():
    job = AshbyJobsScraper('acme')._normalize({'title': 'Coordinator', 'jobUrl': 'https://jobs.ashbyhq.com/acme/456'})
    assert job.salary.min is None
    assert job.country == 'Unknown'
    assert job.work_setup == 'unknown'


@pytest.mark.parametrize('url', [
    'https://greenhouse.io.evil.example/acme',
    'https://jobs.lever.co.evil.example/acme',
    'https://evilmyworkdayjobs.com/acme',
    'https://jobs.ashbyhq.com.evil.example/acme',
])
def test_spoofed_domains_are_not_supported(url):
    assert not is_supported_career_url(url)
    assert get_scraper_for_url(url) is None


def test_registry_accepts_ashby_and_preserves_board_case():
    scraper = get_scraper_for_url('https://jobs.ashbyhq.com/Acme')
    assert isinstance(scraper, AshbyJobsScraper)
    assert scraper.company_token == 'Acme'
    assert is_supported_career_url('https://jobs.ashbyhq.com/Acme')


def test_errors_are_not_silently_successful():
    scraper = AshbyJobsScraper('acme')
    scraper._session.get = Mock(side_effect=RuntimeError('rate limited'))
    with pytest.raises(RuntimeError):
        scraper.scrape_jobs(SearchFilters())
