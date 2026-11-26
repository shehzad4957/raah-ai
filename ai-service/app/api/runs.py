"""POST /v1/runs — runs the navigator and streams NDJSON: {"type":"step","data":StepEvent} lines, then exactly one
{"type":"report","data":FinalReport} or {"type":"error","message":...} line."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.agents.orchestrator import execute_run
from app.core.security import require_service_key
from app.schemas.execution import RunRequest
from app.workflow.events import StepRecorder
from app.workflow.runner import WorkflowDeps

logger = logging.getLogger("raah.runs")
router = APIRouter(prefix="/v1", tags=["runs"], dependencies=[Depends(require_service_key)])

DepsFactory = Callable[[], AbstractAsyncContextManager[WorkflowDeps]]


def _line(payload: dict) -> bytes:  # type: ignore[type-arg]
    return (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")


@router.post("/runs")
async def start_run(run: RunRequest, request: Request) -> StreamingResponse:
    deps_factory: DepsFactory = request.app.state.deps_factory
    queue: asyncio.Queue[bytes | None] = asyncio.Queue()
    recorder = StepRecorder(sink=lambda e: queue.put_nowait(_line({"type": "step", "data": e.model_dump(mode="json", by_alias=True)})))

    async def produce() -> None:
        try:
            async with deps_factory() as deps:
                report = await execute_run(run, deps, recorder)
            queue.put_nowait(_line({"type": "report", "data": report.model_dump(mode="json", by_alias=True)}))
        except Exception:  # details are logged server-side only
            logger.exception("run failed", extra={"request_id": run.run_id})
            queue.put_nowait(_line({"type": "error", "message": "The run failed unexpectedly."}))
        finally:
            queue.put_nowait(None)

    async def stream() -> AsyncIterator[bytes]:
        task = asyncio.create_task(produce())
        try:
            while (item := await queue.get()) is not None:
                yield item
        finally:
            if not task.done():
                task.cancel()  # the backend disconnected: stop fetching and calling the model

    return StreamingResponse(stream(), media_type="application/x-ndjson")
