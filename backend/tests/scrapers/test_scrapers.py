import pytest
import sys
from pathlib import Path
from unittest.mock import MagicMock

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.scrapers.base import SearchFilters
from app.scrapers.greenhouse_scraper import HTTPStatusError
from app.scrapers import (
    get_scraper_for_url,
    is_supported_career_url,
    GreenhouseJobsScraper,
    LeverJobsScraper,
    WorkdayJobsScraper,
    AmazonJobsScraper,
    GoogleJobsScraper,
    MicrosoftJobsScraper,
    MetaJobsScraper,
    UberJobsScraper,
    extract_greenhouse_company_token,
    extract_lever_company_token,
    parse_workday_url,
)


def test_greenhouse_token_extraction():
    assert extract_greenhouse_company_token("https://boards.greenhouse.io/stripe") == "stripe"
    assert extract_greenhouse_company_token("https://boards-api.greenhouse.io/v1/boards/figma/jobs") == "figma"
    assert extract_greenhouse_company_token("https://boards.greenhouse.io/airbnb/jobs/554433") == "airbnb"


def test_greenhouse_normalization():
    scraper = GreenhouseJobsScraper(company_token="stripe")
    mock_item = {
        "id": 987654,
        "title": "Senior Infrastructure Engineer (Remote)",
        "updated_at": "2026-10-01T12:00:00Z",
        "absolute_url": "https://boards.greenhouse.io/stripe/jobs/987654",
        "location": {"name": "San Francisco, CA, USA"},
        "content": "<p>We are looking for someone with strong Python, Go, and Kubernetes skills to build cloud infrastructure.</p>",
    }

    norm = scraper._normalize(mock_item)
    assert norm.id == "gh-stripe-987654"
    assert norm.company_name == "Stripe"
    assert norm.company_domain == "stripe.com"
    assert norm.title == "Senior Infrastructure Engineer (Remote)"
    assert norm.work_setup == "remote"
    assert norm.is_remote_eligible is True
    assert norm.experience_level == "senior"
    assert "Python" in norm.skills
    assert "Go" in norm.skills
    assert "Kubernetes" in norm.skills
    assert norm.sources[0].platform == "greenhouse"


def test_greenhouse_404_graceful_handling():
    scraper = GreenhouseJobsScraper(company_token="linear")

    # 1. Direct status code 404
    mock_resp_404 = MagicMock()
    mock_resp_404.status_code = 404
    scraper._session.get = MagicMock(return_value=mock_resp_404)
    jobs = scraper.scrape_jobs(SearchFilters(keyword=""))
    assert jobs == []

    # 2. HTTPStatusError with status_code 404
    mock_resp = MagicMock()
    mock_resp.status_code = 404
    try:
        exc = HTTPStatusError("404 Not Found", request=MagicMock(), response=mock_resp)
    except TypeError:
        exc = HTTPStatusError("404 Not Found")
        exc.response = mock_resp
    scraper._session.get = MagicMock(side_effect=exc)
    jobs = scraper.scrape_jobs(SearchFilters(keyword=""))
    assert jobs == []

    # 3. curl_cffi or other exception with 404 status
    generic_exc = Exception("HTTP Error 404: Not Found")
    generic_exc.response = mock_resp
    scraper._session.get = MagicMock(side_effect=generic_exc)
    jobs = scraper.scrape_jobs(SearchFilters(keyword=""))
    assert jobs == []


def test_lever_token_extraction():
    assert extract_lever_company_token("https://jobs.lever.co/figma") == "figma"
    assert extract_lever_company_token("https://jobs.lever.co/spotify/abc-123-def") == "spotify"


def test_lever_normalization():
    scraper = LeverJobsScraper(company_token="figma")
    mock_item = {
        "id": "lever-figma-001",
        "text": "Full Stack Engineer - Core App",
        "createdAt": 1727784000000,
        "categories": {
            "commitment": "Full time",
            "department": "Engineering",
            "location": "New York, NY",
            "workplaceType": "hybrid",
        },
        "descriptionPlain": "You will build features using TypeScript, React, and Node.js.",
        "applyUrl": "https://jobs.lever.co/figma/lever-figma-001/apply",
    }

    norm = scraper._normalize(mock_item)
    assert norm.id == "lever-figma-lever-figma-001"
    assert norm.company_name == "Figma"
    assert norm.company_domain == "figma.com"
    assert norm.work_setup == "hybrid"
    assert norm.is_remote_eligible is True
    assert norm.experience_level == "mid"
    assert norm.job_type == "full-time"
    assert "TypeScript" in norm.skills
    assert "React" in norm.skills
    assert norm.sources[0].platform == "lever"


def test_workday_url_parsing():
    host, tenant, site = parse_workday_url("https://adobe.wd5.myworkdayjobs.com/en-US/external_experienced")
    assert host == "adobe.wd5.myworkdayjobs.com"
    assert tenant == "adobe"
    assert site == "external_experienced"

    host2, tenant2, site2 = parse_workday_url("https://target.wd1.myworkdayjobs.com/targetcareers")
    assert host2 == "target.wd1.myworkdayjobs.com"
    assert tenant2 == "target"
    assert site2 == "targetcareers"


