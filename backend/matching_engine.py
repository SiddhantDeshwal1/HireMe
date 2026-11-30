"""
HireMe Multi-Dimensional Candidate & Job Matching Engine
========================================================
Calculates calibrated match scores between candidate profiles and job postings
across 5 dimensions:
1. Skill similarity (weighted Jaccard + IDF).
2. Role title similarity (token overlap and role ontology).
3. Seniority level transition matrix.
4. Compensation continuous trapezoidal overlap.
5. Work setup compatibility.

Outputs a calibrated composite score (0-100%) and granular dimensional breakdown.
"""
from __future__ import annotations

import math
import re
from typing import Any

# ─────────────────────────────────────────────────────────────────────────────
# 1. Skill IDF (Inverse Document Frequency) Weights
# ─────────────────────────────────────────────────────────────────────────────

# Precomputed IDF weights reflecting skill scarcity and signal strength.
# Ubiquitous/Generic: 1.0 - 1.2
# Standard Languages/Tools: 1.5 - 1.8
# Specialized Tech/Frameworks: 2.2 - 2.8
# High-Specialization / Niche / Cutting-Edge: 3.2 - 4.0
DEFAULT_SKILL_IDF: dict[str, float] = {
    # Ubiquitous
    "Git": 1.1,
    "Linux": 1.2,
    "HTML5": 1.1,
    "CSS3": 1.1,
    "SQL": 1.2,
    "JavaScript": 1.2,
    "REST API": 1.3,
    "Unit Testing": 1.3,
    "CI/CD": 1.4,
    # Standard Core
    "Python": 1.5,
    "Java": 1.5,
    "TypeScript": 1.6,
    "React": 1.6,
    "Node.js": 1.6,
    "Docker": 1.6,
    "PostgreSQL": 1.6,
    "MySQL": 1.5,
    "AWS": 1.6,
    "C++": 1.7,
    "C#": 1.6,
    "PHP": 1.5,
    "Ruby": 1.6,
    # Specialized
    "FastAPI": 2.2,
    "Next.js": 2.1,
    "Kubernetes": 2.2,
    "GraphQL": 2.2,
    "Redis": 2.0,
    "Django": 2.0,
    "Spring Boot": 2.0,
    "Terraform": 2.2,
    "MongoDB": 1.9,
    "Go": 2.1,
    "Rust": 2.5,
    "Apache Kafka": 2.5,
    "Elasticsearch": 2.2,
    "Microservices": 2.0,
    "Distributed Systems": 2.4,
    "Vue.js": 2.0,
    "Angular": 2.0,
    "Tailwind CSS": 1.9,
    "PyTest": 1.8,
    "Jest": 1.8,
    "Cypress": 2.1,
    "Playwright": 2.3,
    # High-Specialization / Modern AI & Data
    "PyTorch": 3.0,
    "TensorFlow": 2.8,
    "LLMs": 3.2,
    "LangChain": 3.4,
    "LlamaIndex": 3.5,
    "RAG": 3.4,
    "Apache Spark": 2.8,
    "PySpark": 2.9,
    "ClickHouse": 3.2,
    "Snowflake": 2.8,
    "Databricks": 2.9,
    "OpenAI": 3.0,
    "Anthropic Claude": 3.5,
    "Hugging Face": 3.2,
    "Pinecone": 3.3,
    "ChromaDB": 3.3,
    "Solidity": 3.8,
    "WebAssembly": 3.6,
    "Zero Trust": 3.2,
    "ScyllaDB": 3.5,
    "Istio": 3.1,
    "ArgoCD": 3.0,
}

BASE_DEFAULT_IDF: float = 2.0


