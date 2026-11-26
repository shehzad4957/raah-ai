from pydantic import Field

from app.schemas.common import ApiModel
from app.schemas.enums import ConditionOutcome, ConditionType, EligibilityClassification
from app.schemas.opportunity import Evidence


class ConditionResult(ApiModel):
    description: str = Field(max_length=1000)
    condition_type: ConditionType
    outcome: ConditionOutcome
    is_mandatory: bool
    actual_value: str | None = Field(default=None, max_length=500)
    expected_value: str | None = Field(default=None, max_length=500)
    explanation: str = Field(max_length=1000)
    evidence: Evidence | None = None


class EligibilityEvaluation(ApiModel):
    """Produced only by the deterministic engine. The explanation is templated from the results, not generated."""

    opportunity_slug: str
    cycle_label: str
    classification: EligibilityClassification
    matched: list[ConditionResult] = Field(default_factory=list)
    failed: list[ConditionResult] = Field(default_factory=list)
    missing: list[ConditionResult] = Field(default_factory=list)
    missing_profile_fields: list[str] = Field(default_factory=list)
    explanation: str = Field(max_length=4000)
    engine_version: str = Field(max_length=20)


class EligibilityReport(ApiModel):
    evaluations: list[EligibilityEvaluation] = Field(default_factory=list)
    missing_profile_fields: list[str] = Field(default_factory=list, description="Union across opportunities: what to ask the student.")
