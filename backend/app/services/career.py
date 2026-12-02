"""Account-owned career facts and conservative, source-backed assessments.

No model guesses are promoted into candidate facts. Resume coverage describes
the evidence available to HireMe, not the candidate's full ability.
"""
from __future__ import annotations

from datetime import datetime, timezone
import html
import json
import re

from app.db.database import get_connection


def init_career_tables() -> None:
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS career_profiles (
            username TEXT PRIMARY KEY REFERENCES users(username),
            facts_json TEXT NOT NULL DEFAULT '[]',
            constraints_json TEXT NOT NULL DEFAULT '{}',
            updated_at TEXT NOT NULL
        )""")
        conn.commit()


def get_career_profile(username: str) -> dict:
    init_career_tables()
    row = get_connection().execute(
        "SELECT facts_json, constraints_json, updated_at FROM career_profiles WHERE username = ?", (username,)
    ).fetchone()
    return {
        "facts": json.loads(row["facts_json"]) if row else [],
        "constraints": json.loads(row["constraints_json"]) if row else {
            "country": None, "requiresSponsorship": None, "maxExperience": None,
        },
        "updatedAt": row["updated_at"] if row else None,
    }


def save_career_profile(username: str, facts: list[dict], constraints: dict) -> dict:
    init_career_tables()
    now = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("""INSERT INTO career_profiles (username, facts_json, constraints_json, updated_at)
            VALUES (?, ?, ?, ?) ON CONFLICT(username) DO UPDATE SET
            facts_json=excluded.facts_json, constraints_json=excluded.constraints_json,
            updated_at=excluded.updated_at""", (username, json.dumps(facts), json.dumps(constraints), now))
        conn.commit()
    return get_career_profile(username)


def _skill_key(value: str) -> str:
    key = value.casefold().strip()
    return {"postgres": "postgresql", "nodejs": "node.js", "reactjs": "react", "react.js": "react",
            "golang": "go", "python3": "python", "python 3": "python"}.get(key, key)


def resume_coverage(job_skills: list[str], facts: list[dict], resume_skills: list[str]) -> dict:
    present = {_skill_key(s) for s in resume_skills}
    confirmed, unconfirmed = set(), set()
    for fact in facts:
        target = confirmed if fact.get("confirmed") else unconfirmed
        target.update(_skill_key(s) for s in fact.get("skills", []))
        if fact.get("kind") in ("skill", "certification"):
            target.add(_skill_key(fact.get("title", "")))
    result = {"present": [], "omitted": [], "unconfirmed": [], "missing": []}
    seen = set()
    for skill in job_skills:
        key = _skill_key(skill)
        if not key or key in seen:
            continue
        seen.add(key)
        bucket = "present" if key in present else "omitted" if key in confirmed else "unconfirmed" if key in unconfirmed else "missing"
        result[bucket].append(skill)
    return result


COUNTRIES = {
    "india": "India", "in": "India", "united states": "United States", "usa": "United States",
    "us": "United States", "u.s.": "United States", "united kingdom": "United Kingdom", "uk": "United Kingdom",
    "canada": "Canada", "germany": "Germany", "singapore": "Singapore",
}
COUNTRY_PATTERN = r"India|United States|USA|U\.S\.|United Kingdom|UK|Canada|Germany|Singapore"


def _sentences(job: dict) -> list[str]:
    text = job.get("descriptionMarkdown") or job.get("description_markdown") or job.get("descriptionHtml") or ""
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return [s.strip() for s in re.split(r"[\n;]+|(?<=[.!?])\s+", text) if s.strip()]


def assess_job(job: dict, career: dict, resume_skills: list[str]) -> dict:
    sentences = _sentences(job)
    constraints = career.get("constraints", {})
    checks = []

    def add(criterion, status="unknown", evidence=None, explanation="No explicit requirement was found in the listing."):
        checks.append({"criterion": criterion, "status": status, "evidence": evidence, "explanation": explanation})

    negative = [s for s in sentences if re.search(r"\b(?:no (?:visa )?sponsorship|(?:cannot|can't|unable to|will not|do not|does not) (?:offer |provide )?(?:visa )?sponsor\w*|sponsorship (?:is )?not (?:available|provided|offered))\b", s, re.I)]
    positive = [s for s in sentences if s not in negative and re.search(r"\b(?:visa sponsorship (?:is )?(?:available|provided|offered)|(?:we (?:offer|provide)|will provide) (?:visa )?sponsorship)\b", s, re.I)]
    needs = constraints.get("requiresSponsorship")
    if negative and positive:
        add("sponsorship", "needs_confirmation", " | ".join(negative + positive), "The listing contains conflicting sponsorship statements. Confirm with the employer.")
    elif negative:
        add("sponsorship", "conflicts" if needs is True else "meets" if needs is False else "needs_confirmation", negative[0],
            "The listing excludes sponsorship. " + ("Your profile says you require it." if needs is True else "Your profile says you do not require it." if needs is False else "Confirm whether you require sponsorship."))
    elif positive:
        add("sponsorship", "needs_confirmation", positive[0], "The listing states sponsorship is available; your individual eligibility still needs employer confirmation.")
    else:
        add("sponsorship", explanation="Sponsorship availability is not explicitly established. Employer history and missing text do not confirm it.")

    # Only explicit residency requirements; a company's office address proves nothing.
    residency = []
    for sentence in sentences:
        if re.search(r"\b(?:unless|or|relocat\w*|not required|do not|don't)\b", sentence, re.I):
            continue
        match = re.search(r"\bmust (?:be (?:based|located)|reside|live) in (?:the )?(" + COUNTRY_PATTERN + r")\b", sentence, re.I)
        if match:
            # Multiple country alternatives require a richer parser; preserve uncertainty.
            countries = re.findall(COUNTRY_PATTERN, sentence, re.I)
            if len(countries) == 1:
                residency.append((sentence, COUNTRIES.get(match.group(1).casefold(), match.group(1))))
    country = COUNTRIES.get(str(constraints.get("country") or "").casefold().strip())
    if residency and len({c for _, c in residency}) == 1:
        evidence, required = residency[0]
        add("residency", "meets" if country == required else "conflicts" if country else "needs_confirmation", evidence,
            f"This listing states a residency requirement for {required}. " + (f"Your selected country is {country}." if country else "Confirm your country of residence."))
    elif residency:
        add("residency", "needs_confirmation", " | ".join(s for s, _ in residency), "Multiple residency requirements need employer clarification.")
    else:
        add("residency", explanation="No unambiguous residency restriction was extracted. Remote work does not imply worldwide eligibility.")

    experience = []
    for sentence in sentences:
        if re.search(r"\b(?:preferred|ideally|nice.to.have|bonus)\b", sentence, re.I):
            continue
        match = re.search(r"\b(?:minimum(?: of)?|at least|required:?|must have)\s+(\d{1,2})\+?\s+years?\b", sentence, re.I)
        if not match:
            match = re.search(r"\b(\d{1,2})\+?\s+years?(?: of)?(?: relevant| professional| industry| work)? experience (?:is |are )?required\b", sentence, re.I)
        if match:
            experience.append((sentence, int(match.group(1))))
    maximum = constraints.get("maxExperience")
    if experience:
        evidence, required = max(experience, key=lambda item: item[1])
        add("experience", "needs_confirmation" if maximum is None else "conflicts" if required > maximum else "meets", evidence,
            f"The explicit minimum is {required} years. " + ("Set your maximum required-experience preference to compare." if maximum is None else f"Your search preference permits requirements up to {maximum:g} years; this is not verification of your experience."))
    else:
        add("experience", explanation="No unambiguous mandatory experience minimum was extracted. Preferred experience is not treated as a blocker.")

    return {
        "eligibility": checks,
        "resumeCoverage": resume_coverage(job.get("skills", []), career.get("facts", []), resume_skills),
        "assessedAt": datetime.now(timezone.utc).isoformat(),
        "sourceUrl": job.get("applyUrl") or job.get("apply_url"),
        "careerProfile": career,
    }


def generate_confirmation_question(unconfirmed_skill: str, facts: list[dict]) -> str:
    """Generate Category 3 focused confirmation question for an unconfirmed skill."""
    skill_clean = unconfirmed_skill.strip()
    key = _skill_key(skill_clean)

    # 1. Look for a fact that explicitly lists or names this skill
    matching_fact = None
    for fact in facts:
        fact_skills = {_skill_key(s) for s in fact.get("skills") or []}
        if fact.get("kind") in ("skill", "certification") and _skill_key(fact.get("title", "")) == key:
            matching_fact = fact
            break
        if key in fact_skills:
            matching_fact = fact
            break

    # 2. Look for mention in description or title
    if not matching_fact:
        for fact in facts:
            text = f"{fact.get('title', '')} {fact.get('description', '')}".lower()
            if key in text or skill_clean.lower() in text:
                matching_fact = fact
                break

    # 3. Fallback to any project or experience in facts
    if not matching_fact:
        for fact in facts:
            if fact.get("kind") in ("project", "experience"):
                matching_fact = fact
                break

    if not matching_fact:
        return f"Did you use {skill_clean} in any of your recent projects or work experience?"

    kind = matching_fact.get("kind") or "experience"
    title = (matching_fact.get("title") or "").strip()
    company = (matching_fact.get("company_name") or matching_fact.get("companyName") or "").strip()
    role = (matching_fact.get("role_title") or matching_fact.get("roleTitle") or "").strip()

    if kind == "experience":
        if role and company:
            return f"Did you use {skill_clean} in your role as {role} at {company}?"
        elif company:
            return f"Did you use {skill_clean} in your experience at {company}?"
        elif role:
            return f"Did you use {skill_clean} in your role as {role}?"
        elif title:
            return f"Did you use {skill_clean} in your experience as {title}?"
        else:
            return f"Did you use {skill_clean} in your work experience?"
    elif kind == "project":
        if title:
            return f"Did you use {skill_clean} in your {title} project?"
        else:
            return f"Did you use {skill_clean} in your project?"
    elif kind == "certification":
        if title:
            return f"Did you use {skill_clean} as part of your {title} certification?"
        else:
            return f"Did you use {skill_clean} in your certification?"
    elif kind == "education":
        if title:
            return f"Did you use {skill_clean} during your studies in {title}?"
        else:
            return f"Did you use {skill_clean} in your education?"
    else:
        if title:
            return f"Did you use {skill_clean} in your work on {title}?"
        else:
            return f"Did you use {skill_clean} in your experience?"
