from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.enums import AgentName, StepStatus, TaskOrigin, WorkflowState
from app.schemas.execution import FinalReport, RunRequest, StepEvent
from app.schemas.opportunity import Evidence, ExtractedField, ExtractedOpportunity
from app.schemas.plan import ApplicationTask

EVIDENCE = Evidence(source_url="https://www.doecgb.gov.pk/nominations/general/criteria", passage="Candidates must hold GB domicile.")


def test_run_request_requires_explicit_consent() -> None:
    with pytest.raises(ValidationError):
        RunRequest(run_id="r1", request_text="Find scholarships", ai_processing_consent=False)
    assert RunRequest(run_id="r1", request_text="Find scholarships", ai_processing_consent=True).ai_processing_consent


def test_final_report_must_be_terminal() -> None:
    with pytest.raises(ValidationError):
        FinalReport(run_id="r1", state=WorkflowState.DISCOVERY_RUNNING)
    assert FinalReport(run_id="r1", state=WorkflowState.NEEDS_HUMAN_REVIEW).state == WorkflowState.NEEDS_HUMAN_REVIEW


def test_official_task_must_cite_evidence_but_suggestions_need_not() -> None:
    with pytest.raises(ValidationError):
        ApplicationTask(title="Attach domicile certificate", origin=TaskOrigin.OFFICIAL)
    assert ApplicationTask(title="Attach domicile certificate", origin=TaskOrigin.OFFICIAL, evidence=EVIDENCE).evidence
    assert ApplicationTask(title="Start collecting documents early", origin=TaskOrigin.SUGGESTED).evidence is None


def test_extracted_opportunity_keeps_unknown_fields_null_and_requires_sources() -> None:
    extracted = ExtractedOpportunity(
        name=ExtractedField[str](value="General Nominations", evidence=EVIDENCE),
        sponsor=ExtractedField[str](value="DOEC GB", evidence=EVIDENCE),
        opportunity_type=ExtractedField(),
        source_urls=[EVIDENCE.source_url],
    )
    assert extracted.closes_on.value is None and extracted.closes_on.evidence is None
    assert extracted.requirements is None

    with pytest.raises(ValidationError):
        ExtractedOpportunity(name=ExtractedField(), sponsor=ExtractedField(), opportunity_type=ExtractedField(), source_urls=[])


def test_step_event_serializes_camel_case_for_dotnet() -> None:
    event = StepEvent(sequence=1, state=WorkflowState.DISCOVERY_RUNNING, agent=AgentName.DISCOVERY, tool="fetch_official_page",
                      status=StepStatus.SUCCEEDED, started_at=datetime(2026, 11, 23, tzinfo=UTC), duration_ms=120)

    wire = event.model_dump(by_alias=True, mode="json")

    assert wire["state"] == "DiscoveryRunning" and wire["agent"] == "Discovery"
    assert wire["durationMs"] == 120 and wire["sourceUrls"] == []


def test_step_event_rejects_non_positive_sequence_and_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        StepEvent(sequence=0, state=WorkflowState.FAILED, agent=AgentName.ORCHESTRATOR, status=StepStatus.FAILED,
                  started_at=datetime.now(UTC))
    with pytest.raises(ValidationError):
        StepEvent.model_validate({"sequence": 1, "state": "Failed", "agent": "Orchestrator", "status": "Failed",
                                  "startedAt": "2026-11-23T00:00:00Z", "secret": "x"})
