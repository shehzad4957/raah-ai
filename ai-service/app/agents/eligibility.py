"""Agent 4 — Eligibility Evaluation. A thin, traced wrapper around the deterministic engine; it makes no LLM calls."""

from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime

from app.eligibility.engine import evaluate
from app.schemas.eligibility import EligibilityReport
from app.schemas.enums import AgentName, WorkflowState
from app.schemas.profile import StudentProfile
from app.schemas.verification_report import VerificationReport
from app.workflow.events import StepRecorder


class EligibilityAgent:
    def __init__(self, recorder: StepRecorder, today: Callable[[], date] = lambda: datetime.now(UTC).date()) -> None:
        self._recorder = recorder
        self._today = today

    def run(self, profile: StudentProfile, verification: VerificationReport) -> EligibilityReport:
        overall = self._recorder.start(WorkflowState.ELIGIBILITY_RUNNING, AgentName.ELIGIBILITY,
                                       input_summary=f"{len(verification.opportunities)} opportunities")
        today = self._today()
        report = EligibilityReport()
        for item in verification.opportunities:
            step = self._recorder.start(WorkflowState.ELIGIBILITY_RUNNING, AgentName.ELIGIBILITY, tool="evaluate_eligibility",
                                        input_summary=item.record.name)
            evaluation = evaluate(profile, item.record, today)
            report.evaluations.append(evaluation)
            step.succeed(f"{evaluation.classification}: {len(evaluation.matched)} met, {len(evaluation.failed)} not met, "
                         f"{len(evaluation.missing)} to confirm", [s.url for s in item.record.sources])
        report.missing_profile_fields = sorted({f for e in report.evaluations for f in e.missing_profile_fields})
        counts = Counter(e.classification for e in report.evaluations)
        overall.succeed(", ".join(f"{n} {c}" for c, n in sorted(counts.items())) or "nothing to evaluate")
        return report
