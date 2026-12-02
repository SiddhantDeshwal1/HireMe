"""
HireMe Database Skill Enrichment Migration Script
=================================================
Scans all job postings in `db/hireme_jobs.db`, extracts technical skills
from `description_markdown` and `description_html` using the comprehensive 250+
skill taxonomy, merges them with existing skills, and updates `skills_json`.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import DB_PATH
from app.db.database import get_connection
from app.services.skill_extractor import extract_skills_from_text

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("enrich_db_skills")


def enrich_database(db_path: Path | str | None = None) -> dict[str, Any]:
    """
    Enrich all job listings in SQLite database with extracted skills from descriptions.
    Returns migration execution statistics.
    """
    target_path = Path(db_path) if db_path else DB_PATH
    if not target_path.exists():
        log.error("Database not found at %s", target_path)
        return {"error": f"Database not found at {target_path}"}

    log.info("Connecting to database: %s", target_path)
    if db_path is None:
        conn = get_connection()
    else:
        conn = sqlite3.connect(str(target_path))
        conn.row_factory = sqlite3.Row

    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, title, company_name, skills_json, description_markdown, description_html
        FROM jobs
    """)
    rows = cursor.fetchall()
    total_jobs = len(rows)
    log.info("Found %d total jobs in database.", total_jobs)

    now_iso = datetime.now(timezone.utc).isoformat()
    updated_jobs = 0
    total_skills_before = 0
    total_skills_after = 0
    enriched_samples: list[dict[str, Any]] = []

    for row in rows:
        job_id = row["id"]
        title = row["title"] or ""
        company = row["company_name"] or ""

        # Parse existing skills
        raw_skills = row["skills_json"] or "[]"
        try:
            existing_skills = json.loads(raw_skills)
            if not isinstance(existing_skills, list):
                existing_skills = []
        except Exception:
            existing_skills = []

        total_skills_before += len(existing_skills)

        # Combine text sources for thorough extraction
        desc_md = row["description_markdown"] or ""
        desc_html = row["description_html"] or ""
        combined_text = f"{title}\n{desc_md}\n{desc_html}"

        # Extract technical skills
        extracted_skills = extract_skills_from_text(combined_text)

        # Merge deduplicated preserving order
        merged_skills = list(dict.fromkeys(existing_skills + extracted_skills))
        total_skills_after += len(merged_skills)

        # Check if skills were enriched
        if set(merged_skills) != set(existing_skills):
            new_skills = [s for s in merged_skills if s not in existing_skills]
            updated_jobs += 1
            cursor.execute(
                "UPDATE jobs SET skills_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(merged_skills), now_iso, job_id)
            )

            if len(enriched_samples) < 5:
                enriched_samples.append({
                    "id": job_id,
                    "title": title,
                    "company": company,
                    "before": existing_skills,
                    "newlyAdded": new_skills,
                    "afterCount": len(merged_skills),
                })

    conn.commit()
    if db_path is not None:
        conn.close()

    stats = {
        "totalJobs": total_jobs,
        "updatedJobs": updated_jobs,
        "totalSkillsBefore": total_skills_before,
        "totalSkillsAfter": total_skills_after,
        "skillsNetGain": total_skills_after - total_skills_before,
        "sampleEnrichments": enriched_samples,
    }

    log.info(
        "Enrichment Complete: %d/%d jobs updated. Total skill tags increased from %d to %d (+%d tags).",
        updated_jobs, total_jobs, total_skills_before, total_skills_after, stats["skillsNetGain"]
    )
    return stats


def main() -> None:
    print("=" * 70)
    print("HireMe Database Skill Enrichment Runner")
    print("=" * 70)
    stats = enrich_database()
    print("\nSummary:")
    print(f"- Total jobs scanned: {stats.get('totalJobs')}")
    print(f"- Jobs enriched with new skills: {stats.get('updatedJobs')}")
    print(f"- Total skill instances before: {stats.get('totalSkillsBefore')}")
    print(f"- Total skill instances after: {stats.get('totalSkillsAfter')}")
    print(f"- Net new skill tags added: {stats.get('skillsNetGain')}")

    samples = stats.get("sampleEnrichments", [])
    if samples:
        print("\nSample Enriched Jobs:")
        for s in samples:
            print(f"\n  • [{s['company']}] {s['title']}")
            print(f"    Before: {s['before']}")
            print(f"    Added:  {s['newlyAdded']}")
            print(f"    Total:  {s['afterCount']} skills")
    print("\n" + "=" * 70)


if __name__ == "__main__":
    main()
