"""Deterministic, traceable content selection. Never rewrites candidate facts."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from io import BytesIO
import json
from uuid import uuid4
from xml.sax.saxutils import escape as xml_escape
from zipfile import ZIP_DEFLATED, ZipFile

from app.services.career import _skill_key, resume_coverage
from app.db.database import get_connection, list_user_resumes


ACTION_VERBS = {
    "accelerated", "accomplished", "achieved", "administered", "architected", "automated",
    "built", "collaborated", "constructed", "created", "delivered", "deployed", "designed",
    "developed", "directed", "engineered", "established", "executed", "expanded", "formulated",
    "implemented", "improved", "increased", "initiated", "integrated", "introduced", "launched",
    "led", "managed", "maximized", "mentored", "modernized", "negotiated", "optimized",
    "orchestrated", "overhauled", "pioneered", "reduced", "refactored", "resolved", "restructured",
    "scaled", "simplified", "spearheaded", "standardized", "streamlined", "strengthened",
    "transformed", "unified", "upgraded",
}

METRIC_PATTERN = (
    r"(?:\$\s*\d+(?:[.,]\d+)?\s*[kmbt]?|"
    r"\b\d+(?:[.,]\d+)?\s*[%x]|"
    r"\b\d+(?:[.,]\d+)?\s*[kmbt]?\+?\s*(?:users|clients|customers|requests|qps|rps|ms|milliseconds|seconds|minutes|hours|days|engineers|members|teams|projects|services|endpoints|databases|tb|gb|mb)\b|"
    r"\b(?:reduced|increased|improved|cut|saved|scaled|boosted)\s+(?:by\s+)?\d+)"
)


class HireMeResumeCoverage(dict):
    """Resume coverage metric dict that can also be compared as a float percentage or coverage dict."""
    def __init__(self, percentage: float, **kwargs):
        super().__init__(percentage=percentage, **kwargs)
        self.percentage = percentage

    def __float__(self) -> float:
        return float(self.percentage)

    def __eq__(self, other):
        if isinstance(other, (int, float)):
            return self.percentage == other
        if isinstance(other, dict):
            return all(self.get(k) == v for k, v in other.items())
        return False


class DiagnosticReports(dict):
    """3 distinct diagnostic reports: document_readability, requirement_coverage, writing_quality.
    Iterating over this object yields the combined list of issue items for backward compatibility.
    """
    def __init__(self, reports: dict, flat_issues: list[dict]):
        super().__init__(reports)
        self._flat_issues = flat_issues

    def __iter__(self):
        return iter(self._flat_issues)

    def __getitem__(self, key):
        if isinstance(key, str):
            return super().__getitem__(key)
        return self._flat_issues[key]

    def __len__(self):
        return len(self._flat_issues)


def prepare_resume(job: dict, career: dict, profile: dict) -> dict:
    original = profile.get("resumeText") or ""
    profile_skills = list(profile.get("resumeSkills") or [])
    if not original.strip() and profile.get("username"):
        saved = list_user_resumes(str(profile["username"]))
        primary = next((r for r in saved if r.get("isPrimary")), None) or (saved[0] if saved else None)
        if primary:
            original = primary.get("resumeText") or ""
            if not profile_skills:
                profile_skills = list(primary.get("resumeSkills") or [])
    skills = job.get("skills") or []
    facts = career.get("facts") or []
    selected = []
    for fact in facts:
        if fact.get("confirmed") is not True:
            continue
        fact_skills = list(fact.get("skills") or [])
        if fact.get("kind") in ("skill", "certification"):
            fact_skills.append(fact.get("title", ""))
        keys = {_skill_key(skill) for skill in fact_skills}
        matches = list(dict.fromkeys(skill for skill in skills if _skill_key(skill) in keys))
        if matches:
            selected.append({
                "factId": fact["id"], "kind": fact["kind"], "title": fact["title"],
                "description": fact.get("description") or "", "matchedSkills": matches,
            })
    coverage = resume_coverage(skills, facts, profile_skills)

    # Coverage metric labeled hireme_resume_coverage (never ATS score)
    total_skills = len(coverage["present"]) + len(coverage["omitted"]) + len(coverage["unconfirmed"]) + len(coverage["missing"])
    coverage_pct = round((len(coverage["present"]) / total_skills) * 100, 1) if total_skills > 0 else 0.0

    hireme_resume_coverage = HireMeResumeCoverage(
        percentage=coverage_pct,
        present_count=len(coverage["present"]),
        omitted_count=len(coverage["omitted"]),
        unconfirmed_count=len(coverage["unconfirmed"]),
        missing_count=len(coverage["missing"]),
        total_skills=total_skills,
        ratio=f"{len(coverage['present'])}/{total_skills}" if total_skills else "0/0",
        present=coverage["present"],
        omitted=coverage["omitted"],
        unconfirmed=coverage["unconfirmed"],
        missing=coverage["missing"],
    )

    # 1. document_readability report
    has_text = bool(original.strip())
    has_email = bool(re.search(r"[^\s@]+@[^\s@]+\.[^\s@]+", original))
    encoding_clean = "\ufffd" not in original
    readability_issues = []
    if not has_text:
        readability_issues.append({"code": "no_resume_text", "message": "No saved resume text is available. Upload or paste a resume in your profile before preparing a complete application."})
    else:
        if not has_email:
            readability_issues.append({"code": "email_not_detected", "message": "An email address was not detected in the saved text. Check your contact details."})
        if not encoding_clean:
            readability_issues.append({"code": "unreadable_characters", "message": "Replacement characters were detected. Review the original file and its extracted text."})

    document_readability = {
        "status": "pass" if (has_text and has_email and encoding_clean) else "warning" if has_text else "missing",
        "text_extracted": has_text,
        "email_detected": has_email,
        "encoding_clean": encoding_clean,
        "char_count": len(original),
        "issues": readability_issues,
    }

    # 2. requirement_coverage report
    coverage_issues = []
    if not skills:
        coverage_issues.append({"code": "no_job_skills", "message": "This listing has no extracted skills. Read its requirements directly; no automatic content selection was made."})

    requirement_coverage_report = {
        "hireme_resume_coverage": hireme_resume_coverage,
        "present": coverage["present"],
        "omitted": coverage["omitted"],
        "unconfirmed": coverage["unconfirmed"],
        "missing": coverage["missing"],
        "issues": coverage_issues,
    }

    # 3. writing_quality report
    word_count = len(original.split())
    found_verbs = sorted(list({m.group(0).lower() for m in re.finditer(r"\b(" + "|".join(ACTION_VERBS) + r")\b", original, re.I)})) if has_text else []
    metrics_matches = [m.group(0).strip() for m in re.finditer(METRIC_PATTERN, original, re.I)] if has_text else []
    writing_issues = []
    if has_text:
        if word_count > 1000:
            writing_issues.append({"code": "long_text", "message": "The saved text exceeds 1,000 words. Consider which details are most relevant to this application."})
        elif word_count < 100:
            writing_issues.append({"code": "short_text", "message": "The saved text is under 100 words. A standard resume is typically 300 to 700 words."})
        if len(found_verbs) < 2:
            writing_issues.append({"code": "few_action_verbs", "message": "Consider incorporating strong action verbs (e.g. built, engineered, optimized) to highlight contributions."})
        if len(metrics_matches) == 0:
            writing_issues.append({"code": "no_quantifiable_metrics", "message": "Consider adding quantifiable metrics (e.g. percentages, user scale, speedups) to demonstrate measurable impact."})

    writing_quality = {
        "word_count": word_count,
        "action_verbs": found_verbs,
        "action_verb_count": len(found_verbs),
        "quantifiable_metrics": metrics_matches,
        "metrics_count": len(metrics_matches),
        "issues": writing_issues,
    }

    all_issues = readability_issues + coverage_issues + writing_issues
    diagnostics = DiagnosticReports({
        "document_readability": document_readability,
        "requirement_coverage": requirement_coverage_report,
        "writing_quality": writing_quality,
    }, flat_issues=all_issues)

    additions = []
    for fact in selected:
        # Suggestions are source content, not generated assertions or new metrics.
        additions.append(f"{fact['title']}\n{fact['description']}\nRelevant skills: {', '.join(fact['matchedSkills'])}".strip())
    draft = original
    if additions:
        draft += ("\n\n" if draft else "") + "CANDIDATE-CONFIRMED CONTENT TO REVIEW\n\n" + "\n\n".join(additions)

    return {
        "jobId": job["id"], "jobTitle": job.get("title") or "Job",
        "originalResumeText": original, "draftText": draft,
        "selectedFacts": selected, "coverage": coverage,
        "hireme_resume_coverage": hireme_resume_coverage,
        "diagnostics": diagnostics,
        "limitations": [
            "This is an editable content worksheet, not a formatted application-ready resume. Remove review headings and duplicate content before use.",
            "Selections use extracted job skills and candidate-confirmed facts. Missing evidence does not mean you lack a skill.",
            "Text checks do not inspect page layout or reproduce an employer's ATS. Review the exported file before submitting it.",
        ],
    }


def init_resume_version_tables() -> None:
    """Create an immutable, account-owned record of reviewed application materials."""
    with get_connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS resume_versions (
            id TEXT PRIMARY KEY, username TEXT NOT NULL, job_id TEXT NOT NULL,
            job_title TEXT NOT NULL, template TEXT NOT NULL, reviewed_text TEXT NOT NULL,
            suggested_fact_ids_json TEXT NOT NULL, created_at TEXT NOT NULL
        )""")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_resume_versions_owner ON resume_versions(username, created_at DESC)")
        conn.commit()


