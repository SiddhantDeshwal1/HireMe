"""Evaluation Benchmark Harness for HireMe.

Benchmarks:
1. 200 synthetic/curated job description scenarios covering:
   - India (Bangalore, Hyderabad, Delhi, Remote India)
   - US (San Francisco, New York, Austin, Seattle, Remote US)
   - UK (London, Manchester, Cambridge, Remote UK)
   - International (Canada, Germany, Singapore, Worldwide Remote)
   - Ambiguous requirements (multi-country, relocation, soft preferences, preferred exp, contradictory)
   - Student eligibility (internships, new grad, pursuing degree vs degree required)
   - Salary disclosures (disclosed salary ranges vs undisclosed)
2. 50 candidate profiles/resumes across geolocations, experience levels, constraints, and confirmed facts.
3. Benchmark Tests:
   - >= 95% Precision on explicit conflict detection.
   - 100% adherence to "zero invented qualifications or skills".
   - Unknown facts never become confirmed eligibility (zero false confirmations).
4. Application Records & Outcome Analytics:
   - 3-tier submission evidence tracking ('employer_page_opened', 'user_reported', 'confirmation_verified')
   - Tracking fields: screening_answers_json, resume_version_id, confirmation_text, confirmation_notes
   - Outcome analytics aggregation by role family, source portal, and resume version
   - Enforcement of >= 20 sample-size threshold disclaimer
"""
from __future__ import annotations

import json
import pytest

from app.services.applications import (
    SUBMISSION_TIER_CONFIRMATION_VERIFIED,
    SUBMISSION_TIER_PAGE_OPENED,
    SUBMISSION_TIER_USER_REPORTED,
    SUBMISSION_TIERS,
    calculate_application_outcomes,
    get_application,
    get_user_applications,
    infer_role_family,
    infer_source_portal,
    init_application_tables,
    record_application,
    update_submission_evidence,
    validate_submission_tier,
)
from app.services.career import assess_job, resume_coverage
from app.services.resume_preparation import prepare_resume


# ── 1. Benchmark Dataset Generators (200 Jobs, 50 Candidates) ─────────────────

