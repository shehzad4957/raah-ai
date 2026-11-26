from pydantic import Field

from app.schemas.common import ApiModel
from app.schemas.opportunity import ExtractedOpportunity, OpportunityRecord


class VerifiedOpportunity(ApiModel):
    record: OpportunityRecord
    extracted: ExtractedOpportunity | None = Field(default=None, description="None for records reused from an earlier run.")


class VerificationReport(ApiModel):
    opportunities: list[VerifiedOpportunity] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
