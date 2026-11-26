"""Relevance filter. Cases come from the real 2026-11-24 run (Intermediate, 70%, BS Computer Science at COMSATS) that returned
MBBS, DVM and a Master's/PhD scholarship. The filter must drop those on evidence and keep anything it cannot judge."""

from datetime import UTC, datetime

import pytest

from app.relevance.filter import (
    StudentGoal,
    build_goal,
    fields_in,
    filter_candidates,
    filter_records,
    judge,
    skipped_note,
    stages_in,
)
from app.schemas.discovery import DiscoveredSource
from app.schemas.enums import AgentName, ConditionOperator, ConditionType, EducationLevel, StepStatus
from app.schemas.opportunity import (
    ConditionNode,
    GroupNode,
    LevelSetValue,
    OpportunityCycleRecord,
    OpportunityRecord,
    SourceDocument,
    TextSetValue,
)
from app.schemas.profile import AcademicRecord, StudentProfile
from app.schemas.verification import VerificationResult
from app.sources.registry import get_registry
from app.tools.text import url_hash

REG = get_registry()
STUDENT = StudentProfile(region="Gilgit-Baltistan", education_level=EducationLevel.INTERMEDIATE,
                         desired_degree="BS Computer Science", target_institution="COMSATS",
                         academic_records=[AcademicRecord(level=EducationLevel.INTERMEDIATE, obtained_marks=775, total_marks=1100)])
GOAL = build_goal(STUDENT, REG)


def keep(texts: list[str | None], source: str = "hec", levels: tuple[EducationLevel, ...] = (), goal: StudentGoal = GOAL) -> bool:
    return judge(goal, texts=texts, source_ids=[source], registry=REG, required_levels=levels).relevant


# ---- goal -------------------------------------------------------------------------------------------------------


def test_goal_from_the_real_profile() -> None:
    assert GOAL.stage == "undergraduate"
    assert GOAL.fields == {"Computing"}
    assert GOAL.target_source_ids == {"comsats"}
    assert GOAL.describe() == "BS Computer Science at COMSATS"


def test_graduates_aim_for_postgraduate_study() -> None:
    goal = build_goal(STUDENT.model_copy(update={"education_level": EducationLevel.BACHELORS, "desired_degree": "MS Computer Science"}), REG)
    assert goal.stage == "postgraduate"


# ---- text classification ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "fields"),
    [
        ("MBBS and BDS reserved seats for Gilgit-Baltistan", {"Medical and health"}),
        ("Nominations Against DVM, Pharm-D & BSc Agriculture Quota Seats", {"Medical and health", "Agriculture"}),
        ("Engineering reserved seats for Gilgit-Baltistan", {"Engineering"}),
        ("BS Software Engineering", {"Computing", "Engineering"}),
        ("BSCS admissions", {"Computing"}),
        ("Undergraduate Scholarship Program for the students of Gilgit-Baltistan", set()),
        ("Is it open? Be quick, AI-ready", set()),  # bare 'it', 'be', 'ai' are ordinary words
        ("/nominations/dvm-dpt-bs-agriculture-d-pharmacy/criteria", {"Medical and health", "Agriculture"}),
        ("Lawrence College", set()),  # whole words only
    ],
)
def test_fields_are_detected_from_whole_words(text: str, fields: set[str]) -> None:
    assert fields_in(text) == fields


@pytest.mark.parametrize(
    ("text", "stages"),
    [
        ("Commonwealth Scholarship Programme (Master’s & PhD)", {"postgraduate"}),
        ("Graduate Scholarship", {"postgraduate"}),
        ("Undergraduate Scholarships", {"undergraduate"}),
        ("Admissions open: BS, MS and PhD programmes", {"undergraduate", "postgraduate"}),
        ("HEC Need Based Scholarship", set()),
    ],
)
def test_study_stage_is_detected(text: str, stages: set[str]) -> None:
    assert stages_in(text) == stages


# ---- the real run -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    ["MBBS and BDS reserved seats for Gilgit-Baltistan", "Nominations Against DVM, Pharm-D & BSc Agriculture Quota Seats",
     "Engineering reserved seats for Gilgit-Baltistan"],
)
def test_other_fields_from_the_real_run_are_dropped(name: str) -> None:
    assert not keep([name], source="doec-gb")


def test_masters_and_phd_scholarship_is_dropped_for_an_intermediate_student() -> None:
    assert not keep(["Commonwealth Scholarship Programme (Master’s & PhD)"])
    # Also on structured evidence alone: the scholarship requires a Bachelors degree.
    assert not keep(["Commonwealth Scholarship Programme"], levels=(EducationLevel.BACHELORS,))


