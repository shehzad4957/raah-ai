import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.enums import EducationLevel
from app.schemas.profile import AcademicRecord, StudentProfile, percentage_from_marks


@pytest.mark.parametrize(
    ("obtained", "total", "expected"),
    [
        (814, 1100, Decimal("74.00")),  # demo scenario
        (1, 3, Decimal("33.33")),
        (2, 3, Decimal("66.67")),
        (1, 8, Decimal("12.50")),
        (1001, 2000, Decimal("50.05")),
        (0, 1100, Decimal("0.00")),
        (1100, 1100, Decimal("100.00")),
    ],
)
def test_percentage_from_marks_is_exact_and_rounds_half_up(obtained: int, total: int, expected: Decimal) -> None:
    assert percentage_from_marks(obtained, total) == expected


@pytest.mark.parametrize(("obtained", "total"), [(1200, 1100), (-1, 1100), (10, 0)])
def test_percentage_from_marks_rejects_impossible_marks(obtained: int, total: int) -> None:
    with pytest.raises(ValueError):
        percentage_from_marks(obtained, total)


def test_marks_must_be_given_together_and_be_consistent() -> None:
    with pytest.raises(ValidationError):
        AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=814)
    with pytest.raises(ValidationError):
        AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=1200, total_marks=1100)


def test_marks_derived_percentage_is_authoritative_and_inconsistency_is_flagged() -> None:
    consistent = AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=814, total_marks=1100, percentage=Decimal("74"))
    inconsistent = AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=814, total_marks=1100, percentage=Decimal("80"))
    stated_only = AcademicRecord(level=EducationLevel.INTERMEDIATE, percentage=Decimal("74"))

    assert consistent.effective_percentage == Decimal("74.00") and not consistent.percentage_inconsistent
    assert inconsistent.effective_percentage == Decimal("74.00") and inconsistent.percentage_inconsistent
    assert stated_only.effective_percentage == Decimal("74") and not stated_only.percentage_inconsistent


def test_cgpa_requires_scale_and_cannot_exceed_it() -> None:
    with pytest.raises(ValidationError):
        AcademicRecord(level=EducationLevel.BACHELORS, cgpa=Decimal("3.2"))
    with pytest.raises(ValidationError):
        AcademicRecord(level=EducationLevel.BACHELORS, cgpa=Decimal("4.2"), cgpa_scale=Decimal("4.0"))
    assert AcademicRecord(level=EducationLevel.BACHELORS, cgpa=Decimal("3.2"), cgpa_scale=Decimal("4.0")).cgpa == Decimal("3.2")


def test_one_record_per_level() -> None:
    record = AcademicRecord(level=EducationLevel.INTERMEDIATE, percentage=Decimal("70"))
    with pytest.raises(ValidationError):
        StudentProfile(academic_records=[record, record])


@pytest.mark.parametrize(
    ("dob", "reference", "age"),
    [
        (date(2008, 5, 10), date(2026, 5, 9), 17),
        (date(2008, 5, 10), date(2026, 5, 10), 18),  # birthday on the reference date counts
        (date(2008, 2, 29), date(2026, 2, 28), 17),  # leap-day birthday not yet reached
        (date(2008, 2, 29), date(2026, 3, 1), 18),
    ],
)
def test_age_on_reference_date(dob: date, reference: date, age: int) -> None:
    assert StudentProfile(date_of_birth=dob).age_on(reference) == age


def test_unknown_age_stays_unknown() -> None:
    assert StudentProfile().age_on(date(2026, 1, 1)) is None


def test_future_date_of_birth_rejected() -> None:
    with pytest.raises(ValidationError):
        StudentProfile(date_of_birth=date.today() + timedelta(days=1))


def test_demo_profile_round_trips_as_camel_case_json_with_numeric_values() -> None:
    profile = StudentProfile.model_validate(
        {
            "region": "Gilgit-Baltistan",
            "district": "Ghanche",
            "nationality": "Pakistani",
            "educationLevel": "Intermediate",
            "desiredDegree": "BS Computer Science",
            "householdMonthlyIncomePkr": 50000,
            "academicRecords": [{"level": "Intermediate", "obtainedMarks": 814, "totalMarks": 1100, "percentage": 74}],
        }
    )

    wire = json.loads(profile.model_dump_json(by_alias=True, exclude_none=True))

    assert wire["householdMonthlyIncomePkr"] == 50000.0
    assert wire["academicRecords"][0]["percentage"] == 74.0
    assert profile.record_for(EducationLevel.INTERMEDIATE).effective_percentage == Decimal("74.00")


def test_unknown_fields_are_rejected() -> None:
    with pytest.raises(ValidationError):
        StudentProfile.model_validate({"region": "Gilgit-Baltistan", "fullName": "should not be sent"})
