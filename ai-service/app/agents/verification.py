"""Agent 3 — Verification. Deterministic: runs the checks in `verification/checks.py`, derives the status by fixed rules,
and builds the `OpportunityRecord` the backend stores. It never asks an LLM whether an opportunity is genuine."""

import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from app.context import get_context
from app.schemas.enums import AgentName, DataOrigin, VerificationStatus, WorkflowState
from app.schemas.enums import VerificationCheckName as Check
from app.schemas.extraction import ExtractionResult, SourceText
from app.schemas.opportunity import ExtractedOpportunity, OpportunityCycleRecord, OpportunityRecord, SourceDocument
from app.schemas.verification import VerificationCheck, VerificationResult
from app.schemas.verification_report import VerificationReport, VerifiedOpportunity
from app.sources.registry import SourceRegistry
from app.tools.text import url_hash
from app.verification import checks as vc
from app.workflow.events import StepRecorder

DEFAULT_FRESHNESS: timedelta = get_context().freshness  # education-context/operational/policies.yaml
_SLUG_PART = re.compile(r"[^a-z0-9]+")


def slugify(*parts: str) -> str:
    slug = _SLUG_PART.sub("-", " ".join(parts).lower()).strip("-")
    return slug[:200].rstrip("-") or "opportunity"


def verify(extracted: ExtractedOpportunity, documents: dict[str, SourceText], registry: SourceRegistry, now: datetime,
           conflicts: list[str], freshness: timedelta = DEFAULT_FRESHNESS) -> VerificationResult:
    checks: list[VerificationCheck] = []
    checks += vc.check_sources(extracted, documents)
    checks += vc.check_domains(extracted, registry)
    evidence_checks, matched = vc.check_evidence(extracted, documents)
    checks += evidence_checks
    checks += vc.check_required_evidence(extracted)
    checks += vc.check_dates(extracted)
    checks += vc.check_expiry(extracted, now.date(), closes_evidence_matched="closes_on" in matched)
    checks += vc.check_freshness(extracted, documents, now, freshness)
    checks.append(VerificationCheck(check=Check.NO_CONFLICTS, passed=not conflicts,
                                    detail="; ".join(conflicts)[:1000] if conflicts else "no conflicting sources"))
    return VerificationResult(status=vc.derive_status(checks), checks=checks, conflicts=conflicts, checked_at=now)


def build_record(extracted: ExtractedOpportunity, documents: dict[str, SourceText], registry: SourceRegistry,
                 verification: VerificationResult, prompt_version: str | None = None) -> OpportunityRecord:
    primary_url = extracted.source_urls[0]
    primary = documents.get(primary_url)
    source = registry.source_for_url(primary_url)
    # Factual fallbacks only: the page title and the registered publisher of the page — never an invented name.
    name = extracted.name.value or (primary.title if primary and primary.title else primary_url)
    sponsor = extracted.sponsor.value or (source.name if source else urlsplit(primary_url).hostname or "Unknown publisher")
    fingerprint = (primary.content_hash if primary and primary.content_hash else url_hash(primary_url))[:8]
    levels = extracted.education_levels.value or []

    cycle = OpportunityCycleRecord(
        # Without a stated cycle, a content-derived label: changed content → new cycle row, never an overwrite.
        cycle_label=(extracted.cycle_label.value or f"unlabelled-{fingerprint}")[:50],
        target_level=levels[0] if len(levels) == 1 else None,
        opens_on=extracted.opens_on.value,
        # Dates are kept as stated; a record with inconsistent dates is NeedsReview and keeps only the closing date.
        closes_on=extracted.closes_on.value if not (extracted.opens_on.value and extracted.closes_on.value
                                                    and extracted.closes_on.value < extracted.opens_on.value) else None,
        application_url=extracted.application_url.value,
        procedure=extracted.procedure.value or [],
        required_documents=extracted.required_documents,
        requirements=extracted.requirements,
        data_origin=DataOrigin.LIVE,
        verification=verification,
        extraction_prompt_version=prompt_version,
    )
    sources = [
        SourceDocument(
            url=url,
            url_hash=url_hash(url),
            domain=(urlsplit(url).hostname or "").lower(),
            title=documents[url].title if url in documents else None,
            content_type=documents[url].content_type if url in documents else None,
            content_hash=documents[url].content_hash if url in documents else None,
            retrieved_at=(documents[url].retrieved_at if url in documents else None) or verification.checked_at,
            reachable=url in documents,
            failure_reason=None if url in documents else "not retrieved in this run",
        )
        for url in extracted.source_urls
    ]
    return OpportunityRecord(
        slug=slugify(source.id if source else "unlisted", name),
        name=name[:300],
        sponsor=sponsor[:200],
        opportunity_type=extracted.opportunity_type.value,
        cycle=cycle,
        sources=sources,
    )


