import itertools
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.agents.eligibility import EligibilityAgent
from app.eligibility.engine import evaluate
from app.eligibility.geography import place_matches
from app.schemas.enums import (
    ConditionOperator as Op,
    ConditionOutcome as Outcome,
    ConditionType as CT,
    EducationLevel as Level,
    EligibilityClassification as C,
    StepStatus,
    VerificationStatus,
)
from app.schemas.opportunity import (
    ConditionNode,
    GroupNode,
    LevelSetValue,
    NumberValue,
    OpportunityCycleRecord,
    OpportunityRecord,
    SourceDocument,
    TextSetValue,
)
from app.schemas.profile import AcademicRecord, StudentProfile
from app.schemas.verification import VerificationResult
from app.schemas.verification_report import VerificationReport, VerifiedOpportunity
from app.workflow.events import StepRecorder

TODAY = date(2026, 11, 23)
NOW = datetime(2026, 11, 23, tzinfo=UTC)

# The brief's demo student: Ghanche, Gilgit-Baltistan, 814/1100 in FSc, BS Computer Science, PKR 50,000/month.
DEMO = StudentProfile(
    region="Gilgit-Baltistan", district="Ghanche", nationality="Pakistani", education_level=Level.INTERMEDIATE,
    desired_degree="BS Computer Science", household_monthly_income_pkr=Decimal("50000"),
    academic_records=[AcademicRecord(level=Level.INTERMEDIATE, obtained_marks=814, total_marks=1100, percentage=Decimal("74"))],
)


def pct(minimum: float, description: str = "Minimum marks in HSSC / F.Sc", mandatory: bool = True) -> ConditionNode:
    return ConditionNode(condition_type=CT.MIN_PERCENTAGE, operator=Op.GTE, value=NumberValue(value=minimum, unit="percent"),
                         description=f"{minimum}% {description}", is_mandatory=mandatory)


def marks(minimum: int, out_of: int | None) -> ConditionNode:
    return ConditionNode(condition_type=CT.MIN_MARKS, operator=Op.GTE, value=NumberValue(value=minimum, unit="marks", out_of=out_of),
                         description=f"{minimum} marks in HSSC")


def places(ct: CT, *values: str, op: Op = Op.IN) -> ConditionNode:
    return ConditionNode(condition_type=ct, operator=op, value=TextSetValue(values=list(values)), description=f"{ct} {values}")


def number(ct: CT, op: Op, value: float, unit: str) -> ConditionNode:
    return ConditionNode(condition_type=ct, operator=op, value=NumberValue(value=value, unit=unit), description=f"{ct} {value}")


def other(text: str = "Eligibility criteria will be same as set by the relevant universities") -> ConditionNode:
    return ConditionNode(condition_type=CT.OTHER, description=text)


def record(*children: ConditionNode | GroupNode, status: VerificationStatus = VerificationStatus.VERIFIED,
           closes: date | None = None, target: Level | None = Level.BACHELORS) -> OpportunityRecord:
    tree = GroupNode(node_type="And", children=list(children)) if children else None
    return OpportunityRecord(
        slug="doec-gb-test", name="Test opportunity", sponsor="DOEC GB",
        cycle=OpportunityCycleRecord(cycle_label="2026", target_level=target, closes_on=closes, requirements=tree,
                                     verification=VerificationResult(status=status, checked_at=NOW)),
        sources=[SourceDocument(url="https://www.doecgb.gov.pk/x", url_hash="0" * 64, domain="www.doecgb.gov.pk",
                                retrieved_at=NOW, reachable=True)],
    )


def run(profile: StudentProfile, rec: OpportunityRecord):  # type: ignore[no-untyped-def]
    return evaluate(profile, rec, TODAY)


def with_profile(**changes) -> StudentProfile:  # type: ignore[no-untyped-def]
    return DEMO.model_copy(update=changes)


# ---- academic percentages ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("minimum", "expected"), [(50, C.ELIGIBLE), (74, C.ELIGIBLE), (74.01, C.NOT_ELIGIBLE), (75, C.NOT_ELIGIBLE)])
def test_percentage_computed_from_marks_with_exact_boundaries(minimum: float, expected: C) -> None:
    result = run(DEMO, record(pct(minimum)))

    assert result.classification == expected
    leaf = (result.matched or result.failed)[0]
    assert leaf.actual_value == "74%" and "814/1100 marks = 74%" in leaf.explanation


