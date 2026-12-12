"""Cost controls (decision D-039), offline: per-operation thinking, usage ledger, run cap, truncation, retries, log hygiene.
No test sends a request; fake replies stand in for Vertex AI, and conftest blocks real credentials."""

import asyncio
import json
import logging
from types import SimpleNamespace

import httpx
import pytest
from google.genai import types
from pydantic import ValidationError

from app.config import Settings
from app.core.logging import JsonFormatter
from app.llm.gemini import (MAX_OUTPUT_TOKENS, CallGate, ModelReply, Operation, OutputTruncatedError, attempt_call,
                            generation_config, new_ledger, worst_case_cost)
from app.llm.usage import Attempt, Outcome, Prices, RunBudgetExceededError, UsageLedger

KEY = "k" * 32
VERTEX = {"google_cloud_project": "test-project", "google_cloud_location": "global", "llm_model": "gemini-test-model"}


def vertex_settings(**overrides: object) -> Settings:
    return Settings(service_api_key=KEY, **{**VERTEX, **overrides})  # type: ignore[arg-type]


def usage(prompt: int, output: int, thinking: int, tool_use: int = 0) -> types.GenerateContentResponseUsageMetadata:
    return types.GenerateContentResponseUsageMetadata(prompt_token_count=prompt, candidates_token_count=output,
                                                      thoughts_token_count=thinking, tool_use_prompt_token_count=tool_use)


def ok(text: str = "{}", u: types.GenerateContentResponseUsageMetadata | None = None) -> ModelReply:
    return ModelReply(text, u if u is not None else usage(100, 10, 50), types.FinishReason.STOP)


async def no_sleep(_: float) -> None:
    return None


class _ApiError(Exception):
    def __init__(self, code: int, message: str = "error") -> None:
        super().__init__(message)
        self.code = code


def call_once(settings: Settings, ledger: UsageLedger, replies: list, operation: Operation = Operation.EXTRACTION,
              input_chars: int = 1000) -> tuple[ModelReply | BaseException, int]:
    """Runs attempt_call against scripted replies (a ModelReply or an exception per attempt); returns result and calls made."""
    calls = [0]

    async def call() -> ModelReply:
        calls[0] += 1
        item = replies.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item

    async def go():  # type: ignore[no-untyped-def]
        return await attempt_call(settings=settings, ledger=ledger, operation=operation, model="m", gate=CallGate(0),
                                  input_chars=input_chars, call=call, sleep=no_sleep)

    try:
        return asyncio.run(go()), calls[0]
    except BaseException as exc:  # noqa: BLE001 - returned for assertions
        return exc, calls[0]


# ---- thinking configuration ---------------------------------------------------------------------------------------


def test_default_thinking_levels_per_operation() -> None:
    s = vertex_settings()
    levels = {op: generation_config(s, op).thinking_config.thinking_level for op in Operation}  # type: ignore[union-attr]
    # Extraction MEDIUM for the first deployment (user decision 2026-11-26), pending the Gate 3c-a A/B check.
    assert levels == {Operation.EXTRACTION: types.ThinkingLevel.MEDIUM, Operation.PROFILE: types.ThinkingLevel.MINIMAL,
                      Operation.PLANNING: types.ThinkingLevel.MINIMAL, Operation.OCR: types.ThinkingLevel.MINIMAL,
                      Operation.SEARCH: types.ThinkingLevel.LOW}


def test_max_output_tokens_per_operation() -> None:
    s = vertex_settings()
    assert {op: generation_config(s, op).max_output_tokens for op in Operation} == MAX_OUTPUT_TOKENS
    assert MAX_OUTPUT_TOKENS[Operation.PROFILE] == 1024 and MAX_OUTPUT_TOKENS[Operation.OCR] == 4096
    assert MAX_OUTPUT_TOKENS[Operation.EXTRACTION] == 8192


