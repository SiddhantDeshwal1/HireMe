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
