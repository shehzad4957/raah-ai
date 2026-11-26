"""Agent 5 — Application Planning.

The checklist is deterministic and evidence-linked (official tasks always cite a source passage). Gemini, when available,
only rewrites the summary and adds up to five labelled suggestions; that text is validated by code and replaced by a
template if it introduces numbers, URLs or claims that are not in the facts.
"""

import json
import re
from pathlib import Path

from app.llm.structured import StructuredLlm
from app.schemas.eligibility import EligibilityEvaluation, EligibilityReport
from app.schemas.enums import AgentName, ConditionOutcome, ConditionType, EligibilityClassification as C, TaskOrigin, WorkflowState
from app.schemas.opportunity import Evidence, ExtractedOpportunity, OpportunityRecord
from app.schemas.plan import ApplicationPlan, ApplicationTask, LlmPlanText, PlanningReport
from app.schemas.verification_report import VerificationReport, VerifiedOpportunity
from app.workflow.events import StepRecorder

PROMPT_VERSION = "planning.v1"
PROMPT_FILE = Path(__file__).resolve().parents[2] / "prompts" / f"{PROMPT_VERSION}.md"
BEGIN, END = "BEGIN_UNTRUSTED_FACTS", "END_UNTRUSTED_FACTS"
_MARKER = re.compile(r"(BEGIN|END)_UNTRUSTED_FACTS", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_URL = re.compile(r"https?://[^\s)>\]]+", re.IGNORECASE)
FORBIDDEN = re.compile(
    r"\b(submitted|has been submitted|we (have )?applied|guarantee[ds]?|will be selected|assured of|"
    r"applied on your behalf|application is complete)\b", re.IGNORECASE)
ELIGIBLE_CLAIM = re.compile(r"\byou are (fully )?eligible\b|\byou qualify\b", re.IGNORECASE)

FIELD_LABELS = {
    "dateOfBirth": "your date of birth",
    "domicile": "your domicile (as on your domicile certificate)",
    "householdMonthlyIncomePkr": "your household monthly income",
    "desiredDegree": "the degree programme you want to study",
    "educationLevel": "your current education level",
    "nationality": "your nationality",
    "region": "your region",
    "targetInstitution": "the university you intend to apply to",
}
PLANNED = {C.ELIGIBLE, C.POTENTIALLY_ELIGIBLE, C.UNVERIFIED}
PROFILE_LESS_FIELDS = {"targetInstitution"}


def _field_label(field: str) -> str:
    if field.startswith("academicRecords["):
        level = field[len("academicRecords["):].split("]")[0]
        return f"your {level} obtained and total marks"
    return FIELD_LABELS.get(field, field)


def _task(title: str, origin: TaskOrigin, evidence: Evidence | None = None, detail: str | None = None, due=None) -> ApplicationTask:  # type: ignore[no-untyped-def]
    # "Official" is only allowed with a supporting passage; without one the task is honestly a suggestion.
    return ApplicationTask(title=title[:300], detail=detail[:2000] if detail else None, due_on=due,
                           origin=origin if evidence is not None or origin == TaskOrigin.SUGGESTED else TaskOrigin.SUGGESTED,
                           evidence=evidence)


def build_checklist(record: OpportunityRecord, extracted: ExtractedOpportunity | None,
                    evaluation: EligibilityEvaluation) -> list[ApplicationTask]:
    cycle = record.cycle
    source_url = record.sources[0].url
    tasks: list[ApplicationTask] = []

    if evaluation.classification == C.UNVERIFIED:
        tasks.append(_task("Confirm these details on the official source before preparing an application", TaskOrigin.SUGGESTED,
                           detail=f"RAAH could not fully verify this opportunity. Check {source_url}."))

    for field in evaluation.missing_profile_fields:
        if field in PROFILE_LESS_FIELDS:
            continue  # handled as a confirmation task below; the profile has no such field
        tasks.append(_task(f"Add {_field_label(field)} to your RAAH profile", TaskOrigin.SUGGESTED,
                           detail="This lets RAAH check the related requirement for you."))

    for item in evaluation.missing:
        if item.condition_type == ConditionType.UNIVERSITY:
            tasks.append(_task(f"Confirm the university you choose is eligible: {item.expected_value}", TaskOrigin.OFFICIAL,
                               item.evidence, detail=item.explanation))
        elif item.outcome == ConditionOutcome.UNVERIFIABLE:
            tasks.append(_task(f"Confirm requirement: {item.description}", TaskOrigin.OFFICIAL, item.evidence, detail=item.explanation))

    for document in cycle.required_documents:
        tasks.append(_task(f"Prepare: {document.name}", TaskOrigin.OFFICIAL, document.evidence))

    procedure_evidence = extracted.procedure.evidence if extracted else None
    for step in cycle.procedure:
        tasks.append(_task(step, TaskOrigin.OFFICIAL, procedure_evidence))

    closes_evidence = extracted.closes_on.evidence if extracted else None
    if cycle.closes_on:
        tasks.append(_task(f"Submit your application yourself before {cycle.closes_on:%d %B %Y}", TaskOrigin.OFFICIAL,
                           closes_evidence, due=cycle.closes_on))
    else:
        tasks.append(_task("Find the application deadline on the official page", TaskOrigin.SUGGESTED,
                           detail="The source RAAH read does not state a deadline."))

    url_evidence = extracted.application_url.evidence if extracted else None
    if cycle.application_url:
        tasks.append(_task("Apply through the official application link", TaskOrigin.OFFICIAL, url_evidence,
                           detail=cycle.application_url))
    else:
        tasks.append(_task("Visit the official source page for how to apply", TaskOrigin.SUGGESTED, detail=source_url))
    return tasks


def template_summary(record: OpportunityRecord, evaluation: EligibilityEvaluation) -> str:
    lead = {
        C.ELIGIBLE: "Based on the official source, you meet every requirement RAAH could check.",
        C.POTENTIALLY_ELIGIBLE: "You may qualify: some requirements are met and others still need to be confirmed.",
        C.UNVERIFIED: "This opportunity's details could not be fully verified, so treat the result as indicative.",
    }.get(evaluation.classification, "")
    return f"{record.name} ({record.sponsor}). {lead} {evaluation.explanation}".strip()


def facts_for(record: OpportunityRecord, evaluation: EligibilityEvaluation) -> dict:  # type: ignore[type-arg]
    cycle = record.cycle
    return {
        "opportunity": record.name,
        "sponsor": record.sponsor,
        "classification": str(evaluation.classification),
        "met": [m.description for m in evaluation.matched],
        "not_met": [f.description for f in evaluation.failed if f.is_mandatory],
        "to_confirm": [m.description for m in evaluation.missing],
        "student_values": sorted({v for r in evaluation.matched + evaluation.failed for v in (r.actual_value, r.expected_value) if v}),
        "required_documents": [d.name for d in cycle.required_documents],
        "deadline": cycle.closes_on.isoformat() if cycle.closes_on else "not stated",
        "application_link": cycle.application_url or "not stated",
        "official_source": record.sources[0].url,
    }


def build_prompt(facts: dict) -> str:  # type: ignore[type-arg]
    body = _MARKER.sub("[marker removed]", json.dumps(facts, ensure_ascii=False, indent=2))
    return f"{BEGIN}\n{body}\n{END}\n\nWrite the summary and suggested steps."


def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(text)}