@pytest.mark.parametrize("level", ["", "minimal", "low", "medium", "high"])
def test_thinking_budget_is_never_sent(level: str) -> None:
    s = vertex_settings(**{f"llm_thinking_{n}": level for n in ("extraction", "profile", "planning", "ocr", "search")})
    for op in Operation:
        config = generation_config(s, op)
        sent = config.model_dump(mode="json", exclude_none=True, by_alias=True)
        assert "thinkingBudget" not in json.dumps(sent) and "thinking_budget" not in json.dumps(sent)
        if level:
            assert config.thinking_config is not None and config.thinking_config.thinking_budget is None
        else:
            assert config.thinking_config is None  # model default (MEDIUM for gemini-3.5-flash)


def test_structured_llm_sends_the_operation_config_without_thinking_budget() -> None:
    from app.llm.structured import GeminiStructuredLlm

    llm = GeminiStructuredLlm(vertex_settings())
    for op, config in llm._configs.items():
        assert config.thinking_config is not None and config.thinking_config.thinking_budget is None
        assert config.max_output_tokens == MAX_OUTPUT_TOKENS[op]


@pytest.mark.parametrize("bad", ["ultra", "xhigh", "none", "1024"])
def test_invalid_thinking_level_fails_at_startup(bad: str) -> None:
    with pytest.raises(ValidationError):
        vertex_settings(llm_thinking_extraction=bad)


def test_thinking_level_is_case_insensitive_in_settings() -> None:
    assert vertex_settings(llm_thinking_ocr=" MINIMAL ").llm_thinking_ocr == "minimal"


# ---- ledger and cost estimate -------------------------------------------------------------------------------------


def test_thinking_and_tool_use_tokens_are_priced() -> None:
    ledger = UsageLedger(Prices(1.50, 9.00), 1.0)
    reservation = ledger.reserve("extraction", "m", 0.1, 1)
    record = ledger.settle(reservation, "extraction", "m", 1, Outcome.OK, usage(1000, 100, 900, tool_use=500))
    # input (1000 + 500) * 1.50 + output (100 + 900 thinking) * 9.00, per million
    assert record.estimated_cost_usd == pytest.approx((1500 * 1.50 + 1000 * 9.00) / 1_000_000)
    assert ledger.totals()["thinkingTokens"] == 900 and ledger.totals()["toolUseTokens"] == 500


def test_reply_without_usage_is_charged_at_worst_case() -> None:
    ledger = UsageLedger(Prices(1.50, 9.00), 1.0)
    record = ledger.settle(ledger.reserve("ocr", "m", 0.05, 1), "ocr", "m", 1, Outcome.OK, None)
    assert record.estimated_cost_usd == 0.05 and record.tokens_known is False


def test_worst_case_uses_pessimistic_input_and_full_output_budget() -> None:
    s = vertex_settings()
    worst = worst_case_cost(s, Operation.EXTRACTION, 38_000)  # ~30k-char source + instruction + schema
    assert worst == pytest.approx((15_200 * 1.50 + 8192 * 9.00) / 1_000_000)
    assert worst_case_cost(s, Operation.OCR, 300) > worst_case_cost(s, Operation.PROFILE, 300)  # image allowance


# ---- run cap ------------------------------------------------------------------------------------------------------


def test_cap_counts_the_next_calls_worst_case_not_only_spend_so_far() -> None:
    ledger = UsageLedger(Prices(1.50, 9.00), 0.10)
    ledger.settle(ledger.reserve("extraction", "m", 0.05, 1), "extraction", "m", 1, Outcome.OK,
                  usage(10_000, 1_000, 3_200))  # 0.015 + 0.0378 = ~$0.053 spent
    assert ledger.spent_usd < 0.10
    with pytest.raises(RunBudgetExceededError):
        ledger.reserve("extraction", "m", 0.06, 1)  # 0.053 + 0.06 > 0.10 although spend alone is below the cap
    assert ledger.attempts[-1].outcome == Outcome.REFUSED and ledger.attempts[-1].estimated_cost_usd == 0


