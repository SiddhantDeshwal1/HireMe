"""Profiles must reflect supplied data, without invented candidate details."""
import uuid

import pytest

from app.db.database import create_user, get_connection, get_or_create_user_profile, update_user_profile


def unique_username():
    return f"profile_defaults_{uuid.uuid4().hex}"


def test_new_profile_has_no_invented_candidate_details():
    profile = get_or_create_user_profile(unique_username())

    for field in (
        "name", "firstName", "lastName", "email", "phone", "location", "citizenship",
        "workAuthorization", "currentTitle", "linkedinUrl", "githubUrl", "portfolioUrl",
        "leetcodeUrl", "codeforcesUrl", "resumeFileName", "resumeText", "visaSponsorship",
        "militaryVeteranStatus", "governmentEmployee", "gender", "raceEthnicity", "disabilityStatus",
    ):
        assert profile[field] == "", field
    assert profile["yearsOfExperience"] == 0
    assert profile["resumeSkills"] == []
    assert profile["bestProjects"] == []
    assert profile["preferences"] == {}


def test_new_profile_uses_existing_account_identity():
    username = unique_username()
    user = create_user(username, "unused-profile-test-hash", email="asha@example.test", name="Asha Rao")

    profile = get_or_create_user_profile(username)
    assert profile["id"] == user["id"]
    assert profile["firstName"] == "Asha"
    assert profile["lastName"] == "Rao"
    assert profile["name"] == "Asha Rao"
    assert profile["email"] == "asha@example.test"
    assert profile["resumeFileName"] == ""
    assert profile["resumeSkills"] == []
    assert profile["bestProjects"] == []


def test_existing_profile_values_survive_repeated_reads_and_updates():
    username = unique_username()
    get_or_create_user_profile(username)
    supplied = {
        "firstName": "Sam", "lastName": "Chen", "email": "sam@example.test",
        "phone": "+44 1234 567890", "location": "London", "citizenship": "UK",
        "workAuthorization": "Requires sponsorship", "yearsOfExperience": 3,
        "currentTitle": "Backend Engineer", "codeforcesUrl": "https://codeforces.com/profile/sam",
        "resumeFileName": "sam.txt", "resumeText": "I work with Rust", "resumeSkills": ["Rust"],
        "bestProjects": [{"title": "Queue", "skills": ["Rust"], "link": "https://example.test/queue", "description": "A task queue"}],
        "visaSponsorship": "Yes", "militaryVeteranStatus": "Prefer not to say",
        "governmentEmployee": "Yes", "gender": "Self-described",
        "raceEthnicity": "Prefer not to say", "disabilityStatus": "Prefer not to say",
    }
    update_user_profile(username, supplied)
    actual = get_or_create_user_profile(username)
    for field, value in supplied.items():
        assert actual[field] == value, field

    update_user_profile(username, {"location": "Manchester"})
    again = get_or_create_user_profile(username)
    assert again["location"] == "Manchester"
    for field, value in supplied.items():
        if field != "location":
            assert again[field] == value, field


def test_empty_legacy_fields_do_not_trigger_sample_fallbacks():
    username = unique_username()
    get_or_create_user_profile(username)
    with get_connection() as conn:
        conn.execute(
            "UPDATE user_profiles SET first_name = NULL, last_name = NULL, email = NULL, "
            "phone = NULL, resume_file_name = NULL, resume_skills_json = NULL, "
            "best_projects_json = NULL, years_of_experience = 0 WHERE username = ?",
            (username,),
        )
        conn.commit()

    profile = get_or_create_user_profile(username)
    assert profile["firstName"] == ""
    assert profile["lastName"] == ""
    assert profile["email"] == ""
    assert profile["phone"] == ""
    assert profile["resumeFileName"] == ""
    assert profile["resumeSkills"] == []
    assert profile["bestProjects"] == []
    assert profile["yearsOfExperience"] == 0


@pytest.mark.parametrize("key_style", ["camel", "snake"])
def test_explicit_empty_strings_and_zero_clear_saved_fields(key_style):
    username = unique_username()
    get_or_create_user_profile(username)
    fields = [
        ("firstName", "first_name", "Sam"),
        ("lastName", "last_name", "Chen"),
        ("workAuthorization", "work_authorization", "Authorized"),
        ("currentTitle", "current_title", "Engineer"),
        ("yearsOfExperience", "years_of_experience", 6),
        ("linkedinUrl", "linkedin_url", "https://linkedin.com/in/sam"),
        ("githubUrl", "github_url", "https://github.com/sam"),
        ("portfolioUrl", "portfolio_url", "https://example.test/sam"),
        ("leetcodeUrl", "leetcode_url", "https://leetcode.com/u/sam"),
        ("codeforcesUrl", "codeforces_url", "https://codeforces.com/profile/sam"),
        ("visaSponsorship", "visa_sponsorship", "Yes"),
        ("militaryVeteranStatus", "military_veteran_status", "Prefer not to say"),
        ("governmentEmployee", "government_employee", "Yes"),
        ("raceEthnicity", "race_ethnicity", "Prefer not to say"),
        ("disabilityStatus", "disability_status", "Prefer not to say"),
        ("resumeFileName", "resume_file_name", "resume.txt"),
        ("resumeText", "resume_text", "Resume content"),
    ]
    update_user_profile(username, {camel: value for camel, _, value in fields})
    cleared = update_user_profile(username, {
        camel if key_style == "camel" else snake: 0 if camel == "yearsOfExperience" else ""
        for camel, snake, _ in fields
    })
    for camel, _, _ in fields:
        assert cleared[camel] == (0 if camel == "yearsOfExperience" else ""), camel
