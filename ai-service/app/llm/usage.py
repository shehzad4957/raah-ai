"""Per-run AI usage ledger (decision D-039): every model attempt is recorded, and every estimate errs high.

- Successful and truncated attempts: Vertex AI's reported token counts, priced at the configured rates. Input = prompt + tool-use
  tokens (grounding results may in fact be free); output = candidate + thinking tokens (thinking is billed as output). Cached
  tokens are priced as normal input. A reply without usage metadata is charged at the attempt's worst case.
- Failed, timed-out or cancelled attempts: "possibly billed", tokens unknown, charged at the attempt's worst case.
- The run cap is checked BEFORE each attempt against spend so far + open reservations + that attempt's worst case, so a single
  large call cannot push the run past the cap.

Log lines (logger "raah.ai_usage", one per attempt) carry only operation, model, outcome, attempt number, token counts, estimated
cost and an error label (exception type and HTTP status). Never prompt text, document text, quotes, URLs or student values.
"""

import logging
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from google.genai import types

logger = logging.getLogger("raah.ai_usage")


class Outcome(StrEnum):
    OK = "ok"
    TRUNCATED = "truncated"  # finish_reason MAX_TOKENS: billed, output unusable
    FAILED = "failed"  # error, timeout or cancellation: possibly billed, tokens unknown
    REFUSED = "refused"  # not sent: the run's AI spending cap would be exceeded


class RunBudgetExceededError(Exception):
    """The next AI call could push this run past LLM_MAX_RUN_COST_USD, so it was not sent."""


@dataclass(frozen=True)
class Prices:
    input_per_million: float
    output_per_million: float

    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.input_per_million + output_tokens * self.output_per_million) / 1_000_000


@dataclass(frozen=True)
class Attempt:
    operation: str
    model: str
    attempt: int
    outcome: Outcome
    tokens_known: bool
    prompt_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    tool_use_tokens: int = 0
    cached_tokens: int = 0
    estimated_cost_usd: float = 0.0
    error: str | None = None

    def log_fields(self) -> dict[str, Any]:
        return {
            "operation": self.operation, "model": self.model, "attempt": self.attempt, "outcome": self.outcome.value,
            "tokensKnown": self.tokens_known, "promptTokens": self.prompt_tokens, "outputTokens": self.output_tokens,
            "thinkingTokens": self.thinking_tokens, "toolUseTokens": self.tool_use_tokens, "cachedTokens": self.cached_tokens,
            "estimatedCostUsd": round(self.estimated_cost_usd, 6), "error": self.error,
        }


@dataclass
class Reservation:
    worst_case_usd: float
    open: bool = True


def add_usage(total: types.GenerateContentResponseUsageMetadata | None,
              more: types.GenerateContentResponseUsageMetadata | None) -> types.GenerateContentResponseUsageMetadata | None:
    """Sums the counters of several responses that belong to one attempt (ADK may emit more than one event)."""
    if more is None:
        return total
    if total is None:
        return more.model_copy()
    names = ("prompt_token_count", "candidates_token_count", "thoughts_token_count", "tool_use_prompt_token_count",
             "cached_content_token_count", "total_token_count")
    return total.model_copy(update={n: (getattr(total, n) or 0) + (getattr(more, n) or 0) for n in names})