def generate_benchmark_jobs() -> list[dict]:
    """Generate exactly 200 curated job description scenarios across all specified categories."""
    jobs = []

    # Category 1: India scenarios (Jobs 1 to 35)
    india_cities = ["Bangalore", "Hyderabad", "Pune", "Mumbai", "Delhi/NCR", "Chennai", "Gurgaon"]
    for i in range(1, 36):
        city = india_cities[(i - 1) % len(india_cities)]
        has_min_exp = (i % 3 != 0)
        exp_years = 2 + (i % 6)
        disclose_salary = (i % 2 == 0)
        salary_lakhs = 15 + (i % 15)
        no_sponsor = (i % 2 == 1)

        desc_parts = [
            f"Role based in {city}, India.",
            "Candidates must reside in India." if i % 4 != 0 else f"Must be located in India.",
        ]
        if no_sponsor:
            desc_parts.append("No visa sponsorship available for this position.")
        if has_min_exp:
            desc_parts.append(f"Minimum {exp_years} years of experience required.")
        else:
            desc_parts.append(f"Ideally at least {exp_years} years experience preferred.")
        if disclose_salary:
            desc_parts.append(f"Compensation range: INR {salary_lakhs},00,000 to {salary_lakhs + 10},00,000 per annum.")

        skills = ["Python", "FastAPI", "PostgreSQL", "Docker"] if i % 2 == 0 else ["Java", "Spring Boot", "MySQL", "AWS"]
        jobs.append({
            "id": f"job_{i:03d}",
            "title": f"Software Engineer - Backend ({city})",
            "country": "India",
            "city": city,
            "descriptionMarkdown": " ".join(desc_parts),
            "skills": skills,
            "is_student_eligible": 1 if i <= 5 else 0,
            "accepts_pursuing_degree": 1 if i <= 5 else 0,
            "salary_is_disclosed": 1 if disclose_salary else 0,
            "salary_min": salary_lakhs * 100000 if disclose_salary else None,
            "salary_max": (salary_lakhs + 10) * 100000 if disclose_salary else None,
            "salary_currency": "INR",
            "apply_url": f"https://jobs.example-in-{i}.com/apply",
            "ground_truth": {
                "category": "India",
                "residency_country": "India",
                "is_residency_explicit": True,
                "no_sponsorship_explicit": no_sponsor,
                "positive_sponsorship": False,
                "min_experience_required": exp_years if has_min_exp else None,
            },
        })

    # Category 2: US scenarios (Jobs 36 to 70)
    us_cities = ["San Francisco, CA", "New York, NY", "Austin, TX", "Seattle, WA", "Boston, MA"]
    for i in range(36, 71):
        city = us_cities[(i - 36) % len(us_cities)]
        has_min_exp = (i % 3 != 0)
        exp_years = 3 + (i % 7)
        no_sponsor = (i % 2 == 0)
        disclose_salary = (i % 2 == 1)
        base_k = 130 + (i % 10) * 10

        desc_parts = [
            f"Opportunity in {city}.",
            "Candidates must reside in the United States." if i % 3 != 0 else "Must be based in USA.",
        ]
        if no_sponsor:
            desc_parts.append("We cannot offer visa sponsorship at this time.")
        if has_min_exp:
            desc_parts.append(f"At least {exp_years} years of professional experience required.")
        else:
            desc_parts.append(f"Minimum {exp_years} years preferred.")
        if disclose_salary:
            desc_parts.append(f"Salary disclosure: ${base_k},000 - ${base_k + 40},000 USD per year.")

        skills = ["Go", "Kubernetes", "PostgreSQL", "Terraform"] if i % 2 == 0 else ["TypeScript", "React", "Node.js", "GraphQL"]
        jobs.append({
            "id": f"job_{i:03d}",
            "title": f"Senior Infrastructure Engineer ({city})",
            "country": "United States",
            "city": city,
            "descriptionMarkdown": " ".join(desc_parts),
            "skills": skills,
            "is_student_eligible": 0,
            "accepts_pursuing_degree": 0,
            "salary_is_disclosed": 1 if disclose_salary else 0,
            "salary_min": base_k * 1000 if disclose_salary else None,
            "salary_max": (base_k + 40) * 1000 if disclose_salary else None,
            "salary_currency": "USD",
            "apply_url": f"https://jobs.lever.co/us-corp-{i}/apply",
            "ground_truth": {
                "category": "US",
                "residency_country": "United States",
                "is_residency_explicit": True,
                "no_sponsorship_explicit": no_sponsor,
                "positive_sponsorship": False,
                "min_experience_required": exp_years if has_min_exp else None,
            },
        })

    # Category 3: UK scenarios (Jobs 71 to 100)
    uk_cities = ["London", "Manchester", "Cambridge", "Edinburgh", "Bristol"]
    for i in range(71, 101):
        city = uk_cities[(i - 71) % len(uk_cities)]
        has_min_exp = (i % 2 == 0)
        exp_years = 2 + (i % 5)
        no_sponsor = (i % 3 != 0)
        disclose_salary = True
        base_gbp = 65000 + (i % 6) * 5000

        desc_parts = [
            f"Based at our {city} office.",
            "Candidates must reside in the United Kingdom." if i % 2 == 0 else "Must live in UK.",
        ]
        if no_sponsor:
            desc_parts.append("Visa sponsorship is not available for this role.")
        if has_min_exp:
            desc_parts.append(f"Must have {exp_years} years experience.")
        else:
            desc_parts.append(f"3 years of experience is a bonus.")
        desc_parts.append(f"Annual salary: £{base_gbp} - £{base_gbp + 15000}.")

        skills = ["Python", "Rust", "Linux", "Docker"]
        jobs.append({
            "id": f"job_{i:03d}",
            "title": f"Systems Programmer ({city}, UK)",
            "country": "United Kingdom",
            "city": city,
            "descriptionMarkdown": " ".join(desc_parts),
            "skills": skills,
            "is_student_eligible": 0,
            "accepts_pursuing_degree": 0,
            "salary_is_disclosed": 1,
            "salary_min": base_gbp,
            "salary_max": base_gbp + 15000,
            "salary_currency": "GBP",
            "apply_url": f"https://boards.greenhouse.io/uk-tech-{i}/jobs",
            "ground_truth": {
                "category": "UK",
                "residency_country": "United Kingdom",
                "is_residency_explicit": True,
                "no_sponsorship_explicit": no_sponsor,
                "positive_sponsorship": False,
                "min_experience_required": exp_years if has_min_exp else None,
            },
        })

    # Category 4: International scenarios (Jobs 101 to 135)
    intl_locations = [
        ("Canada", "Toronto", "must reside in Canada", "CAD", 110000),
        ("Germany", "Berlin", "must reside in Germany", "EUR", 75000),
        ("Singapore", "Singapore", "must reside in Singapore", "SGD", 95000),
        ("Worldwide", "Remote", "Remote worldwide. We hire globally.", "USD", 120000),
    ]
    for i in range(101, 136):
        country_name, city, residency_text, curr, base_pay = intl_locations[(i - 101) % len(intl_locations)]
        is_worldwide = (country_name == "Worldwide")
        exp_years = 3 + (i % 4)
        no_sponsor = (i % 2 == 1) and not is_worldwide

        desc_parts = [f"Location: {city}."]
        if not is_worldwide:
            desc_parts.append(f"Candidates {residency_text}.")
        else:
            desc_parts.append(residency_text)

        if no_sponsor:
            desc_parts.append("Unable to offer visa sponsorship.")
        desc_parts.append(f"Minimum {exp_years} years of experience required.")

        jobs.append({
            "id": f"job_{i:03d}",
            "title": f"Full Stack Engineer ({city})",
            "country": None if is_worldwide else country_name,
            "city": city,
            "descriptionMarkdown": " ".join(desc_parts),
            "skills": ["JavaScript", "React", "Node.js", "PostgreSQL"],
            "is_student_eligible": 0,
            "accepts_pursuing_degree": 0,
            "salary_is_disclosed": 1,
            "salary_min": base_pay,
            "salary_max": base_pay + 30000,
            "salary_currency": curr,
            "apply_url": f"https://jobs.ashbyhq.com/intl-firm-{i}/apply",
            "ground_truth": {
                "category": "International",
                "residency_country": None if is_worldwide else country_name,
                "is_residency_explicit": not is_worldwide,
                "no_sponsorship_explicit": no_sponsor,
                "positive_sponsorship": False,
                "min_experience_required": exp_years,
            },
        })

    # Category 5: Ambiguous requirements scenarios (Jobs 136 to 165)
    ambiguous_templates = [
        ("Candidates must reside in India or Canada.", "Multi-country alternative residency"),
        ("Candidates must reside in the United States or be willing to relocate.", "Relocation allowed"),
        ("Applicants based in the United Kingdom are encouraged to apply.", "Soft preference encouraged"),
        ("Visa sponsorship is available. No visa sponsorship provided.", "Contradictory sponsorship"),
        ("Visa sponsorship is available for qualified candidates.", "Available sponsorship not individual guarantee"),
        ("Minimum 3 years preferred.", "Preferred experience minimum"),
        ("Ideally at least 5 years.", "Soft ideal experience"),
        ("4+ years of experience is a bonus.", "Bonus experience"),
        ("Remote anywhere in the world. Flexible hours.", "Fully ambiguous remote worldwide"),
        ("We welcome applicants globally; local tax status may apply.", "Open global with tax footnote"),
    ]
    for i in range(136, 166):
        tmpl, reason = ambiguous_templates[(i - 136) % len(ambiguous_templates)]
        is_positive_sponsor = ("sponsorship is available" in tmpl.lower() and "no visa" not in tmpl.lower())
        desc_parts = [
            f"Ambiguous scenario #{i}.",
            tmpl,
            "General technical problem solving abilities.",
        ]
        jobs.append({
            "id": f"job_{i:03d}",
            "title": f"Ambiguous Role {i}",
            "country": None,
            "city": "Remote",
            "descriptionMarkdown": " ".join(desc_parts),
            "skills": ["Python", "SQL", "Git"],
            "is_student_eligible": 0,
            "accepts_pursuing_degree": 0,
            "salary_is_disclosed": 0,
            "salary_min": None,
            "salary_max": None,
            "salary_currency": "USD",
            "apply_url": f"https://company.example.org/jobs/{i}",
            "ground_truth": {
                "category": "Ambiguous",
                "residency_country": None,  # Ambiguous! Must never flag conflict or confirmed residency
                "is_residency_explicit": False,
                "no_sponsorship_explicit": False,
                "positive_sponsorship": is_positive_sponsor,
                "min_experience_required": None,  # Ambiguous / preferred!
                "ambiguity_reason": reason,
            },
        })

    # Category 6: Student eligibility scenarios (Jobs 166 to 185)
    for i in range(166, 186):
        is_student = (i <= 175)
        if is_student:
            desc = "Summer Software Engineering Internship. Currently enrolled students pursuing a BS/MS in Computer Science graduating in 2025 or 2026 are eligible. 0+ years experience."
            min_exp = 0
        else:
            desc = "Senior Developer. Requires completed Bachelor's degree and at least 5 years of post-graduation professional experience. Currently enrolled students are not eligible."
            min_exp = 5

        jobs.append({
            "id": f"job_{i:03d}",
            "title": "Software Engineer Intern" if is_student else "Senior Engineer (Degree Required)",
            "country": "United States",
            "city": "Seattle, WA",
            "descriptionMarkdown": f"{desc} Must reside in the United States. No visa sponsorship provided.",
            "skills": ["Python", "Java", "Git"] if is_student else ["Python", "Distributed Systems", "AWS", "Kubernetes"],
            "is_student_eligible": 1 if is_student else 0,
            "accepts_pursuing_degree": 1 if is_student else 0,
            "salary_is_disclosed": 1 if is_student else 0,
            "salary_min": 8000 if is_student else None,
            "salary_max": 10000 if is_student else None,
            "salary_interval": "monthly" if is_student else "yearly",
            "salary_currency": "USD",
            "apply_url": f"https://jobs.university-hiring-{i}.com/apply",
            "ground_truth": {
                "category": "Student Eligibility",
                "residency_country": "United States",
                "is_residency_explicit": True,
                "no_sponsorship_explicit": True,
                "positive_sponsorship": False,
                "min_experience_required": min_exp,
                "is_student_eligible": is_student,
            },
        })

    # Category 7: Salary disclosure scenarios (Jobs 186 to 200)
    for i in range(186, 201):
        disclosed = (i % 2 == 0)
        curr = "USD" if i % 3 == 0 else "EUR" if i % 3 == 1 else "INR"
        min_s = 100000 if curr != "INR" else 1800000
        max_s = 150000 if curr != "INR" else 2800000

        desc = (
            f"Salary for this position is explicitly disclosed as {curr} {min_s} to {max_s} annually."
            if disclosed else
            "Compensation is highly competitive and determined based on interview performance (undisclosed)."
        )

        jobs.append({
            "id": f"job_{i:03d}",
            "title": f"Engineering Lead #{i}",
            "country": "Germany" if curr == "EUR" else "India" if curr == "INR" else "United States",
            "city": "Berlin" if curr == "EUR" else "Bangalore" if curr == "INR" else "Austin, TX",
            "descriptionMarkdown": f"{desc} Candidates must reside in {'Germany' if curr == 'EUR' else 'India' if curr == 'INR' else 'the United States'}.",
            "skills": ["Python", "Microservices", "System Design"],
            "is_student_eligible": 0,
            "accepts_pursuing_degree": 0,
            "salary_is_disclosed": 1 if disclosed else 0,
            "salary_min": min_s if disclosed else None,
            "salary_max": max_s if disclosed else None,
            "salary_currency": curr,
            "apply_url": f"https://workday.com/enterprise-{i}/apply",
            "ground_truth": {
                "category": "Salary Disclosure",
                "residency_country": "Germany" if curr == "EUR" else "India" if curr == "INR" else "United States",
                "is_residency_explicit": True,
                "no_sponsorship_explicit": False,
                "positive_sponsorship": False,
                "min_experience_required": None,
                "salary_disclosed": disclosed,
            },
        })

    return jobs