def test_general_gb_undergraduate_scholarship_is_kept() -> None:
    assert keep(["Undergraduate Scholarship Program for the students of Gilgit-Baltistan"], levels=(EducationLevel.INTERMEDIATE,))


# ---- keep when unsure (a hidden real opportunity is worse than noise) --------------------------------------------


def test_opportunity_without_field_or_stage_is_kept() -> None:
    assert keep(["Prime Minister's Laptop Scheme"])
    assert keep([None])


def test_mixed_fields_including_the_students_field_are_kept() -> None:
    assert keep(["Admissions: BS Computer Science, MBBS and BBA"], source="doec-gb")


def test_unrecognised_desired_degree_disables_only_the_field_check() -> None:
    goal = build_goal(STUDENT.model_copy(update={"desired_degree": "BS Psychology", "target_institution": None}), REG)
    assert goal.fields == frozenset()
    assert keep(["MBBS reserved seats"], source="doec-gb", goal=goal)  # cannot judge the field: kept
    assert not keep(["PhD fellowship"], goal=goal)  # the stage check still applies


def test_requirement_of_intermediate_or_bachelors_is_not_postgraduate_only() -> None:
    assert keep(["Scholarship"], levels=(EducationLevel.INTERMEDIATE, EducationLevel.BACHELORS))


# ---- institution ------------------------------------------------------------------------------------------------


def test_admissions_of_another_university_are_dropped_when_a_target_is_named() -> None:
    assert keep(["Undergraduate admissions Spring 2027"], source="comsats")
    assert not keep(["Undergraduate admissions Spring 2027"], source="nust")


def test_scholarship_bodies_are_institution_neutral() -> None:
    assert keep(["Need based scholarship"], source="hec")
    assert keep(["Need based scholarship"], source="doec-gb")


def test_no_target_means_no_institution_check() -> None:
    goal = build_goal(STUDENT.model_copy(update={"target_institution": None}), REG)
    assert keep(["Undergraduate admissions"], source="nust", goal=goal)


# ---- candidates (before extraction) and records (after) ---------------------------------------------------------


def candidate(url: str, title: str | None, source: str = "doec-gb") -> DiscoveredSource:
    return DiscoveredSource(url=url, title=title, source_id=source, is_pdf=False, found_via="entry_page", score=5)


def test_irrelevant_pages_are_skipped_before_extraction_with_reasons() -> None:
    pages = [
        candidate("https://www.doecgb.gov.pk/nominations/general/criteria", "Nominations Criteria"),
        candidate("https://www.doecgb.gov.pk/nominations/medical/criteria", "Nominations Criteria"),
        candidate("https://www.doecgb.gov.pk/nominations/dvm-dpt-bs-agriculture-d-pharmacy/criteria", None),
        candidate("https://www.hec.gov.pk/english/HECAnnouncements/Pages/CW-Scholarship.aspx",
                  "Commonwealth Scholarship Programme (Master's & PhD)", source="hec"),
        candidate("https://lahore.comsats.edu.pk/new/news/spring-2027-admissions-open-comsats-lahore-campus",
                  "Admissions Open (Spring 2027)", source="comsats"),
    ]

    kept, skipped = filter_candidates(GOAL, pages, REG)

    assert [c.url.split("/")[-2] if "nominations" in c.url else c.source_id for c in kept] == ["general", "comsats"]
    assert len(skipped) == 3
    note = skipped_note(GOAL, skipped, before_reading=True)
    assert note is not None and note.startswith("Not relevant to BS Computer Science at COMSATS: 3 pages skipped before reading")
    assert "Medical and health, not Computing" in note
    assert "for Master's/PhD study" in note


def test_host_name_does_not_decide_the_field() -> None:
    # 'medical' in a domain would otherwise drop every page of a site; only the path and link text count.
    assert filter_candidates(GOAL, [candidate("https://www.hec.gov.pk/english/news", "News", source="hec")], REG)[0]


def record(name: str, url: str, *, programmes: list[str] | None = None, levels: list[EducationLevel] | None = None) -> OpportunityRecord:
    children = []
    if programmes:
        children.append(ConditionNode(node_type="Condition", condition_type=ConditionType.DEGREE_PROGRAM,
                                      operator=ConditionOperator.IN, value=TextSetValue(values=programmes), description="programmes"))
    if levels:
        children.append(ConditionNode(node_type="Condition", condition_type=ConditionType.EDUCATION_LEVEL,
                                      operator=ConditionOperator.IN, value=LevelSetValue(levels=levels), description="level"))
    now = datetime(2026, 11, 24, tzinfo=UTC)
    return OpportunityRecord(
        slug="x", name=name, sponsor="s",
        cycle=OpportunityCycleRecord(cycle_label="2026", requirements=GroupNode(node_type="And", children=children) if children else None,
                                     verification=VerificationResult(status="Verified", checks=[], checked_at=now)),
        sources=[SourceDocument(url=url, url_hash=url_hash(url), domain="d", retrieved_at=now, reachable=True)])