def test_stated_percentage_inconsistent_with_marks_uses_the_marks() -> None:
    profile = with_profile(academic_records=[AcademicRecord(level=Level.INTERMEDIATE, obtained_marks=814, total_marks=1100,
                                                            percentage=Decimal("80"))])

    result = run(profile, record(pct(78)))

    assert result.classification == C.NOT_ELIGIBLE  # 74% from marks, not the claimed 80%
    assert "differs from your marks" in result.failed[0].explanation


def test_cgpa_is_never_converted_into_a_percentage() -> None:
    profile = with_profile(academic_records=[AcademicRecord(level=Level.BACHELORS, cgpa=Decimal("3.6"), cgpa_scale=Decimal("4"))])

    result = run(profile, record(pct(60, "in Bachelor degree"), target=Level.MASTERS))

    assert result.classification == C.POTENTIALLY_ELIGIBLE
    assert result.missing[0].outcome == Outcome.MISSING and "not converted" in result.missing[0].explanation


def test_unknown_marks_are_missing_with_the_field_to_ask_for() -> None:
    result = run(with_profile(academic_records=[]), record(pct(50)))

    assert result.classification == C.POTENTIALLY_ELIGIBLE
    assert result.missing_profile_fields == ["academicRecords[Intermediate].obtainedMarks/totalMarks"]


def test_requirement_wording_selects_the_qualification() -> None:
    result = run(DEMO, record(pct(60, "in Matric (SSC)")))

    assert result.classification == C.POTENTIALLY_ELIGIBLE  # Matric result not provided; Intermediate is not substituted
    assert result.missing_profile_fields == ["academicRecords[Matric].obtainedMarks/totalMarks"]


@pytest.mark.parametrize(("node", "outcome"), [
    (marks(660, None), Outcome.UNVERIFIABLE),  # total not stated
    (marks(660, 1200), Outcome.UNVERIFIABLE),  # different marking totals
    (marks(660, 1100), Outcome.MET),
    (marks(900, 1100), Outcome.FAILED),
])
def test_minimum_marks_require_matching_totals(node: ConditionNode, outcome: Outcome) -> None:
    result = run(DEMO, record(node))
    assert (result.matched + result.failed + result.missing)[0].outcome == outcome


# ---- age, place, income, degree, level, university ---------------------------------------------------------


@pytest.mark.parametrize(("dob", "expected"), [(date(2004, 12, 15), C.ELIGIBLE), (date(2004, 12, 14), C.NOT_ELIGIBLE)])
def test_age_is_checked_on_the_closing_date(dob: date, expected: C) -> None:
    # Max age 21 on the closing date 2026-12-14: born 2004-12-15 is still 21 (eligible); born 2004-12-14 turns 22 that day (not).
    rec = record(number(CT.MAX_AGE, Op.LTE, 21, "years"), closes=date(2026, 12, 14))

    assert run(with_profile(date_of_birth=dob), rec).classification == expected


def test_missing_date_of_birth() -> None:
    result = run(DEMO, record(number(CT.MAX_AGE, Op.LTE, 22, "years")))
    assert result.classification == C.POTENTIALLY_ELIGIBLE and result.missing_profile_fields == ["dateOfBirth"]


@pytest.mark.parametrize(("domicile", "outcome"), [("Ghanche", Outcome.MET), ("Gilgit-Baltistan", Outcome.MET), ("GB", Outcome.MET),
                                                   ("Lahore", Outcome.FAILED), (None, Outcome.MISSING)])
def test_domicile_matching_by_district_and_region(domicile: str | None, outcome: Outcome) -> None:
    result = run(with_profile(domicile=domicile), record(places(CT.DOMICILE, "Gilgit-Baltistan")))
    assert (result.matched + result.failed + result.missing)[0].outcome == outcome


def test_home_region_is_not_used_as_a_substitute_for_domicile() -> None:
    result = run(with_profile(domicile=None), record(places(CT.DOMICILE, "Gilgit-Baltistan")))
    assert result.classification == C.POTENTIALLY_ELIGIBLE and result.missing_profile_fields == ["domicile"]


def test_unknown_district_never_matches_a_region() -> None:
    assert not place_matches("Unknownabad", "Gilgit-Baltistan")
    assert place_matches("Pakistani", "Pakistan")


@pytest.mark.parametrize(("income", "expected"), [(Decimal("45000"), C.ELIGIBLE), (Decimal("50000"), C.NOT_ELIGIBLE), (None, C.POTENTIALLY_ELIGIBLE)])
def test_household_income_ceiling(income: Decimal | None, expected: C) -> None:
    rec = record(number(CT.MAX_HOUSEHOLD_INCOME, Op.LTE, 45000, "pkr_per_month"))
    assert run(with_profile(household_monthly_income_pkr=income), rec).classification == expected