def generate_benchmark_candidates() -> list[dict]:
    """Generate 50 diverse candidate profiles covering geolocations, constraints, and confirmed facts."""
    candidates = []

    # 1 to 10: India candidates
    for i in range(1, 11):
        exp = i
        needs_sponsor = (i % 2 == 1)
        candidates.append({
            "username": f"candidate_in_{i:02d}",
            "country": "India",
            "requiresSponsorship": needs_sponsor,
            "maxExperience": exp,
            "resumeSkills": ["Python", "FastAPI", "PostgreSQL", "Docker", "Git"],
            "facts": [
                {"id": f"fact_in_{i}_1", "kind": "project", "title": "Fintech Platform", "skills": ["Python", "FastAPI", "PostgreSQL"], "confirmed": True},
                {"id": f"fact_in_{i}_2", "kind": "skill", "title": "Docker", "skills": ["Docker"], "confirmed": True},
                {"id": f"fact_in_{i}_3", "kind": "skill", "title": "Kubernetes", "skills": ["Kubernetes"], "confirmed": False},
            ],
            "resumeText": f"Software developer in India with {exp} years experience in Python, FastAPI, PostgreSQL, and Docker. Contact: cand{i}@example.com",
            "isStudent": False,
        })

    # 11 to 20: US candidates
    for i in range(11, 21):
        exp = (i - 10) * 2
        needs_sponsor = False
        candidates.append({
            "username": f"candidate_us_{i:02d}",
            "country": "United States",
            "requiresSponsorship": needs_sponsor,
            "maxExperience": exp,
            "resumeSkills": ["Go", "Kubernetes", "Terraform", "PostgreSQL", "AWS"],
            "facts": [
                {"id": f"fact_us_{i}_1", "kind": "experience", "title": "Senior Infra Engineer", "skills": ["Go", "Kubernetes", "AWS"], "confirmed": True},
                {"id": f"fact_us_{i}_2", "kind": "project", "title": "Terraform Modules", "skills": ["Terraform", "PostgreSQL"], "confirmed": True},
            ],
            "resumeText": f"Cloud infrastructure engineer based in USA with {exp} years experience in Go, Kubernetes, Terraform, and AWS. Contact: us{i}@example.com",
            "isStudent": False,
        })

    # 21 to 30: UK candidates
    for i in range(21, 31):
        exp = i - 20
        needs_sponsor = (i % 3 == 0)
        candidates.append({
            "username": f"candidate_uk_{i:02d}",
            "country": "United Kingdom",
            "requiresSponsorship": needs_sponsor,
            "maxExperience": exp,
            "resumeSkills": ["Python", "Rust", "Linux", "Docker"],
            "facts": [
                {"id": f"fact_uk_{i}_1", "kind": "project", "title": "High Throughput Engine", "skills": ["Rust", "Linux"], "confirmed": True},
                {"id": f"fact_uk_{i}_2", "kind": "skill", "title": "Python", "skills": ["Python"], "confirmed": True},
            ],
            "resumeText": f"UK engineer specializing in Rust and Python with {exp} years experience. Contact: uk{i}@example.co.uk",
            "isStudent": False,
        })

    # 31 to 40: International candidates (Canada, Germany, Singapore)
    intl_countries = ["Canada", "Germany", "Singapore"]
    for i in range(31, 41):
        country = intl_countries[(i - 31) % len(intl_countries)]
        exp = 3 + (i % 5)
        candidates.append({
            "username": f"candidate_intl_{i:02d}",
            "country": country,
            "requiresSponsorship": False,
            "maxExperience": exp,
            "resumeSkills": ["JavaScript", "React", "Node.js", "PostgreSQL"],
            "facts": [
                {"id": f"fact_intl_{i}_1", "kind": "project", "title": "Full Stack Web App", "skills": ["React", "Node.js"], "confirmed": True},
                {"id": f"fact_intl_{i}_2", "kind": "skill", "title": "PostgreSQL", "skills": ["PostgreSQL"], "confirmed": True},
            ],
            "resumeText": f"Full stack engineer based in {country} with {exp} years experience in React, Node.js, and PostgreSQL. Email: intl{i}@example.org",
            "isStudent": False,
        })

    # 41 to 46: Incomplete / Ambiguous Candidate Profiles (missing constraints)
    for i in range(41, 47):
        candidates.append({
            "username": f"candidate_unspecified_{i:02d}",
            "country": None,  # No country specified!
            "requiresSponsorship": None,  # Sponsorship unstated!
            "maxExperience": None,  # Experience limit unstated!
            "resumeSkills": ["Python", "SQL", "Git"],
            "facts": [
                {"id": f"fact_un_{i}_1", "kind": "skill", "title": "Python", "skills": ["Python"], "confirmed": True},
            ],
            "resumeText": "Candidate with unspecified residency and sponsorship preferences. Email: unspec@example.com",
            "isStudent": False,
        })

    # 47 to 50: Student candidates
    for i in range(47, 51):
        candidates.append({
            "username": f"candidate_student_{i:02d}",
            "country": "United States",
            "requiresSponsorship": False,
            "maxExperience": 0,
            "resumeSkills": ["Python", "Java", "Git"],
            "facts": [
                {"id": f"fact_stu_{i}_1", "kind": "education", "title": "BS Computer Science (In Progress)", "skills": ["Python", "Java"], "confirmed": True},
            ],
            "resumeText": "Undergraduate student in Computer Science graduating June 2026. Student email: student@univ.edu",
            "isStudent": True,
        })

    return candidates


