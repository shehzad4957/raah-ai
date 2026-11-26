from datetime import datetime

from pydantic import Field, field_validator

from app.schemas.common import ApiModel
from app.schemas.eligibility import EligibilityEvaluation
from app.schemas.enums import AgentName, StepStatus, WorkflowState
from app.schemas.opportunity import OpportunityRecord
from app.schemas.plan import ApplicationPlan
from app.schemas.profile import StudentProfile

TERMINAL_STATES = frozenset({WorkflowState.COMPLETED, WorkflowState.NEEDS_HUMAN_REVIEW, WorkflowState.FAILED, WorkflowState.NEEDS_INFO})


class RunRequest(ApiModel):
    """Sent by the .NET backend after authenticating the student. Contains no names, emails or phone numbers."""

    run_id: str = Field(min_length=1, max_length=64)
    request_text: str | None = Field(default=None, max_length=2000)
    profile: StudentProfile | None = None
    ai_processing_consent: bool
    cached_records: list[OpportunityRecord] = Field(
        default_factory=list, max_length=50,
        description="Verified records from recent runs; if fresh, the research agents are skipped.")

    @field_validator("ai_processing_consent")
    @classmethod
    def _consent_required(cls, value: bool) -> bool:
        if not value:
            raise ValueError("consent is required before student data is sent to the AI provider")
        return value


class StepEvent(ApiModel):
    """A real execution event, streamed to .NET and shown in the Agent Execution screen."""

    sequence: int = Field(ge=1)
    state: WorkflowState
    agent: AgentName
    tool: str | None = Field(default=None, max_length=100)
    input_summary: str | None = Field(default=None, max_length=1000)
    output_summary: str | None = Field(default=None, max_length=2000)
    status: StepStatus
    started_at: datetime
    duration_ms: int | None = Field(default=None, ge=0)
    source_urls: list[str] = Field(default_factory=list, max_length=50)
    error: str | None = Field(default=None, max_length=1000)


class OpportunityResult(ApiModel):
    record: OpportunityRecord
    evaluation: EligibilityEvaluation
    plan: ApplicationPlan | None = None


class FinalReport(ApiModel):
    run_id: str
    state: WorkflowState
    profile_used: StudentProfile | None = None
    results: list[OpportunityResult] = Field(default_factory=list)
    missing_profile_fields: list[str] = Field(default_factory=list)
    research_performed: bool = False
    notes: list[str] = Field(default_factory=list, description="Honest limitations of this run, e.g. sources that could not be reached.")

    @field_validator("state")
    @classmethod
    def _terminal(cls, value: WorkflowState) -> WorkflowState:
        if value not in TERMINAL_STATES:
            raise ValueError("a final report must have a terminal state")
        return value
