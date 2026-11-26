"""Natural-language request → StudentProfile (orchestrator step PROFILE_VALIDATION).

Gemini fills a flat schema; code validates every value and drops invalid ones with notes. A structured profile sent by the
backend always takes precedence over values parsed from text.
"""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from pydantic import BaseModel, ValidationError

from app.llm.structured import StructuredLlm
from app.schemas.enum_text import parse_education_level
from app.schemas.enums import EducationLevel
from app.schemas.profile import AcademicRecord, StudentProfile

PROMPT_VERSION = "profile.v2"
PROMPT_FILE = Path(__file__).resolve().parents[2] / "prompts" / f"{PROMPT_VERSION}.md"
BEGIN, END = "BEGIN_UNTRUSTED_REQUEST", "END_UNTRUSTED_REQUEST"
_MARKER = re.compile(r"(BEGIN|END)_UNTRUSTED_REQUEST", re.IGNORECASE)


class LlmProfile(BaseModel):
    region: str | None = None
    district: str | None = None
    domicile: str | None = None
    nationality: str | None = None
    education_level: str | None = None
    academic_level: str | None = None
    obtained_marks: float | None = None
    total_marks: float | None = None
    percentage: float | None = None
    desired_degree: str | None = None
    target_institution: str | None = None
    household_monthly_income_pkr: float | None = None


def _level(value: str | None, notes: list[str], field: str) -> EducationLevel | None:
    if not value:
        return None
    level = parse_education_level(value)
    if level is None:
        notes.append(f"{field}: '{value[:30]}' is not a recognised education level; ignored")
    return level


def _decimal(value: float | None) -> Decimal | None:
    try:
        return None if value is None else Decimal(str(value))
    except InvalidOperation:
        return None


def to_profile(raw: LlmProfile) -> tuple[StudentProfile, list[str]]:
    notes: list[str] = []
    level = _level(raw.education_level, notes, "education_level")
    academic_level = _level(raw.academic_level, notes, "academic_level") or level
    records: list[AcademicRecord] = []
    if academic_level and (raw.obtained_marks is not None or raw.percentage is not None):
        both_marks = raw.obtained_marks is not None and raw.total_marks is not None
        try:
            records.append(AcademicRecord(
                level=academic_level,
                obtained_marks=int(raw.obtained_marks) if both_marks else None,
                total_marks=int(raw.total_marks) if both_marks else None,
                percentage=_decimal(raw.percentage),
            ))
        except (ValidationError, ValueError):
            notes.append("stated marks are inconsistent (for example obtained above total); not used")

    fields = {
        "region": raw.region, "district": raw.district, "domicile": raw.domicile, "nationality": raw.nationality,
        "education_level": level, "desired_degree": raw.desired_degree, "target_institution": raw.target_institution,
        "household_monthly_income_pkr": _decimal(raw.household_monthly_income_pkr),
    }
    profile = StudentProfile(academic_records=records)
    for name, value in fields.items():
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        try:
            profile = StudentProfile.model_validate({**profile.model_dump(), name: value})
        except ValidationError:
            notes.append(f"{name}: value rejected by validation")
    return profile, notes


def merge(structured: StudentProfile | None, parsed: StudentProfile | None) -> StudentProfile | None:
    """Structured values win; parsed text only fills gaps."""
    if structured is None or parsed is None:
        return structured or parsed
    data = parsed.model_dump()
    data.update({k: v for k, v in structured.model_dump().items() if v not in (None, [])})
    return StudentProfile.model_validate(data)


_LEVEL_ORDER = list(EducationLevel)


def highest_record_level(profile: StudentProfile) -> EducationLevel | None:
    levels = [r.level for r in profile.academic_records]
    return max(levels, key=_LEVEL_ORDER.index) if levels else None


def complete(profile: StudentProfile | None) -> StudentProfile | None:
    """An unstated education level is the highest level the student has a result for (a result proves the level was passed)."""
    if profile is None or profile.education_level is not None:
        return profile
    highest = highest_record_level(profile)
    return profile if highest is None else profile.model_copy(update={"education_level": highest})


def critical_missing(profile: StudentProfile | None) -> list[str]:
    """Without these, no meaningful or relevant search is possible; the run stops and asks the student.

    'desiredDegree' is required so results can be limited to the student's field (a CS student must not get MBBS seats).
    'educationLevelMismatch' means the stated level differs from the highest result, e.g. 'Bachelors' with only an Intermediate
    result; evaluating either value could produce a false eligible, so the student must correct it.
    """
    if profile is None:
        return ["academicRecords", "region", "desiredDegree"]
    missing: list[str] = []
    if not any(r.effective_percentage is not None or r.cgpa is not None for r in profile.academic_records):
        missing.append("academicRecords")
    if not (profile.region or profile.domicile or profile.district):
        missing.append("region")
    if not (profile.desired_degree and profile.desired_degree.strip()):
        missing.append("desiredDegree")
    highest = highest_record_level(profile)
    if profile.education_level is not None and highest is not None and profile.education_level != highest:
        missing.append("educationLevelMismatch")
    return missing


async def parse_request(text: str, llm: StructuredLlm) -> tuple[StudentProfile, list[str]]:
    prompt = f"{BEGIN}\n{_MARKER.sub('[marker removed]', text)}\n{END}\n\nExtract the profile fields."
    raw = await llm.generate(name="profile_parser", instruction=PROMPT_FILE.read_text(encoding="utf-8"), prompt=prompt,
                             schema=LlmProfile)
    return to_profile(raw)
