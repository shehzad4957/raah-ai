"""Schemas of the Education Context Layer files (`ai-service/education-context/`, D-043).

Every file states its schema version, kind, review status and provenance. Unknown keys are rejected, terms are compared in
normalized form ("F.Sc" = "f sc"), and one word may carry only one meaning, so a typo or a contradictory entry stops the
service at start-up instead of silently changing an eligibility or relevance decision.
"""

import re
from datetime import date
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.common import ApiModel
from app.schemas.enums import EducationLevel, OpportunityType

_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def normalize_term(text: str) -> str:
    """'F.Sc' -> 'f sc', 'Gupis-Yasin' -> 'gupis yasin'. The same normalization the terminology lookups use."""
    return _NON_ALNUM.sub(" ", text.lower()).strip()


def _normalized_unique(values: list[str], what: str) -> list[str]:
    keys = [normalize_term(v) for v in values]
    if any(not k for k in keys):
        raise ValueError(f"{what}: empty term")
    duplicates = sorted({k for k in keys if keys.count(k) > 1})
    if duplicates:
        raise ValueError(f"{what}: listed more than once: {', '.join(duplicates)}")
    return values


class ContextFile(ApiModel):
    schema_version: Literal[1]
    review_status: Literal["draft", "reviewed"]
    reviewed_on: date | None = None
    provenance: str = Field(min_length=1)
    notes: str | None = None

    @model_validator(mode="after")
    def _reviewed_has_date(self) -> "ContextFile":
        if self.review_status == "reviewed" and self.reviewed_on is None:
            raise ValueError("reviewStatus 'reviewed' needs reviewedOn")
        return self


class LevelTerms(ApiModel):
    level: EducationLevel
    synonyms: list[str] = Field(default_factory=list)

    @field_validator("synonyms")
    @classmethod
    def _unique(cls, values: list[str]) -> list[str]:
        return _normalized_unique(values, "synonyms")


class EducationLevelsFile(ContextFile):
    kind: Literal["education-levels"]
    levels: list[LevelTerms] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_meaning_per_word(self) -> "EducationLevelsFile":
        _check_synonym_table([(t.level.value, t.synonyms) for t in self.levels], [m.value for m in EducationLevel], "level")
        return self


class TypeTerms(ApiModel):
    type: OpportunityType
    synonyms: list[str] = Field(default_factory=list)

    @field_validator("synonyms")
    @classmethod
    def _unique(cls, values: list[str]) -> list[str]:
        return _normalized_unique(values, "synonyms")


class OpportunityTypesFile(ContextFile):
    kind: Literal["opportunity-types"]
    types: list[TypeTerms] = Field(min_length=1)

    @model_validator(mode="after")
    def _one_meaning_per_word(self) -> "OpportunityTypesFile":
        _check_synonym_table([(t.type.value, t.synonyms) for t in self.types], [m.value for m in OpportunityType], "type")
        return self


def _check_synonym_table(rows: list[tuple[str, list[str]]], canonical: list[str], what: str) -> None:
    names = [name for name, _ in rows]
    if len(names) != len(set(names)):
        raise ValueError(f"each {what} may appear once")
    canonical_keys = {normalize_term(c) for c in canonical}
    owner: dict[str, str] = {}
    for name, synonyms in rows:
        for synonym in synonyms:
            key = normalize_term(synonym)
            if key in canonical_keys:  # canonical names always match first; repeating one as a synonym is dead or contradictory
                raise ValueError(f"'{synonym}' is a {what} name itself and cannot be a synonym of {name}")
            if key in owner:
                raise ValueError(f"'{synonym}' is a synonym of both {owner[key]} and {name}")
            owner[key] = name


class FieldTerms(ApiModel):
    name: str = Field(min_length=1)
    phrases: list[str] = Field(min_length=1)

    @field_validator("phrases")
    @classmethod
    def _phrases(cls, values: list[str]) -> list[str]:
        _normalized_unique(values, "phrases")
        for value in values:
            key = normalize_term(value)
            if " " not in key and len(key) < 3:
                raise ValueError(f"single-word phrase '{value}' is too short; two-letter words match ordinary English")
        return values


class FieldsFile(ContextFile):
    kind: Literal["fields"]
    fields: list[FieldTerms] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique(self) -> "FieldsFile":
        names = [f.name for f in self.fields]
        if len(names) != len(set(names)):
            raise ValueError("field names must be unique")
        _normalized_unique([p for f in self.fields for p in f.phrases], "phrases across fields")
        return self


class StudyStagesFile(ContextFile):
    kind: Literal["study-stages"]
    undergraduate_phrases: list[str] = Field(min_length=1)
    postgraduate_phrases: list[str] = Field(min_length=1)
    completed_levels_meaning_postgraduate: list[EducationLevel] = Field(min_length=1)

    @model_validator(mode="after")
    def _disjoint(self) -> "StudyStagesFile":
        _normalized_unique(self.undergraduate_phrases + self.postgraduate_phrases, "stage phrases")
        return self


class PlaceAlias(ApiModel):
    alias: str = Field(min_length=1)
    canonical: str = Field(min_length=1)


class PlaceAliasesFile(ContextFile):
    kind: Literal["place-aliases"]
    aliases: list[PlaceAlias] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> "PlaceAliasesFile":
        _normalized_unique([a.alias for a in self.aliases], "aliases")
        return self


class RegionFile(ContextFile):
    kind: Literal["region"]
    name: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    districts: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique(self) -> "RegionFile":
        _normalized_unique([self.name, *self.aliases, *self.districts], f"names in region {self.name}")
        return self


class NeverInferred(ApiModel):
    id: str = Field(pattern=r"^[a-z0-9-]+$")
    rule: str = Field(min_length=1)
    decision: str = Field(pattern=r"^D-\d{3}$")
    enforced_by: list[str] = Field(min_length=1)


class OperationalPoliciesFile(ContextFile):
    kind: Literal["operational-policies"]
    freshness_days: int = Field(ge=1, le=90)
    max_documents_per_run: int = Field(ge=1, le=20)
    never_inferred: list[NeverInferred] = Field(default_factory=list)

    @model_validator(mode="after")
    def _unique_ids(self) -> "OperationalPoliciesFile":
        ids = [r.id for r in self.never_inferred]
        if len(ids) != len(set(ids)):
            raise ValueError("neverInferred ids must be unique")
        return self
