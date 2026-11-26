from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import ApiModel, Number
from app.schemas.enums import EducationLevel

# A stated percentage may differ from marks-derived percentage by rounding on certificates; beyond this it is flagged, not corrected.
PERCENTAGE_TOLERANCE = Decimal("0.5")


def percentage_from_marks(obtained: int, total: int) -> Decimal:
    """Exact percentage rounded half-up to 2 decimals, e.g. 814/1100 -> 74.00."""
    if total <= 0:
        raise ValueError("total marks must be positive")
    if obtained < 0 or obtained > total:
        raise ValueError("obtained marks must be between 0 and total marks")
    return (Decimal(obtained) * 100 / Decimal(total)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class AcademicRecord(ApiModel):
    """One qualification. Marks and CGPA are different measures and are never converted into each other here."""

    level: EducationLevel
    board: str | None = Field(default=None, max_length=150)
    passing_year: int | None = Field(default=None, ge=1950, le=2100)
    obtained_marks: int | None = Field(default=None, ge=0)
    total_marks: int | None = Field(default=None, gt=0)
    percentage: Number | None = Field(default=None, ge=0, le=100)
    cgpa: Number | None = Field(default=None, ge=0)
    cgpa_scale: Number | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _consistent(self) -> "AcademicRecord":
        if (self.obtained_marks is None) != (self.total_marks is None):
            raise ValueError("obtained and total marks must be provided together")
        if self.obtained_marks is not None and self.total_marks is not None and self.obtained_marks > self.total_marks:
            raise ValueError("obtained marks cannot exceed total marks")
        if self.cgpa is not None and (self.cgpa_scale is None or self.cgpa > self.cgpa_scale):
            raise ValueError("cgpa requires a cgpa scale and cannot exceed it")
        return self

    @property
    def marks_percentage(self) -> Decimal | None:
        if self.obtained_marks is None or self.total_marks is None:
            return None
        return percentage_from_marks(self.obtained_marks, self.total_marks)

    @property
    def effective_percentage(self) -> Decimal | None:
        """Marks-derived percentage when marks are known (authoritative), otherwise the stated percentage."""
        return self.marks_percentage if self.marks_percentage is not None else self.percentage

    @property
    def percentage_inconsistent(self) -> bool:
        derived = self.marks_percentage
        return derived is not None and self.percentage is not None and abs(derived - self.percentage) > PERCENTAGE_TOLERANCE


class StudentProfile(ApiModel):
    """Everything optional: unknown values make conditions 'Missing', never assumed."""

    region: str | None = Field(default=None, max_length=100)
    district: str | None = Field(default=None, max_length=100)
    domicile: str | None = Field(default=None, max_length=100)
    nationality: str | None = Field(default=None, max_length=60)
    education_level: EducationLevel | None = None
    desired_degree: str | None = Field(default=None, max_length=200)
    target_institution: str | None = Field(default=None, max_length=150)
    household_monthly_income_pkr: Number | None = Field(default=None, ge=0)
    date_of_birth: date | None = None
    academic_records: list[AcademicRecord] = Field(default_factory=list, max_length=10)

    @field_validator("academic_records")
    @classmethod
    def _unique_levels(cls, records: list[AcademicRecord]) -> list[AcademicRecord]:
        levels = [r.level for r in records]
        if len(levels) != len(set(levels)):
            raise ValueError("only one academic record per education level")
        return records

    @field_validator("date_of_birth")
    @classmethod
    def _not_future(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("date of birth cannot be in the future")
        return value

    def record_for(self, level: EducationLevel) -> AcademicRecord | None:
        return next((r for r in self.academic_records if r.level == level), None)

    def age_on(self, reference: date) -> int | None:
        """Completed years on the reference date (a birthday on that date counts)."""
        if self.date_of_birth is None:
            return None
        dob = self.date_of_birth
        return reference.year - dob.year - ((reference.month, reference.day) < (dob.month, dob.day))