# Descriptive labels: a wrong one is cosmetic, so a value whose quote is not verbatim is dropped (left unknown) instead of
# sending the whole opportunity to review. Requirements, dates, name and links stay strict (2026-11-24, D-031).
DESCRIPTIVE_LABELS = ("sponsor", "opportunity_type", "education_levels")


def drop_unverified_labels(extracted: ExtractedOpportunity,
                           documents: dict[str, SourceText]) -> tuple[ExtractedOpportunity, list[str]]:
    checks, matched = vc.check_evidence(extracted, documents)
    unmatched = {c.field for c in checks if not c.passed}
    dropped = [label for label in DESCRIPTIVE_LABELS
               if label in unmatched and label not in matched and getattr(extracted, label).value is not None]
    if not dropped:
        return extracted, []
    cleaned = extracted.model_copy(update={label: type(getattr(extracted, label))() for label in dropped})
    return cleaned, [f"{', '.join(dropped)} left unknown: the quoted passage was not found verbatim in the source"]


class VerificationAgent:
    def __init__(self, registry: SourceRegistry, recorder: StepRecorder,
                 now: Callable[[], datetime] = lambda: datetime.now(UTC), freshness: timedelta = DEFAULT_FRESHNESS) -> None:
        self._registry = registry
        self._recorder = recorder
        self._now = now
        self._freshness = freshness

    def run(self, extraction: ExtractionResult) -> VerificationReport:
        overall = self._recorder.start(WorkflowState.VERIFICATION_RUNNING, AgentName.VERIFICATION,
                                       input_summary=f"{len(extraction.extracted)} extracted opportunities")
        now = self._now()
        documents = {d.url: d for d in extraction.documents}
        conflicts = vc.find_conflicts(extraction.extracted)
        report = VerificationReport()

        for i, extracted in enumerate(extraction.extracted):
            label = extracted.name.value or extracted.source_urls[0]
            step = self._recorder.start(WorkflowState.VERIFICATION_RUNNING, AgentName.VERIFICATION,
                                        tool="verify_opportunity", input_summary=label)
            extracted, dropped_notes = drop_unverified_labels(extracted, documents)
            report.notes += [f"{label}: {n}" for n in dropped_notes]
            result = verify(extracted, documents, self._registry, now, conflicts.get(i, []), self._freshness)
            record = build_record(extracted, documents, self._registry, result, extraction.prompt_version)
            report.opportunities.append(VerifiedOpportunity(record=record, extracted=extracted))
            failed = [c for c in result.checks if not c.passed]
            step.succeed(f"{result.status}: {len(result.checks) - len(failed)}/{len(result.checks)} checks passed"
                         + (f"; first issue: {failed[0].detail}" if failed else ""), extracted.source_urls)

        counts = Counter(o.record.cycle.verification.status for o in report.opportunities)
        review = counts[VerificationStatus.NEEDS_REVIEW]
        if review:
            report.notes.append(f"{review} opportunit{'y' if review == 1 else 'ies'} need human review before being treated as verified.")
        overall.succeed(", ".join(f"{n} {s}" for s, n in sorted(counts.items())) or "nothing to verify")
        return report