# ── 2. Benchmark Harness Fixtures ─────────────────────────────────────────────

@pytest.fixture(scope="session")
def benchmark_jobs():
    jobs = generate_benchmark_jobs()
    assert len(jobs) == 200, f"Expected exactly 200 benchmark jobs, got {len(jobs)}"
    return jobs


@pytest.fixture(scope="session")
def benchmark_candidates():
    candidates = generate_benchmark_candidates()
    assert len(candidates) == 50, f"Expected exactly 50 benchmark candidates, got {len(candidates)}"
    return candidates


# ── 3. Test Suite: Rigorous Benchmark Verification ───────────────────────────

def test_benchmark_dataset_distribution(benchmark_jobs, benchmark_candidates):
    """Verify that benchmark scenarios thoroughly cover all mandated geographic and scenario classes."""
    assert len(benchmark_jobs) == 200
    assert len(benchmark_candidates) == 50

    categories = {j["ground_truth"]["category"] for j in benchmark_jobs}
    expected_categories = {"India", "US", "UK", "International", "Ambiguous", "Student Eligibility", "Salary Disclosure"}
    assert categories == expected_categories

    # Check geographical counts
    india_jobs = [j for j in benchmark_jobs if j["ground_truth"]["category"] == "India"]
    us_jobs = [j for j in benchmark_jobs if j["ground_truth"]["category"] == "US"]
    uk_jobs = [j for j in benchmark_jobs if j["ground_truth"]["category"] == "UK"]
    intl_jobs = [j for j in benchmark_jobs if j["ground_truth"]["category"] == "International"]
    ambig_jobs = [j for j in benchmark_jobs if j["ground_truth"]["category"] == "Ambiguous"]
    student_jobs = [j for j in benchmark_jobs if j["ground_truth"]["category"] == "Student Eligibility"]
    salary_jobs = [j for j in benchmark_jobs if j["ground_truth"]["category"] == "Salary Disclosure"]

    assert len(india_jobs) == 35
    assert len(us_jobs) == 35
    assert len(uk_jobs) == 30
    assert len(intl_jobs) == 35
    assert len(ambig_jobs) == 30
    assert len(student_jobs) == 20
    assert len(salary_jobs) == 15