def test_open_reservations_count_against_the_cap() -> None:
    ledger = UsageLedger(Prices(1.50, 9.00), 0.10)
    ledger.reserve("ocr", "m", 0.06, 1)
    with pytest.raises(RunBudgetExceededError):
        ledger.reserve("ocr", "m", 0.06, 1)  # concurrent call: the first reservation is still open


def test_refused_call_is_never_sent() -> None:
    s = vertex_settings(llm_max_run_cost_usd=0.01)  # below one extraction's worst case
    result, calls = call_once(s, new_ledger(s), [ok()], input_chars=38_000)
    assert isinstance(result, RunBudgetExceededError) and calls == 0


# ---- attempts, retries and possibly-billed failures ---------------------------------------------------------------


def test_success_records_actual_tokens() -> None:
    s = vertex_settings()
    ledger = new_ledger(s)
    result, calls = call_once(s, ledger, [ok(u=usage(200, 20, 80))])
    assert isinstance(result, ModelReply) and calls == 1
    (record,) = ledger.attempts
    assert (record.outcome, record.prompt_tokens, record.output_tokens, record.thinking_tokens) == (Outcome.OK, 200, 20, 80)


def test_retryable_failures_are_retried_and_recorded_as_possibly_billed() -> None:
    s = vertex_settings()
    ledger = new_ledger(s)
    result, calls = call_once(s, ledger, [_ApiError(503), httpx.ReadTimeout("slow"), ok()])
    assert isinstance(result, ModelReply) and calls == 3  # LLM_MAX_RETRIES=2 -> 3 attempts in total
    failed = [a for a in ledger.attempts if a.outcome == Outcome.FAILED]
    assert [a.error for a in failed] == ["_ApiError 503", "ReadTimeout"]
    worst = worst_case_cost(s, Operation.EXTRACTION, 1000)
    assert all(a.tokens_known is False and a.estimated_cost_usd == pytest.approx(worst) for a in failed)
    assert [a.attempt for a in ledger.attempts] == [1, 2, 3]


def test_attempts_stop_after_the_configured_total() -> None:
    s = vertex_settings()
    ledger = new_ledger(s)
    result, calls = call_once(s, ledger, [_ApiError(500), _ApiError(500), _ApiError(500), ok()])
    assert isinstance(result, _ApiError) and calls == 3 and len(ledger.attempts) == 3


def test_non_retryable_errors_are_not_retried_but_still_recorded() -> None:
    s = vertex_settings()
    ledger = new_ledger(s)
    result, calls = call_once(s, ledger, [_ApiError(400), ok()])
    assert isinstance(result, _ApiError) and calls == 1
    assert ledger.attempts[0].outcome == Outcome.FAILED and ledger.attempts[0].tokens_known is False


def test_cancelled_attempt_is_recorded_as_possibly_billed() -> None:
    s = vertex_settings()
    ledger = new_ledger(s)
    result, _ = call_once(s, ledger, [asyncio.CancelledError()])
    assert isinstance(result, asyncio.CancelledError)
    assert ledger.attempts[0].outcome == Outcome.FAILED and ledger.attempts[0].error == "CancelledError"


def test_estimate_errs_high_when_attempts_fail() -> None:
    s = vertex_settings()
    ledger = new_ledger(s)
    call_once(s, ledger, [_ApiError(503), ok(u=usage(200, 20, 80))])
    actual = s.llm_price_input_per_million * 200 / 1e6 + s.llm_price_output_per_million * 100 / 1e6
    assert ledger.spent_usd > actual  # the failed attempt is charged at its worst case


# ---- truncation (finish_reason MAX_TOKENS) ------------------------------------------------------------------------


def test_max_tokens_reply_is_an_error_recorded_with_its_tokens_and_not_retried() -> None:
    s = vertex_settings()
    ledger = new_ledger(s)
    truncated = ModelReply('{"partial": ', usage(300, 24, 1000), types.FinishReason.MAX_TOKENS)
    result, calls = call_once(s, ledger, [truncated, ok()], operation=Operation.PROFILE)
    assert isinstance(result, OutputTruncatedError) and calls == 1
    (record,) = ledger.attempts
    assert record.outcome == Outcome.TRUNCATED and record.thinking_tokens == 1000 and record.estimated_cost_usd > 0


