"""Shared Gemini call policy on Vertex AI: one client configuration, per-operation generation settings, an attempt loop that
records every attempt in the run's usage ledger, per-attempt timeout, pacing and the daily-quota breaker.

Authentication is Application Default Credentials (decision D-032); no API key is ever passed or read by this service.
Retries run here, not inside google-genai (decision D-039): the SDK is set to a single attempt per request so that every
attempt, including failed and timed-out ones, is visible to the ledger and checked against the run's spending cap.
"""

import asyncio
import math
import random
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, TypeVar

import httpx
from google import genai
from google.adk.models.google_llm import Gemini
from google.genai import types

from app.config import Settings
from app.llm.usage import Outcome, Prices, UsageLedger

RETRYABLE_STATUS = (429, 500, 502, 503, 504)

NOT_CONFIGURED = "Vertex AI is not configured (GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION and LLM_MODEL are required)"


class Operation(StrEnum):
    EXTRACTION = "extraction"
    PROFILE = "profile_parser"
    PLANNING = "planning"
    OCR = "ocr"
    SEARCH = "search"


# Thinking tokens count against max_output_tokens. Sizes approved in the D-039 design.
MAX_OUTPUT_TOKENS: dict[Operation, int] = {
    Operation.EXTRACTION: 8192, Operation.PROFILE: 1024, Operation.PLANNING: 1024, Operation.OCR: 4096, Operation.SEARCH: 2048,
}
# Worst-case input not visible as prompt text: a rendered PDF page image (assumption: <= 2,000 tokens) and grounding results.
EXTRA_INPUT_TOKENS: dict[Operation, int] = {Operation.OCR: 2000, Operation.SEARCH: 4000}
# Deliberately pessimistic characters-per-token for worst-case estimates (English is ~4; Urdu and tables are denser).
WORST_CASE_CHARS_PER_TOKEN = 2.5


def _thinking_setting(settings: Settings, operation: Operation) -> str:
    return {
        Operation.EXTRACTION: settings.llm_thinking_extraction, Operation.PROFILE: settings.llm_thinking_profile,
        Operation.PLANNING: settings.llm_thinking_planning, Operation.OCR: settings.llm_thinking_ocr,
        Operation.SEARCH: settings.llm_thinking_search,
    }[operation]


def generation_config(settings: Settings, operation: Operation, *, temperature: float | None = None
                      ) -> types.GenerateContentConfig:
    """Only `thinking_level` is ever set; `thinking_budget` is deprecated for Gemini 3+ and combining both is a 400 error."""
    level = _thinking_setting(settings, operation)
    thinking = types.ThinkingConfig(thinking_level=types.ThinkingLevel(level.upper())) if level else None
    return types.GenerateContentConfig(temperature=temperature, max_output_tokens=MAX_OUTPUT_TOKENS[operation],
                                       thinking_config=thinking)


def prices(settings: Settings) -> Prices:
    return Prices(settings.llm_price_input_per_million, settings.llm_price_output_per_million)


def new_ledger(settings: Settings) -> UsageLedger:
    return UsageLedger(prices(settings), settings.llm_max_run_cost_usd)


def worst_case_cost(settings: Settings, operation: Operation, input_chars: int) -> float:
    input_tokens = math.ceil(input_chars / WORST_CASE_CHARS_PER_TOKEN) + EXTRA_INPUT_TOKENS.get(operation, 0)
    return prices(settings).cost(input_tokens, MAX_OUTPUT_TOKENS[operation])


def sdk_retry_options() -> types.HttpRetryOptions:
    # One attempt per SDK request; retries happen in `attempt_call` so the ledger sees each one.
    return types.HttpRetryOptions(attempts=1)


def http_options(settings: Settings) -> types.HttpOptions:
    # HttpOptions.timeout is in milliseconds and applies to each attempt.
    return types.HttpOptions(timeout=round(settings.llm_timeout_seconds * 1000), retry_options=sdk_retry_options())


def vertex_client_kwargs(settings: Settings) -> dict[str, Any]:
    """google.genai.Client arguments for Vertex AI. Explicit project/location make the SDK ignore any API key found in the
    process environment, so the backend can never silently switch to the Gemini Developer API."""
    if not settings.llm_config_complete:
        raise ValueError(NOT_CONFIGURED)
    return {"enterprise": True, "project": settings.google_cloud_project, "location": settings.google_cloud_location,
            "http_options": http_options(settings)}


def genai_client(settings: Settings) -> genai.Client:
    """Builds the client without any network call; credentials are loaded on the first request."""
    return genai.Client(**vertex_client_kwargs(settings))


def model_chain(settings: Settings) -> list[str]:
    """LLM_MODEL first, then LLM_FALLBACK_MODELS in order (empty by default on Vertex AI)."""
    names = [settings.llm_model or "", *settings.llm_fallback_model_list]
    return [n for n in dict.fromkeys(names) if n]


def gemini_model(settings: Settings, model: str | None = None) -> Gemini:
    kwargs = vertex_client_kwargs(settings)
    return Gemini(model=model or settings.llm_model, retry_options=sdk_retry_options(), client_kwargs=kwargs)


_AUTH_ERROR_TYPES = ("RefreshError", "DefaultCredentialsError")


def error_label(exc: BaseException) -> str:
    """Exception type plus HTTP status when the SDK reports one, e.g. 'ClientError 403'. Never the message text, which can
    echo request content."""
    code = getattr(exc, "code", None)
    return f"{type(exc).__name__} {code}" if isinstance(code, int) else type(exc).__name__


