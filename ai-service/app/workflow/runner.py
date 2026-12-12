"""The navigator workflow: an explicit, deterministic state machine over the five agents.

States: RequestReceived → ProfileValidation → [NeedsInfo] → Discovery → Extraction → Verification → Eligibility → Planning
        → Completed | NeedsHumanReview | Failed.
The orchestrator decides which research agents are needed (fresh cached records skip them), applies a timeout to each agent,
records every decision as a step, and continues with whatever succeeded. It never lets an LLM choose the control flow.
"""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TypeVar
from urllib.parse import urlsplit

from app.agents import profile_parser
from app.context import get_context
from app.agents.discovery import DiscoveryAgent, _fair_top
from app.agents.eligibility import EligibilityAgent
from app.agents.extraction import ExtractionAgent, ExtractionLimits
from app.agents.planning import PlanningAgent
from app.agents.search import GroundingRedirectResolver, SearchProvider
from app.agents.verification import VerificationAgent
from app.llm.structured import StructuredLlm
from app.llm.usage import UsageLedger
from app.relevance.filter import Skipped, StudentGoal, build_goal, filter_candidates, filter_records, skipped_note
from app.schemas.discovery import DiscoveredSource
from app.schemas.enums import AgentName, VerificationStatus, WorkflowState as S
from app.schemas.execution import FinalReport, OpportunityResult, RunRequest
from app.schemas.opportunity import OpportunityRecord
from app.schemas.verification_report import VerificationReport, VerifiedOpportunity
from app.sources.registry import SourceRegistry
from app.tools.ocr import OcrProvider
from app.tools.safe_fetch import SafeFetcher
from app.tools.text import canonical_url
from app.workflow.events import StepRecorder

T = TypeVar("T")

# Pages that only list or link to other pages; they rarely describe one opportunity's conditions.
INDEX_PATH_HINTS = ("sitedownloads", "newsandnotices", "seeall", "/pages/default.aspx", "announcements.aspx")


@dataclass(frozen=True)
class WorkflowLimits:
    agent_timeout_seconds: float = 240.0
    # Defaults come from education-context/operational/policies.yaml (D-043); tests may still pass their own values.
    freshness: timedelta = field(default_factory=lambda: get_context().freshness)
    max_documents: int = field(default_factory=lambda: get_context().max_documents_per_run)


@dataclass
class WorkflowDeps:
    registry: SourceRegistry
    fetcher: SafeFetcher
    search: SearchProvider | None = None
    resolver: GroundingRedirectResolver | None = None
    llm: StructuredLlm | None = None
    ocr: OcrProvider | None = None
    planning_ai_wording: bool = True
    ledger: UsageLedger | None = None
    now: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    limits: WorkflowLimits = field(default_factory=WorkflowLimits)


class AgentTimeout(Exception):
    pass


def split_by_recent_reads(candidates: list[DiscoveredSource], fresh: list[OpportunityRecord]
                          ) -> tuple[list[OpportunityRecord], list[DiscoveredSource]]:
    """Pages read and verified within the freshness window are reused instead of being sent to Gemini again.
    Returns (records to reuse, candidates still to read)."""
    by_url: dict[str, list[OpportunityRecord]] = {}
    settled = (VerificationStatus.VERIFIED, VerificationStatus.EXPIRED)  # a page that needed review is worth reading again
    for record in (r for r in fresh if r.cycle.verification.status in settled):
        for source in record.sources:
            by_url.setdefault(canonical_url(source.url), []).append(record)
    reused: dict[tuple[str, str], OpportunityRecord] = {}
    to_read: list[DiscoveredSource] = []
    for candidate in candidates:
        records = by_url.get(canonical_url(candidate.url))
        if records:
            for record in records:
                reused.setdefault((record.slug, record.cycle.cycle_label), record)
        else:
            to_read.append(candidate)
    return list(reused.values()), to_read


def select_for_extraction(candidates: list[DiscoveredSource], limit: int) -> list[DiscoveredSource]:
    """Skip list-only pages, then share the budget fairly across sources (best-first within each)."""
    specific = [c for c in candidates if not any(h in urlsplit(c.url).path.lower() for h in INDEX_PATH_HINTS)]
    return _fair_top(specific, limit)


def fresh_cached_records(records: list[OpportunityRecord], now: datetime, freshness: timedelta) -> list[OpportunityRecord]:
    return [r for r in records
            if r.cycle.verification.status in (VerificationStatus.VERIFIED, VerificationStatus.NEEDS_REVIEW, VerificationStatus.EXPIRED)
            and all(now - s.retrieved_at <= freshness for s in r.sources)]