def calculate_skill_similarity(
    candidate_skills: list[str],
    job_skills: list[str],
    idf_weights: dict[str, float] | None = None,
) -> tuple[float, list[str], list[str]]:
    """
    Calculate weighted Jaccard + IDF skill similarity.
    Balances employer requirement coverage (recall) with Jaccard overlap.
    Returns: (score [0.0 - 1.0], matched_skills, missing_skills)
    """
    if not candidate_skills and not job_skills:
        return 0.70, [], []
    if not job_skills:
        # Job lists no explicit requirements, neutral baseline
        return 0.75, [], []
    if not candidate_skills:
        return 0.0, [], job_skills

    idf_map = idf_weights or DEFAULT_SKILL_IDF

    # Normalize canonical names
    c_map = {s.lower().strip(): s for s in candidate_skills if s and s.strip()}
    j_map = {s.lower().strip(): s for s in job_skills if s and s.strip()}

    c_keys = set(c_map.keys())
    j_keys = set(j_keys_val for j_keys_val in j_map.keys())

    intersection = c_keys & j_keys
    union = c_keys | j_keys
    missing = j_keys - c_keys

    matched_skills = [j_map[k] for k in intersection]
    missing_skills = [j_map[k] for k in missing]

    # Calculate weighted sums
    w_intersection = sum(idf_map.get(j_map.get(k, c_map.get(k, "")), BASE_DEFAULT_IDF) for k in intersection)
    w_job = sum(idf_map.get(j_map[k], BASE_DEFAULT_IDF) for k in j_keys)
    w_union = sum(idf_map.get(j_map.get(k, c_map.get(k, "")), BASE_DEFAULT_IDF) for k in union)

    # Job requirement recall (coverage)
    coverage = (w_intersection / w_job) if w_job > 0 else 0.0

    # Weighted Jaccard
    jaccard = (w_intersection / w_union) if w_union > 0 else 0.0

    # 75% coverage + 25% Jaccard
    skill_score = (0.75 * coverage) + (0.25 * jaccard)
    return min(1.0, max(0.0, skill_score)), matched_skills, missing_skills


# ─────────────────────────────────────────────────────────────────────────────
# 2. Role Title Similarity (Token Overlap & Semantic Mapping)
# ─────────────────────────────────────────────────────────────────────────────

STOP_WORDS = {
    "a", "an", "the", "and", "or", "in", "for", "of", "to", "at", "with",
    "on", "by", "from", "up", "about", "into", "through", "after", "is", "are",
}

TITLE_SYNONYMS = {
    "developer": "engineer",
    "programmer": "engineer",
    "coder": "engineer",
    "swe": "engineer",
    "dev": "engineer",
    "front-end": "frontend",
    "front": "frontend",
    "back-end": "backend",
    "back": "backend",
    "full-stack": "fullstack",
    "full": "fullstack",
    "stack": "fullstack",
    "sre": "devops",
    "infrastructure": "devops",
    "platform": "devops",
    "cloud": "devops",
    "ai": "ml",
    "machine": "ml",
    "learning": "ml",
    "qa": "quality",
    "sdet": "quality",
    "test": "quality",
    "testing": "quality",
}

# Remove seniority tokens from title comparison since seniority has its own matrix
SENIORITY_TOKENS = {
    "junior", "jr", "entry", "associate", "mid", "senior", "sr",
    "staff", "principal", "lead", "head", "director", "vp", "chief", "intern", "internship"
}


def _tokenize_title(title: str) -> set[str]:
    """Normalize and tokenize title string into semantic stems."""
    if not title:
        return set()
    cleaned = re.sub(r"[^a-zA-Z0-9\s-]", " ", title.lower())
    raw_tokens = cleaned.split()
    normalized = set()
    for tok in raw_tokens:
        tok = tok.strip()
        if not tok or tok in STOP_WORDS or tok in SENIORITY_TOKENS:
            continue
        synonym = TITLE_SYNONYMS.get(tok, tok)
        normalized.add(synonym)
    return normalized


def calculate_title_similarity(candidate_titles: str | list[str], job_title: str) -> float:
    """
    Compute title similarity between candidate's desired role(s) and job title
    using token Jaccard overlap and semantic domain matching.
    """
    if not job_title:
        return 0.70  # Neutral
    if not candidate_titles:
        return 0.70

    job_tokens = _tokenize_title(job_title)
    if not job_tokens:
        return 0.70

    if isinstance(candidate_titles, str):
        candidates = [candidate_titles]
    else:
        candidates = candidate_titles

    best_score = 0.0
    for cand in candidates:
        cand_tokens = _tokenize_title(cand)
        if not cand_tokens:
            continue

        intersection = cand_tokens & job_tokens
        union = cand_tokens | job_tokens
        jaccard = len(intersection) / len(union) if union else 0.0

        # Substring / exact prefix bonus (e.g. "Full Stack Developer" in "Senior Full Stack Engineer")
        bonus = 0.0
        c_clean = cand.lower()
        j_clean = job_title.lower()
        if c_clean in j_clean or j_clean in c_clean:
            bonus = 0.35
        elif any(k in job_tokens for k in cand_tokens if k not in ("engineer", "specialist")):
            bonus = 0.20

        cand_score = min(1.0, jaccard + bonus)
        if cand_score > best_score:
            best_score = cand_score

    return max(0.20, best_score) if best_score > 0 else 0.40


# ─────────────────────────────────────────────────────────────────────────────
# 3. Seniority Level Transition Matrix
# ─────────────────────────────────────────────────────────────────────────────

