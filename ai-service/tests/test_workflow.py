import asyncio
import json
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents.orchestrator import execute_run
from app.agents.profile_parser import LlmProfile, critical_missing, merge, to_profile
from app.config import Settings
from app.main import create_app
from app.schemas.discovery import DiscoveredSource
from app.schemas.enums import AgentName, EducationLevel, EligibilityClassification as C, StepStatus, VerificationStatus, WorkflowState as S
from app.schemas.execution import RunRequest
from app.schemas.extraction import LlmCondition, LlmDocument, LlmExtraction
from app.schemas.plan import LlmPlanText
from app.schemas.profile import AcademicRecord, StudentProfile
from app.sources.registry import get_registry
from app.tools.safe_fetch import FetchPolicy, SafeFetcher
from app.workflow.events import StepRecorder
from app.workflow.runner import WorkflowDeps, WorkflowLimits, select_for_extraction
from tests.test_discovery import fixture_site

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
KEY = "k" * 32
PROFILE = StudentProfile(region="Gilgit-Baltistan", district="Ghanche", domicile="Ghanche", nationality="Pakistani",
                         education_level=EducationLevel.INTERMEDIATE, desired_degree="BS Computer Science",
                         academic_records=[AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=814, total_marks=1100)])

GENERAL = LlmExtraction(
    describes_specific_opportunity=True,
    name="Nominations Against BS General Seats", name_quote="Eligibility Criteria for Nominations Against BS General Seats",
    required_documents=[LlmDocument(name="Attested certificates", quote="Certificates/Transcript/Degrees to be attached must be attested")],
    conditions=[
        LlmCondition(condition_type="Domicile", operator="In", text_values=["Gilgit-Baltistan"],
                     description="Applicant must be a citizen of Gilgit-Baltistan", quote="Applicant must be a citizen of Gilgit-Baltistan"),
        LlmCondition(condition_type="Other", description="University criteria apply",
                     quote="Eligibility criteria will be same as set by the relevant universities."),
    ],
)


class RoutingLlm:
    """Fake model: answers by requested schema; extraction succeeds only for the general-criteria page."""

    model_name = "fake"

    def __init__(self, delay: float = 0.0) -> None:
        self.delay = delay
        self.calls: list[str] = []

    async def generate(self, *, name, instruction, prompt, schema):  # type: ignore[no-untyped-def]
        self.calls.append(schema.__name__)
        if self.delay:
            await asyncio.sleep(self.delay)
        if schema is LlmExtraction:
            return GENERAL if "Source URL: https://www.doecgb.gov.pk/nominations/general/criteria" in prompt \
                else LlmExtraction(describes_specific_opportunity=False)
        if schema is LlmPlanText:
            return LlmPlanText(summary="Confirm the university criteria and keep your documents ready.")
        if schema is LlmProfile:
            return LlmProfile(region="Gilgit-Baltistan", district="Ghanche", education_level="Intermediate",
                              obtained_marks=814, total_marks=1100, desired_degree="BS Computer Science")
        raise AssertionError(schema)


class CountingTransport(httpx.MockTransport):
    def __init__(self, handler) -> None:  # type: ignore[no-untyped-def]
        self.count = 0

        def counted(request: httpx.Request) -> httpx.Response:
            self.count += 1
            return handler(request)

        super().__init__(counted)


def make_deps(llm=None, handler=fixture_site, limits: WorkflowLimits | None = None):  # type: ignore[no-untyped-def]
    transport = CountingTransport(handler)
    client = httpx.AsyncClient(transport=transport)

    async def resolver(host: str) -> list[str]:
        return ["111.68.100.163"]

    async def no_sleep(_: float) -> None:
        return None

    fetcher = SafeFetcher(get_registry(), client, FetchPolicy(retries=0), resolver=resolver, sleep=no_sleep)
    deps = WorkflowDeps(registry=get_registry(), fetcher=fetcher, llm=llm, now=lambda: NOW, limits=limits or WorkflowLimits())
    return deps, transport


