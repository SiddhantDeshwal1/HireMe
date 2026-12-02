"""
Filter application and sorting logic for HireMe.
Applies search filters and multi-criteria constraints to NormalizedJob objects and dictionaries.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from app.models.job import NormalizedJob
from app.scrapers.base import SearchFilters

# ── Currency Exchange Rates to USD Base ──────────────────────────────────────
CURRENCY_TO_USD: dict[str, float] = {
    "USD": 1.0,
    "EUR": 1.08,     # 1 EUR = 1.08 USD
    "GBP": 1.28,     # 1 GBP = 1.28 USD
    "INR": 1.0 / 85.0,  # 1 USD = 85 INR -> 1 INR = ~0.01176 USD
    "CAD": 0.74,     # 1 CAD = 0.74 USD
    "AUD": 0.65,     # 1 AUD = 0.65 USD
    "SGD": 0.75,     # 1 SGD = 0.75 USD
}

EXP_LEVEL_MAP: dict[str, tuple[float, float]] = {
    "intern": (0.0, 0.5),
    "entry": (0.0, 2.0),
    "mid": (2.0, 5.0),
    "senior": (5.0, 8.0),
    "lead": (8.0, 12.0),
    "executive": (12.0, 25.0),
    "director": (10.0, 25.0),
}


def to_usd(amount: float | None, currency: str = "USD") -> float | None:
    """Convert an amount from a given currency to USD."""
    if amount is None:
        return None
    code = (currency or "USD").upper().strip()
    rate = CURRENCY_TO_USD.get(code, 1.0)
    return amount * rate


def from_usd(amount: float | None, target_currency: str = "USD") -> float | None:
    """Convert an amount from USD to the target currency."""
    if amount is None:
        return None
    code = (target_currency or "USD").upper().strip()
    rate = CURRENCY_TO_USD.get(code, 1.0)
    return (amount / rate) if rate > 0 else amount


def _get_field(job: Any, *names: str, default: Any = None) -> Any:
    """Safely extract a field value across NormalizedJob objects and dicts."""
    for name in names:
        if isinstance(job, dict):
            if name in job and job[name] is not None:
                return job[name]
        else:
            if hasattr(job, name):
                val = getattr(job, name)
                if val is not None:
                    return val
    return default


def _hours_ago(dt_str: str) -> float:
    """Hours elapsed since an ISO datetime string."""
    try:
        dt = datetime.fromisoformat(dt_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 3600)
    except (ValueError, TypeError):
        return float("inf")


def get_annualized_salary_usd(job: Any) -> tuple[float | None, float | None, bool]:
    """
    Compute annualized min and max salary converted to USD base.
    Returns (salary_min_usd, salary_max_usd, is_disclosed).
    """
    salary = _get_field(job, "salary")
    min_val = None
    max_val = None
    curr = "USD"
    interval = "yearly"
    is_disclosed = False

    if salary is not None:
        if isinstance(salary, dict):
            min_val = salary.get("min")
            max_val = salary.get("max")
            curr = salary.get("currency") or "USD"
            interval = salary.get("interval") or "yearly"
            is_disclosed = bool(salary.get("isDisclosed") or salary.get("is_disclosed") or min_val is not None or max_val is not None)
        else:
            min_val = getattr(salary, "min", None)
            max_val = getattr(salary, "max", None)
            curr = getattr(salary, "currency", "USD") or "USD"
            interval = getattr(salary, "interval", "yearly") or "yearly"
            is_disclosed = getattr(salary, "is_disclosed", min_val is not None or max_val is not None)
    else:
        min_val = _get_field(job, "salary_min")
        max_val = _get_field(job, "salary_max")
        curr = _get_field(job, "salary_currency", default="USD")
        interval = _get_field(job, "salary_interval", default="yearly")
        is_disclosed = bool(_get_field(job, "salary_is_disclosed", default=False) or min_val is not None or max_val is not None)

    # Check for direct USD fields if available
    direct_min_usd = _get_field(job, "salary_min_usd")
    direct_max_usd = _get_field(job, "salary_max_usd")
    if direct_min_usd is not None or direct_max_usd is not None:
        return direct_min_usd, direct_max_usd, True

    if min_val is None and max_val is None:
        return None, None, is_disclosed

    multiplier = 2000.0 if interval == "hourly" else (12.0 if interval == "monthly" else 1.0)
    min_ann = (min_val * multiplier) if min_val is not None else None
    max_ann = (max_val * multiplier) if max_val is not None else None

    min_usd = to_usd(min_ann, curr)
    max_usd = to_usd(max_ann, curr)
    return min_usd, max_usd, True


def get_job_experience_range(job: Any, allow_fallback: bool = False) -> tuple[float | None, float | None, bool]:
    """
    Extract required experience range (min_exp, max_exp, is_mentioned).
    Checked on min_exp, minExp, min_experience, minExperience and max equivalents.
    If not explicitly set and allow_fallback is True, falls back to experience_level mapping.
    """
    min_e = _get_field(job, "min_exp", "minExp", "min_experience", "minExperience")
    max_e = _get_field(job, "max_exp", "maxExp", "max_experience", "maxExperience")

    if min_e is not None or max_e is not None:
        return (
            float(min_e) if min_e is not None else None,
            float(max_e) if max_e is not None else None,
            True,
        )

    if allow_fallback:
        exp_lvl = str(_get_field(job, "experience_level", "experienceLevel", default="") or "").lower().strip()
        if exp_lvl in EXP_LEVEL_MAP:
            lvl_min, lvl_max = EXP_LEVEL_MAP[exp_lvl]
            return lvl_min, lvl_max, False

    return None, None, False


def apply_filters(
    jobs: list[NormalizedJob] | list[dict[str, Any]],
    filters: SearchFilters | None = None,
    *,
    min_exp: float | None = None,
    max_exp: float | None = None,
    include_unmentioned_exp: bool = True,
    min_salary: float | None = None,
    max_salary: float | None = None,
    currency: str = "USD",
    include_unmentioned_salary: bool = True,
    include_no_salary: bool | None = None,
    is_student: bool = False,
    graduation_years: list[int] | None = None,
    degrees: list[str] | None = None,
    strict_student_matching: bool = False,
    locations: list[str] | None = None,
    remote_eligible: bool | None = None,
    remote_only: bool = False,
    skills: list[str] | None = None,
    organisations: list[str] | None = None,
    companies: list[str] | None = None,
    work_setup: list[str] | None = None,
    job_type: list[str] | None = None,
    experience_level: list[str] | None = None,
    date_posted: str | None = None,
    keyword: str | None = None,
) -> list[Any]:
    """
    Filter a list of NormalizedJob objects or dicts using continuous interval
    matching, multi-currency salary conversion, location preferences, and student filters.
    """
    # Merge SearchFilters object defaults if provided
    if filters is not None:
        if keyword is None:
            keyword = filters.keyword
        if work_setup is None and filters.work_setup:
            work_setup = filters.work_setup
        if job_type is None and filters.job_type:
            job_type = filters.job_type
        if experience_level is None and filters.experience_level:
            experience_level = filters.experience_level
        if min_salary is None and filters.min_salary > 0:
            min_salary = float(filters.min_salary)
        if date_posted is None:
            date_posted = filters.date_posted

        if min_exp is None:
            min_exp = getattr(filters, "min_exp", None) or getattr(filters, "min_experience", None)
        if max_exp is None:
            max_exp = getattr(filters, "max_exp", None) or getattr(filters, "max_experience", None)
        if not is_student and getattr(filters, "is_student", False):
            is_student = True
        if graduation_years is None:
            if getattr(filters, "graduation_years", None):
                graduation_years = getattr(filters, "graduation_years")
            elif getattr(filters, "graduation_year", None) is not None:
                graduation_years = [getattr(filters, "graduation_year")]
        if not strict_student_matching and (getattr(filters, "strict_mode", False) or getattr(filters, "strict_student_matching", False)):
            strict_student_matching = True
        if currency == "USD" and getattr(filters, "currency", None):
            currency = getattr(filters, "currency")
        if include_unmentioned_salary and hasattr(filters, "include_unmentioned_salary"):
            include_unmentioned_salary = getattr(filters, "include_unmentioned_salary")
        if locations is None and getattr(filters, "preferred_locations", None):
            locations = getattr(filters, "preferred_locations")
        elif locations is None and getattr(filters, "locations", None):
            locations = getattr(filters, "locations")
        if remote_eligible is None and getattr(filters, "remote_eligible", None) is not None:
            remote_eligible = getattr(filters, "remote_eligible")

    # Unify aliases
    if include_no_salary is not None:
        include_unmentioned_salary = include_no_salary
    target_orgs = [o.strip().lower() for o in (organisations or companies or []) if o.strip()]

    # Convert filter salaries to USD
    filter_min_usd = to_usd(min_salary, currency) if min_salary is not None and min_salary > 0 else None
    filter_max_usd = to_usd(max_salary, currency) if max_salary is not None and max_salary > 0 else None

    # Normalize work setups and job types
    target_setups = {s.lower().replace("onsite", "on-site").strip() for s in (work_setup or []) if s.strip()}
    target_job_types = {t.lower().replace("intern", "internship").strip() for t in (job_type or []) if t.strip()}
    target_exp_levels = {e.lower().strip() for e in (experience_level or []) if e.strip()}
    target_skills = {s.lower().strip() for s in (skills or []) if s.strip()}
    target_locs = [l.lower().strip() for l in (locations or []) if l.strip()]

    result = []
    for job in jobs:
        if bool(_get_field(job, "is_dead", "isDead", default=False)):
            continue

        # ── Keyword Search ────────────────────────────────────────────────────
        if keyword and keyword.strip():
            q = keyword.strip().lower()
            title = str(_get_field(job, "title", default="")).lower()
            comp_name = str(_get_field(job, "company_name", default="")).lower()
            if isinstance(_get_field(job, "company"), dict):
                comp_name = str(job["company"].get("name", "")).lower()
            desc = str(_get_field(job, "description_markdown", "descriptionMarkdown", default="")).lower()
            job_skills = " ".join([str(s).lower() for s in _get_field(job, "skills", default=[])])
            searchable = f"{title} {comp_name} {desc} {job_skills}"
            if q not in searchable:
                continue

        # ── Organisations / Companies ─────────────────────────────────────────
        if target_orgs:
            comp_name = str(_get_field(job, "company_name", default="")).lower()
            if isinstance(_get_field(job, "company"), dict):
                comp_name = str(job["company"].get("name", "")).lower()
            org_name = str(_get_field(job, "organization_name", "organizationName", default="")).lower()

            matched_org = False
            for org in target_orgs:
                if org == "amazon":
                    if any(alias in comp_name for alias in ("amazon", "adci", "adsipl", "asspl", "aws", "pillpack", "prime now", "annapurna")):
                        matched_org = True
                        break
                elif org in comp_name or org in org_name:
                    matched_org = True
                    break
            if not matched_org:
                continue

        # ── Work Setup / Arrangement ──────────────────────────────────────────
        if target_setups:
            job_setup = str(_get_field(job, "work_setup", "workSetup", default="unknown")).lower().replace("onsite", "on-site").strip()
            if job_setup not in target_setups:
                # If remote_eligible is true and remote was requested, allow
                if "remote" in target_setups and bool(_get_field(job, "is_remote_eligible", "isRemoteEligible", default=False)):
                    pass
                else:
                    continue

        # ── Job Type / Employment Type ────────────────────────────────────────
        if target_job_types:
            jt = str(_get_field(job, "job_type", "jobType", default="full-time")).lower().replace("intern", "internship").strip()
            if jt not in target_job_types:
                continue

        # ── Experience Level (Categorical) ────────────────────────────────────
        if target_exp_levels:
            el = str(_get_field(job, "experience_level", "experienceLevel", default="mid")).lower().strip()
            if el not in target_exp_levels:
                continue

        # ── Experience Range (Continuous Interval Overlap) ────────────────────
        # Condition: eff_min <= max_exp and eff_max >= min_exp
        if min_exp is not None or max_exp is not None or not include_unmentioned_exp:
            job_min_e, job_max_e, is_exp_mentioned = get_job_experience_range(job)
            if not is_exp_mentioned:
                if not include_unmentioned_exp:
                    continue
            else:
                eff_min = job_min_e if job_min_e is not None else 0.0
                eff_max = job_max_e if job_max_e is not None else 99.0
                c_min = min_exp if min_exp is not None else 0.0
                c_max = max_exp if max_exp is not None else 99.0

                if not (eff_min <= c_max and eff_max >= c_min):
                    continue

        # ── Salary Range (Multi-Currency to USD Base) ─────────────────────────
        job_min_usd, job_max_usd, is_sal_disclosed = get_annualized_salary_usd(job)
        if not is_sal_disclosed:
            if not include_unmentioned_salary:
                continue
        else:
            eff_j_max = job_max_usd if job_max_usd is not None else job_min_usd
            eff_j_min = job_min_usd if job_min_usd is not None else job_max_usd

            if filter_min_usd is not None and eff_j_max is not None and eff_j_max < filter_min_usd:
                continue
            if filter_max_usd is not None and eff_j_min is not None and eff_j_min > filter_max_usd:
                continue

        # ── Student & Early Career Matching ───────────────────────────────────
        if is_student:
            is_student_eligible = bool(
                _get_field(job, "is_student_eligible", "isStudentEligible", "studentEligible", "student_eligible", "studentFriendly", "student_friendly", default=False)
            )
            jt = str(_get_field(job, "job_type", "jobType", default="")).lower()
            title = str(_get_field(job, "title", default="")).lower()
            desc = str(_get_field(job, "description_markdown", "descriptionMarkdown", default="")).lower()
            exp_lvl = str(_get_field(job, "experience_level", "experienceLevel", default="")).lower()
            job_min_e, _, has_e = get_job_experience_range(job)

            is_student_role = (
                is_student_eligible
                or "intern" in jt
                or any(w in title for w in ("intern", "student", "graduate", "university", "campus", "apprentice", "new grad", "early career", "co-op"))
            )
            if not is_student_role and not strict_student_matching:
                # In non-strict mode, entry-level jobs qualify
                is_student_role = exp_lvl in ("entry", "intern") or (has_e and (job_min_e or 0) <= 2.0)

            if not is_student_role:
                continue

            # Graduation year matching
            if graduation_years and len(graduation_years) > 0:
                eligible_years = _get_field(job, "graduation_years_eligible", "graduationYears", "graduation_years", default=[])
                if eligible_years:
                    if not (set(eligible_years) & set(graduation_years)):
                        continue
                elif strict_student_matching:
                    if not any(str(yr) in desc or str(yr) in title for yr in graduation_years):
                        continue

            # Degree requirements matching
            if degrees and len(degrees) > 0:
                job_degrees = [str(d).lower() for d in _get_field(job, "degree_requirements", "degreeRequirements", default=[])]
                accepts_pursuing = bool(_get_field(job, "accepts_pursuing_degree", "acceptsPursuingDegree", default=False))

                degree_matched = False
                for d in degrees:
                    d_clean = d.lower().strip()
                    if "pursuing" in d_clean:
                        if accepts_pursuing or "pursuing" in desc or "enrolled" in desc:
                            degree_matched = True
                            break
                    elif any(d_clean in jd for jd in job_degrees) or d_clean in desc:
                        degree_matched = True
                        break

                if not degree_matched and strict_student_matching:
                    continue

        # ── Location & Remote Eligibility ─────────────────────────────────────
        if remote_only:
            is_remote = (
                bool(_get_field(job, "is_remote_eligible", "isRemoteEligible", default=False))
                or str(_get_field(job, "work_setup", "workSetup", default="")).lower() == "remote"
            )
            if not is_remote:
                continue
        elif target_locs:
            city = str(_get_field(job, "city", default="") or "").lower()
            state = str(_get_field(job, "state", default="") or "").lower()
            country = str(_get_field(job, "country", default="") or "").lower()
            combined_loc = f"{city} {state} {country}".lower()

            matched_loc = False
            for tl in target_locs:
                if tl in combined_loc or tl in city or tl in state or tl in country:
                    matched_loc = True
                    break
                # Check parts if comma-separated, e.g. "bengaluru, india"
                if "," in tl:
                    parts = [p.strip() for p in tl.split(",") if p.strip()]
                    if len(parts) >= 2 and (parts[0] in city or parts[0] in combined_loc):
                        matched_loc = True
                        break
                # Country synonyms
                if tl in ("india", "ind", "in") and (country in ("in", "ind", "india") or state in ("ka", "mh", "tn", "ts", "tg", "dl")):
                    matched_loc = True
                    break
                if tl in ("united states", "usa", "us") and country in ("us", "usa", "united states"):
                    matched_loc = True
                    break
            if not matched_loc and remote_eligible:
                is_remote = (
                    bool(_get_field(job, "is_remote_eligible", "isRemoteEligible", default=False))
                    or str(_get_field(job, "work_setup", "workSetup", default="")).lower() == "remote"
                )
                if is_remote:
                    matched_loc = True

            if not matched_loc:
                continue

        # ── Skills Match ──────────────────────────────────────────────────────
        if target_skills:
            job_skill_set = {str(s).lower().strip() for s in _get_field(job, "skills", default=[])}
            title = str(_get_field(job, "title", default="")).lower()
            desc = str(_get_field(job, "description_markdown", "descriptionMarkdown", default="")).lower()

            if not (target_skills & job_skill_set):
                if not any(ts in title or ts in desc for ts in target_skills):
                    continue

        # ── Date Posted ───────────────────────────────────────────────────────
        if date_posted and date_posted != "all":
            posted_at = str(_get_field(job, "posted_at", "postedAt", default=""))
            hours = _hours_ago(posted_at)
            if date_posted == "24h" and hours > 24:
                continue
            if date_posted == "7d" and hours > 7 * 24:
                continue
            if date_posted == "30d" and hours > 30 * 24:
                continue

        result.append(job)

    return result


def sort_jobs(
    jobs: list[NormalizedJob] | list[dict[str, Any]],
    sort_by: str = "relevant",
    user_skills: list[str] | None = None,
) -> list[Any]:
    """
    Sort jobs by the specified criterion:
    - 'newest' / 'date': by posted_at descending
    - 'salary': by annualized USD salary descending (unmentioned salaries last)
    - 'experience': by min_exp ascending (unmentioned experience last)
    - 'relevant': skill overlap + freshness score
    """
    if sort_by in ("newest", "date"):
        return sorted(
            jobs,
            key=lambda j: str(_get_field(j, "posted_at", "postedAt", default="")),
            reverse=True,
        )

    if sort_by == "salary":
        def salary_sort_key(j: Any) -> float:
            min_usd, max_usd, is_disclosed = get_annualized_salary_usd(j)
            if not is_disclosed or (min_usd is None and max_usd is None):
                return -1.0
            return max_usd if max_usd is not None else (min_usd if min_usd is not None else -1.0)

        return sorted(jobs, key=salary_sort_key, reverse=True)

    if sort_by == "experience":
        def exp_sort_key(j: Any) -> float:
            min_e, max_e, has_e = get_job_experience_range(j)
            if not has_e or min_e is None:
                return 999.0
            return min_e

        return sorted(jobs, key=exp_sort_key, reverse=False)

    # Default / 'relevant': skill overlap + freshness score
    user_skill_set = {s.lower().strip() for s in (user_skills or []) if s.strip()}

    def relevance_sort_key(j: Any) -> tuple[float, str]:
        job_skills = {str(s).lower().strip() for s in _get_field(j, "skills", default=[])}
        overlap_count = len(user_skill_set & job_skills) if user_skill_set else 0

        posted_at = str(_get_field(j, "posted_at", "postedAt", default=""))
        hours = _hours_ago(posted_at)
        # Freshness: decay over 30 days (720 hrs) from 1.0 down to 0.0
        freshness = max(0.0, 1.0 - (hours / 720.0))

        # Each matched skill adds 10 points; freshness contributes up to 5 points
        score = (overlap_count * 10.0) + (freshness * 5.0)
        return (score, posted_at)

    return sorted(jobs, key=relevance_sort_key, reverse=True)


def paginate_cursor(
    jobs: list[NormalizedJob] | list[dict[str, Any]],
    cursor: str | None = None,
    limit: int = 20,
) -> tuple[list[Any], str | None, bool]:
    """
    Cursor-based pagination over a list.
    Cursor is the job id of the last seen item.
    Returns (page_items, next_cursor, has_more).
    """
    if cursor:
        ids = [str(_get_field(j, "id", default="")) for j in jobs]
        try:
            start = ids.index(cursor) + 1
        except ValueError:
            start = 0
    else:
        start = 0

    page = jobs[start : start + limit]
    has_more = (start + limit) < len(jobs)
    next_cursor = str(_get_field(page[-1], "id", default="")) if has_more and page else None
    return page, next_cursor, has_more