SENIORITY_RANKS = {
    "intern": 0,
    "entry": 1,
    "mid": 2,
    "senior": 3,
    "lead": 4,
    "principal": 5,
    "director": 6,
}

SENIORITY_TRANSITION_MATRIX: dict[str, dict[str, float]] = {
    "intern": {
        "intern": 1.0, "entry": 0.85, "mid": 0.30, "senior": 0.10, "lead": 0.05, "principal": 0.0, "director": 0.0
    },
    "entry": {
        "intern": 0.70, "entry": 1.0, "mid": 0.85, "senior": 0.35, "lead": 0.10, "principal": 0.05, "director": 0.0
    },
    "mid": {
        "intern": 0.35, "entry": 0.80, "mid": 1.0, "senior": 0.85, "lead": 0.45, "principal": 0.20, "director": 0.05
    },
    "senior": {
        "intern": 0.15, "entry": 0.50, "mid": 0.85, "senior": 1.0, "lead": 0.88, "principal": 0.65, "director": 0.30
    },
    "lead": {
        "intern": 0.10, "entry": 0.30, "mid": 0.65, "senior": 0.90, "lead": 1.0, "principal": 0.85, "director": 0.60
    },
    "principal": {
        "intern": 0.05, "entry": 0.15, "mid": 0.45, "senior": 0.80, "lead": 0.90, "principal": 1.0, "director": 0.75
    },
    "director": {
        "intern": 0.0, "entry": 0.10, "mid": 0.30, "senior": 0.60, "lead": 0.85, "principal": 0.80, "director": 1.0
    },
}


def _normalize_seniority(val: str | None) -> str:
    """Map arbitrary seniority strings into canonical standard levels."""
    if not val:
        return "mid"
    v = val.lower().strip()
    if any(k in v for k in ("intern", "trainee", "student")):
        return "intern"
    if any(k in v for k in ("entry", "junior", "jr", "associate", "graduate", "fresh")):
        return "entry"
    if any(k in v for k in ("principal", "staff", "architect", "distinguished")):
        return "principal"
    if any(k in v for k in ("director", "vp", "head of", "executive", "chief")):
        return "director"
    if any(k in v for k in ("lead", "manager", "tech lead", "team lead")):
        return "lead"
    if any(k in v for k in ("senior", "sr", "experienced")):
        return "senior"
    return "mid"


def calculate_seniority_compatibility(candidate_seniority: str | None, job_seniority: str | None) -> float:
    """Look up seniority compatibility using the empirical transition matrix."""
    cand = _normalize_seniority(candidate_seniority)
    job = _normalize_seniority(job_seniority)

    if cand in SENIORITY_TRANSITION_MATRIX and job in SENIORITY_TRANSITION_MATRIX[cand]:
        return SENIORITY_TRANSITION_MATRIX[cand][job]
    return 0.70


# ─────────────────────────────────────────────────────────────────────────────
# 4. Compensation Continuous Trapezoidal Overlap
# ─────────────────────────────────────────────────────────────────────────────

def calculate_compensation_overlap(
    candidate_min: float | None,
    candidate_max: float | None,
    job_min: float | None,
    job_max: float | None,
) -> float:
    """
    Calculate continuous trapezoidal compensation overlap.
    If job has no salary specified or candidate has no expectation: returns 0.75 neutral score.
    Higher paying job gets 0.95 bonus; lower paying job suffers continuous trapezoidal decay.
    """
    # Treat None, 0, or negative as unspecified
    c_has = candidate_min is not None and candidate_min > 0
    j_has = (job_min is not None and job_min > 0) or (job_max is not None and job_max > 0)

    if not j_has or not c_has:
        return 0.75  # Unpenalized neutral baseline

    c_lo = float(candidate_min)  # type: ignore[arg-type]
    c_hi = float(candidate_max) if (candidate_max and candidate_max >= c_lo) else (c_lo * 1.2)

    j_lo = float(job_min) if (job_min and job_min > 0) else float(job_max or c_lo)
    j_hi = float(job_max) if (job_max and job_max >= j_lo) else (j_lo * 1.25)

    # 1. Direct Overlap: [max(c_lo, j_lo), min(c_hi, j_hi)]
    ov_start = max(c_lo, j_lo)
    ov_end = min(c_hi, j_hi)

    if ov_end >= ov_start:
        overlap_width = ov_end - ov_start
        c_width = max(1.0, c_hi - c_lo)
        j_width = max(1.0, j_hi - j_lo)
        ratio = overlap_width / min(c_width, j_width)
        return min(1.0, 0.70 + (0.30 * min(1.0, ratio)))

    # 2. Job pays strictly more than candidate maximum: great outcome!
    if j_lo > c_hi:
        return 0.95

    # 3. Job pays less than candidate minimum: continuous trapezoidal falloff
    if j_hi < c_lo:
        deficit = (c_lo - j_hi) / c_lo
        if deficit <= 0.05:
            # Within 5% under expectation
            return 0.80 - (2.0 * deficit)
        elif deficit <= 0.15:
            # 5% to 15% under
            return 0.70 - (3.0 * (deficit - 0.05))
        elif deficit <= 0.30:
            # 15% to 30% under
            return 0.40 - (2.0 * (deficit - 0.15))
        else:
            # More than 30% under
            return max(0.0, 0.10 - (0.5 * (deficit - 0.30)))

    return 0.75