@dataclass
class UsageLedger:
    prices: Prices
    max_run_cost_usd: float
    attempts: list[Attempt] = field(default_factory=list)
    _reserved: float = 0.0

    @property
    def spent_usd(self) -> float:
        return sum(a.estimated_cost_usd for a in self.attempts)

    def reserve(self, operation: str, model: str, worst_case_usd: float, attempt: int) -> Reservation:
        if self.spent_usd + self._reserved + worst_case_usd > self.max_run_cost_usd:
            self._record(Attempt(operation, model, attempt, Outcome.REFUSED, tokens_known=True, error="RunBudgetExceededError"))
            raise RunBudgetExceededError(
                f"next {operation} call (worst case ${worst_case_usd:.4f}) could exceed this run's AI spending cap "
                f"of ${self.max_run_cost_usd:.2f} (spent so far about ${self.spent_usd:.4f})")
        self._reserved += worst_case_usd
        return Reservation(worst_case_usd)

    def settle(self, reservation: Reservation, operation: str, model: str, attempt: int, outcome: Outcome,
               usage: types.GenerateContentResponseUsageMetadata | None) -> Attempt:
        self._release(reservation)
        if usage is None:
            record = Attempt(operation, model, attempt, outcome, tokens_known=False,
                             estimated_cost_usd=reservation.worst_case_usd, error="usage metadata missing")
        else:
            prompt = usage.prompt_token_count or 0
            output = usage.candidates_token_count or 0
            thinking = usage.thoughts_token_count or 0
            tool_use = usage.tool_use_prompt_token_count or 0
            record = Attempt(operation, model, attempt, outcome, tokens_known=True, prompt_tokens=prompt, output_tokens=output,
                             thinking_tokens=thinking, tool_use_tokens=tool_use,
                             cached_tokens=usage.cached_content_token_count or 0,
                             estimated_cost_usd=self.prices.cost(prompt + tool_use, output + thinking))
        return self._record(record)

    def settle_failed(self, reservation: Reservation, operation: str, model: str, attempt: int, error: str) -> Attempt:
        self._release(reservation)
        return self._record(Attempt(operation, model, attempt, Outcome.FAILED, tokens_known=False,
                                    estimated_cost_usd=reservation.worst_case_usd, error=error))

    def _release(self, reservation: Reservation) -> None:
        if reservation.open:
            reservation.open = False
            self._reserved = max(0.0, self._reserved - reservation.worst_case_usd)

    def _record(self, attempt: Attempt) -> Attempt:
        self.attempts.append(attempt)
        logger.info("ai_call", extra={"ai_call": attempt.log_fields()})
        return attempt

    def totals(self, operation: str | None = None) -> dict[str, Any]:
        rows = [a for a in self.attempts if operation is None or a.operation == operation]
        return {
            "attempts": len(rows),
            "succeeded": sum(a.outcome == Outcome.OK for a in rows),
            "truncated": sum(a.outcome == Outcome.TRUNCATED for a in rows),
            "failedPossiblyBilled": sum(a.outcome == Outcome.FAILED for a in rows),
            "refused": sum(a.outcome == Outcome.REFUSED for a in rows),
            "promptTokens": sum(a.prompt_tokens for a in rows),
            "outputTokens": sum(a.output_tokens for a in rows),
            "thinkingTokens": sum(a.thinking_tokens for a in rows),
            "toolUseTokens": sum(a.tool_use_tokens for a in rows),
            "estimatedCostUsd": round(sum(a.estimated_cost_usd for a in rows), 6),
        }

    def summary(self) -> dict[str, Any]:
        operations = list(dict.fromkeys(a.operation for a in self.attempts))
        return {"total": self.totals(), "byOperation": {op: self.totals(op) for op in operations},
                "capUsd": self.max_run_cost_usd, "prices": {"inputPerMillion": self.prices.input_per_million,
                                                            "outputPerMillion": self.prices.output_per_million}}

    def describe(self) -> str:
        """One line for the run trace. Contains counts only."""
        t = self.totals()
        text = (f"{t['attempts']} AI attempt(s): {t['promptTokens']} input, {t['outputTokens']} output, "
                f"{t['thinkingTokens']} thinking tokens; estimated ${t['estimatedCostUsd']:.4f} "
                f"(estimate errs high; cap ${self.max_run_cost_usd:.2f})")
        extras = [f"{t[k]} {label}" for k, label in (("truncated", "truncated"), ("failedPossiblyBilled", "failed (possibly billed)"),
                                                     ("refused", "refused by the cap")) if t[k]]
        return text + (f"; {', '.join(extras)}" if extras else "")
