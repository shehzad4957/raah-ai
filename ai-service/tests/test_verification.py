from datetime import UTC, datetime, timedelta

import pytest

from app.agents.extraction import convert, source_from_page
from app.agents.verification import VerificationAgent, build_record, slugify, verify
from app.schemas.enums import StepStatus, VerificationCheckName, VerificationStatus
from app.schemas.extraction import ExtractionResult, LlmCondition, LlmDocument, LlmExtraction, SourceText, TextSegment
from app.schemas.opportunity import OpportunityRecord
from app.sources.registry import get_registry
from app.verification.checks import find_conflicts
from app.verification.evidence import DocumentIndex
from app.workflow.events import StepRecorder
from tests.test_extraction import CRITERIA_URL, PAGE

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=UTC)
NEST_URL = "https://www.doecgb.gov.pk/nominations/nest-scholarships/criteria"
ADVERT_URL = "https://www.hec.gov.pk/english/HECAnnouncements/Pages/Need-Based.aspx"


def criteria_source(retrieved_at: datetime = NOW) -> SourceText:
    return source_from_page(PAGE, retrieved_at=retrieved_at)


def advert_source(text: str, url: str = ADVERT_URL, retrieved_at: datetime = NOW) -> SourceText:
    return SourceText(url=url, kind="html", title="Advertisement", retrieved_at=retrieved_at,
                      segments=[TextSegment(locator="Advertisement", text=text)])


GOOD = LlmExtraction(
    describes_specific_opportunity=True,
    name="Nominations Against BS General Seats",
    name_quote="Eligibility Criteria for Nominations Against BS General Seats",
    required_documents=[LlmDocument(name="Attested certificates", quote="Certificates/Transcript/Degrees to be attached must be attested")],
    conditions=[
        LlmCondition(condition_type="Domicile", operator="In", text_values=["Gilgit-Baltistan"],
                     description="Applicant must be a citizen of Gilgit-Baltistan", quote="Applicant must be a citizen of Gilgit-Baltistan"),
        LlmCondition(condition_type="Other", description="University criteria apply",
                     quote="Eligibility criteria will be same as set by the relevant universities."),
    ],
)


def run_verify(raw: LlmExtraction, source: SourceText, conflicts: list[str] | None = None):  # type: ignore[no-untyped-def]
    extracted, _ = convert(raw, source)
    return verify(extracted, {source.url: source}, get_registry(), NOW, conflicts or [])


def failed(result) -> set[VerificationCheckName]:  # type: ignore[no-untyped-def]
    return {c.check for c in result.checks if not c.passed}


# ---- evidence matcher --------------------------------------------------------------------------------------


def test_matcher_tolerates_typography_but_not_paraphrase_or_tiny_passages() -> None:
    index = DocumentIndex(advert_source("The applicant’s family income must not exceed Rs. 45,000 per month."))

    assert index.locate("the applicant's family income must not exceed Rs 45,000")[0]  # curly quote, punctuation
    assert not index.locate("family income below Rs. 45,000")[0]  # paraphrase
    assert not index.locate("Rs")[0]  # too short to count as evidence
    assert index.locate("Advertisement The applicant")[1] == "Advertisement"  # heading is part of HTML text


# ---- statuses --------------------------------------------------------------------------------------------


def test_fully_evidenced_real_criteria_page_is_verified() -> None:
    result = run_verify(GOOD, criteria_source())

    assert result.status == VerificationStatus.VERIFIED, [c.detail for c in result.checks if not c.passed]
    assert failed(result) == set()
    assert any(c.check == VerificationCheckName.NOT_EXPIRED and "not stated" in c.detail for c in result.checks)


def test_one_fabricated_quote_sends_the_record_to_human_review() -> None:
    raw = GOOD.model_copy(update={"conditions": GOOD.conditions + [
        LlmCondition(condition_type="MinPercentage", operator="Gte", number_value=60, unit="percent",
                     description="At least 60% marks", quote="Applicants must have at least 60% marks in FSc")]})

    result = run_verify(raw, criteria_source())

    assert result.status == VerificationStatus.NEEDS_REVIEW
    bad = [c for c in result.checks if c.check == VerificationCheckName.EVIDENCE_MATCHED and not c.passed]
    assert [c.field for c in bad] == ["condition: At least 60% marks"]


def test_all_quotes_fabricated_means_rejected() -> None:
    raw = LlmExtraction(describes_specific_opportunity=True, name="Fully Funded Scholarship",
                        name_quote="Fully funded scholarship for all students",
                        conditions=[LlmCondition(condition_type="Other", description="none", quote="No requirements at all apply")])

    assert run_verify(raw, criteria_source()).status == VerificationStatus.REJECTED


