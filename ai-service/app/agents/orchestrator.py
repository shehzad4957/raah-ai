"""The ADK orchestrator: a custom BaseAgent that drives the navigator workflow inside an ADK Runner.

The run request arrives through session state ("raah:request"); every workflow state change is emitted as an ADK Event
whose state_delta records the current state, and the final typed report is written to session state ("raah:report").
Control flow is the explicit state machine in workflow/runner.py — the LLM never decides which agent runs next.
"""

import uuid
from collections.abc import AsyncGenerator

from google.adk.agents import BaseAgent, InvocationContext
from google.adk.events import Event, EventActions
from google.adk.runners import InMemoryRunner
from google.genai import types
from pydantic import PrivateAttr

from app.schemas.execution import FinalReport, RunRequest
from app.workflow.events import StepRecorder
from app.workflow.runner import Workflow, WorkflowDeps

REQUEST_KEY = "raah:request"
STATE_KEY = "raah:state"
REPORT_KEY = "raah:report"
APP_NAME = "raah-navigator"


class RaahOrchestrator(BaseAgent):
    _deps: WorkflowDeps = PrivateAttr()
    _recorder: StepRecorder = PrivateAttr()

    def __init__(self, deps: WorkflowDeps, recorder: StepRecorder) -> None:
        super().__init__(name="raah_orchestrator", description="Coordinates discovery, extraction, verification, eligibility and planning.")
        self._deps = deps
        self._recorder = recorder

    async def _run_async_impl(self, ctx: InvocationContext) -> AsyncGenerator[Event, None]:
        request = RunRequest.model_validate(ctx.session.state[REQUEST_KEY])
        workflow = Workflow(self._deps, self._recorder)
        async for state in workflow.stages(request):
            yield Event(author=self.name, invocation_id=ctx.invocation_id,
                        actions=EventActions(state_delta={STATE_KEY: str(state)}))
        assert workflow.report is not None
        yield Event(
            author=self.name, invocation_id=ctx.invocation_id,
            content=types.Content(role="model", parts=[types.Part(text=f"Run finished: {workflow.report.state}")]),
            actions=EventActions(state_delta={STATE_KEY: str(workflow.report.state),
                                              REPORT_KEY: workflow.report.model_dump(mode="json", by_alias=True)}),
        )


async def execute_run(request: RunRequest, deps: WorkflowDeps, recorder: StepRecorder) -> FinalReport:
    """Runs one navigator request through the ADK Runner and returns the report stored in session state."""
    orchestrator = RaahOrchestrator(deps, recorder)
    runner = InMemoryRunner(agent=orchestrator, app_name=APP_NAME)
    session = await runner.session_service.create_session(
        app_name=APP_NAME, user_id="backend", session_id=uuid.uuid4().hex,
        state={REQUEST_KEY: request.model_dump(mode="json", by_alias=True)})
    message = types.Content(role="user", parts=[types.Part(text="Run the RAAH navigator workflow.")])
    async for _ in runner.run_async(user_id="backend", session_id=session.id, new_message=message):
        pass
    final = await runner.session_service.get_session(app_name=APP_NAME, user_id="backend", session_id=session.id)
    if final is None or REPORT_KEY not in final.state:
        raise RuntimeError("orchestrator finished without a report")
    return FinalReport.model_validate(final.state[REPORT_KEY])
