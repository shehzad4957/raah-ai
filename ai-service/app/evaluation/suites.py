"""Evaluation suites. `eligibility` needs no LLM; `extraction` runs a StructuredLlm (Gemini, or the gold-replay self-check)."""

import time
from typing import Any

from app.agents.extraction import build_prompt, convert, load_instruction
from app.agents.verification import build_record, verify
from app.eligibility.engine import evaluate
from app.evaluation.dataset import Case, Dataset
from app.evaluation.metrics import ExtractionScores, score_classifications, score_extraction
from app.llm.structured import StructuredLlm
from app.schemas.enums import VerificationCheckName, VerificationStatus
from app.schemas.extraction import LlmExtraction
from app.schemas.opportunity import OpportunityRecord
from app.sources.registry import get_registry
from app.verification.checks import labelled_evidence
from app.verification.evidence import DocumentIndex


def gold_record(case: Case, dataset: Dataset) -> tuple[OpportunityRecord, list[str]]:
    """Builds the record exactly as production would from the gold extraction. Real pages must verify; synthetic cases
    cannot (they are not official sources), so their status is set to Verified explicitly and reported as such."""
    extracted, notes = convert(case.gold, case.source)
    result = verify(extracted, {case.source.url: case.source}, get_registry(), dataset.reference_time, [])
    problems = [f"{case.id}: {n}" for n in notes]
    if case.synthetic:
        result = result.model_copy(update={"status": VerificationStatus.VERIFIED})
    elif result.status != VerificationStatus.VERIFIED:
        failed = "; ".join(c.detail for c in result.checks if not c.passed)
        problems.append(f"{case.id}: gold labels do not verify against the page ({result.status}: {failed})")
    return build_record(extracted, {case.source.url: case.source}, get_registry(), result), problems


def run_eligibility(dataset: Dataset) -> dict[str, Any]:
    records: dict[str, OpportunityRecord] = {}
    problems: list[str] = []
    for case in dataset.cases:
        records[case.id], case_problems = gold_record(case, dataset)
        problems += case_problems

    pairs = []
    for profile_id, row in dataset.expected.items():
        for opportunity_id, expected in row.items():
            predicted = evaluate(dataset.profiles[profile_id], records[opportunity_id], dataset.reference_date).classification
            pairs.append((f"{profile_id} x {opportunity_id}", expected, predicted))

    scores = score_classifications(pairs)
    return {
        "suite": "eligibility",
        "cases": scores.total,
        "accuracy": round(scores.accuracy, 4),
        "falseEligible": scores.false_eligible,
        "perClass": scores.per_class,
        "confusion": scores.confusion,
        "mismatches": scores.mismatches,
        "datasetProblems": problems,
        "syntheticCases": [c.id for c in dataset.cases if c.synthetic],
    }


async def run_extraction(dataset: Dataset, llm: StructuredLlm) -> dict[str, Any]:
    total = ExtractionScores()
    per_case: list[dict[str, Any]] = []
    ledger = getattr(llm, "ledger", None)
    for case in [c for c in dataset.cases if not c.synthetic]:
        started = time.perf_counter()
        error = None
        extracted = None
        attempts_before = len(ledger.attempts) if ledger is not None else 0
        repairs_before = getattr(llm, "repairs", 0)
        try:
            raw = await llm.generate(name="extraction", instruction=load_instruction(), prompt=build_prompt(case.source),
                                     schema=LlmExtraction)
            if raw.describes_specific_opportunity:
                extracted, _ = convert(raw, case.source)
        except Exception as exc:  # recorded per case; the suite continues
            error = f"{type(exc).__name__}: {exc}"[:300]
        seconds = time.perf_counter() - started

        status = None
        verified: set[str] = set()
        passages: list[str] = []
        if extracted is not None:
            index = DocumentIndex(case.source)
            passages = [ev.passage for _, ev in labelled_evidence(extracted)]
            verified = {p for p in passages if index.locate(p)[0]}
            result = verify(extracted, {case.source.url: case.source}, get_registry(), dataset.reference_time, [])
            status = result.status.value
            name_ok = bool(extracted.name.value) and any(k.lower() in extracted.name.value.lower() for k in case.scoring.name_keywords)
            type_ok = (extracted.opportunity_type.value.value if extracted.opportunity_type.value else None) in case.scoring.type_any_of
            docs_ok = all(any(k.lower() in d.name.lower() for d in extracted.required_documents) for k in case.scoring.required_document_keywords)
            evidence_failures = sum(1 for c in result.checks if c.check == VerificationCheckName.EVIDENCE_MATCHED and not c.passed)
        else:
            name_ok = type_ok = docs_ok = False
            evidence_failures = 0

        scores = score_extraction(case.id, case.gold, extracted, verified, passages, case.scoring.acceptable_extra_passages)
        total = total.add(scores)
        per_case.append({
            "case": case.id, "seconds": round(seconds, 2), "error": error, "verification": status, "nameCorrect": name_ok,
            "typeAcceptable": type_ok, "requiredDocumentsFound": docs_ok, "conditionRecall": round(scores.condition_recall, 3),
            "conditionPrecision": round(scores.condition_precision, 3), "unsupportedClaims": scores.unsupported_claims,
            "evidenceFailures": evidence_failures, "hallucinatedFields": scores.hallucinated_fields, "detail": scores.detail,
            "repairs": getattr(llm, "repairs", 0) - repairs_before,
            "attempts": [a.log_fields() for a in ledger.attempts[attempts_before:]] if ledger is not None else [],
        })

    usage = getattr(llm, "usage", None)
    return {
        "suite": "extraction",
        "model": getattr(llm, "model_name", None),
        "documents": len(per_case),
        "conditionRecall": round(total.condition_recall, 4),
        "conditionPrecision": round(total.condition_precision, 4),
        "structureAccuracy": round(total.structure_accuracy, 4),
        "evidenceCorrectness": round(total.evidence_correctness, 4),
        "unsupportedClaims": total.unsupported_claims,
        "hallucinatedFields": total.hallucinated_fields,
        "nameAccuracy": round(sum(c["nameCorrect"] for c in per_case) / len(per_case), 4) if per_case else None,
        "verifiedRate": round(sum(c["verification"] == "Verified" for c in per_case) / len(per_case), 4) if per_case else None,
        "meanSecondsPerDocument": round(sum(c["seconds"] for c in per_case) / len(per_case), 2) if per_case else None,
        "tokenUsage": usage,
        "repairRate": round(sum(c["repairs"] for c in per_case) / len(per_case), 4) if per_case else None,
        "ledger": ledger.summary() if ledger is not None else None,
        "cases": per_case,
    }


class GoldReplayLlm:
    """Offline self-check: returns the gold labels as if the model had produced them. Proves the scoring pipeline (expected
    result: perfect scores) without any paid call; it says nothing about Gemini's accuracy."""

    model_name = "gold-replay"

    def __init__(self, dataset: Dataset) -> None:
        self._by_url = {c.source.url: c.gold for c in dataset.cases}

    async def generate(self, *, name, instruction, prompt, schema):  # type: ignore[no-untyped-def]
        url = prompt.split("Source URL: ", 1)[1].split("\n", 1)[0]
        return self._by_url[url]
