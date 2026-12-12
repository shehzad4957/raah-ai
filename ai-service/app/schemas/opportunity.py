from datetime import date, datetime
from typing import Annotated, Generic, Literal, TypeVar

from pydantic import Field, model_validator

from app.schemas.common import ApiModel, Number
from app.schemas.enums import (
    ConditionOperator,
    ConditionType,
    DataOrigin,
    EducationLevel,
    OpportunityType,
)
from app.schemas.verification import VerificationResult

T = TypeVar("T")


class Evidence(ApiModel):
    """A verbatim passage from an official source supporting one extracted value."""

    source_url: str = Field(max_length=2048)
    passage: str = Field(min_length=1, max_length=4000)
    locator: str | None = Field(default=None, max_length=200, description="Page number or section heading.")
    confidence: float | None = Field(default=None, ge=0, le=1)


class SourceDocument(ApiModel):
    url: str = Field(max_length=2048)
    url_hash: str = Field(pattern=r"^[0-9a-f]{64}$", description="SHA-256 of the canonical URL (computed here, stored by .NET).")
    domain: str = Field(max_length=253)
    title: str | None = Field(default=None, max_length=500)
    content_type: str | None = Field(default=None, max_length=100)
    content_hash: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    published_on: date | None = None
    retrieved_at: datetime
    reachable: bool
    failure_reason: str | None = Field(default=None, max_length=500)


# ---- Requirement values (typed, unit-aware) ------------------------------------------------------------------

NumberUnit = Literal["percent", "marks", "pkr_per_month", "years"]


class NumberValue(ApiModel):
    kind: Literal["number"] = "number"
    value: Number = Field(ge=0)
    unit: NumberUnit
    out_of: Number | None = Field(default=None, gt=0, description="Total marks the minimum refers to (marks only), e.g. 660 out of 1100.")

    @model_validator(mode="after")
    def _out_of_only_for_marks(self) -> "NumberValue":
        if self.out_of is not None and (self.unit != "marks" or self.value > self.out_of):
            raise ValueError("out_of applies only to marks and must not be below the value")
        return self


class TextSetValue(ApiModel):
    kind: Literal["text_set"] = "text_set"
    values: list[str] = Field(min_length=1, max_length=200)


class LevelSetValue(ApiModel):
    kind: Literal["level_set"] = "level_set"
    levels: list[EducationLevel] = Field(min_length=1)


ConditionValue = Annotated[NumberValue | TextSetValue | LevelSetValue, Field(discriminator="kind")]

_SET_OPERATORS = {ConditionOperator.IN, ConditionOperator.NOT_IN, ConditionOperator.EQ}

# condition type -> (allowed operators, value kind, required unit)
CONDITION_RULES: dict[ConditionType, tuple[set[ConditionOperator], str, str | None]] = {
    ConditionType.MIN_PERCENTAGE: ({ConditionOperator.GTE}, "number", "percent"),
    ConditionType.MIN_MARKS: ({ConditionOperator.GTE}, "number", "marks"),
    ConditionType.MIN_AGE: ({ConditionOperator.GTE}, "number", "years"),
    ConditionType.MAX_AGE: ({ConditionOperator.LTE}, "number", "years"),
    ConditionType.MAX_HOUSEHOLD_INCOME: ({ConditionOperator.LTE}, "number", "pkr_per_month"),
    ConditionType.EDUCATION_LEVEL: (_SET_OPERATORS, "level_set", None),
    ConditionType.NATIONALITY: (_SET_OPERATORS, "text_set", None),
    ConditionType.DOMICILE: (_SET_OPERATORS, "text_set", None),
    ConditionType.REGION: (_SET_OPERATORS, "text_set", None),
    ConditionType.DEGREE_PROGRAM: (_SET_OPERATORS, "text_set", None),
    ConditionType.UNIVERSITY: (_SET_OPERATORS, "text_set", None),
}