def _version_dict(row) -> dict:
    item = dict(row)
    item["suggestedFactIds"] = json.loads(item.pop("suggested_fact_ids_json"))
    item["jobId"] = item.pop("job_id")
    item["jobTitle"] = item.pop("job_title")
    item["reviewedText"] = item.pop("reviewed_text")
    item["createdAt"] = item.pop("created_at")
    return item


def save_resume_version(username: str, job: dict, reviewed_text: str, template: str, suggested_fact_ids: list[str]) -> dict:
    text = reviewed_text.strip()
    if not text or len(text) > 40000:
        raise ValueError("Reviewed resume text must contain 1 to 40,000 characters")
    if "CANDIDATE-CONFIRMED CONTENT TO REVIEW" in text:
        raise ValueError("Remove the worksheet review heading before saving a resume")
    if template not in {"classic", "compact"}:
        raise ValueError("Unsupported resume template")
    init_resume_version_tables()
    version_id = f"rv_{uuid4().hex}"
    created_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute("""INSERT INTO resume_versions
            (id, username, job_id, job_title, template, reviewed_text, suggested_fact_ids_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (
            version_id, username, job["id"], job.get("title") or "Job", template, text,
            json.dumps(suggested_fact_ids), created_at,
        ))
        conn.commit()
        row = conn.execute("SELECT * FROM resume_versions WHERE id = ? AND username = ?", (version_id, username)).fetchone()
        return _version_dict(row)


def get_resume_version(username: str, version_id: str) -> dict | None:
    init_resume_version_tables()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM resume_versions WHERE id = ? AND username = ?", (version_id, username)).fetchone()
        return _version_dict(row) if row else None


def list_resume_versions(username: str, job_id: str | None = None) -> list[dict]:
    init_resume_version_tables()
    with get_connection() as conn:
        if job_id:
            rows = conn.execute("SELECT * FROM resume_versions WHERE username = ? AND job_id = ? ORDER BY created_at DESC", (username, job_id)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM resume_versions WHERE username = ? ORDER BY created_at DESC", (username,)).fetchall()
        return [_version_dict(row) for row in rows]


def _wrapped_lines(text: str, width: int) -> list[str]:
    import textwrap
    lines = []
    for paragraph in text.splitlines():
        lines.extend(textwrap.wrap(paragraph, width=width, break_long_words=True, break_on_hyphens=False) or [""])
    return lines


def render_resume_pdf(text: str, template: str) -> bytes:
    """Render a simple selectable-text PDF. Reject glyphs the built-in font cannot represent."""
    if template not in {"classic", "compact"}:
        raise ValueError("Unsupported resume template")
    try:
        text.encode("cp1252")
    except UnicodeEncodeError as exc:
        raise ValueError("PDF export supports Western characters only; use DOCX for this resume") from exc
    font_size, leading, width = (10, 13, 98) if template == "classic" else (9, 11, 108)
    per_page = 54 if template == "classic" else 64
    lines = _wrapped_lines(text, width)
    pages = [lines[i:i + per_page] for i in range(0, len(lines), per_page)] or [[""]]
    objects: list[bytes] = []
    def add(value: bytes) -> int:
        objects.append(value)
        return len(objects)
    catalog = add(b"")
    page_tree = add(b"")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    page_refs = []
    for page_lines in pages:
        commands = [f"BT /F1 {font_size} Tf {leading} TL 48 760 Td".encode()]
        for line in page_lines:
            raw = line.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            commands.append(b"(" + raw + b") Tj T*")
        commands.append(b"ET")
        stream = b"\n".join(commands)
        content_ref = add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream")
        page_refs.append(add(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 {font} 0 R >> >> /Contents {content_ref} 0 R >>".encode()))
    objects[catalog - 1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[page_tree - 1] = b"<< /Type /Pages /Kids [" + b" ".join(f"{ref} 0 R".encode() for ref in page_refs) + b"] /Count " + str(len(page_refs)).encode() + b" >>"
    output = BytesIO()
    output.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, value in enumerate(objects, 1):
        offsets.append(output.tell())
        output.write(f"{index} 0 obj\n".encode() + value + b"\nendobj\n")
    xref = output.tell()
    output.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.write(f"{offset:010d} 00000 n \n".encode())
    output.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode())
    return output.getvalue()


def render_resume_docx(text: str, template: str) -> bytes:
    """Render an editable, single-column Word document without external services."""
    if template not in {"classic", "compact"}:
        raise ValueError("Unsupported resume template")
    spacing = "120" if template == "classic" else "60"
    paragraphs = []
    for line in text.splitlines() or [""]:
        safe = xml_escape(line)
        paragraphs.append(f'<w:p><w:pPr><w:spacing w:after="{spacing}"/></w:pPr><w:r><w:t xml:space="preserve">{safe}</w:t></w:r></w:p>')
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        '<w:body>' + ''.join(paragraphs) + '<w:sectPr/></w:body></w:document>')
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr("word/document.xml", document)
    return output.getvalue()
