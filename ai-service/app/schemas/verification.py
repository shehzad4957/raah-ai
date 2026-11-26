from datetime import datetime

from pydantic import Field

from app.schemas.common import ApiModel
from app.schemas.enums import VerificationCheckName, VerificationStatus


class VerificationCheck(ApiModel):
    """Outcome of one deterministic check. `field` names the extracted field the check concerns, if any."""

    check: VerificationCheckName
    passed: bool
    detail: str = Field(max_length=1000)
    field: str | None = Field(default=None, max_length=100)


class VerificationResult(ApiModel):
    """Status is derived from the checks by deterministic rules (Phase 6) — never set by an LLM."""

    status: VerificationStatus
    checks: list[VerificationCheck] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    checked_at: datetime