class ConditionNode(ApiModel):
    """A single typed comparison. 'Other' conditions carry no structured value and are always Unverifiable for the engine."""

    node_type: Literal["Condition"] = "Condition"
    condition_type: ConditionType
    operator: ConditionOperator | None = None
    value: ConditionValue | None = None
    description: str = Field(min_length=1, max_length=1000)
    is_mandatory: bool = True
    evidence: Evidence | None = None

    @model_validator(mode="after")
    def _type_matches_value(self) -> "ConditionNode":
        if self.condition_type == ConditionType.OTHER:
            if self.value is not None or self.operator is not None:
                raise ValueError("'Other' conditions must not carry a structured operator or value")
            return self
        operators, kind, unit = CONDITION_RULES[self.condition_type]
        if self.operator not in operators:
            raise ValueError(f"{self.condition_type} requires operator in {sorted(operators)}")
        if self.value is None or self.value.kind != kind:
            raise ValueError(f"{self.condition_type} requires a '{kind}' value")
        if unit is not None and isinstance(self.value, NumberValue) and self.value.unit != unit:
            raise ValueError(f"{self.condition_type} requires unit '{unit}'")
        if (self.condition_type == ConditionType.MIN_PERCENTAGE and isinstance(self.value, NumberValue)
                and self.value.value > 100):
            raise ValueError("percentage cannot exceed 100")
        return self


class GroupNode(ApiModel):
    """AND: every child must hold. OR: at least one child must hold."""

    node_type: Literal["And", "Or"]
    children: list["RequirementNode"] = Field(min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=1000)
    is_mandatory: bool = True


RequirementNode = Annotated[ConditionNode | GroupNode, Field(discriminator="node_type")]
GroupNode.model_rebuild()


def iter_conditions(node: RequirementNode):
    """Depth-first traversal of the leaf conditions in a requirement tree."""
    if isinstance(node, ConditionNode):
        yield node
    else:
        for child in node.children:
            yield from iter_conditions(child)


# ---- Extraction output (Agent 2) ------------------------------------------------------------------------------


class ExtractedField(ApiModel, Generic[T]):
    """A value plus the passage that supports it. value=None means the source does not state it; never guessed."""

    value: T | None = None
    evidence: Evidence | None = None


class RequiredDocument(ApiModel):
    name: str = Field(min_length=1, max_length=300)
    evidence: Evidence | None = None


class ExtractedOpportunity(ApiModel):
    name: ExtractedField[str]
    sponsor: ExtractedField[str]
    opportunity_type: ExtractedField[OpportunityType]
    cycle_label: ExtractedField[str] = Field(default_factory=ExtractedField[str])
    education_levels: ExtractedField[list[EducationLevel]] = Field(default_factory=ExtractedField[list[EducationLevel]])
    opens_on: ExtractedField[date] = Field(default_factory=ExtractedField[date])
    closes_on: ExtractedField[date] = Field(default_factory=ExtractedField[date])
    application_url: ExtractedField[str] = Field(default_factory=ExtractedField[str])
    procedure: ExtractedField[list[str]] = Field(default_factory=ExtractedField[list[str]])
    participating_universities: ExtractedField[list[str]] = Field(default_factory=ExtractedField[list[str]])
    required_documents: list[RequiredDocument] = Field(default_factory=list, max_length=50)
    requirements: GroupNode | None = Field(default=None, description="Root of the AND/OR requirement tree, if any requirement is stated.")
    source_urls: list[str] = Field(min_length=1, max_length=20)


# ---- Verified record (stored by .NET) --------------------------------------------------------------------------


class OpportunityCycleRecord(ApiModel):
    cycle_label: str = Field(min_length=1, max_length=50)
    target_level: EducationLevel | None = None
    opens_on: date | None = None
    closes_on: date | None = None
    application_url: str | None = Field(default=None, max_length=2048)
    procedure: list[str] = Field(default_factory=list)
    required_documents: list[RequiredDocument] = Field(default_factory=list)
    requirements: GroupNode | None = None
    data_origin: DataOrigin = DataOrigin.LIVE
    verification: VerificationResult
    # Provenance (Gate 2c): which extraction prompt produced these facts. None for records made before 2026-12-12.
    extraction_prompt_version: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _dates(self) -> "OpportunityCycleRecord":
        if self.opens_on and self.closes_on and self.closes_on < self.opens_on:
            raise ValueError("closing date cannot be before opening date")
        return self


class OpportunityRecord(ApiModel):
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=200)
    name: str = Field(min_length=1, max_length=300)
    sponsor: str = Field(min_length=1, max_length=200)
    opportunity_type: OpportunityType | None = Field(default=None, description="None when the source does not state it; never guessed.")
    country: str = "Pakistan"
    cycle: OpportunityCycleRecord
    sources: list[SourceDocument] = Field(min_length=1)