@pytest.mark.parametrize(("programs", "op", "expected"), [
    (["Computer Science"], Op.IN, C.ELIGIBLE),
    (["Software Engineering", "Computer Science"], Op.IN, C.ELIGIBLE),
    (["Software Engineering"], Op.IN, C.NOT_ELIGIBLE),
    (["MBBS", "BDS"], Op.NOT_IN, C.ELIGIBLE),
    (["Computer Science"], Op.NOT_IN, C.NOT_ELIGIBLE),
])
def test_degree_programme_matching(programs: list[str], op: Op, expected: C) -> None:
    assert run(DEMO, record(places(CT.DEGREE_PROGRAM, *programs, op=op))).classification == expected


def test_nationality_and_education_level() -> None:
    level = ConditionNode(condition_type=CT.EDUCATION_LEVEL, operator=Op.IN, value=LevelSetValue(levels=[Level.INTERMEDIATE]),
                          description="Intermediate passed")
    assert run(DEMO, record(places(CT.NATIONALITY, "Pakistan"), level)).classification == C.ELIGIBLE


def test_university_conditions_depend_on_the_students_choice() -> None:
    # Key renamed 2026-11-24 from 'targetUniversity' to the real profile field 'targetInstitution'.
    result = run(DEMO, record(places(CT.UNIVERSITY, "KIU", "NUST")))
    assert result.classification == C.POTENTIALLY_ELIGIBLE and result.missing_profile_fields == ["targetInstitution"]


@pytest.mark.parametrize(
    ("target", "required", "op", "expected"),
    [
        # The real 2026-11-24 case: Abdullah Foundation, "associated with COMSATS University, Islamabad".
        ("COMSATS", ["COMSATS University, Islamabad"], Op.IN, C.ELIGIBLE),
        ("CUI Lahore", ["COMSATS University Islamabad"], Op.IN, C.ELIGIBLE),
        ("NUST", ["KIU", "NUST"], Op.IN, C.ELIGIBLE),
        # Known and different: a real 'not met', never eligible.
        ("NUST", ["COMSATS University, Islamabad"], Op.IN, C.NOT_ELIGIBLE),
        ("COMSATS", ["NUST"], Op.NOT_IN, C.ELIGIBLE),
        ("COMSATS", ["COMSATS"], Op.NOT_IN, C.NOT_ELIGIBLE),
        # Unresolvable on either side: stays to-confirm (false eligible is the worst outcome).
        ("Some Private College", ["COMSATS"], Op.IN, C.POTENTIALLY_ELIGIBLE),
        ("COMSATS", ["Any HEC recognised public sector university"], Op.IN, C.POTENTIALLY_ELIGIBLE),
        ("Communications Institute", ["COMSATS"], Op.IN, C.POTENTIALLY_ELIGIBLE),  # 'cui'/'comsats' not whole words
    ],
)
def test_university_condition_uses_the_target_institution(target: str, required: list[str], op: Op, expected: C) -> None:
    profile = DEMO.model_copy(update={"target_institution": target})
    assert run(profile, record(places(CT.UNIVERSITY, *required, op=op))).classification == expected


def test_explanation_has_no_doubled_full_stop() -> None:
    result = run(DEMO.model_copy(update={"target_institution": None}),
                 record(places(CT.UNIVERSITY, "COMSATS University, Islamabad.")))
    assert ".." not in result.explanation


# ---- AND / OR / optional / unstructured -------------------------------------------------------------------


def test_or_group_met_by_one_alternative_does_not_report_the_other_as_failed() -> None:
    either = GroupNode(node_type="Or", children=[pct(80), places(CT.DOMICILE, "Gilgit-Baltistan")])

    result = run(with_profile(domicile="Ghanche"), record(either))

    assert result.classification == C.ELIGIBLE and result.failed == [] and len(result.matched) == 1


def test_or_group_with_all_alternatives_failed_is_not_eligible() -> None:
    either = GroupNode(node_type="Or", children=[pct(80), pct(90)])
    result = run(DEMO, record(either))
    assert result.classification == C.NOT_ELIGIBLE and len(result.failed) == 2


def test_or_group_with_failed_and_unknown_alternatives_is_undetermined() -> None:
    either = GroupNode(node_type="Or", children=[pct(80), places(CT.DOMICILE, "Gilgit-Baltistan")])
    result = run(with_profile(domicile=None), record(either))
    assert result.classification == C.POTENTIALLY_ELIGIBLE and result.missing_profile_fields == ["domicile"]