def run(request: RunRequest, deps: WorkflowDeps):  # type: ignore[no-untyped-def]
    recorder = StepRecorder()
    return asyncio.run(execute_run(request, deps, recorder)), recorder


def request(**kwargs) -> RunRequest:  # type: ignore[no-untyped-def]
    return RunRequest(run_id="run-1", ai_processing_consent=True, **({"profile": PROFILE} | kwargs))


# ---- full workflow through the ADK Runner ---------------------------------------------------------------------


def test_full_run_through_adk_produces_evidence_backed_results() -> None:
    deps, _ = make_deps(RoutingLlm())

    report, recorder = run(request(), deps)

    assert report.state == S.COMPLETED and report.research_performed
    assert len(report.results) == 1
    result = report.results[0]
    assert result.record.name == "Nominations Against BS General Seats"
    assert result.record.cycle.verification.status == VerificationStatus.VERIFIED
    assert result.evaluation.classification == C.POTENTIALLY_ELIGIBLE  # domicile met, university criteria to confirm
    assert result.plan is not None and result.plan.summary_source == "ai"
    states = list(dict.fromkeys(e.state for e in recorder.events))
    assert states == [S.PROFILE_VALIDATION, S.DISCOVERY_RUNNING, S.EXTRACTION_RUNNING, S.VERIFICATION_RUNNING,
                      S.ELIGIBILITY_RUNNING, S.PLANNING_RUNNING, S.COMPLETED]
    agents = {e.agent for e in recorder.events}
    assert agents == {AgentName.ORCHESTRATOR, AgentName.DISCOVERY, AgentName.EXTRACTION, AgentName.VERIFICATION,
                      AgentName.ELIGIBILITY, AgentName.PLANNING}


def test_without_gemini_the_run_is_honest_about_what_it_could_not_do() -> None:
    deps, _ = make_deps(None)

    report, _ = run(request(request_text="I am from Ghanche"), deps)

    assert report.state == S.COMPLETED and report.results == []
    assert any("not interpreted" in n for n in report.notes)
    assert any("Structured extraction was not performed" in n for n in report.notes)
    assert any("No opportunity could be extracted" in n for n in report.notes)


def test_missing_critical_information_stops_before_any_research() -> None:
    deps, transport = make_deps(None)
    incomplete = PROFILE.model_copy(update={"academic_records": []})

    report, recorder = run(request(profile=incomplete), deps)

    assert report.state == S.NEEDS_INFO and report.missing_profile_fields == ["academicRecords"]
    assert transport.count == 0 and not report.research_performed
    assert recorder.events[-1].tool == "finish"


def test_natural_language_request_is_parsed_and_merged_with_the_saved_profile() -> None:
    deps, _ = make_deps(RoutingLlm())
    saved = StudentProfile(domicile="Ghanche")  # structured value wins; text fills the gaps

    report, _ = run(request(profile=saved, request_text="I am from Ghanche, GB. 814/1100 in FSc. I want BS Computer Science."), deps)

    used = report.profile_used
    assert used.domicile == "Ghanche" and used.region == "Gilgit-Baltistan"
    assert used.record_for(EducationLevel.INTERMEDIATE).effective_percentage == Decimal("74.00")
    assert report.state == S.COMPLETED


def test_fresh_cached_records_skip_research_and_stale_ones_do_not() -> None:
    first, _ = run(request(), make_deps(RoutingLlm())[0])
    cached = [r.record for r in first.results]

    deps, transport = make_deps(RoutingLlm())
    reused, recorder = run(request(cached_records=cached), deps)
    assert transport.count == 0 and not reused.research_performed
    assert reused.results[0].evaluation.classification == C.POTENTIALLY_ELIGIBLE
    assert any(e.tool == "plan_research" and e.status == StepStatus.SKIPPED for e in recorder.events)

    stale = [r.model_copy(update={"sources": [s.model_copy(update={"retrieved_at": NOW - timedelta(days=30)}) for s in r.sources]})
             for r in cached]
    deps, transport = make_deps(RoutingLlm())
    refreshed, _ = run(request(cached_records=stale), deps)
    assert refreshed.research_performed and transport.count > 0