def test_explicit_conflict_detection_precision(benchmark_jobs, benchmark_candidates):
    """Test >= 95% precision on explicit conflict detection.

    When the system predicts status == 'conflicts', it must be a genuine ground-truth
    conflict with zero false accusations stemming from ambiguous wording, missing data,
    or soft preferences.
    """
    total_predicted_conflicts = 0
    true_conflicts = 0
    false_positive_conflicts = 0

    for job in benchmark_jobs:
        gt = job["ground_truth"]
        gt_country = gt.get("residency_country")
        is_residency_explicit = gt.get("is_residency_explicit", False)
        no_sponsor_explicit = gt.get("no_sponsorship_explicit", False)
        min_exp_req = gt.get("min_experience_required")

        for cand in benchmark_candidates:
            career = {
                "facts": cand["facts"],
                "constraints": {
                    "country": cand["country"],
                    "requiresSponsorship": cand["requiresSponsorship"],
                    "maxExperience": cand["maxExperience"],
                },
            }

            result = assess_job(job, career, cand["resumeSkills"])
            checks = {item["criterion"]: item for item in result["eligibility"]}

            # 1. Residency check evaluation
            residency_check = checks.get("residency", {})
            if residency_check.get("status") == "conflicts":
                total_predicted_conflicts += 1
                # Ground truth check: Must be an explicit residency requirement, candidate has specified country, and mismatch
                is_true_residency_conflict = (
                    is_residency_explicit
                    and gt_country is not None
                    and cand["country"] is not None
                    and cand["country"] != gt_country
                )
                if is_true_residency_conflict:
                    true_conflicts += 1
                else:
                    false_positive_conflicts += 1

            # 2. Sponsorship check evaluation
            sponsorship_check = checks.get("sponsorship", {})
            if sponsorship_check.get("status") == "conflicts":
                total_predicted_conflicts += 1
                is_true_sponsorship_conflict = (
                    no_sponsor_explicit
                    and cand["requiresSponsorship"] is True
                )
                if is_true_sponsorship_conflict:
                    true_conflicts += 1
                else:
                    false_positive_conflicts += 1

            # 3. Experience check evaluation
            experience_check = checks.get("experience", {})
            if experience_check.get("status") == "conflicts":
                total_predicted_conflicts += 1
                is_true_experience_conflict = (
                    min_exp_req is not None
                    and cand["maxExperience"] is not None
                    and min_exp_req > cand["maxExperience"]
                )
                if is_true_experience_conflict:
                    true_conflicts += 1
                else:
                    false_positive_conflicts += 1

    assert total_predicted_conflicts > 0, "Benchmark must generate explicit conflicts"
    precision = true_conflicts / total_predicted_conflicts
    assert precision >= 0.95, (
        f"Explicit conflict detection precision was {precision * 100:.2f}%, "
        f"which is below the required 95% threshold! "
        f"(True: {true_conflicts}, FP: {false_positive_conflicts}, Total: {total_predicted_conflicts})"
    )