def _urls(text: str) -> set[str]:
    return {u.rstrip(".,;:!?'\"") for u in _URL.findall(text)}


def validate_plan_text(text: LlmPlanText, facts: dict, evaluation: EligibilityEvaluation) -> list[str]:  # type: ignore[type-arg]
    """Returns problems; an empty list means the AI text may be used."""
    facts_text = json.dumps(facts, ensure_ascii=False)
    allowed_numbers = _numbers(facts_text)
    allowed_urls = _urls(facts_text)
    problems: list[str] = []
    for label, content in [("summary", text.summary)] + [(f"suggestion {i + 1}", s) for i, s in enumerate(text.suggested_steps)]:
        invented = _numbers(content) - allowed_numbers
        if invented:
            problems.append(f"{label}: numbers not in the facts {sorted(invented)}")
        urls = _urls(content) - allowed_urls
        if urls:
            problems.append(f"{label}: links not in the facts")
        if label != "summary" and (_NUMBER.search(content) or _URL.search(content)):
            problems.append(f"{label}: suggestions must not contain numbers or links")
        if FORBIDDEN.search(content):
            problems.append(f"{label}: claims a submission or guaranteed outcome")
        if evaluation.classification != C.ELIGIBLE and ELIGIBLE_CLAIM.search(content):
            problems.append(f"{label}: claims eligibility, but the result is {evaluation.classification}")
    return problems


