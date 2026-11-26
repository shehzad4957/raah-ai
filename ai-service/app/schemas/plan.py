from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.common import ApiModel
from app.schemas.enums import TaskOrigin
from app.schemas.opportunity import Evidence


class ApplicationTask(ApiModel):
    title: str = Field(min_length=1, max_length=300)
    detail: str | None = Field(default=None, max_length=2000)
    due_on: date | None = None
    origin: TaskOrigin
    evidence: Evidence | None = None

    @model_validator(mode="after")
    def _official_needs_evidence(self) -> "ApplicationTask":
        # "Official" is a claim about the source; without a supporting passage it must be labelled a suggestion.
        if self.origin == TaskOrigin.OFFICIAL and self.evidence is None:
            raise ValueError("official tasks must cite source evidence")
        return self


class LlmPlanText(BaseModel):
    """What Gemini may write: wording only. Validated by code before use (see agents/planning.py)."""

    summary: str = Field(max_length=1500)
    suggested_steps: list[str] = Field(default_factory=list, max_length=5)


PLAN_DISCLAIMER = ("RAAH does not submit applications. Apply yourself through the official channel. Final eligibility and selection "
                   "are decided by the sponsoring organisation.")


class ApplicationPlan(ApiModel):
    """Guidance only. The student submits the application through the official channel; RAAH never submits."""

    opportunity_slug: str
    cycle_label: str
    summary: str = Field(max_length=4000)
    summary_source: Literal["template", "ai"] = "template"
    official_application_url: str | None = Field(default=None, max_length=2048)
    official_source_url: str = Field(max_length=2048)
    deadline: date | None = None
    tasks: list[ApplicationTask] = Field(default_factory=list, max_length=50)
    disclaimer: str = PLAN_DISCLAIMER


class PlanningReport(ApiModel):
    plans: list[ApplicationPlan] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    prompt_version: str | None = None
