"""Model-written type/level words. Values in the first cases are the exact ones that produced 'unknown value' notes in the
real 2026-11-24 run."""

import pytest

from app.agents.profile_parser import LlmProfile, to_profile
from app.schemas.enum_text import parse_education_level, parse_opportunity_type
from app.schemas.enums import EducationLevel as L, OpportunityType as T


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("scholarship", T.SCHOLARSHIP), ("Nomination", T.ADMISSION), ("Nominations", T.ADMISSION), ("admission", T.ADMISSION),
        ("Scholarship", T.SCHOLARSHIP), ("SCHOLARSHIPS", T.SCHOLARSHIP), ("Admissions", T.ADMISSION),
        ("Reserved seats", T.ADMISSION), ("quota seats", T.ADMISSION), ("Stipend", T.SCHOLARSHIP),
        ("fellowship", T.FELLOWSHIP), ("Grants", T.GRANT), ("internships", T.INTERNSHIP), ("Training", T.TRAINING),
        ("loan", None), ("", None), (None, None), ("scholarship program", None),  # unknown stays unknown
    ],
)
def test_opportunity_type_words(text: str | None, expected: T | None) -> None:
    assert parse_opportunity_type(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Intermediate", L.INTERMEDIATE), ("intermediate", L.INTERMEDIATE), ("HSSC", L.INTERMEDIATE), ("F.Sc", L.INTERMEDIATE),
        ("FSc", L.INTERMEDIATE), ("A-Level", L.INTERMEDIATE), ("I.Com", L.INTERMEDIATE), ("matric", L.MATRIC), ("SSC", L.MATRIC),
        ("bachelors", L.BACHELORS), ("Bachelor", L.BACHELORS), ("BS", L.BACHELORS), ("Masters", L.MASTERS), ("M.Phil", L.MPHIL),
        ("mphil", L.MPHIL), ("Ph.D", L.PHD), ("phd", L.PHD), ("doctorate", L.PHD), ("diploma", L.DIPLOMA),
        ("undergraduate", None), ("Grade 9", None), ("", None), (None, None),
    ],
)
def test_education_level_words(text: str | None, expected: L | None) -> None:
    assert parse_education_level(text) == expected


def test_profile_parser_accepts_lower_case_levels() -> None:
    profile, notes = to_profile(LlmProfile(education_level="intermediate", academic_level="fsc", obtained_marks=775, total_marks=1100))
    assert profile.education_level == L.INTERMEDIATE
    assert profile.academic_records[0].level == L.INTERMEDIATE
    assert notes == []