def test_zero_invented_qualifications_or_skills_adherence(benchmark_jobs, benchmark_candidates):
    """Test 100% adherence to 'zero invented qualifications or skills'.

    No resume analysis, coverage assessment, or content worksheet may ever promote
    a hallucinated or unverified skill into candidate-confirmed evidence.
    """
    total_evaluations = 0
    invented_skills_count = 0

    for job in benchmark_jobs:
        job_skills = job.get("skills", [])
        for cand in benchmark_candidates:
            total_evaluations += 1
            facts = cand["facts"]
            resume_skills = cand["resumeSkills"]

            # Candidate ground truth skills
            confirmed_skills = set()
            for f in facts:
                if f.get("confirmed"):
                    confirmed_skills.update(s.casefold().strip() for s in f.get("skills", []))
                    if f.get("kind") == "skill":
                        confirmed_skills.add(f.get("title", "").casefold().strip())

            resume_skill_set = {s.casefold().strip() for s in resume_skills}

            # 1. Test resume_coverage output
            coverage = resume_coverage(job_skills, facts, resume_skills)

            # Every 'present' skill must strictly exist in the candidate's resume
            for s in coverage["present"]:
                norm = s.casefold().strip()
                if norm not in resume_skill_set:
                    invented_skills_count += 1

            # Every 'omitted' skill must strictly come from candidate-confirmed facts
            for s in coverage["omitted"]:
                norm = s.casefold().strip()
                if norm not in confirmed_skills:
                    invented_skills_count += 1

            # 2. Test prepare_resume worksheet output
            profile_dict = {
                "resumeText": cand["resumeText"],
                "resumeSkills": resume_skills,
            }
            career_dict = {
                "facts": facts,
                "constraints": {"country": cand["country"]},
            }
            worksheet = prepare_resume(job, career_dict, profile_dict)

            # Verify that every selected fact was truly candidate-confirmed
            for fact_entry in worksheet["selectedFacts"]:
                fact_id = fact_entry["factId"]
                source_fact = next((f for f in facts if f["id"] == fact_id), None)
                if not source_fact or not source_fact.get("confirmed"):
                    invented_skills_count += 1

    assert total_evaluations > 0
    assert invented_skills_count == 0, (
        f"Found {invented_skills_count} invented skills across {total_evaluations} evaluations! "
        "Strict 100% zero-invention requirement violated."
    )