def test_workday_normalization():
    scraper = WorkdayJobsScraper(site_url="https://adobe.wd5.myworkdayjobs.com/external_experienced")
    mock_item = {
        "title": "Lead Cloud Architect",
        "externalPath": "/job/San-Jose-CA/Lead-Cloud-Architect_R998877",
        "locationsText": "San Jose, CA, USA",
        "postedOn": "Posted 2 Days Ago",
        "bulletFields": ["R998877"],
    }

    norm = scraper._normalize(mock_item)
    assert "wd-adobe" in norm.id
    assert norm.company_name == "Adobe"
    assert norm.company_domain == "adobe.com"
    assert norm.experience_level == "lead"
    assert "Cloud" in norm.skills
    assert norm.sources[0].platform == "workday"


def test_scraper_router_and_supported_urls():
    # Fixed registry urls
    assert is_supported_career_url("https://www.amazon.jobs/en-gb/search")
    assert isinstance(get_scraper_for_url("https://www.amazon.jobs/en-gb/search"), AmazonJobsScraper)
    assert isinstance(get_scraper_for_url("https://careers.google.com/jobs/results/"), GoogleJobsScraper)

    # Generic Greenhouse
    gh_url = "https://boards.greenhouse.io/stripe"
    assert is_supported_career_url(gh_url)
    gh_scraper = get_scraper_for_url(gh_url)
    assert isinstance(gh_scraper, GreenhouseJobsScraper)
    assert gh_scraper.company_token == "stripe"

    # Generic Lever
    lever_url = "https://jobs.lever.co/figma"
    assert is_supported_career_url(lever_url)
    lever_scraper = get_scraper_for_url(lever_url)
    assert isinstance(lever_scraper, LeverJobsScraper)
    assert lever_scraper.company_token == "figma"

    # Generic Workday
    wd_url = "https://adobe.wd5.myworkdayjobs.com/en-US/external_experienced"
    assert is_supported_career_url(wd_url)
    wd_scraper = get_scraper_for_url(wd_url)
    assert isinstance(wd_scraper, WorkdayJobsScraper)
    assert wd_scraper.tenant == "adobe"

    # Unsupported random domain
    assert not is_supported_career_url("https://some-unsupported-random-site.xyz/careers")
    assert get_scraper_for_url("https://some-unsupported-random-site.xyz/careers") is None


def test_scrapers_default_query_is_empty_string():
    import json

    # 1. Google
    g_scraper = GoogleJobsScraper()
    mock_resp = MagicMock()
    mock_resp.text = "<html></html>"
    g_scraper._session.get = MagicMock(return_value=mock_resp)
    g_scraper.scrape_jobs(SearchFilters(keyword=None))
    assert g_scraper._session.get.called
    assert "q=&page=1" in g_scraper._session.get.call_args[0][0]

    # 2. Microsoft
    ms_scraper = MicrosoftJobsScraper()
    ms_scraper._ensure_session = MagicMock()
    ms_scraper._session.get = MagicMock(return_value=MagicMock(json=lambda: {"data": {"positions": []}}))
    ms_scraper.scrape_jobs(SearchFilters(keyword=None))
    assert ms_scraper._session.get.call_args[1]["params"]["query"] == ""

    # 3. Meta
    meta_scraper = MetaJobsScraper()
    meta_scraper._ensure_session = MagicMock()
    meta_scraper._session.post = MagicMock(return_value=MagicMock(json=lambda: {"data": {}}))
    meta_scraper.scrape_jobs(SearchFilters(keyword=None))
    post_data = meta_scraper._session.post.call_args[1]["data"]
    variables = json.loads(post_data["variables"])
    assert variables["search_input"]["q"] == ""

    # 4. Uber
    uber_scraper = UberJobsScraper()
    uber_scraper._session.get = MagicMock(return_value=MagicMock(json=lambda: {"jobs": []}))
    uber_scraper.scrape_jobs(SearchFilters(keyword=None))
    assert uber_scraper._session.get.call_args[1]["params"]["q"] == ""


def test_workday_pagination_and_default_query():
    wd_scraper = WorkdayJobsScraper("https://adobe.wd5.myworkdayjobs.com/external_experienced")

    # 2 pages of responses
    page1 = {
        "jobPostings": [
            {"title": f"Dev {i}", "externalPath": f"/job/{i}", "bulletFields": [f"ID{i}"]}
            for i in range(20)
        ],
        "total": 35,
    }
    page2 = {
        "jobPostings": [
            {"title": f"Dev {i}", "externalPath": f"/job/{i}", "bulletFields": [f"ID{i}"]}
            for i in range(20, 35)
        ],
        "total": 35,
    }

    resp1 = MagicMock()
    resp1.json.return_value = page1
    resp2 = MagicMock()
    resp2.json.return_value = page2

    wd_scraper._session.post = MagicMock(side_effect=[resp1, resp2])

    jobs = wd_scraper.scrape_jobs(SearchFilters(keyword="", max_pages=2))

    assert len(jobs) == 35
    assert wd_scraper._session.post.call_count == 2

    call1_json = wd_scraper._session.post.call_args_list[0][1]["json"]
    assert call1_json["searchText"] == ""
    assert call1_json["offset"] == 0
    assert call1_json["limit"] == 20

    call2_json = wd_scraper._session.post.call_args_list[1][1]["json"]
    assert call2_json["searchText"] == ""
    assert call2_json["offset"] == 20
    assert call2_json["limit"] == 20