def test_profile_parsing_truncated_at_1024_is_not_parsed_or_repaired() -> None:
    from app.agents.profile_parser import LlmProfile
    from app.llm.structured import GeminiStructuredLlm

    class Fake(GeminiStructuredLlm):
        sent: list[int] = []

        async def _invoke(self, model, operation, instruction, prompt, schema):  # type: ignore[no-untyped-def]
            self.sent.append(self._configs[operation].max_output_tokens)  # type: ignore[arg-type]
            return ModelReply('{"education_level": "Interme', usage(400, 24, 1000), types.FinishReason.MAX_TOKENS)

    llm = Fake(vertex_settings())
    with pytest.raises(OutputTruncatedError):
        asyncio.run(llm.generate(name="profile_parser", instruction="i", prompt="p", schema=LlmProfile))
    assert llm.sent == [1024] and llm.repairs == 0  # one attempt, no repair of the partial JSON
    assert llm.ledger.attempts[-1].outcome == Outcome.TRUNCATED


class _FakeModels:
    def __init__(self, response: object) -> None:
        self.response = response
        self.configs: list[types.GenerateContentConfig] = []

    async def generate_content(self, *, model: str, contents: object, config: types.GenerateContentConfig) -> object:
        self.configs.append(config)
        return self.response


def _fake_ocr(response: object):  # type: ignore[no-untyped-def]
    from app.tools.ocr import GeminiOcr

    ocr = GeminiOcr(vertex_settings())
    models = _FakeModels(response)
    ocr._client = SimpleNamespace(aio=SimpleNamespace(models=models))  # type: ignore[assignment]
    return ocr, models


def _ocr_response(text: str, finish: types.FinishReason, u: types.GenerateContentResponseUsageMetadata) -> object:
    return SimpleNamespace(text=text, usage_metadata=u, candidates=[SimpleNamespace(finish_reason=finish)])


def test_ocr_truncated_at_4096_is_an_error_and_the_page_text_is_not_used() -> None:
    from app.schemas.tools import PdfPage, PdfText
    from app.tools import ocr as ocr_module

    ocr, models = _fake_ocr(_ocr_response("partial page text", types.FinishReason.MAX_TOKENS, usage(1200, 3000, 1096)))
    with pytest.raises(OutputTruncatedError):
        asyncio.run(ocr.transcribe(b"png"))
    config = models.configs[0]
    assert config.max_output_tokens == 4096 and config.thinking_config.thinking_level == types.ThinkingLevel.MINIMAL
    assert config.thinking_config.thinking_budget is None
    assert ocr.ledger.attempts[-1].outcome == Outcome.TRUNCATED and ocr.ledger.attempts[-1].thinking_tokens == 1096

    pdf = PdfText(url="https://www.hec.gov.pk/a.pdf", page_count=1, pages=[PdfPage(page_number=1, text="", needs_ocr=True)])
    original = ocr_module.render_page_png
    ocr_module.render_page_png = lambda data, number: b"png"  # type: ignore[assignment]
    try:
        result, notes = asyncio.run(ocr_module.apply_ocr(b"%PDF", pdf, ocr))
    finally:
        ocr_module.render_page_png = original  # type: ignore[assignment]
    assert notes == ["page 1: OCR failed (OutputTruncatedError)"]
    assert result.pages[0].text == "" and not result.pages[0].ocr_applied


def test_ocr_usage_is_now_recorded() -> None:
    ocr, _ = _fake_ocr(_ocr_response("Transcribed.", types.FinishReason.STOP, usage(1100, 40, 12)))
    assert asyncio.run(ocr.transcribe(b"png")) == "Transcribed."
    (record,) = ocr.ledger.attempts
    assert (record.operation, record.prompt_tokens, record.output_tokens, record.thinking_tokens) == ("ocr", 1100, 40, 12)


