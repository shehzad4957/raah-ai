"""Extraction contracts.

`LlmExtraction` is deliberately flat and simple (strings, numbers, lists): it is what Gemini fills in under structured output.
It is NOT the domain model — `agents/extraction.py` converts it into the strict `ExtractedOpportunity`, validating every value.
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import ApiModel
from app.schemas.opportunity import ExtractedOpportunity

# ---- LLM-facing schema (snake_case, simple types, Gemini-compatible) -----------------------------------------


class LlmDocument(BaseModel):
    name: str
    quote: str | None = None


class LlmCondition(BaseModel):
    condition_type: str
    operator: str | None = None
    number_value: float | None = None
    unit: str | None = None
    out_of: float | None = None
    text_values: list[str] = Field(default_factory=list)
    levels: list[str] = Field(default_factory=list)
    description: str
    mandatory: bool = True
    any_of_group: str | None = None
    quote: str | None = None


class LlmExtraction(BaseModel):
    describes_specific_opportunity: bool
    name: str | None = None
    name_quote: str | None = None
    sponsor: str | None = None
    sponsor_quote: str | None = None
    opportunity_type: str | None = None
    opportunity_type_quote: str | None = None
    cycle_label: str | None = None
    cycle_label_quote: str | None = None
    education_levels: list[str] = Field(default_factory=list)
    education_levels_quote: str | None = None
    opens_on: str | None = None
    opens_on_quote: str | None = None
    closes_on: str | None = None
    closes_on_quote: str | None = None
    application_url: str | None = None
    application_url_quote: str | None = None
    procedure_steps: list[str] = Field(default_factory=list)
    procedure_quote: str | None = None
    participating_universities: list[str] = Field(default_factory=list)
    universities_quote: str | None = None
    required_documents: list[LlmDocument] = Field(default_factory=list)
    conditions: list[LlmCondition] = Field(default_factory=list)


# ---- Source documents and results ----------------------------------------------------------------------------


class TextSegment(ApiModel):
    locator: str | None = Field(default=None, description="Section heading or 'page N'.")
    text: str


class SourceText(ApiModel):
    """The exact text the extraction model saw. Verification matches evidence against these segments."""

    url: str
    kind: Literal["html", "pdf"]
    title: str | None = None
    segments: list[TextSegment] = Field(default_factory=list)
    truncated: bool = False
    content_hash: str | None = None
    retrieved_at: datetime | None = None
    content_type: str | None = None

    @property
    def is_empty(self) -> bool:
        return not any(s.text.strip() for s in self.segments)


class SkippedSource(ApiModel):
    url: str
    reason: str = Field(max_length=500)


class ExtractionResult(ApiModel):
    extracted: list[ExtractedOpportunity] = Field(default_factory=list)
    documents: list[SourceText] = Field(default_factory=list)
    skipped: list[SkippedSource] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    model: str | None = None
    prompt_version: str | None = None