def reusable_cached_records(goal: StudentGoal, records: list[OpportunityRecord],
                            registry: SourceRegistry) -> list[OpportunityRecord]:
    """Recent records may replace research only if they answer THIS student's goal: some must be relevant, and when a
    university is named, at least one must come from it. Otherwise (e.g. a previous search found only other fields) research."""
    relevant, _ = filter_records(goal, records, registry)
    if not relevant or not goal.target_source_ids:
        return relevant
    from_target = any(s is not None and s.id in goal.target_source_ids
                      for r in relevant for s in (registry.source_for_url(d.url) for d in r.sources))
    return relevant if from_target else []


class Workflow:
    def __init__(self, deps: WorkflowDeps, recorder: StepRecorder) -> None:
        self.deps = deps
        self.recorder = recorder
        self.state = S.REQUEST_RECEIVED
        self.report: FinalReport | None = None

    async def run(self, request: RunRequest) -> FinalReport:
        async for _ in self.stages(request):
            pass
        assert self.report is not None
        return self.report

    async def stages(self, request: RunRequest) -> AsyncIterator[S]:
        """Yields each state as it is entered (the ADK orchestrator turns these into session-state events)."""
        notes: list[str] = []
        yield self._enter(S.PROFILE_VALIDATION)
        profile = await self._validate_profile(request, notes)
        missing = profile_parser.critical_missing(profile)
        if missing:
            self._finish(request, S.NEEDS_INFO, profile, [], missing, notes, research=False)
            yield self.state
            return

        assert profile is not None  # critical_missing rejects a missing profile
        goal = build_goal(profile, self.deps.registry)
        now = self.deps.now()
        fresh = fresh_cached_records(request.cached_records, now, self.deps.limits.freshness)
        cached = reusable_cached_records(goal, fresh, self.deps.registry)
        verification: VerificationReport
        if cached:
            decision = self.recorder.start(S.DISCOVERY_RUNNING, AgentName.ORCHESTRATOR, tool="plan_research")
            decision.skip(f"Reusing {len(cached)} verified record(s) checked within {self.deps.limits.freshness.days} days; "
                          "discovery, extraction and verification not needed")
            verification = VerificationReport(opportunities=[VerifiedOpportunity(record=r) for r in cached])
            research = False
        else:
            research = True
            yield self._enter(S.DISCOVERY_RUNNING)
            discovery = await self._guarded(
                DiscoveryAgent(self.deps.fetcher, self.deps.registry, self.recorder, self.deps.search, self.deps.resolver).run(profile),
                "Discovery")
            if discovery is None or not discovery.candidates:
                notes.append("No official source could be reached or no candidate pages were found.")
                self._finish(request, S.FAILED, profile, [], [], notes, research)
                yield self.state
                return
            notes += discovery.notes
            relevant, skipped = filter_candidates(goal, discovery.candidates, self.deps.registry)
            self._record_relevance(S.DISCOVERY_RUNNING, goal, len(discovery.candidates), skipped, before_reading=True, notes=notes)
            if not relevant:
                notes.append(f"No official page relevant to {goal.describe()} was found in the sources searched.")
                self._finish(request, S.COMPLETED, profile, [], [], notes, research)
                yield self.state
                return
            reused, to_read = split_by_recent_reads(relevant, fresh)
            if reused:
                self.recorder.start(S.DISCOVERY_RUNNING, AgentName.ORCHESTRATOR, tool="reuse_recent_reads",
                                    input_summary=f"{len(relevant)} relevant pages").succeed(
                    f"{len(reused)} opportunit{'y' if len(reused) == 1 else 'ies'} reused from pages read within "
                    f"{self.deps.limits.freshness.days} days (no AI call); {len(to_read)} page(s) still to read")
            selected = select_for_extraction(to_read, self.deps.limits.max_documents)

            yield self._enter(S.EXTRACTION_RUNNING)
            extraction_agent = ExtractionAgent(self.deps.fetcher, self.recorder, self.deps.llm, self.deps.ocr,
                                               ExtractionLimits(max_documents=self.deps.limits.max_documents))
            extraction = await self._guarded(extraction_agent.run(discovery.model_copy(update={"candidates": selected})), "Extraction")
            if extraction is None:
                self._finish(request, S.FAILED, profile, [], [], notes, research)
                yield self.state
                return
            notes += extraction.notes

            yield self._enter(S.VERIFICATION_RUNNING)
            verification = VerificationAgent(self.deps.registry, self.recorder, now=self.deps.now).run(extraction)
            notes += verification.notes
            new_keys = {(v.record.slug, v.record.cycle.cycle_label) for v in verification.opportunities}
            verification = verification.model_copy(update={"opportunities": verification.opportunities + [
                VerifiedOpportunity(record=r) for r in reused if (r.slug, r.cycle.cycle_label) not in new_keys]})

        kept, skipped = filter_records(goal, [v.record for v in verification.opportunities], self.deps.registry)
        self._record_relevance(S.VERIFICATION_RUNNING, goal, len(verification.opportunities), skipped, before_reading=False, notes=notes)
        kept_ids = {id(r) for r in kept}
        verification = verification.model_copy(
            update={"opportunities": [v for v in verification.opportunities if id(v.record) in kept_ids]})

        yield self._enter(S.ELIGIBILITY_RUNNING)
        eligibility = EligibilityAgent(self.recorder, today=lambda: now.date()).run(profile, verification)

        yield self._enter(S.PLANNING_RUNNING)
        planning_llm = self.deps.llm if self.deps.planning_ai_wording else None
        planning = await self._guarded(PlanningAgent(self.recorder, planning_llm).run(verification, eligibility), "Planning")
        notes += planning.notes if planning else ["Planning did not complete; eligibility results are still shown."]
        plans = {(p.opportunity_slug, p.cycle_label): p for p in (planning.plans if planning else [])}

        records = {(v.record.slug, v.record.cycle.cycle_label): v.record for v in verification.opportunities}
        results = [OpportunityResult(record=records[(e.opportunity_slug, e.cycle_label)], evaluation=e,
                                     plan=plans.get((e.opportunity_slug, e.cycle_label)))
                   for e in eligibility.evaluations]
        if not results:
            notes.append("No opportunity could be extracted and verified in this run.")
        needs_review = any(r.record.cycle.verification.status == VerificationStatus.NEEDS_REVIEW for r in results)
        self._finish(request, S.NEEDS_HUMAN_REVIEW if needs_review else S.COMPLETED, profile, results,
                     eligibility.missing_profile_fields, notes, research)
        yield self.state

    # ---- helpers -----------------------------------------------------------------------------------------------

    def _record_relevance(self, state: S, goal: StudentGoal, total: int, skipped: list[Skipped], *, before_reading: bool,
                          notes: list[str]) -> None:
        what = "pages" if before_reading else "opportunities"
        step = self.recorder.start(state, AgentName.ORCHESTRATOR, tool="relevance_filter",
                                   input_summary=f"{total} {what} checked against: {goal.describe()}")
        step.succeed(f"{total - len(skipped)} relevant, {len(skipped)} not relevant")
        note = skipped_note(goal, skipped, before_reading=before_reading)
        if note:
            notes.append(note)

    def _enter(self, state: S) -> S:
        self.state = state
        return state

    async def _validate_profile(self, request: RunRequest, notes: list[str]):  # type: ignore[no-untyped-def]
        step = self.recorder.start(S.PROFILE_VALIDATION, AgentName.ORCHESTRATOR, tool="validate_profile",
                                   input_summary="structured profile" + (" + request text" if request.request_text else ""))
        parsed = None
        if request.request_text and self.deps.llm is not None:
            try:
                parsed, parse_notes = await asyncio.wait_for(profile_parser.parse_request(request.request_text, self.deps.llm),
                                                             self.deps.limits.agent_timeout_seconds)
                notes += [f"profile: {n}" for n in parse_notes]
            except Exception as exc:  # parsing is optional; the structured profile still works
                notes.append(f"The request text could not be interpreted ({type(exc).__name__}); the saved profile was used.")
        elif request.request_text:
            notes.append("The request text was not interpreted (Gemini not configured); the saved profile was used.")
        profile = profile_parser.complete(profile_parser.merge(request.profile, parsed))
        missing = profile_parser.critical_missing(profile)
        if missing:
            step.fail(f"Critical information missing: {', '.join(missing)}")
        else:
            step.succeed("Profile valid" + (" (merged with details from the request text)" if parsed else ""))
        return profile

    async def _guarded(self, coro: Awaitable[T], name: str) -> T | None:
        try:
            return await asyncio.wait_for(coro, self.deps.limits.agent_timeout_seconds)
        except TimeoutError:
            self.recorder.start(self.state, AgentName.ORCHESTRATOR, tool="timeout").fail(
                f"{name} agent exceeded {self.deps.limits.agent_timeout_seconds:.0f} s")
        except Exception as exc:  # an agent crash is recorded; the run ends or continues honestly
            self.recorder.start(self.state, AgentName.ORCHESTRATOR, tool="agent_error").fail(f"{name} agent failed: {type(exc).__name__}")
        return None

    def _finish(self, request: RunRequest, state: S, profile, results, missing, notes, research: bool) -> None:  # type: ignore[no-untyped-def]
        self.state = state
        summary = {S.NEEDS_INFO: "More information is needed: " + ", ".join(missing)}.get(
            state, f"{len(results)} opportunities evaluated")
        if self.deps.ledger is not None and self.deps.ledger.attempts:
            self.recorder.start(state, AgentName.ORCHESTRATOR, tool="ai_usage").succeed(self.deps.ledger.describe())
        step = self.recorder.start(state, AgentName.ORCHESTRATOR, tool="finish")
        (step.fail if state == S.FAILED else step.succeed)(summary)  # type: ignore[operator]
        self.report = FinalReport(run_id=request.run_id, state=state, profile_used=profile, results=results,
                                  missing_profile_fields=missing, research_performed=research, notes=list(dict.fromkeys(notes)))