def is_auth_error(reason: str) -> bool:
    """Credentials missing, expired or revoked (google-auth errors), or rejected by Vertex AI (401/403)."""
    return any(name in reason for name in _AUTH_ERROR_TYPES) or reason.endswith((" 401", " 403"))


def is_quota_error(reason: str) -> bool:
    return "ResourceExhausted" in reason or "QuotaExhausted" in reason or "429" in reason


def is_budget_error(reason: str) -> bool:
    return "RunBudgetExceeded" in reason


def is_truncation_error(reason: str) -> bool:
    return "OutputTruncated" in reason


class OutputTruncatedError(Exception):
    """The reply stopped at max_output_tokens (thinking included). Its partial output is never used or repaired."""


class QuotaExhaustedError(Exception):
    """The daily request quota is used up; calls fail immediately until it resets (no minute-long retries)."""


def is_retryable(exc: BaseException) -> bool:
    code = getattr(exc, "code", None)
    return (isinstance(code, int) and code in RETRYABLE_STATUS) or isinstance(exc, (httpx.TimeoutException,
                                                                                    httpx.TransportError, TimeoutError))


def backoff_seconds(settings: Settings, attempt: int) -> float:
    return min(60.0, settings.llm_retry_initial_seconds * 2 ** (attempt - 1)) + random.uniform(0, 1)


@dataclass(frozen=True)
class ModelReply:
    text: str
    usage: types.GenerateContentResponseUsageMetadata | None
    finish_reason: types.FinishReason | None


async def attempt_call(*, settings: Settings, ledger: UsageLedger, operation: Operation, model: str, gate: "CallGate",
                       input_chars: int, call: Callable[[], Awaitable[ModelReply]],
                       sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> ModelReply:
    """Up to LLM_MAX_RETRIES + 1 attempts on 429/5xx/timeouts. Before each attempt the run cap is checked against spend so far
    plus this attempt's worst case (RunBudgetExceededError, nothing sent). Every attempt is settled in the ledger: actual tokens
    when reported, otherwise the worst case ("possibly billed"). MAX_TOKENS raises OutputTruncatedError and is not retried."""
    attempts = settings.llm_max_retries + 1
    worst = worst_case_cost(settings, operation, input_chars)
    for attempt in range(1, attempts + 1):
        reservation = ledger.reserve(operation.value, model, worst, attempt)
        try:
            reply = await call()
        except BaseException as exc:  # includes cancellation by the agent timeout: the request may still be billed
            ledger.settle_failed(reservation, operation.value, model, attempt, error_label(exc))
            if not isinstance(exc, Exception):
                raise
            gate.observe(exc)
            if gate.exhausted or not is_retryable(exc) or attempt == attempts:
                raise
            await sleep(backoff_seconds(settings, attempt))
            continue
        if reply.finish_reason == types.FinishReason.MAX_TOKENS:
            ledger.settle(reservation, operation.value, model, attempt, Outcome.TRUNCATED, reply.usage)
            raise OutputTruncatedError(f"{operation.value} reply reached max_output_tokens={MAX_OUTPUT_TOKENS[operation]}")
        ledger.settle(reservation, operation.value, model, attempt, Outcome.OK, reply.usage)
        return reply
    raise AssertionError("unreachable")  # the loop returns or raises


_RETRY_DELAY = re.compile(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+)")


class CallGate:
    """Spaces calls at least `interval` seconds apart across every Gemini user in this process (extraction, search, OCR),
    and acts as a circuit breaker once a daily quota is reported exhausted."""

    def __init__(self, interval: float, clock=time.monotonic) -> None:  # type: ignore[no-untyped-def]
        self.interval = interval
        self._clock = clock
        self._lock = asyncio.Lock()
        self._last: float | None = None
        self._exhausted_until: float | None = None

    def observe(self, exc: BaseException) -> None:
        """Trip the breaker when Gemini reports an exhausted *daily* quota. Per-minute 429s are left to retries and pacing."""
        text = str(exc)
        if getattr(exc, "code", None) == 429 and "PerDay" in text:
            match = _RETRY_DELAY.search(text)
            self._exhausted_until = self._clock() + (float(match.group(1)) if match else 3600.0)

    @property
    def exhausted(self) -> bool:
        return self._exhausted_until is not None and self._clock() < self._exhausted_until

    async def wait(self) -> None:
        if self.exhausted:
            raise QuotaExhaustedError("the daily AI request quota has been used up")
        if self.interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            if self._last is not None and (delay := self._last + self.interval - now) > 0:
                await asyncio.sleep(delay)
            self._last = time.monotonic()


_gates: dict[tuple[str, float], CallGate] = {}


def call_gate(settings: Settings, model: str | None = None) -> CallGate:
    """One gate per model (quotas are per model) and interval, shared by every caller in the process."""
    key = (model or settings.llm_model or "", settings.llm_min_interval_seconds)
    return _gates.setdefault(key, CallGate(settings.llm_min_interval_seconds))


T = TypeVar("T")


async def with_fallback(chain: list[tuple[str, CallGate]], call: Callable[[str], Awaitable[T]]) -> T:
    """Runs `call(model)` on the first model whose daily quota is not used up. A daily-quota error trips that model's
    breaker and moves on to the next model; any other error is raised unchanged. All exhausted -> QuotaExhaustedError."""
    for model, gate in chain:
        if gate.exhausted:
            continue
        try:
            await gate.wait()
            return await call(model)
        except Exception as exc:
            gate.observe(exc)
            if gate.exhausted:
                continue
            raise
    raise QuotaExhaustedError("the daily AI request quota has been used up on every configured model")