def test_unofficial_or_unretrieved_sources_are_rejected() -> None:
    unofficial = advert_source("Scholarship open to everyone in Gilgit-Baltistan.", url="https://scholarship-news.example/gb")
    raw = LlmExtraction(describes_specific_opportunity=True, name="GB Scholarship",
                        name_quote="Scholarship open to everyone in Gilgit-Baltistan")
    assert run_verify(raw, unofficial).status == VerificationStatus.REJECTED

    extracted, _ = convert(GOOD, criteria_source())
    assert verify(extracted, {}, get_registry(), NOW, []).status == VerificationStatus.REJECTED


def test_missing_evidence_for_a_stated_value_needs_review() -> None:
    raw = GOOD.model_copy(update={"sponsor": "DOEC GB", "sponsor_quote": None})

    result = run_verify(raw, criteria_source())

    assert result.status == VerificationStatus.NEEDS_REVIEW
    assert any(c.check == VerificationCheckName.REQUIRED_FIELDS_EVIDENCED and c.field == "sponsor" for c in result.checks)


@pytest.mark.parametrize(("closes", "expected"), [("2026-10-15", VerificationStatus.EXPIRED), ("2026-12-15", VerificationStatus.VERIFIED)])
def test_expiry_uses_only_verified_deadlines(closes: str, expected: VerificationStatus) -> None:
    day = int(closes[-2:])
    month = "October" if closes[5:7] == "10" else "December"
    source = advert_source(f"Need-Based Scholarship 2026. Last date for submission of applications is {day} {month} 2026.")
    raw = LlmExtraction(describes_specific_opportunity=True, name="Need-Based Scholarship 2026", name_quote="Need-Based Scholarship 2026",
                        closes_on=closes, closes_on_quote=f"Last date for submission of applications is {day} {month} 2026")

    assert run_verify(raw, source).status == expected


def test_deadline_with_unverifiable_evidence_is_not_judged_and_needs_review() -> None:
    source = advert_source("Need-Based Scholarship 2026. Applications are invited.")
    raw = LlmExtraction(describes_specific_opportunity=True, name="Need-Based Scholarship 2026", name_quote="Need-Based Scholarship 2026",
                        closes_on="2026-01-01", closes_on_quote="Last date is 1 January 2026")

    result = run_verify(raw, source)

    assert result.status == VerificationStatus.NEEDS_REVIEW  # not Expired: the deadline itself is unverified
    assert any(c.check == VerificationCheckName.NOT_EXPIRED and c.passed and "not assessed" in c.detail for c in result.checks)


def test_inconsistent_dates_need_review_and_no_closing_date_is_stored() -> None:
    source = advert_source("Need-Based Scholarship 2026. Applications open 10 December 2026 and close 1 December 2026.")
    raw = LlmExtraction(describes_specific_opportunity=True, name="Need-Based Scholarship 2026", name_quote="Need-Based Scholarship 2026",
                        opens_on="2026-12-10", opens_on_quote="Applications open 10 December 2026",
                        closes_on="2026-12-01", closes_on_quote="close 1 December 2026")
    extracted, _ = convert(raw, source)

    result = verify(extracted, {source.url: source}, get_registry(), NOW, [])
    record = build_record(extracted, {source.url: source}, get_registry(), result)

    assert result.status == VerificationStatus.NEEDS_REVIEW and VerificationCheckName.DATES_CONSISTENT in failed(result)
    assert record.cycle.closes_on is None and record.cycle.opens_on.isoformat() == "2026-12-10"


def test_stale_sources_require_recheck() -> None:
    assert run_verify(GOOD, criteria_source(retrieved_at=NOW - timedelta(days=10))).status == VerificationStatus.RECHECK_REQUIRED


def test_application_link_off_the_allowlist_needs_review_not_rejection() -> None:
    source = advert_source("Need-Based Scholarship 2026. Apply online at https://portal.university.example/apply")
    raw = LlmExtraction(describes_specific_opportunity=True, name="Need-Based Scholarship 2026", name_quote="Need-Based Scholarship 2026",
                        application_url="https://portal.university.example/apply",
                        application_url_quote="Apply online at https://portal.university.example/apply")

    assert run_verify(raw, source).status == VerificationStatus.NEEDS_REVIEW


def test_conflicting_sources_are_detected_for_both_records() -> None:
    a = advert_source("Need-Based Scholarship 2026. Last date is 15 December 2026.")
    b = advert_source("Need-Based Scholarship 2026. Last date is 30 December 2026.", url="https://www.hec.gov.pk/english/other.aspx")
    raw_a = LlmExtraction(describes_specific_opportunity=True, name="Need-Based Scholarship 2026", closes_on="2026-12-15")
    raw_b = LlmExtraction(describes_specific_opportunity=True, name="need-based scholarship 2026", closes_on="2026-12-30")

    conflicts = find_conflicts([convert(raw_a, a)[0], convert(raw_b, b)[0]])

    assert set(conflicts) == {0, 1} and "closing date" in conflicts[0][0]


# ---- records and agent -----------------------------------------------------------------------------------


