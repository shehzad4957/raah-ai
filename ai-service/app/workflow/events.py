"""Execution trace: every agent/tool step emits a Started event and exactly one terminal event (Succeeded/Failed/Skipped).

These are the real events shown in the Agent Execution screen; nothing else produces progress messages.
"""

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from app.schemas.enums import AgentName, StepStatus, WorkflowState
from app.schemas.execution import StepEvent

Sink = Callable[[StepEvent], None]


def _clip(text: str | None, limit: int) -> str | None:
    if text is None:
        return None
    return text if len(text) <= limit else text[: limit - 1] + "…"


class StepRecorder:
    def __init__(self, sink: Sink | None = None, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._sink = sink
        self._clock = clock
        self._sequence = 0
        self.events: list[StepEvent] = []

    def start(self, state: WorkflowState, agent: AgentName, *, tool: str | None = None,
              input_summary: str | None = None) -> "StepHandle":
        handle = StepHandle(self, state, agent, tool, _clip(input_summary, 1000), self._clock())
        self._emit(handle, StepStatus.STARTED)
        return handle

    def _emit(self, handle: "StepHandle", status: StepStatus, *, output_summary: str | None = None,
              source_urls: Sequence[str] = (), error: str | None = None, duration_ms: int | None = None) -> None:
        self._sequence += 1
        event = StepEvent(
            sequence=self._sequence,
            state=handle.state,
            agent=handle.agent,
            tool=handle.tool,
            input_summary=handle.input_summary,
            output_summary=_clip(output_summary, 2000),
            status=status,
            started_at=handle.started_at,
            duration_ms=duration_ms,
            source_urls=list(dict.fromkeys(source_urls))[:50],
            error=_clip(error, 1000),
        )
        self.events.append(event)
        if self._sink is not None:
            self._sink(event)


class StepHandle:
    def __init__(self, recorder: StepRecorder, state: WorkflowState, agent: AgentName, tool: str | None,
                 input_summary: str | None, started_at: datetime) -> None:
        self._recorder = recorder
        self.state = state
        self.agent = agent
        self.tool = tool
        self.input_summary = input_summary
        self.started_at = started_at
        self._t0 = time.perf_counter()
        self._finished = False

    def succeed(self, output_summary: str | None = None, source_urls: Sequence[str] = ()) -> None:
        self._finish(StepStatus.SUCCEEDED, output_summary=output_summary, source_urls=source_urls)

    def fail(self, error: str, source_urls: Sequence[str] = ()) -> None:
        self._finish(StepStatus.FAILED, error=error, source_urls=source_urls)

    def skip(self, reason: str) -> None:
        self._finish(StepStatus.SKIPPED, output_summary=reason)

    def _finish(self, status: StepStatus, **kwargs) -> None:  # type: ignore[no-untyped-def]
        if self._finished:
            raise RuntimeError("a step can only finish once")
        self._finished = True
        duration = int((time.perf_counter() - self._t0) * 1000)
        self._recorder._emit(self, status, duration_ms=duration, **kwargs)