def test_unreachable_sources_fail_the_run_honestly() -> None:
    deps, _ = make_deps(RoutingLlm(), handler=lambda r: httpx.Response(503))

    report, _ = run(request(), deps)

    assert report.state == S.FAILED and any("No official source could be reached" in n for n in report.notes)


def test_agent_timeout_is_recorded_and_ends_the_run() -> None:
    deps, _ = make_deps(RoutingLlm(delay=0.5), limits=WorkflowLimits(agent_timeout_seconds=0.2))

    report, recorder = run(request(), deps)

    assert report.state == S.FAILED
    assert any(e.tool == "timeout" and e.status == StepStatus.FAILED for e in recorder.events)


def test_needs_review_records_escalate_the_run() -> None:
    llm = RoutingLlm()
    original = llm.generate

    async def unverifiable(*, name, instruction, prompt, schema):  # type: ignore[no-untyped-def]
        result = await original(name=name, instruction=instruction, prompt=prompt, schema=schema)
        return result.model_copy(update={"sponsor": "DOEC", "sponsor_quote": None}) if schema is LlmExtraction and \
            result.describes_specific_opportunity else result

    llm.generate = unverifiable  # type: ignore[method-assign]
    report, _ = run(request(), make_deps(llm)[0])

    assert report.state == S.NEEDS_HUMAN_REVIEW and report.results[0].evaluation.classification == C.UNVERIFIED


def test_selection_skips_list_pages_and_shares_budget_across_sources() -> None:
    def c(url: str, source: str, score: int) -> DiscoveredSource:
        return DiscoveredSource(url=url, source_id=source, is_pdf=False, found_via="link", score=score)

    selected = select_for_extraction([
        c("https://www.doecgb.gov.pk/sitedownloads", "doec-gb", 20),
        c("https://www.doecgb.gov.pk/nominations/general/criteria", "doec-gb", 9),
        c("https://www.doecgb.gov.pk/nominations/medical/criteria", "doec-gb", 9),
        c("https://www.hec.gov.pk/english/HECAnnouncements/Pages/Announcements.aspx", "hec", 10),
        c("https://www.hec.gov.pk//english/HECAnnouncements/Pages/CW-Scholarship.aspx", "hec", 3),
    ], limit=2)

    assert {s.url for s in selected} == {"https://www.doecgb.gov.pk/nominations/general/criteria",
                                         "https://www.hec.gov.pk//english/HECAnnouncements/Pages/CW-Scholarship.aspx"}


# ---- profile parsing --------------------------------------------------------------------------------------------


def test_profile_parsing_never_invents_or_copies_domicile_and_drops_invalid_values() -> None:
    # 'Grade 9' is not a level (FSc is: it maps to Intermediate since 2026-11-24).
    profile, notes = to_profile(LlmProfile(region="Gilgit-Baltistan", district="Ghanche", education_level="Grade 9",
                                           obtained_marks=1200, total_marks=1100))

    assert profile.domicile is None and profile.region == "Gilgit-Baltistan"
    assert profile.academic_records == []
    assert any("not a recognised education level" in n for n in notes)
    # desiredDegree became required on 2026-11-24 (results must be limited to the student's field; approved by the user).
    assert critical_missing(profile) == ["academicRecords", "desiredDegree"]
    assert critical_missing(None) == ["academicRecords", "region", "desiredDegree"]
    assert merge(StudentProfile(region="Punjab"), profile).region == "Punjab"


# ---- streaming endpoint -----------------------------------------------------------------------------------------


