"""
HireMe Resume Analysis & Skill Extraction Engine
================================================
Extracts programming languages, frameworks, infrastructure tools, databases,
experience years, and target roles from PDF and text resumes using pypdf and
specialized technical taxonomy pattern matchers.
"""
from __future__ import annotations

import io
import logging
import re
from typing import Any

from skill_extractor import extract_categorized_skills, extract_skills_from_text

try:
    import pypdf
except ImportError:
    pypdf = None

log = logging.getLogger(__name__)

# ── Skill Taxonomies ──────────────────────────────────────────────────────────

LANGUAGES = [
    ("Python", r"\bpython(?:\d)?\b"),
    ("TypeScript", r"\btypescript\b"),
    ("JavaScript", r"\bjavascript\b|\bjs\b"),
    ("Go", r"\b(?:golang|go)\b"),
    ("Rust", r"\brust\b"),
    ("Java", r"\bjava\b(?!script)"),
    ("C++", r"(?:^|[^a-zA-Z0-9#+])c\+\+(?:[^a-zA-Z0-9#+]|$)"),
    ("C#", r"(?:^|[^a-zA-Z0-9#+])c#(?:[^a-zA-Z0-9#+]|$)"),
    ("Ruby", r"\bruby\b"),
    ("PHP", r"\bphp\b"),
    ("Swift", r"\bswift\b"),
    ("Kotlin", r"\bkotlin\b"),
    ("SQL", r"\bsql\b"),
    ("Scala", r"\bscala\b"),
    ("Shell/Bash", r"\b(?:bash|shell scripting|sh)\b"),
]

FRAMEWORKS = [
    ("React", r"\breact(?:\.js)?\b"),
    ("Next.js", r"\bnext(?:\.js)?\b"),
    ("Node.js", r"\bnode(?:\.js)?\b"),
    ("FastAPI", r"\bfastapi\b"),
    ("Django", r"\bdjango\b"),
    ("Flask", r"\bflask\b"),
    ("Express", r"\bexpress(?:\.js)?\b"),
    ("Spring Boot", r"\bspring(?:\s+boot)?\b"),
    ("Vue.js", r"\bvue(?:\.js)?\b"),
    ("Angular", r"\bangular\b"),
    ("PyTorch", r"\bpytorch\b"),
    ("TensorFlow", r"\btensorflow\b"),
    ("GraphQL", r"\bgraphql\b"),
    ("REST API", r"\brest(?:ful)?(?:\s+apis?)?\b"),
]

INFRA_AND_TOOLS = [
    ("AWS", r"\b(?:aws|amazon web services)\b"),
    ("GCP", r"\b(?:gcp|google cloud(?: platform)?)\b"),
    ("Azure", r"\b(?:azure|microsoft azure)\b"),
    ("Docker", r"\bdocker\b"),
    ("Kubernetes", r"\b(?:kubernetes|k8s)\b"),
    ("Terraform", r"\bterraform\b"),
    ("CI/CD", r"\b(?:ci\/cd|continuous integration|github actions|gitlab ci)\b"),
    ("Linux", r"\blinux\b"),
    ("Git", r"\bgit\b"),
]

