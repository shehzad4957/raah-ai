"""Deterministic eligibility engine (Agent 4's only decision-maker). No LLM is involved.

Leaf outcomes: Met / Failed / Missing (student value unknown) / Unverifiable (requirement has no structured value).
Groups: AND fails on any failed mandatory child, is undetermined if any mandatory child is undetermined, else met.
        OR is met if any child is met, failed only if every child failed, else undetermined. Optional children never fail a group.
Classification (in order): closed/expired → NotEligible; not Verified → Unverified; tree failed → NotEligible;
        tree undetermined or no structured requirements → PotentiallyEligible; tree met → Eligible.
"Eligible" is therefore impossible while any mandatory requirement is unknown, unstructured or unverified.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum

from app.eligibility.geography import place_matches
from app.schemas.eligibility import ConditionResult, EligibilityEvaluation
from app.schemas.enums import (
    ConditionOperator as Op,
    ConditionOutcome as Outcome,
    ConditionType as CT,
    EducationLevel as Level,
    EligibilityClassification as Classification,
    VerificationStatus,
)
from app.schemas.opportunity import ConditionNode, GroupNode, LevelSetValue, NumberValue, OpportunityRecord, TextSetValue
from app.schemas.profile import AcademicRecord, StudentProfile
from app.sources.registry import get_registry
from app.verification.evidence import word_string

ENGINE_VERSION = "1.1.0"  # 1.1.0 (2026-11-24): University conditions use the target institution

LEVEL_ORDER = [Level.MATRIC, Level.INTERMEDIATE, Level.DIPLOMA, Level.BACHELORS, Level.MASTERS, Level.MPHIL, Level.PHD]
# Qualification that admission to a level is normally judged on (used only when the requirement text names none).
QUALIFYING_LEVEL = {Level.BACHELORS: Level.INTERMEDIATE, Level.DIPLOMA: Level.MATRIC, Level.MASTERS: Level.BACHELORS,
                    Level.MPHIL: Level.MASTERS, Level.PHD: Level.MPHIL, Level.INTERMEDIATE: Level.MATRIC}
# Words in a requirement's description that name the qualification it refers to (checked in this order, whole words).
LEVEL_KEYWORDS: list[tuple[tuple[str, ...], Level]] = [
    (("hssc", "fsc", "f sc", "intermediate", "hsc", "fa", "f a", "a level", "ics", "i com", "12th"), Level.INTERMEDIATE),
    (("matric", "matriculation", "ssc", "sscc", "o level", "10th"), Level.MATRIC),
    (("bachelor", "bachelors", "bsc", "graduation", "16 years"), Level.BACHELORS),
    (("master", "masters", "msc", "ma", "18 years"), Level.MASTERS),
]
DEGREE_STOP_WORDS = {"bs", "ba", "bsc", "be", "ms", "msc", "the", "of", "in", "and", "program", "programme", "degree", "hons", "4", "year", "years"}


class Tri(Enum):
    MET = "met"
    FAILED = "failed"
    UNDETERMINED = "undetermined"


@dataclass
class _Leaf:
    node: ConditionNode
    outcome: Outcome
    explanation: str
    actual: str | None = None
    expected: str | None = None
    missing_field: str | None = None

    def result(self) -> ConditionResult:
        return ConditionResult(description=self.node.description, condition_type=self.node.condition_type, outcome=self.outcome,
                               is_mandatory=self.node.is_mandatory, actual_value=self.actual, expected_value=self.expected,
                               explanation=self.explanation[:1000], evidence=self.node.evidence)


@dataclass
class _NodeOutcome:
    state: Tri
    matched: list[_Leaf] = field(default_factory=list)
    failed: list[_Leaf] = field(default_factory=list)
    undetermined: list[_Leaf] = field(default_factory=list)


@dataclass(frozen=True)
class _Context:
    profile: StudentProfile
    reference_date: date
    reference_label: str
    target_level: Level | None


def _fmt(value: Decimal) -> str:
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


# ---- leaf evaluation -------------------------------------------------------------------------------------------


def _qualifying_record(node: ConditionNode, ctx: _Context) -> tuple[Level | None, AcademicRecord | None, str]:
    words = f" {word_string(node.description)} "
    for keywords, level in LEVEL_KEYWORDS:
        if any(f" {k} " in words for k in keywords):
            return level, ctx.profile.record_for(level), "named in the requirement"
    if ctx.target_level in QUALIFYING_LEVEL:
        level = QUALIFYING_LEVEL[ctx.target_level]
        return level, ctx.profile.record_for(level), f"qualification for {ctx.target_level} admission"
    records = sorted(ctx.profile.academic_records, key=lambda r: LEVEL_ORDER.index(r.level), reverse=True)
    if records:
        return records[0].level, records[0], "your highest recorded qualification"
    return None, None, "no academic record provided"


def _min_percentage(node: ConditionNode, value: NumberValue, ctx: _Context) -> _Leaf:
    expected = f">= {_fmt(value.value)}%"
    level, record, why = _qualifying_record(node, ctx)
    level_name = str(level) if level else "academic"
    if record is None:
        return _Leaf(node, Outcome.MISSING, f"Your {level_name} result ({why}) is needed to check this.", expected=expected,
                     missing_field=f"academicRecords[{level_name}].obtainedMarks/totalMarks")
    percentage = record.effective_percentage
    if percentage is None:
        cgpa_note = " Only a CGPA is recorded; it is not converted into a percentage without an official conversion rule." if record.cgpa else ""
        return _Leaf(node, Outcome.MISSING, f"Your {level_name} percentage or marks are needed.{cgpa_note}", expected=expected,
                     missing_field=f"academicRecords[{level_name}].obtainedMarks/totalMarks")
    basis = (f"{record.obtained_marks}/{record.total_marks} marks = {_fmt(percentage)}%" if record.marks_percentage is not None
             else f"{_fmt(percentage)}% (as stated)")
    note = " (your stated percentage differs from your marks; the marks were used)" if record.percentage_inconsistent else ""
    met = percentage >= value.value
    return _Leaf(node, Outcome.MET if met else Outcome.FAILED,
                 f"Your {level_name} result {basis}{note} {'meets' if met else 'is below'} the minimum of {_fmt(value.value)}%.",
                 actual=f"{_fmt(percentage)}%", expected=expected)


def _min_marks(node: ConditionNode, value: NumberValue, ctx: _Context) -> _Leaf:
    expected = f">= {_fmt(value.value)}" + (f" out of {_fmt(value.out_of)}" if value.out_of else "")
    level, record, why = _qualifying_record(node, ctx)
    level_name = str(level) if level else "academic"
    if value.out_of is None:
        return _Leaf(node, Outcome.UNVERIFIABLE,
                     "The requirement does not state the total marks, so your marks cannot be compared reliably.", expected=expected)
    if record is None or record.obtained_marks is None or record.total_marks is None:
        return _Leaf(node, Outcome.MISSING, f"Your {level_name} obtained and total marks ({why}) are needed.", expected=expected,
                     missing_field=f"academicRecords[{level_name}].obtainedMarks/totalMarks")
    if Decimal(record.total_marks) != value.out_of:
        return _Leaf(node, Outcome.UNVERIFIABLE,
                     f"Your marks are out of {record.total_marks}, but the requirement is out of {_fmt(value.out_of)}; "
                     "they are not compared without an official conversion.", actual=f"{record.obtained_marks}/{record.total_marks}",
                     expected=expected)
    met = Decimal(record.obtained_marks) >= value.value
    return _Leaf(node, Outcome.MET if met else Outcome.FAILED,
                 f"Your {level_name} marks {record.obtained_marks}/{record.total_marks} {'meet' if met else 'are below'} the minimum.",
                 actual=f"{record.obtained_marks}/{record.total_marks}", expected=expected)


def _age(node: ConditionNode, value: NumberValue, ctx: _Context, minimum: bool) -> _Leaf:
    expected = f"{'>=' if minimum else '<='} {_fmt(value.value)} years"
    age = ctx.profile.age_on(ctx.reference_date)
    if age is None:
        return _Leaf(node, Outcome.MISSING, "Your date of birth is needed to check the age limit.", expected=expected,
                     missing_field="dateOfBirth")
    met = age >= value.value if minimum else age <= value.value
    return _Leaf(node, Outcome.MET if met else Outcome.FAILED,
                 f"You are {age} on {ctx.reference_date} ({ctx.reference_label}); the limit is {expected}.",
                 actual=f"{age} years", expected=expected)


def _income(node: ConditionNode, value: NumberValue, ctx: _Context) -> _Leaf:
    expected = f"<= PKR {_fmt(value.value)} per month"
    income = ctx.profile.household_monthly_income_pkr
    if income is None:
        return _Leaf(node, Outcome.MISSING, "Your household monthly income is needed for this income-based requirement.",
                     expected=expected, missing_field="householdMonthlyIncomePkr")
    met = income <= value.value
    return _Leaf(node, Outcome.MET if met else Outcome.FAILED,
                 f"Household income PKR {_fmt(income)} per month is {'within' if met else 'above'} the limit of PKR {_fmt(value.value)}.",
                 actual=f"PKR {_fmt(income)}", expected=expected)


def _set_outcome(node: ConditionNode, matches: bool) -> Outcome:
    met = not matches if node.operator == Op.NOT_IN else matches
    return Outcome.MET if met else Outcome.FAILED


def _places(node: ConditionNode, value: TextSetValue, student: str | None, field_name: str, label: str) -> _Leaf:
    expected = ("not " if node.operator == Op.NOT_IN else "") + ", ".join(value.values)
    if not student:
        return _Leaf(node, Outcome.MISSING, f"Your {label} is needed to check this.", expected=expected, missing_field=field_name)
    matches = any(place_matches(student, required) for required in value.values)
    outcome = _set_outcome(node, matches)
    return _Leaf(node, outcome, f"Your {label} '{student}' {'satisfies' if outcome == Outcome.MET else 'does not satisfy'} "
                                f"the requirement ({expected}).", actual=student, expected=expected)


def _degree(node: ConditionNode, value: TextSetValue, ctx: _Context) -> _Leaf:
    expected = ("not " if node.operator == Op.NOT_IN else "") + ", ".join(value.values)
    desired = ctx.profile.desired_degree
    if not desired:
        return _Leaf(node, Outcome.MISSING, "Your intended degree programme is needed.", expected=expected, missing_field="desiredDegree")
    desired_words = set(word_string(desired).split())

    def covers(program: str) -> bool:
        words = set(word_string(program).split()) - DEGREE_STOP_WORDS
        return bool(words) and words <= desired_words

    outcome = _set_outcome(node, any(covers(p) for p in value.values))
    return _Leaf(node, outcome, f"Your intended programme '{desired}' {'matches' if outcome == Outcome.MET else 'does not match'} "
                                f"the eligible programmes ({expected}).", actual=desired, expected=expected)


def _education_level(node: ConditionNode, value: LevelSetValue, ctx: _Context) -> _Leaf:
    expected = ("not " if node.operator == Op.NOT_IN else "") + ", ".join(value.levels)
    level = ctx.profile.education_level
    if level is None:
        return _Leaf(node, Outcome.MISSING, "Your current education level is needed.", expected=expected, missing_field="educationLevel")
    outcome = _set_outcome(node, level in value.levels)
    return _Leaf(node, outcome, f"Your education level {level} {'satisfies' if outcome == Outcome.MET else 'does not satisfy'} "
                                f"the requirement ({expected}).", actual=str(level), expected=expected)


def _known_universities(text: str) -> set[str]:
    """Registry university ids named in the text, by whole-word name/alias match ("CUI" -> comsats)."""
    return {s.id for s in get_registry().sources if s.kind == "university" and s.matches_institution(text)}


def _university(node: ConditionNode, value: TextSetValue, ctx: _Context) -> _Leaf:
    """Met only when the target and a required university resolve to the same registry institution. Failed only when both
    sides resolve to known, different institutions. Anything unresolvable stays Missing: never a guess toward eligible."""
    expected = ("not " if node.operator == Op.NOT_IN else "") + ", ".join(value.values)
    target = (ctx.profile.target_institution or "").strip()
    if not target:
        return _Leaf(node, Outcome.MISSING, "This depends on which university you apply to; check that it is one of: "
                     + ", ".join(value.values) + ".", expected=expected, missing_field="targetInstitution")
    target_ids = _known_universities(target)
    required_ids = set().union(*(_known_universities(v) for v in value.values))
    if not target_ids or not required_ids:
        return _Leaf(node, Outcome.MISSING, f"RAAH cannot tell whether '{target}' is one of: {', '.join(value.values)}; "
                     "confirm it with the official source.", actual=target, expected=expected)
    outcome = _set_outcome(node, bool(target_ids & required_ids))
    return _Leaf(node, outcome, f"Your chosen university '{target}' {'satisfies' if outcome == Outcome.MET else 'does not satisfy'} "
                                f"the requirement ({expected}).", actual=target, expected=expected)


def evaluate_condition(node: ConditionNode, ctx: _Context) -> _Leaf:
    value = node.value
    ct = node.condition_type
    if ct == CT.OTHER or value is None:
        return _Leaf(node, Outcome.UNVERIFIABLE, "This requirement cannot be checked automatically; confirm it with the official source.")
    if ct == CT.MIN_PERCENTAGE and isinstance(value, NumberValue):
        return _min_percentage(node, value, ctx)
    if ct == CT.MIN_MARKS and isinstance(value, NumberValue):
        return _min_marks(node, value, ctx)
    if ct in (CT.MIN_AGE, CT.MAX_AGE) and isinstance(value, NumberValue):
        return _age(node, value, ctx, minimum=ct == CT.MIN_AGE)
    if ct == CT.MAX_HOUSEHOLD_INCOME and isinstance(value, NumberValue):
        return _income(node, value, ctx)
    if ct == CT.EDUCATION_LEVEL and isinstance(value, LevelSetValue):
        return _education_level(node, value, ctx)
    if ct == CT.DEGREE_PROGRAM and isinstance(value, TextSetValue):
        return _degree(node, value, ctx)
    if ct == CT.NATIONALITY and isinstance(value, TextSetValue):
        return _places(node, value, ctx.profile.nationality, "nationality", "nationality")
    if ct == CT.DOMICILE and isinstance(value, TextSetValue):
        # Domicile is a legal status; home region is not used as a substitute.
        return _places(node, value, ctx.profile.domicile, "domicile", "domicile")
    if ct == CT.REGION and isinstance(value, TextSetValue):
        return _places(node, value, ctx.profile.region or ctx.profile.district, "region", "region")
    if ct == CT.UNIVERSITY and isinstance(value, TextSetValue):
        return _university(node, value, ctx)
    return _Leaf(node, Outcome.UNVERIFIABLE, "This requirement could not be evaluated automatically.")


# ---- tree evaluation -------------------------------------------------------------------------------------------


def _leaf_state(leaf: _Leaf) -> Tri:
    return {Outcome.MET: Tri.MET, Outcome.FAILED: Tri.FAILED}.get(leaf.outcome, Tri.UNDETERMINED)


def evaluate_node(node: ConditionNode | GroupNode, ctx: _Context) -> _NodeOutcome:
    if isinstance(node, ConditionNode):
        leaf = evaluate_condition(node, ctx)
        state = _leaf_state(leaf)
        return _NodeOutcome(state, matched=[leaf] if state == Tri.MET else [], failed=[leaf] if state == Tri.FAILED else [],
                            undetermined=[leaf] if state == Tri.UNDETERMINED else [])

    children = [(child, evaluate_node(child, ctx)) for child in node.children]
    if node.node_type == "And":
        mandatory = [o for c, o in children if c.is_mandatory]
        if any(o.state == Tri.FAILED for o in mandatory):
            state = Tri.FAILED
        elif any(o.state == Tri.UNDETERMINED for o in mandatory):
            state = Tri.UNDETERMINED
        else:
            state = Tri.MET
        return _NodeOutcome(state, matched=[leaf for _, o in children for leaf in o.matched],
                            failed=[leaf for _, o in children for leaf in o.failed],
                            undetermined=[leaf for _, o in children for leaf in o.undetermined])

    # OR: alternatives. Once one is met, the others are irrelevant and are not reported as failures.
    met = [o for _, o in children if o.state == Tri.MET]
    if met:
        return _NodeOutcome(Tri.MET, matched=[leaf for o in met for leaf in o.matched])
    if all(o.state == Tri.FAILED for _, o in children):
        return _NodeOutcome(Tri.FAILED, failed=[leaf for _, o in children for leaf in o.failed])
    return _NodeOutcome(Tri.UNDETERMINED, undetermined=[leaf for _, o in children for leaf in o.undetermined])


# ---- classification --------------------------------------------------------------------------------------------


def evaluate(profile: StudentProfile, record: OpportunityRecord, today: date) -> EligibilityEvaluation:
    cycle = record.cycle
    reference_date, reference_label = (cycle.closes_on, "the application closing date") if cycle.closes_on else (today, "today")
    ctx = _Context(profile=profile, reference_date=reference_date, reference_label=reference_label, target_level=cycle.target_level)
    outcome = evaluate_node(cycle.requirements, ctx) if cycle.requirements else None

    matched = [leaf.result() for leaf in outcome.matched] if outcome else []
    failed = [leaf.result() for leaf in outcome.failed] if outcome else []
    missing = [leaf.result() for leaf in outcome.undetermined] if outcome else []
    missing_fields = sorted({leaf.missing_field for leaf in (outcome.undetermined if outcome else []) if leaf.missing_field})
    status = cycle.verification.status
    failed_mandatory = [f for f in failed if f.is_mandatory]

    if status == VerificationStatus.EXPIRED or (cycle.closes_on is not None and cycle.closes_on < today):
        classification = Classification.NOT_ELIGIBLE
        explanation = f"Applications closed on {cycle.closes_on}." if cycle.closes_on else "This cycle has expired."
    elif status != VerificationStatus.VERIFIED:
        classification = Classification.UNVERIFIED
        explanation = (f"The opportunity's information is not verified (status: {status}); the checks below are indicative only "
                       "and must be confirmed with the official source.")
    elif outcome is None:
        classification = Classification.POTENTIALLY_ELIGIBLE
        explanation = "The source states no eligibility conditions that could be checked; confirm eligibility with the official source."
    elif outcome.state == Tri.FAILED:
        classification = Classification.NOT_ELIGIBLE
        explanation = "Does not meet: " + "; ".join(f.description for f in failed_mandatory or failed) + "."
    elif outcome.state == Tri.UNDETERMINED:
        classification = Classification.POTENTIALLY_ELIGIBLE
        explanation = (f"{len(matched)} requirement(s) met; {len(missing)} still to be confirmed: "
                       + "; ".join(m.description.rstrip(". ") for m in missing) + ".")
    else:
        classification = Classification.ELIGIBLE
        explanation = f"All {len(matched)} checked requirement(s) are met, based on the official source."

    return EligibilityEvaluation(
        opportunity_slug=record.slug, cycle_label=cycle.cycle_label, classification=classification,
        matched=matched, failed=failed, missing=missing, missing_profile_fields=missing_fields,
        explanation=explanation[:4000], engine_version=ENGINE_VERSION,
    )