def test_runs_endpoint_streams_steps_then_one_report() -> None:
    @asynccontextmanager
    async def factory():  # type: ignore[no-untyped-def]
        yield make_deps(RoutingLlm())[0]

    client = TestClient(create_app(Settings(service_api_key=KEY, max_request_bytes=2_000_000), deps_factory=factory))
    body = request().model_dump(mode="json", by_alias=True)

    assert client.post("/v1/runs", json=body).status_code == 401
    assert client.post("/v1/runs", json=body | {"aiProcessingConsent": False}, headers={"X-Service-Key": KEY}).status_code == 422

    with client.stream("POST", "/v1/runs", json=body, headers={"X-Service-Key": KEY}) as response:
        assert response.status_code == 200 and response.headers["content-type"].startswith("application/x-ndjson")
        lines = [json.loads(line) for line in response.iter_lines() if line]

    assert all(line["type"] == "step" for line in lines[:-1]) and lines[-1]["type"] == "report"
    assert [line["data"]["sequence"] for line in lines[:-1]] == list(range(1, len(lines)))
    assert lines[-1]["data"]["state"] == "Completed" and lines[-1]["data"]["results"][0]["evaluation"]["classification"] == "PotentiallyEligible"


def test_runs_endpoint_reports_internal_errors_without_details() -> None:
    @asynccontextmanager
    async def broken():  # type: ignore[no-untyped-def]
        raise RuntimeError("secret internal detail")
        yield  # pragma: no cover

    client = TestClient(create_app(Settings(service_api_key=KEY), deps_factory=broken))

    with client.stream("POST", "/v1/runs", json=request().model_dump(mode="json", by_alias=True), headers={"X-Service-Key": KEY}) as r:
        lines = [json.loads(line) for line in r.iter_lines() if line]

    assert lines == [{"type": "error", "message": "The run failed unexpectedly."}]


@pytest.mark.parametrize("field", ["fullName", "email"])
def test_run_requests_reject_personal_identifiers(field: str) -> None:
    with pytest.raises(Exception):
        RunRequest.model_validate({"runId": "r", "aiProcessingConsent": True, "profile": {field: "x"}})


# ---- relevance prerequisites (2026-11-24) -----------------------------------------------------------------------


def _with_intermediate(**changes):  # type: ignore[no-untyped-def]
    from app.schemas.profile import AcademicRecord
    base = StudentProfile(region="Gilgit-Baltistan", desired_degree="BS Computer Science",
                          academic_records=[AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=775, total_marks=1100)])
    return base.model_copy(update=changes)


def test_missing_desired_degree_stops_the_run_to_ask_the_student() -> None:
    assert critical_missing(_with_intermediate(desired_degree=None)) == ["desiredDegree"]
    assert critical_missing(_with_intermediate(desired_degree="   ")) == ["desiredDegree"]


def test_stated_level_above_the_results_is_a_mismatch_not_silently_used() -> None:
    # The real 2026-11-24 case: 'Bachelors' selected while the only result is Intermediate (a false-eligible risk for Master's).
    assert critical_missing(_with_intermediate(education_level=EducationLevel.BACHELORS)) == ["educationLevelMismatch"]
    assert critical_missing(_with_intermediate(education_level=EducationLevel.MATRIC)) == ["educationLevelMismatch"]
    assert critical_missing(_with_intermediate(education_level=EducationLevel.INTERMEDIATE)) == []


def test_unstated_level_is_taken_from_the_highest_result() -> None:
    from app.agents.profile_parser import complete
    from app.schemas.profile import AcademicRecord
    profile = _with_intermediate(academic_records=[
        AcademicRecord(level=EducationLevel.MATRIC, percentage=80),
        AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=775, total_marks=1100)])

    completed = complete(profile)

    assert completed is not None and completed.education_level == EducationLevel.INTERMEDIATE
    assert complete(_with_intermediate(academic_records=[])).education_level is None  # nothing to infer from
    assert complete(None) is None


def test_target_institution_is_parsed_and_structured_value_wins() -> None:
    parsed, _ = to_profile(LlmProfile(desired_degree="BS Computer Science", target_institution="COMSATS"))

    assert parsed.target_institution == "COMSATS"
    assert merge(StudentProfile(target_institution="NUST"), parsed).target_institution == "NUST"
    assert merge(StudentProfile(), parsed).target_institution == "COMSATS"