class PlanningAgent:
    def __init__(self, recorder: StepRecorder, llm: StructuredLlm | None = None) -> None:
        self._recorder = recorder
        self._llm = llm

    async def run(self, verification: VerificationReport, eligibility: EligibilityReport) -> PlanningReport:
        overall = self._recorder.start(WorkflowState.PLANNING_RUNNING, AgentName.PLANNING,
                                       input_summary=f"{len(eligibility.evaluations)} evaluations")
        by_key: dict[tuple[str, str], VerifiedOpportunity] = {
            (v.record.slug, v.record.cycle.cycle_label): v for v in verification.opportunities}
        report = PlanningReport(prompt_version=PROMPT_VERSION if self._llm else None)

        for evaluation in eligibility.evaluations:
            item = by_key.get((evaluation.opportunity_slug, evaluation.cycle_label))
            if item is None:
                report.notes.append(f"{evaluation.opportunity_slug}: no verified record found; no plan created")
                continue
            if evaluation.classification not in PLANNED:
                report.notes.append(f"{item.record.name}: no plan, because the result is {evaluation.classification} "
                                    f"({evaluation.explanation})")
                continue
            report.plans.append(await self._plan(item, evaluation, report))

        if self._llm is None:
            report.notes.append("Plan summaries use rule-based templates (AI wording is switched off or unavailable).")
        overall.succeed(f"{len(report.plans)} application plans; {sum(len(p.tasks) for p in report.plans)} tasks")
        return report

    async def _plan(self, item: VerifiedOpportunity, evaluation: EligibilityEvaluation, report: PlanningReport) -> ApplicationPlan:
        record = item.record
        step = self._recorder.start(WorkflowState.PLANNING_RUNNING, AgentName.PLANNING, tool="build_document_checklist",
                                    input_summary=record.name)
        tasks = build_checklist(record, item.extracted, evaluation)
        summary, source = template_summary(record, evaluation), "template"

        if self._llm is not None:
            facts = facts_for(record, evaluation)
            try:
                text = await self._llm.generate(name="planning", instruction=PROMPT_FILE.read_text(encoding="utf-8"),
                                                prompt=build_prompt(facts), schema=LlmPlanText)
                problems = validate_plan_text(text, facts, evaluation)
                if problems:
                    report.notes.append(f"{record.name}: AI wording rejected ({'; '.join(problems)[:300]}); template used")
                else:
                    summary, source = text.summary, "ai"
                    tasks += [_task(s, TaskOrigin.SUGGESTED) for s in text.suggested_steps[:5] if s.strip()]
            except Exception as exc:  # the deterministic plan is always available
                report.notes.append(f"{record.name}: AI wording unavailable ({type(exc).__name__}); template used")

        plan = ApplicationPlan(
            opportunity_slug=record.slug, cycle_label=record.cycle.cycle_label, summary=summary[:4000], summary_source=source,
            official_application_url=record.cycle.application_url, official_source_url=record.sources[0].url,
            deadline=record.cycle.closes_on, tasks=tasks[:50],
        )
        official = sum(t.origin == TaskOrigin.OFFICIAL for t in plan.tasks)
        step.succeed(f"{len(plan.tasks)} tasks ({official} official, {len(plan.tasks) - official} suggested); summary: {source}",
                     [plan.official_source_url])
        return plan
