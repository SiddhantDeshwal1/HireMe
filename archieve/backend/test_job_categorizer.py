"""
Unit tests for backend.job_categorizer
"""
import sys
from pathlib import Path
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from job_categorizer import categorize_job, CATEGORIES


def test_categories_tuple_matches_contract():
    expected = {"tech", "hr", "sales", "marketing", "finance", "operations", "design", "legal", "healthcare", "other"}
    assert set(CATEGORIES) == expected


@pytest.mark.parametrize("title,description", [
    ("Software Engineer", "Build backend APIs using Python and PostgreSQL"),
    ("Senior Full Stack Developer", "Experience with React, TypeScript, and Node.js"),
    ("DevOps Engineer", "Manage Kubernetes clusters, Terraform, and CI/CD pipelines"),
    ("Data Scientist - AI", "Train deep learning models using PyTorch and Python"),
    ("Site Reliability Engineer (SRE)", "Monitor distributed systems and maintain uptime"),
    ("QA Automation Engineer", "Write automated tests with Selenium and Cypress"),
    ("Cloud Infrastructure Architect", "Design scalable AWS solutions"),
    ("Mobile Developer (iOS/Android)", "Build React Native and Swift mobile apps"),
    ("VP of Engineering", "Lead technical teams and architectural direction"),
])
def test_categorize_tech_roles(title, description):
    assert categorize_job(title, description) == "tech"


@pytest.mark.parametrize("title,description", [
    ("Technical Recruiter", "Source top software engineers and coordinate interviews"),
    ("HR Business Partner (HRBP)", "Support employee relations and leadership coaching"),
    ("Talent Acquisition Specialist", "Manage candidate pipelines in Greenhouse ATS"),
    ("Head of People Operations", "Lead total rewards, culture, and DEI initiatives"),
    ("Compensation & Benefits Manager", "Oversee health benefits, 401k, and payroll administration"),
    ("HR Generalist", "Onboard new employees and maintain HRIS records"),
])
def test_categorize_hr_roles(title, description):
    assert categorize_job(title, description) == "hr"


@pytest.mark.parametrize("title,description", [
    ("Account Executive (Enterprise)", "Close mid-market and enterprise deals, meet quota"),
    ("Sales Development Representative (SDR)", "Cold calling, prospecting, and qualifying inbound leads"),
    ("Director of Sales", "Manage the sales pipeline and revenue targets in Salesforce"),
    ("Business Development Representative", "Outbound lead generation and pitching to clients"),
    ("Key Account Manager", "Nurture client relationships and drive renewals/upsells"),
    ("Sales Engineer", "Demonstrate product value to prospects during sales calls"),
])
def test_categorize_sales_roles(title, description):
    assert categorize_job(title, description) == "sales"


@pytest.mark.parametrize("title,description", [
    ("Digital Marketing Manager", "Execute Google Ads, SEO, and paid social campaigns"),
    ("Product Marketing Manager (PMM)", "Drive product messaging, positioning, and go-to-market strategy"),
    ("Content Strategist & Copywriter", "Produce blog posts, case studies, and brand copy"),
    ("Social Media Coordinator", "Grow audience engagement on LinkedIn and Twitter"),
    ("VP of Marketing", "Oversee brand awareness, demand generation, and marketing operations"),
    ("Growth Marketing Specialist", "Optimize conversion funnels and CAC/LTV metrics"),
])
def test_categorize_marketing_roles(title, description):
    assert categorize_job(title, description) == "marketing"


@pytest.mark.parametrize("title,description", [
    ("Senior Financial Analyst", "Build financial models and quarterly forecast reports"),
    ("Staff Accountant", "Manage general ledger, month-end close, and balance sheet reconciliation"),
    ("FP&A Manager", "Lead corporate budgeting, forecasting, and P&L analysis"),
    ("Tax Manager", "Ensure statutory tax compliance and prepare tax returns"),
    ("Internal Auditor", "Assess SOX compliance, GAAP adherence, and financial controls"),
    ("Chief Financial Officer (CFO)", "Oversee corporate treasury, capital allocation, and finance operations"),
])
def test_categorize_finance_roles(title, description):
    assert categorize_job(title, description) == "finance"


@pytest.mark.parametrize("title,description", [
    ("Operations Manager", "Improve operational efficiency and standardize operating procedures"),
    ("Logistics Coordinator", "Coordinate freight shipments and warehouse distribution"),
    ("Supply Chain Specialist", "Manage inventory levels and supplier lead times"),
    ("Procurement Specialist", "Handle vendor negotiations and purchasing contracts"),
    ("Customer Support Representative", "Resolve incoming user tickets and maintain SLA targets"),
    ("Office Administrator / Executive Assistant", "Manage workplace facilities, scheduling, and office supplies"),
])
def test_categorize_operations_roles(title, description):
    assert categorize_job(title, description) == "operations"


def test_title_precedence_over_domain_description():
    # Role is engineering, working on a sales or finance tool
    job_cat = categorize_job(
        title="Senior Backend Engineer",
        description="Build invoicing, sales pipeline integration, and general ledger sync features."
    )
    assert job_cat == "tech"


def test_description_driven_categorization_when_title_vague():
    # Ambiguous title resolved by description
    cat_hr = categorize_job(
        title="Coordinator",
        description="Lead talent acquisition, screen resumes, and schedule candidate interviews."
    )
    assert cat_hr == "hr"

    cat_fin = categorize_job(
        title="Associate",
        description="Perform balance sheet reconciliations, prepare GAAP statements, and manage general ledger."
    )
    assert cat_fin == "finance"


def test_boundary_matching_prevents_false_positives():
    # 'hr' should not match inside words like 'threat' or 'shareholder'
    cat = categorize_job(
        title="Threat Intelligence Analyst",
        description="Monitor network security logs and identify malware infections."
    )
    assert cat == "tech"


def test_empty_inputs():
    assert categorize_job("", "") == "other"
    assert categorize_job(None, None) == "other"