# ---- quota-saving switches (2026-11-24) ---------------------------------------------------------------------------


def test_planning_ai_wording_can_be_switched_off_to_save_quota() -> None:
    llm = RoutingLlm()
    deps, _ = make_deps(llm)
    deps.planning_ai_wording = False

    report, _ = run(request(), deps)

    assert "LlmPlanText" not in llm.calls  # no Gemini call for wording
    assert report.results and all(r.plan is not None and r.plan.summary_source == "template" for r in report.results)


def test_settings_switch_off_search_and_ai_wording() -> None:
    from app.workflow.deps import settings_deps_factory

    from app.llm.credentials import CredentialStatus

    settings = Settings(service_api_key=KEY, google_cloud_project="test-project", google_cloud_location="global",
                        llm_model="gemini-test-model", search_enabled=False, planning_ai_wording=False)

    async def build():  # type: ignore[no-untyped-def]
        async with settings_deps_factory(settings, CredentialStatus.FOUND)() as deps:
            return deps.search, deps.llm is not None, deps.planning_ai_wording

    search, has_llm, wording = asyncio.run(build())
    assert search is None and has_llm and wording is False


# ---- page-level reuse of recent reads (2026-11-24) ----------------------------------------------------------------


def test_recently_read_pages_are_reused_instead_of_sent_to_gemini_again() -> None:
    first, _ = run(request(), make_deps(RoutingLlm())[0])
    cached = [r.record for r in first.results]
    general = "https://www.doecgb.gov.pk/nominations/general/criteria"
    assert any(s.url == general for r in cached for s in r.sources)

    # A named university the cache does not cover forces research, but the DOEC page read in the first run is reused.
    profile = PROFILE.model_copy(update={"target_institution": "COMSATS"})
    second, recorder = run(request(profile=profile, cached_records=cached), make_deps(RoutingLlm())[0])

    assert second.research_performed
    sent = [e.input_summary or "" for e in recorder.events if e.agent == AgentName.EXTRACTION and e.tool == "extract_opportunity"]
    assert not any(general in s for s in sent)
    assert any(e.tool == "reuse_recent_reads" for e in recorder.events)
    assert "Nominations Against BS General Seats" in [r.record.name for r in second.results]


def test_split_by_recent_reads_reuses_only_pages_with_a_recent_record() -> None:
    from app.schemas.discovery import DiscoveredSource
    from app.workflow.runner import split_by_recent_reads

    first, _ = run(request(), make_deps(RoutingLlm())[0])
    record = first.results[0].record

    def page(url: str) -> DiscoveredSource:
        return DiscoveredSource(url=url, source_id="doec-gb", is_pdf=False, found_via="link", score=5)

    read_before = page(record.sources[0].url + "#section")  # canonical URL ignores the fragment
    new_page = page("https://www.doecgb.gov.pk/nominations/engineering/criteria")

    reused, to_read = split_by_recent_reads([read_before, new_page], [record])

    assert [r.slug for r in reused] == [record.slug]
    assert [c.url for c in to_read] == [new_page.url]


def test_pages_that_needed_review_are_read_again_not_reused() -> None:
    from app.schemas.discovery import DiscoveredSource
    from app.workflow.runner import split_by_recent_reads

    first, _ = run(request(), make_deps(RoutingLlm())[0])
    record = first.results[0].record
    review = record.model_copy(update={"cycle": record.cycle.model_copy(update={"verification": record.cycle.verification.model_copy(
        update={"status": VerificationStatus.NEEDS_REVIEW})})})
    page = DiscoveredSource(url=record.sources[0].url, source_id="doec-gb", is_pdf=False, found_via="link", score=5)

    reused, to_read = split_by_recent_reads([page], [review])

    assert reused == [] and to_read == [page]