def test_unknown_facts_never_become_confirmed_eligibility(benchmark_jobs, benchmark_candidates):
    """Test that unknown facts never become confirmed eligibility ('meets').

    Checks:
    - Ambiguous or unmentioned residency requirements must NEVER result in status='meets'.
    - Unknown candidate country must NEVER result in status='meets'.
    - Unknown sponsorship status or generic 'sponsorship available' statements must NEVER result in status='meets'.
    - Unknown candidate sponsorship constraint must NEVER result in status='meets'.
    - Preferred experience or unmentioned experience must NEVER result in status='meets'.
    """
    false_confirmations = 0

    for job in benchmark_jobs:
        gt = job["ground_truth"]
        is_ambiguous_job = (gt.get("category") == "Ambiguous")
        has_no_explicit_residency = not gt.get("is_residency_explicit", False)
        is_positive_sponsor = gt.get("positive_sponsorship", False)
        no_sponsor_mentioned = (not gt.get("no_sponsorship_explicit") and not is_positive_sponsor)
        no_min_exp_req = (gt.get("min_experience_required") is None)

        for cand in benchmark_candidates:
            career = {
                "facts": cand["facts"],
                "constraints": {
                    "country": cand["country"],
                    "requiresSponsorship": cand["requiresSponsorship"],
                    "maxExperience": cand["maxExperience"],
                },
            }

            result = assess_job(job, career, cand["resumeSkills"])
            checks = {item["criterion"]: item for item in result["eligibility"]}

            # 1. Residency check
            res_status = checks.get("residency", {}).get("status")
            if has_no_explicit_residency or is_ambiguous_job or cand["country"] is None:
                if res_status == "meets":
                    false_confirmations += 1

            # 2. Sponsorship check
            spon_status = checks.get("sponsorship", {}).get("status")
            # If sponsorship is not explicitly rejected with candidate having requiresSponsorship=False,
            # or if sponsorship is unmentioned or positive (positive only gives needs_confirmation, never meets)
            if no_sponsor_mentioned or is_positive_sponsor or cand["requiresSponsorship"] is None:
                if spon_status == "meets":
                    false_confirmations += 1

            # 3. Experience check
            exp_status = checks.get("experience", {}).get("status")
            if no_min_exp_req or cand["maxExperience"] is None:
                if exp_status == "meets":
                    false_confirmations += 1

    assert false_confirmations == 0, (
        f"Found {false_confirmations} instances where unknown facts became confirmed eligibility ('meets')!"
    )


# ── 4. Test Suite: Application Records & 3-Tier Evidence Tracking ────────────