def test_records_are_judged_on_programme_conditions_and_required_levels() -> None:
    records = [
        record("Reserved seats 2026", "https://www.doecgb.gov.pk/nominations/x", programmes=["MBBS", "BDS"]),
        record("Scholarship 2027-28", "https://www.hec.gov.pk/a", levels=[EducationLevel.BACHELORS]),
        record("Need Based Scholarship", "https://www.hec.gov.pk/b", levels=[EducationLevel.INTERMEDIATE]),
        record("Spring 2027 admissions", "https://lahore.comsats.edu.pk/new/admissions", programmes=["BS Computer Science"]),
    ]

    kept, skipped = filter_records(GOAL, records, REG)

    assert [r.name for r in kept] == ["Need Based Scholarship", "Spring 2027 admissions"]
    assert [title for title, _ in skipped] == ["Reserved seats 2026", "Scholarship 2027-28"]


# ---- wired into the run -----------------------------------------------------------------------------------------


def test_run_never_sends_irrelevant_pages_to_extraction_and_says_so() -> None:
    from tests.test_workflow import PROFILE, RoutingLlm, make_deps, request, run

    report, recorder = run(request(profile=PROFILE), make_deps(RoutingLlm())[0])

    extracted = [e.input_summary or "" for e in recorder.events if e.agent == AgentName.EXTRACTION]
    assert not any("/nominations/medical/" in s or "dvm-dpt" in s or "/nominations/engineering/" in s for s in extracted)
    filters = [e for e in recorder.events if e.tool == "relevance_filter" and e.status == StepStatus.SUCCEEDED]
    assert len(filters) == 2
    assert any(n.startswith("Not relevant to BS Computer Science:") and "Medical and health" in n for n in report.notes)
    assert [r.record.name for r in report.results] == ["Nominations Against BS General Seats"]


# ---- cached records must answer the current goal ----------------------------------------------------------------


def test_cached_records_are_reused_only_when_they_answer_the_goal() -> None:
    from app.workflow.runner import reusable_cached_records

    medical = record("MBBS and BDS reserved seats", "https://www.doecgb.gov.pk/nominations/medical/criteria")
    general = record("Need Based Scholarship", "https://www.hec.gov.pk/b")
    comsats = record("Spring 2027 admissions", "https://lahore.comsats.edu.pk/new/admissions")
    no_target = build_goal(STUDENT.model_copy(update={"target_institution": None}), REG)

    # The real case: yesterday's run cached only other-field records -> nothing reusable -> research again.
    assert reusable_cached_records(no_target, [medical], REG) == []
    assert reusable_cached_records(no_target, [medical, general], REG) == [general]
    # A named university needs at least one record from it, or COMSATS would never be searched.
    assert reusable_cached_records(GOAL, [general], REG) == []
    assert reusable_cached_records(GOAL, [general, comsats], REG) == [general, comsats]


def test_run_researches_again_when_cached_records_are_all_irrelevant() -> None:
    from tests.test_workflow import PROFILE, RoutingLlm, make_deps, request, run

    medical = record("MBBS and BDS reserved seats", "https://www.doecgb.gov.pk/nominations/medical/criteria")
    deps, transport = make_deps(RoutingLlm())

    report, _ = run(request(profile=PROFILE, cached_records=[medical]), deps)

    assert report.research_performed and transport.count > 0
    assert all("MBBS" not in r.record.name for r in report.results)


def test_pages_sharing_a_title_are_told_apart_by_their_path() -> None:
    pages = [candidate("https://www.doecgb.gov.pk/nominations/medical/criteria", "Nominations Criteria"),
             candidate("https://www.doecgb.gov.pk/nominations/engineering/criteria", "Nominations Criteria")]

    _, skipped = filter_candidates(GOAL, pages, REG)

    assert [t for t, _ in skipped] == ["Nominations Criteria (/nominations/medical/criteria)",
                                       "Nominations Criteria (/nominations/engineering/criteria)"]


def test_an_unrecognised_target_does_not_hide_field_picked_universities() -> None:
    goal = build_goal(STUDENT.model_copy(update={"target_institution": "Some Private College"}), REG)
    assert goal.target_source_ids == frozenset()
    assert keep(["Undergraduate admissions Spring 2027"], source="nust", goal=goal)