DATABASES_AND_SYSTEMS = [
    ("PostgreSQL", r"\b(?:postgres|postgresql)\b"),
    ("MySQL", r"\bmysql\b"),
    ("MongoDB", r"\bmongodb\b"),
    ("Redis", r"\bredis\b"),
    ("Kafka", r"\b(?:apache\s+)?kafka\b"),
    ("Elasticsearch", r"\belasticsearch\b"),
    ("Distributed Systems", r"\bdistributed systems\b"),
    ("Microservices", r"\bmicroservices\b"),
    ("System Design", r"\bsystem design\b"),
]


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract raw text across up to 20 pages of a PDF document."""
    if not pypdf or not pdf_bytes:
        return ""
    try:
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        texts = []
        for i, page in enumerate(reader.pages[:20]):
            page_text = page.extract_text()
            if page_text:
                texts.append(page_text)
        return "\n".join(texts)
    except Exception as exc:
        log.warning("pypdf extraction failed: %s", exc)
        return ""


def analyze_resume_text(text: str) -> dict[str, Any]:
    """
    Deeply inspect resume text and extract languages, frameworks, cloud tools,
    years of experience, inferred seniority, and recommended roles.
    """
    text_lower = text.lower()

    # Unified Technical Taxonomy Extraction
    categorized = extract_categorized_skills(text)
    all_skills = extract_skills_from_text(text)

    # 1. Match languages
    found_languages: list[str] = categorized.get("languages", [])

    # 2. Match frameworks
    framework_candidates = set(categorized.get("frontend", []))
    backend_frameworks = [
        s for s in categorized.get("backend", [])
        if s in ("FastAPI", "Django", "Flask", "Express.js", "NestJS", "Spring Boot",
                 "ASP.NET Core", "Ruby on Rails", "Phoenix", "Gin", "Fiber",
                 "PyTorch", "TensorFlow", "GraphQL", "REST API", "Spring Framework",
                 "Quarkus", "Micronaut")
    ]
    found_frameworks: list[str] = list(dict.fromkeys(list(framework_candidates) + backend_frameworks))

    # 3. Match infra & cloud
    found_infra: list[str] = categorized.get("cloud", [])

    # 4. Match databases & architecture & security
    backend_others = [s for s in categorized.get("backend", []) if s not in found_frameworks]
    found_systems: list[str] = list(dict.fromkeys(
        categorized.get("databases", []) + backend_others + categorized.get("testing_security", [])
    ))

    # Only explicit experience statements establish a duration. A bare date range
    # may describe education, and a resume without dates does not establish zero.
    years: int | None = None
    exp_matches = re.findall(
        r"(?<![\w.])(\d{1,2})\+?\s*(?:years?|yrs?)\s+"
        r"(?:of\s+)?(?:(?:professional|industry|relevant|total|work)\s+)?(?:experience|exp)\b",
        text_lower,
    )
    exp_matches += re.findall(
        r"\b(?:professional\s+|work\s+)?experience\s*:\s*(\d{1,2})\+?\s*(?:years?|yrs?)\b",
        text_lower,
    )
    if exp_matches:
        years = max(int(value) for value in exp_matches)

    # Seniority is a suggestion only when supported by a duration or a title.
    inferred_seniority = ""
    if (years is not None and years >= 8) or re.search(r"\b(?:staff|principal|lead|director)\b", text_lower):
        inferred_seniority = "lead"
    elif (years is not None and years >= 5) or re.search(r"\b(?:senior|sr\.)\b", text_lower):
        inferred_seniority = "senior"
    elif years is not None and years >= 2:
        inferred_seniority = "mid"
    elif years is not None or re.search(r"\b(?:junior|entry[- ]level)\b", text_lower):
        inferred_seniority = "entry"

    # 7. Infer Suggested Roles
    suggested_roles: list[str] = []
    has_frontend = any(s in all_skills for s in ["React", "Next.js", "Vue.js", "Angular", "JavaScript", "TypeScript", "Tailwind CSS"])
    has_backend = any(s in all_skills for s in ["Python", "Go", "Java", "Node.js", "FastAPI", "Django", "PostgreSQL", "Apache Kafka", "Kafka"])
    has_devops = any(s in all_skills for s in ["Kubernetes", "Docker", "Terraform", "AWS", "CI/CD", "Google Cloud", "Microsoft Azure"])
    has_ml = any(s in all_skills for s in ["PyTorch", "TensorFlow", "Scikit-Learn", "LLMs", "RAG"])

    if has_frontend and has_backend:
        suggested_roles.append("Full Stack Developer")
    if has_backend:
        suggested_roles.append("Backend Engineer")
    if has_frontend:
        suggested_roles.append("Frontend Engineer")
    if has_devops:
        suggested_roles.append("DevOps / Cloud Engineer")
    if has_ml:
        suggested_roles.append("Machine Learning Engineer")

    return {
        "allSkills": all_skills,
        "languages": found_languages,
        "frameworks": found_frameworks,
        "tools": found_infra + found_systems,
        "experienceYears": years,
        "inferredSeniority": inferred_seniority,
        "suggestedRoles": suggested_roles,
    }