def test_grounded_search_usage_is_now_recorded() -> None:
    from app.agents.search import GeminiGroundedSearch

    chunk = SimpleNamespace(web=SimpleNamespace(uri="https://vertexaisearch.cloud.google.com/grounding-api-redirect/x",
                                                title="HEC"))
    event = SimpleNamespace(usage_metadata=usage(60, 15, 120, tool_use=900), finish_reason=types.FinishReason.STOP,
                            grounding_metadata=SimpleNamespace(grounding_chunks=[chunk]))

    class FakeRunner:
        async def run_async(self, **_: object):  # type: ignore[no-untyped-def]
            yield event

    search = GeminiGroundedSearch(vertex_settings(search_enabled=True))
    search._runner = FakeRunner()  # type: ignore[assignment]
    hits = asyncio.run(search.search("COMSATS BS computer science admission"))

    assert [h.title for h in hits] == ["HEC"]
    (record,) = search.ledger.attempts
    assert (record.operation, record.thinking_tokens, record.tool_use_tokens) == ("search", 120, 900)
    assert search.agent.generate_content_config.thinking_config.thinking_level == types.ThinkingLevel.LOW  # type: ignore[union-attr]


# ---- log hygiene --------------------------------------------------------------------------------------------------

STUDENT_TEXT = "My name is Ayesha Khan, 0300-1234567, ayesha@example.com, Ghanche, https://www.comsats.edu.pk/apply?id=778"
ALLOWED_LOG_FIELDS = {"operation", "model", "attempt", "outcome", "tokensKnown", "promptTokens", "outputTokens",
                      "thinkingTokens", "toolUseTokens", "cachedTokens", "estimatedCostUsd", "error"}


def test_per_call_log_line_has_counts_only_and_no_student_text_quotes_or_urls(caplog: pytest.LogCaptureFixture) -> None:
    from app.agents.profile_parser import LlmProfile
    from app.llm.structured import GeminiStructuredLlm

    class Fake(GeminiStructuredLlm):
        async def _invoke(self, model, operation, instruction, prompt, schema):  # type: ignore[no-untyped-def]
            if "corrected JSON" not in prompt:
                raise _ApiError(400, f"bad request echoing {prompt}")
            return ModelReply("{}", usage(50, 5, 5), types.FinishReason.STOP)

    caplog.set_level(logging.INFO, logger="raah.ai_usage")
    with pytest.raises(_ApiError):
        asyncio.run(Fake(vertex_settings()).generate(name="profile_parser", instruction="i", prompt=STUDENT_TEXT,
                                                     schema=LlmProfile))
    records = [r for r in caplog.records if r.name == "raah.ai_usage"]
    assert records
    formatter = JsonFormatter()
    for record in records:
        line = formatter.format(record)
        assert set(record.ai_call) == ALLOWED_LOG_FIELDS  # type: ignore[attr-defined]
        for fragment in ("Ayesha", "0300", "@example.com", "Ghanche", "comsats.edu.pk", "http", "echoing"):
            assert fragment not in line
        assert json.loads(line)["ai_call"]["error"] == "_ApiError 400"


def test_run_trace_gets_one_ai_usage_step_with_counts_only() -> None:
    from tests.test_workflow import RoutingLlm, make_deps, request, run

    deps, _ = make_deps(RoutingLlm())
    deps.ledger = UsageLedger(Prices(1.50, 9.00), 0.75)
    deps.ledger.attempts.append(Attempt("extraction", "m", 1, Outcome.OK, True, 5000, 800, 600, 0, 0, 0.0129))

    _, recorder = run(request(), deps)

    from app.schemas.enums import StepStatus

    usage_steps = [e for e in recorder.events if e.tool == "ai_usage" and e.status == StepStatus.SUCCEEDED]
    assert len(usage_steps) == 1
    tools = [e.tool for e in recorder.events]
    assert tools.index("ai_usage") < len(tools) - 2  # before the finish step
    assert "5000 input, 800 output, 600 thinking tokens" in (usage_steps[0].output_summary or "")
    assert "http" not in (usage_steps[0].output_summary or "")
