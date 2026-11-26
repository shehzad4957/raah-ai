"""Structured-output LLM boundary. Business code depends on `StructuredLlm`, never on the Gemini/ADK SDKs directly."""

import json
import uuid
from typing import Any, Protocol, TypeVar

from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.llm.gemini import (NOT_CONFIGURED, ModelReply, Operation, attempt_call, call_gate, gemini_model, generation_config,
                            model_chain, new_ledger, with_fallback)
from app.llm.usage import UsageLedger, add_usage

T = TypeVar("T", bound=BaseModel)

MAX_REPAIR_ATTEMPTS = 1


class LlmOutputError(Exception):
    """The model did not return output matching the schema, even after a repair attempt."""


class StructuredLlm(Protocol):
    model_name: str

    async def generate(self, *, name: str, instruction: str, prompt: str, schema: type[T]) -> T: ...


def parse_or_none(schema: type[T], text: str) -> tuple[T | None, str | None]:
    try:
        return schema.model_validate_json(text), None
    except ValidationError as exc:
        return None, str(exc)[:1500]


class GeminiStructuredLlm:
    """ADK LlmAgent with output_schema. The fixed instruction is sent as `static_instruction`, which ADK passes literally
    (the `instruction` field would template `{placeholders}` from session state). Untrusted content travels only in the
    user message. `name` selects the operation's generation settings (thinking level, max_output_tokens)."""

    def __init__(self, settings: Settings, ledger: UsageLedger | None = None, temperature: float = 0.1) -> None:
        if not settings.llm_config_complete or settings.llm_model is None:
            raise ValueError(NOT_CONFIGURED)
        self.model_name = settings.llm_model
        self._settings = settings
        self.ledger = ledger or new_ledger(settings)
        names = model_chain(settings)
        self._models = {name: gemini_model(settings, name) for name in names}
        self._chain = [(name, call_gate(settings, name)) for name in names]
        self._gates = dict(self._chain)
        self._configs = {op: generation_config(settings, op, temperature=temperature)
                         for op in (Operation.EXTRACTION, Operation.PROFILE, Operation.PLANNING)}
        self.repairs = 0
        self.last_model: str | None = None

    @property
    def usage(self) -> dict[str, Any]:
        """Cumulative usage for evaluation reports (all operations of this instance), from the ledger."""
        t = self.ledger.totals()
        return {"calls": t["attempts"], "promptTokens": t["promptTokens"], "outputTokens": t["outputTokens"],
                "thinkingTokens": t["thinkingTokens"], "estimatedCostUsd": t["estimatedCostUsd"]}

    async def generate(self, *, name: str, instruction: str, prompt: str, schema: type[T]) -> T:
        # OutputTruncatedError propagates from _run: a truncated (partial) reply is never parsed or sent to repair.
        text = await self._run(name, instruction, prompt, schema)
        parsed, error = parse_or_none(schema, text)
        attempts = 0
        while parsed is None and attempts < MAX_REPAIR_ATTEMPTS:
            attempts += 1
            self.repairs += 1
            repair = (f"{prompt}\n\nYour previous answer did not match the required JSON schema. "
                      f"Validation errors:\n{error}\nReturn only corrected JSON.")
            text = await self._run(name, instruction, repair, schema)
            parsed, error = parse_or_none(schema, text)
        if parsed is None:
            raise LlmOutputError(f"model output did not match {schema.__name__}: {error}")
        return parsed

    async def _run(self, name: str, instruction: str, prompt: str, schema: type[BaseModel]) -> str:
        operation = Operation(name)
        input_chars = len(instruction) + len(prompt) + len(json.dumps(schema.model_json_schema()))

        async def on_model(model: str) -> str:
            reply = await attempt_call(settings=self._settings, ledger=self.ledger, operation=operation, model=model,
                                       gate=self._gates[model], input_chars=input_chars,
                                       call=lambda: self._invoke(model, operation, instruction, prompt, schema))
            self.last_model = model
            return reply.text

        return await with_fallback(self._chain, on_model)

    async def _invoke(self, model: str, operation: Operation, instruction: str, prompt: str,
                      schema: type[BaseModel]) -> ModelReply:
        """One request through ADK. Usage is summed over every event; MAX_TOKENS on any event marks the reply truncated."""
        agent = LlmAgent(
            name=operation.value,
            model=self._models[model],
            static_instruction=instruction,
            output_schema=schema,
            include_contents="none",
            generate_content_config=self._configs[operation],
        )
        runner = Runner(app_name="raah", agent=agent, session_service=InMemorySessionService(), auto_create_session=True)
        final = ""
        usage = None
        finish = None
        message = types.Content(role="user", parts=[types.Part(text=prompt)])
        async for event in runner.run_async(user_id="raah", session_id=uuid.uuid4().hex, new_message=message):
            usage = add_usage(usage, event.usage_metadata)
            if event.finish_reason is not None and finish != types.FinishReason.MAX_TOKENS:
                finish = event.finish_reason
            if event.is_final_response() and event.content and event.content.parts:
                final = "".join(part.text or "" for part in event.content.parts if not part.thought)
        return ModelReply(final, usage, finish)