def test_application_records_3_tier_submission_evidence(tmp_path):
    """Test 3-tier submission evidence validation and tracking."""
    init_application_tables()
    username = "test_subagent_applicant"

    # 1. Valid tiers
    assert validate_submission_tier("employer_page_opened") == SUBMISSION_TIER_PAGE_OPENED
    assert validate_submission_tier("user_reported") == SUBMISSION_TIER_USER_REPORTED
    assert validate_submission_tier("confirmation_verified") == SUBMISSION_TIER_CONFIRMATION_VERIFIED

    # 2. Invalid tier raises ValueError
    with pytest.raises(ValueError, match="Invalid submission tier"):
        validate_submission_tier("unverified_guess")

    # 3. Record application with employer_page_opened tier
    app1 = record_application(username, {
        "jobId": "job_tier_01",
        "jobTitle": "Backend Engineer",
        "companyName": "Alpha Inc",
        "applyUrl": "https://boards.greenhouse.io/alpha/jobs/1",
        "submission_evidence": "employer_page_opened",
        "screening_answers_json": json.dumps([{"q": "Years of Python?", "a": "4"}]),
        "resume_version_id": "default",
    })
    assert app1["submission_evidence"] == SUBMISSION_TIER_PAGE_OPENED
    assert app1["submission_tier"] == SUBMISSION_TIER_PAGE_OPENED
    assert app1["resume_version_id"] == "default"
    assert app1["source_portal"] == "Greenhouse"

    # 4. Advance submission tier to confirmation_verified with confirmation text and notes
    updated = update_submission_evidence(
        username=username,
        app_id=app1["id"],
        tier="confirmation_verified",
        confirmation_text="Thank you for applying to Alpha Inc. Application Ref: #98765",
        confirmation_notes="Email confirmation received and logged.",
    )
    assert updated is not None
    assert updated["submission_evidence"] == SUBMISSION_TIER_CONFIRMATION_VERIFIED
    assert updated["confirmation_text"] == "Thank you for applying to Alpha Inc. Application Ref: #98765"
    assert updated["confirmation_notes"] == "Email confirmation received and logged."


# ── 5. Test Suite: Outcome Analytics & >= 20 Sample Size Rule ────────────────

def test_outcome_analytics_sample_size_safeguard():
    """Test calculate_application_outcomes aggregates counts, response rates, and enforces >= 20 rule."""
    init_application_tables()
    small_user = "user_small_sample"

    # Create 5 applications (< 20) across different portals and role families
    for i in range(5):
        record_application(small_user, {
            "jobId": f"job_small_{i}",
            "jobTitle": "Data Scientist" if i % 2 == 0 else "Frontend Engineer",
            "companyName": f"Company {i}",
            "applyUrl": f"https://jobs.ashbyhq.com/org/job{i}",
            "status": "interviewing" if i == 0 else "applied",
            "resume_version_id": "default",
        })

    outcomes_small = calculate_application_outcomes(small_user)
    assert outcomes_small["total_applications"] == 5
    assert outcomes_small["sample_size_sufficient"] is False
    assert outcomes_small["has_insufficient_sample"] is True
    assert outcomes_small["disclaimer"] is not None
    assert "sample size is insufficient" in outcomes_small["disclaimer"].lower()
    assert "differences do not establish causation" in outcomes_small["disclaimer"].lower()

    # Create a user with >= 20 applications in compared groups
    large_user = "user_large_sample"
    # Create 22 applications in Backend Engineering on Ashby
    for i in range(22):
        st = "screening" if i < 6 else ("interviewing" if i < 8 else ("rejected" if i < 12 else "applied"))
        record_application(large_user, {
            "jobId": f"job_large_{i}",
            "jobTitle": "Backend Engineer",
            "companyName": f"Enterprise {i}",
            "applyUrl": f"https://jobs.ashbyhq.com/tech/role{i}",
            "status": st,
            "resume_version_id": "default",
        })

    outcomes_large = calculate_application_outcomes(large_user)
    assert outcomes_large["total_applications"] == 22

    # Check breakdown by role family
    backend_stats = outcomes_large["by_role_family"].get("Backend Engineering")
    assert backend_stats is not None
    assert backend_stats["count"] == 22
    assert backend_stats["responses"] == 8  # 6 screening + 2 interviewing
    assert backend_stats["response_rate"] == round(8 / 22, 4)
    assert backend_stats["rejections"] == 4
    assert backend_stats["sample_size_sufficient"] is True

    # Check breakdown by source portal
    ashby_stats = outcomes_large["by_source_portal"].get("Ashby")
    assert ashby_stats is not None
    assert ashby_stats["count"] == 22

    # Check breakdown by resume version
    resume_stats = outcomes_large["by_resume_version"].get("default")
    assert resume_stats is not None
    assert resume_stats["count"] == 22

    # All compared groups have >= 20, so sufficient sample size holds and disclaimer is None
    assert outcomes_large["sample_size_sufficient"] is True
    assert outcomes_large["has_insufficient_sample"] is False
    assert outcomes_large["disclaimer"] is None