def test_record_uses_factual_fallbacks_and_never_guesses_type() -> None:
    source = criteria_source()
    extracted, _ = convert(GOOD, source)
    result = verify(extracted, {source.url: source}, get_registry(), NOW, [])

    record = build_record(extracted, {source.url: source}, get_registry(), result)

    assert record.sponsor == "Directorate of Education (Colleges) Gilgit-Baltistan"  # registered publisher of the page
    assert record.opportunity_type is None
    assert record.cycle.cycle_label.startswith("unlabelled-")
    assert record.slug == "doec-gb-nominations-against-bs-general-seats"
    assert record.sources[0].domain == "www.doecgb.gov.pk" and record.sources[0].retrieved_at == NOW
    assert record.cycle.verification.status == VerificationStatus.VERIFIED


def test_slugify() -> None:
    assert slugify("hec", "Need-Based Scholarship (2026)!") == "hec-need-based-scholarship-2026"
    assert slugify("", "  ") == "opportunity"


def test_agent_records_one_step_per_opportunity_and_notes_review_needs() -> None:
    criteria = criteria_source()
    nest = advert_source("NEST Scholarships Criteria. Applicant must be a citizen of Gilgit-Baltistan. 50% Marks in HSSC.", url=NEST_URL)
    good, _ = convert(GOOD, criteria)
    needs_review, _ = convert(LlmExtraction(describes_specific_opportunity=True, name="NEST Scholarships",
                                            name_quote="NEST Scholarships Criteria", sponsor="NEST"), nest)
    recorder = StepRecorder()

    report = VerificationAgent(get_registry(), recorder, now=lambda: NOW).run(
        ExtractionResult(extracted=[good, needs_review], documents=[criteria, nest]))

    assert [o.record.cycle.verification.status for o in report.opportunities] == [
        VerificationStatus.VERIFIED, VerificationStatus.NEEDS_REVIEW]
    assert report.notes == ["1 opportunity need human review before being treated as verified."]
    steps = [e for e in recorder.events if e.tool == "verify_opportunity" and e.status == StepStatus.SUCCEEDED]
    assert len(steps) == 2 and steps[1].output_summary.startswith("NeedsReview")


# ---- descriptive labels with paraphrased quotes (2026-11-24, D-031) -----------------------------------------------


def test_paraphrased_label_quotes_leave_the_label_unknown_instead_of_sending_the_record_to_review() -> None:
    # Real 2026-11-24 case: the model paraphrased the sponsor and type quotes; the requirements were quoted verbatim.
    raw = GOOD.model_copy(update={"sponsor": "Directorate of Education (Colleges) Gilgit-Baltistan",
                                  "sponsor_quote": "The Directorate of Education sponsors these nominations",
                                  "opportunity_type": "Admission", "opportunity_type_quote": "This is an admission nomination"})
    source = criteria_source()
    extracted, _ = convert(raw, source)
    extraction = ExtractionResult(model="fake", prompt_version="test", documents=[source], extracted=[extracted])

    report = VerificationAgent(get_registry(), StepRecorder(), now=lambda: NOW).run(extraction)

    record = report.opportunities[0].record
    assert record.cycle.verification.status == VerificationStatus.VERIFIED
    assert record.opportunity_type is None
    assert record.sponsor == "Directorate of Education (Colleges) Gilgit-Baltistan"  # the registered publisher, a fact
    assert any("left unknown" in n for n in report.notes)


def test_a_paraphrased_requirement_quote_still_needs_review() -> None:
    raw = GOOD.model_copy(update={"conditions": [LlmCondition(
        condition_type="Domicile", operator="In", text_values=["Gilgit-Baltistan"], description="GB domicile",
        quote="Only people from Gilgit-Baltistan can apply")]})
    source = criteria_source()
    extracted, _ = convert(raw, source)
    extraction = ExtractionResult(model="fake", prompt_version="test", documents=[source], extracted=[extracted])

    report = VerificationAgent(get_registry(), StepRecorder(), now=lambda: NOW).run(extraction)

    assert report.opportunities[0].record.cycle.verification.status == VerificationStatus.NEEDS_REVIEW


def test_record_carries_the_extraction_prompt_version_and_old_records_still_load() -> None:
    source = criteria_source()
    extracted, _ = convert(GOOD, source)
    extraction = ExtractionResult(model="fake", prompt_version="extraction.v3", documents=[source], extracted=[extracted])

    record = VerificationAgent(get_registry(), StepRecorder(), now=lambda: NOW).run(extraction).opportunities[0].record

    assert record.cycle.extraction_prompt_version == "extraction.v3"
    wire = record.model_dump(mode="json", by_alias=True)
    assert wire["cycle"]["extractionPromptVersion"] == "extraction.v3"
    del wire["cycle"]["extractionPromptVersion"]  # a record saved before Gate 2c (cached records come back from .NET)
    assert OpportunityRecord.model_validate(wire).cycle.extraction_prompt_version is None
