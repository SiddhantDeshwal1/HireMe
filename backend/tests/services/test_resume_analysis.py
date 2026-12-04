"""Resume analysis reports evidence from text instead of sample candidate data."""
import io

import pytest

import app.ai.resume.analyzer as resume_analyzer
from app.ai.resume.analyzer import analyze_resume_text, extract_text_from_pdf


@pytest.mark.parametrize("text", ["", " \n\t", "Managed retail operations and customer accounts."])
def test_unsupported_text_does_not_invent_skills_or_experience(text):
    analysis = analyze_resume_text(text)
    for field in ("allSkills", "languages", "frameworks", "tools", "suggestedRoles"):
        assert analysis[field] == [], field
    assert analysis["experienceYears"] is None
    assert analysis["inferredSeniority"] == ""


@pytest.mark.parametrize("text", [
    "Python developer",
    "Education: Computer Science, 2010 - 2014",
    "Worked on a project for 4 years",
    "Degree completed after 4 years of study",
])
def test_unknown_experience_is_not_inferred_from_skills_dates_or_other_durations(text):
    assert analyze_resume_text(text)["experienceYears"] is None


@pytest.mark.parametrize("statement,expected_years,expected_level", [
    ("0 years of experience", 0, "entry"),
    ("3 years of professional experience", 3, "mid"),
    ("5+ years of experience", 5, "senior"),
    ("Experience: 9 years", 9, "lead"),
])
def test_explicit_experience_is_preserved(statement, expected_years, expected_level):
    analysis = analyze_resume_text(f"Python developer with {statement}.")
    assert analysis["experienceYears"] == expected_years
    assert analysis["inferredSeniority"] == expected_level
    assert "Python" in analysis["allSkills"]


def test_seniority_title_does_not_invent_years():
    analysis = analyze_resume_text("Senior Python developer")
    assert analysis["inferredSeniority"] == "senior"
    assert analysis["experienceYears"] is None


def test_invalid_pdf_is_not_raw_decoded_as_a_resume():
    assert extract_text_from_pdf(b"%PDF-1.7\nPython React AWS 5 years of experience") == ""


def test_pdf_extraction_without_parser_does_not_raw_decode(monkeypatch):
    monkeypatch.setattr(resume_analyzer, "pypdf", None)
    assert extract_text_from_pdf(b"Python developer with 5 years of experience") == ""


def readable_pdf_bytes():
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 720 Td (Python developer with 5 years of experience) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    document = io.BytesIO()
    writer.write(document)
    return document.getvalue()


def test_readable_pdf_extracts_actual_text():
    text = extract_text_from_pdf(readable_pdf_bytes())
    assert "Python developer with 5 years of experience" in text
    assert analyze_resume_text(text)["experienceYears"] == 5


def annotated_pdf_bytes():
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
        TextStringObject,
    )

    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({
        NameObject("/Type"): NameObject("/Font"),
        NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
    })
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
    })
    stream = (
        b"BT /F1 12 Tf "
        b"1 0 0 1 72 740 Tm (Ada Lovelace) Tj "
        b"1 0 0 1 72 720 Tm (LinkedIn | LeetCode | GitHub | Codeforces) Tj "
        b"1 0 0 1 72 680 Tm (PROJECTS) Tj "
        b"1 0 0 1 72 660 Tm (CP Toolkit - Python, FastAPI | Mar 2025) Tj "
        b"1 0 0 1 72 642 Tm (- Built workflows using Python and) Tj "
        b"1 0 0 1 72 626 Tm (Bash.) Tj "
        b"1 0 0 1 72 600 Tm (Private Demo - React | https://demo.vercel.app) Tj "
        b"ET"
    )
    content = DecodedStreamObject()
    content.set_data(stream)
    page[NameObject("/Contents")] = writer._add_object(content)

    def link_annot(x1: int, y1: int, x2: int, y2: int, uri: str) -> DictionaryObject:
        return writer._add_object(DictionaryObject({
            NameObject("/Type"): NameObject("/Annot"),
            NameObject("/Subtype"): NameObject("/Link"),
            NameObject("/Rect"): ArrayObject([
                NumberObject(x1), NumberObject(y1), NumberObject(x2), NumberObject(y2),
            ]),
            NameObject("/A"): DictionaryObject({
                NameObject("/S"): NameObject("/URI"),
                NameObject("/URI"): TextStringObject(uri),
            }),
        }))

    page[NameObject("/Annots")] = ArrayObject([
        link_annot(72, 714, 120, 730, "https://www.linkedin.com/in/adalovelace"),
        link_annot(130, 714, 180, 730, "https://leetcode.com/u/adalovelace"),
        link_annot(190, 714, 240, 730, "https://github.com/adalovelace"),
        link_annot(250, 714, 310, 730, "https://codeforces.com/profile/adalovelace"),
        link_annot(72, 654, 160, 670, "https://github.com/adalovelace/cp-toolkit"),
    ])

    document = io.BytesIO()
    writer.write(document)
    return document.getvalue()


def test_pdf_hyperlinks_extract_profile_links_and_github_only_projects():
    text = extract_text_from_pdf(annotated_pdf_bytes())
    analysis = analyze_resume_text(text)
    extracted = analysis["extractedProfile"]

    assert extracted["linkedinUrl"] == "https://www.linkedin.com/in/adalovelace"
    assert extracted["leetcodeUrl"] == "https://leetcode.com/u/adalovelace"
    assert extracted["githubUrl"] == "https://github.com/adalovelace"
    assert extracted["codeforcesUrl"] == "https://codeforces.com/profile/adalovelace"

    projects = extracted["bestProjects"]
    assert len(projects) == 1
    assert projects[0]["title"].startswith("CP Toolkit")
    assert projects[0]["link"] == "https://github.com/adalovelace/cp-toolkit"
    assert "Bash." in projects[0]["description"]


def test_projects_without_github_link_are_not_auto_added():
    text = (
        "Ada Lovelace\n"
        "PROJECTS\n"
        "Portfolio Site — Next.js | https://ada.vercel.app\n"
        "• Built personal blog and portfolio.\n"
        "\n"
        "Offline Calculator — C++\n"
        "• Built scientific CLI calculator.\n"
        "\n"
        "Distributed Queue — Go, Redis | https://github.com/adalovelace/dqueue\n"
        "• Built reliable worker queue with retries.\n"
    )
    projects = analyze_resume_text(text)["extractedProfile"]["bestProjects"]
    assert len(projects) == 1
    assert projects[0]["title"] == "Distributed Queue"
    assert projects[0]["link"] == "https://github.com/adalovelace/dqueue"