# ─────────────────────────────────────────────────────────────────────────────
# 5. Work Setup Compatibility
# ─────────────────────────────────────────────────────────────────────────────

SETUP_AFFINITY: dict[str, dict[str, float]] = {
    "remote": {"remote": 1.0, "hybrid": 0.40, "on-site": 0.10, "unknown": 0.70},
    "hybrid": {"hybrid": 1.0, "remote": 0.85, "on-site": 0.55, "unknown": 0.70},
    "on-site": {"on-site": 1.0, "hybrid": 0.75, "remote": 0.50, "unknown": 0.70},
}


def _normalize_setup(val: str | None) -> str:
    """Normalize work setup into remote, hybrid, or on-site."""
    if not val:
        return "unknown"
    v = val.lower().strip()
    if "remote" in v:
        return "remote"
    if "hybrid" in v:
        return "hybrid"
    if any(k in v for k in ("on-site", "onsite", "in-person", "office")):
        return "on-site"
    return "unknown"


def calculate_work_setup_compatibility(
    candidate_setup: str | list[str] | None,
    job_setup: str | None,
) -> float:
    """
    Calculate work setup compatibility.
    Supports candidate preferences as a single string or list of acceptable setups.
    """
    norm_job = _normalize_setup(job_setup)
    if not candidate_setup:
        return 0.75
    if norm_job == "unknown":
        return 0.75

    if isinstance(candidate_setup, str):
        preferences = [candidate_setup]
    else:
        preferences = candidate_setup

    best_score = 0.0
    for pref in preferences:
        cand_norm = _normalize_setup(pref)
        if cand_norm in SETUP_AFFINITY:
            score = SETUP_AFFINITY[cand_norm].get(norm_job, 0.70)
        else:
            score = 0.70
        if score > best_score:
            best_score = score

    return best_score if best_score > 0 else 0.75


# ─────────────────────────────────────────────────────────────────────────────
# 6. Composite Score Engine (Calibrated 0-100%)
# ─────────────────────────────────────────────────────────────────────────────

WEIGHTS = {
    "skill": 0.45,
    "title": 0.25,
    "seniority": 0.12,
    "work_setup": 0.10,
    "compensation": 0.08,
}