def test_optional_requirement_not_met_does_not_disqualify() -> None:
    result = run(DEMO, record(pct(50), pct(90, "preferred in HSSC", mandatory=False)))

    assert result.classification == C.ELIGIBLE
    assert len(result.failed) == 1 and result.failed[0].is_mandatory is False


def test_unstructured_requirement_prevents_eligible() -> None:
    result = run(DEMO, record(pct(50), other()))
    assert result.classification == C.POTENTIALLY_ELIGIBLE and result.missing[0].outcome == Outcome.UNVERIFIABLE


def test_mandatory_failure_wins_over_unknowns() -> None:
    result = run(with_profile(domicile=None), record(pct(90), places(CT.DOMICILE, "Gilgit-Baltistan"), other()))
    assert result.classification == C.NOT_ELIGIBLE and "Does not meet" in result.explanation


def test_no_stated_requirements_is_never_eligible() -> None:
    assert run(DEMO, record()).classification == C.POTENTIALLY_ELIGIBLE


# ---- verification and deadlines ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", [VerificationStatus.NEEDS_REVIEW, VerificationStatus.RECHECK_REQUIRED, VerificationStatus.REJECTED])
def test_unverified_information_is_never_presented_as_eligible(status: VerificationStatus) -> None:
    result = run(DEMO, record(pct(50), status=status))
    assert result.classification == C.UNVERIFIED and result.matched  # details still shown, marked indicative


def test_expired_or_closed_cycles_are_not_eligible() -> None:
    assert run(DEMO, record(pct(50), status=VerificationStatus.EXPIRED, closes=date(2026, 10, 1))).classification == C.NOT_ELIGIBLE
    closed = run(DEMO, record(pct(50), closes=date(2026, 11, 22)))
    assert closed.classification == C.NOT_ELIGIBLE and "closed on 2026-11-22" in closed.explanation
    assert run(DEMO, record(pct(50), closes=TODAY)).classification == C.ELIGIBLE  # closing today is still open


# ---- demo scenario (real DOEC GB NEST Scholarships criteria) ------------------------------------------------


def nest_record() -> OpportunityRecord:
    return record(places(CT.DOMICILE, "Gilgit-Baltistan"), pct(50, "Marks in HSSC"), other())


def test_demo_student_with_ghanche_domicile_is_potentially_eligible_for_nest() -> None:
    result = run(with_profile(domicile="Ghanche"), nest_record())

    assert result.classification == C.POTENTIALLY_ELIGIBLE  # never Eligible: university criteria still apply
    assert [m.condition_type for m in result.matched] == [CT.DOMICILE, CT.MIN_PERCENTAGE]
    assert [m.outcome for m in result.missing] == [Outcome.UNVERIFIABLE]


def test_demo_student_without_domicile_is_asked_for_it() -> None:
    result = run(DEMO, nest_record())
    assert result.classification == C.POTENTIALLY_ELIGIBLE and result.missing_profile_fields == ["domicile"]


# ---- false-eligible sweep -----------------------------------------------------------------------------------


LEAF_STATES = {
    "met": pct(50),
    "failed": pct(90),
    "missing": places(CT.DOMICILE, "Gilgit-Baltistan"),  # DEMO has no domicile
    "other": other(),
}


@pytest.mark.parametrize("states", list(itertools.product(LEAF_STATES, repeat=3)))
def test_eligible_if_and_only_if_every_mandatory_requirement_is_met(states: tuple[str, str, str]) -> None:
    result = run(DEMO, record(*(LEAF_STATES[s] for s in states)))

    if all(s == "met" for s in states):
        assert result.classification == C.ELIGIBLE
    elif "failed" in states:
        assert result.classification == C.NOT_ELIGIBLE
    else:
        assert result.classification == C.POTENTIALLY_ELIGIBLE


# ---- agent ----------------------------------------------------------------------------------------------------


def test_agent_traces_each_evaluation_and_aggregates_missing_fields() -> None:
    recorder = StepRecorder()
    verification = VerificationReport(opportunities=[
        VerifiedOpportunity(record=nest_record()),
        VerifiedOpportunity(record=record(number(CT.MAX_AGE, Op.LTE, 22, "years"))),
    ])

    report = EligibilityAgent(recorder, today=lambda: TODAY).run(DEMO, verification)

    assert [e.classification for e in report.evaluations] == [C.POTENTIALLY_ELIGIBLE, C.POTENTIALLY_ELIGIBLE]
    assert report.missing_profile_fields == ["dateOfBirth", "domicile"]
    steps = [e for e in recorder.events if e.tool == "evaluate_eligibility" and e.status == StepStatus.SUCCEEDED]
    assert len(steps) == 2 and steps[0].output_summary.startswith("PotentiallyEligible")