def calculate_composite_match_score(
    candidate_skills: list[str],
    job_skills: list[str],
    candidate_title: str | list[str] | None = None,
    job_title: str = "",
    candidate_seniority: str | None = None,
    job_seniority: str | None = None,
    candidate_salary_min: float | None = None,
    candidate_salary_max: float | None = None,
    job_salary_min: float | None = None,
    job_salary_max: float | None = None,
    candidate_work_setup: str | list[str] | None = None,
    job_work_setup: str | None = None,
) -> dict[str, Any]:
    """
    Calculate calibrated composite match score across all 5 dimensions.
    Returns:
    - compositeScore (0-100 integer)
    - matchLevel ("Strong Match", "Good Match", "Moderate Match", "Standard")
    - matchedSkills (list of matching skills)
    - missingSkills (list of unfulfilled job skills)
    - breakdown (dict of individual normalized 0.0 - 1.0 scores)
    """
    # 1. Skill Similarity
    skill_score, matched_skills, missing_skills = calculate_skill_similarity(
        candidate_skills, job_skills
    )

    # 2. Title Similarity
    title_score = calculate_title_similarity(
        candidate_title or [], job_title
    )

    # 3. Seniority Compatibility
    seniority_score = calculate_seniority_compatibility(
        candidate_seniority, job_seniority
    )

    # 4. Compensation Overlap
    comp_score = calculate_compensation_overlap(
        candidate_salary_min, candidate_salary_max,
        job_salary_min, job_salary_max,
    )

    # 5. Work Setup Compatibility
    setup_score = calculate_work_setup_compatibility(
        candidate_work_setup, job_work_setup
    )

    # Weighted Composite Sum
    raw_composite = (
        (skill_score * WEIGHTS["skill"]) +
        (title_score * WEIGHTS["title"]) +
        (seniority_score * WEIGHTS["seniority"]) +
        (setup_score * WEIGHTS["work_setup"]) +
        (comp_score * WEIGHTS["compensation"])
    )

    score_100 = int(round(raw_composite * 100))
    score_100 = min(100, max(0, score_100))

    if score_100 >= 75:
        match_level = "Strong Match"
    elif score_100 >= 55:
        match_level = "Good Match"
    elif score_100 >= 35:
        match_level = "Moderate Match"
    else:
        match_level = "Standard"

    reasons: list[str] = []
    if matched_skills:
        reasons.append(
            f"Matched {len(matched_skills)} skill{'s' if len(matched_skills) > 1 else ''}: "
            f"{', '.join(matched_skills[:3])}{f' (+{len(matched_skills) - 3} more)' if len(matched_skills) > 3 else ''}"
        )
    if title_score >= 0.75:
        reasons.append(f"Strong role title alignment for '{job_title}'")
    elif title_score >= 0.55:
        reasons.append(f"Related role domain for '{job_title}'")

    if seniority_score >= 0.85:
        reasons.append(f"Fits {job_seniority or 'expected'} seniority level")
    elif seniority_score >= 0.70:
        reasons.append(f"High-potential stretch opportunity ({job_seniority or 'target'} level)")

    if setup_score >= 0.85 and job_work_setup and job_work_setup != "unknown":
        reasons.append(f"Matches preferred work setup ({job_work_setup})")

    if comp_score >= 0.85:
        reasons.append("Compensation aligns with target expectations")

    return {
        "score": score_100,
        "compositeScore": score_100,
        "matchLevel": match_level,
        "matchedSkills": matched_skills,
        "missingSkills": missing_skills,
        "matchReasons": reasons,
        "breakdown": {
            "skill": round(skill_score, 4),
            "title": round(title_score, 4),
            "seniority": round(seniority_score, 4),
            "workSetup": round(setup_score, 4),
            "compensation": round(comp_score, 4),
        },
    }


def calculate_match_score(
    candidate: dict[str, Any] | Any,
    job: dict[str, Any] | Any,
) -> dict[str, Any]:
    """
    Universal helper to compute match score between a candidate and a job.
    Accepts dicts, dataclasses (like NormalizedJob), or Pydantic models.
    """
    def _get(obj: Any, *keys: str, default: Any = None) -> Any:
        for k in keys:
            if isinstance(obj, dict) and k in obj:
                return obj[k]
            if hasattr(obj, k):
                return getattr(obj, k)
        return default

    # Extract Candidate Fields
    c_skills = _get(candidate, "skills", "resumeSkills", "allSkills", "primaryTechStack", default=[])
    c_titles = _get(candidate, "title", "targetRole", "targetRoles", "suggestedRoles", default=[])
    c_seniority = _get(candidate, "seniority", "experience_level", "inferredSeniority", "seniorityLevel", default="mid")
    c_sal_min = _get(candidate, "salaryMin", "salary_min", "minSalary", default=None)
    c_sal_max = _get(candidate, "salaryMax", "salary_max", "maxSalary", default=None)
    c_setup = _get(candidate, "workSetup", "work_setup", "workPreferences", default=None)

    # Extract Job Fields
    j_skills = _get(job, "skills", "skills_json", default=[])
    if isinstance(j_skills, str):
        import json
        try:
            j_skills = json.loads(j_skills)
        except Exception:
            j_skills = []

    j_title = _get(job, "title", default="")
    j_seniority = _get(job, "experience_level", "experienceLevel", default="mid")

    # Salary can be nested in job.salary or flat
    j_sal = _get(job, "salary", default=None)
    j_sal_min = _get(j_sal, "min", default=None) if j_sal else _get(job, "salary_min", "salaryMin", default=None)
    j_sal_max = _get(j_sal, "max", default=None) if j_sal else _get(job, "salary_max", "salaryMax", default=None)

    j_setup = _get(job, "work_setup", "workSetup", default="unknown")

    return calculate_composite_match_score(
        candidate_skills=c_skills,
        job_skills=j_skills,
        candidate_title=c_titles,
        job_title=j_title,
        candidate_seniority=c_seniority,
        job_seniority=j_seniority,
        candidate_salary_min=c_sal_min,
        candidate_salary_max=c_sal_max,
        job_salary_min=j_sal_min,
        job_salary_max=j_sal_max,
        candidate_work_setup=c_setup,
        job_work_setup=j_setup,
    )
