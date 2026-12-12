"""Evaluation additions for Gate 3c-a, offline: AND/OR grouping score, section-filtered sources, A/B runner with one shared
total cap that stops the comparison."""

import argparse
import asyncio
import json

import pytest
from google.genai import types

from app.agents.extraction import convert
from app.evaluation.dataset import DATASETS, load, load_source
from app.evaluation.metrics import score_extraction
from app.evaluation.run import parse_cap, parse_levels
from app.evaluation.suites import run_extraction_ab
from app.llm.usage import Outcome, Prices, UsageLedger
from app.schemas.extraction import LlmCondition, LlmExtraction, SourceText, TextSegment

TEXT = ("Courses studied at HSSC or equivalent level Mathematics. Pre-medical students who have passed additional maths "
        "are eligible to apply. HSSC (FSc) or an equivalent examination 50% minimum marks.")
SOURCE = SourceText(url="synthetic://evaluation/grouping", kind="html", segments=[TextSegment(locator=None, text=TEXT)])


def _gold(group: str | None) -> LlmExtraction:
    return LlmExtraction(describes_specific_opportunity=True, name="Test", conditions=[
        LlmCondition(condition_type="Other", description="Mathematics at HSSC", any_of_group=group,
                     quote="Courses studied at HSSC or equivalent level Mathematics"),
        LlmCondition(condition_type="Other", description="Pre-medical with additional maths", any_of_group=group,
                     quote="Pre-medical students who have passed additional maths are eligible to apply"),
        LlmCondition(condition_type="MinPercentage", operator="Gte", number_value=50, unit="percent",
                     description="50% in HSSC", quote="HSSC (FSc) or an equivalent examination 50% minimum marks"),
    ])


def _score(gold: LlmExtraction, model_output: LlmExtraction):  # type: ignore[no-untyped-def]
    extracted, _ = convert(model_output, SOURCE)
    return score_extraction("t", gold, extracted, set(), [], [])


def test_or_alternatives_extracted_as_and_are_a_grouping_error() -> None:
    scores = _score(_gold("subjects"), _gold(None))  # model required BOTH subjects
    assert scores.condition_recall == 1.0  # every condition found...
    assert scores.grouping_errors == 1 and scores.grouping_pairs == 3  # ...but the OR became an AND
    assert any("should be alternatives (OR)" in d for d in scores.detail)


def test_and_requirements_extracted_as_or_are_a_grouping_error() -> None:
    scores = _score(_gold(None), _gold("subjects"))
    assert scores.grouping_errors == 1 and any("should be separate requirements (AND)" in d for d in scores.detail)


def test_correct_grouping_scores_full_marks() -> None:
    scores = _score(_gold("subjects"), _gold("x"))  # group label names may differ; membership is what counts
    assert scores.grouping_errors == 0 and scores.grouping_accuracy == 1.0


def test_section_filter_keeps_only_named_sections_and_rejects_unknown_headings() -> None:
    folder = DATASETS / "v1"
    manifest = json.loads((folder / "documents" / "manifest.json").read_text(encoding="utf-8"))
    item = {"id": "nu", "document": "nu_eligibility_criteria.html",
            "sectionHeadings": ["2. BS (Computing Programs)", "Computing Domain:"]}
    source = load_source(folder, manifest, item)
    assert [s.locator for s in source.segments] == ["2. BS (Computing Programs)", "Computing Domain:"]
    assert "Pre-medical students who have passed additional maths" in source.segments[1].text
    with pytest.raises(ValueError, match="sectionHeadings"):
        load_source(folder, manifest, {**item, "sectionHeadings": ["No such heading"]})


def test_approved_nu_case_gives_the_model_only_the_bs_computing_sections() -> None:
    case = next(c for c in load("v1").cases if c.id == "nu-bs-computing")
    assert [s.locator for s in case.source.segments] == ["Eligibility Criteria", "Undergraduate Programs",
                                                         "2. BS (Computing Programs)", "Computing Domain:"]
    groups = [c.any_of_group for c in case.gold.conditions if c.any_of_group]
    assert groups == ["hssc-subjects", "hssc-subjects"] and case.gold.closes_on is None


class _CostedReplay:
    """Returns the gold labels and books a fixed cost in the shared ledger, as a real call would."""

    model_name = "fake"

    def __init__(self, dataset, ledger: UsageLedger, cost_tokens: int) -> None:  # type: ignore[no-untyped-def]
        self.ledger = ledger
        self.repairs = 0
        self._gold = {c.source.url: c.gold for c in dataset.cases}
        self._tokens = cost_tokens
        self.calls = 0

    async def generate(self, *, name, instruction, prompt, schema):  # type: ignore[no-untyped-def]
        reservation = self.ledger.reserve("extraction", "fake", 0.10, 1)  # raises once the total cap would be crossed
        self.calls += 1
        usage = types.GenerateContentResponseUsageMetadata(prompt_token_count=0, candidates_token_count=self._tokens,
                                                           thoughts_token_count=0)
        self.ledger.settle(reservation, "extraction", "fake", 1, Outcome.OK, usage)
        url = next(u for u in self._gold if u in prompt)
        return self._gold[url]


def test_ab_total_cap_stops_the_whole_comparison_and_levels_stay_aligned() -> None:
    data = load("v1")
    cases = [c for c in data.cases if not c.synthetic]
    ledger = UsageLedger(Prices(1.0, 1.0), max_run_cost_usd=0.35)  # 0.10 worst case per call -> the 4th call is refused
    llms = {"medium": _CostedReplay(data, ledger, 100_000), "low": _CostedReplay(data, ledger, 100_000)}  # $0.10 each

    report = asyncio.run(run_extraction_ab(data, llms, cases))  # type: ignore[arg-type]

    assert report["stoppedByCap"] is True and report["totalCapUsd"] == 0.35
    assert llms["medium"].calls + llms["low"].calls == 3  # nothing sent after the refusal
    outcomes = [a.outcome for a in ledger.attempts]
    assert outcomes.count(Outcome.OK) == 3 and outcomes[-1] == Outcome.REFUSED
    medium, low = report["levels"]["medium"], report["levels"]["low"]
    assert medium["documents"] == 2 and low["documents"] == 2  # case 1 at both levels, case 2 medium; low refused
    assert low["cases"][-1]["stoppedByCap"] is True and "RunBudgetExceededError" in low["cases"][-1]["error"]
    assert report["ledger"]["total"]["estimatedCostUsd"] == pytest.approx(0.30)


def test_ab_runner_requires_one_shared_ledger() -> None:
    data = load("v1")
    llms = {"medium": _CostedReplay(data, UsageLedger(Prices(1, 1), 1), 1),
            "low": _CostedReplay(data, UsageLedger(Prices(1, 1), 1), 1)}
    with pytest.raises(ValueError, match="one shared usage ledger"):
        asyncio.run(run_extraction_ab(data, llms, []))  # type: ignore[arg-type]


def test_ab_reports_thinking_per_call_and_repair_rate() -> None:
    data = load("v1")
    cases = [c for c in data.cases if not c.synthetic][:2]
    ledger = UsageLedger(Prices(1.0, 1.0), 1.0)
    report = asyncio.run(run_extraction_ab(data, {"medium": _CostedReplay(data, ledger, 10),  # type: ignore[arg-type]
                                                  "low": _CostedReplay(data, ledger, 10)}, cases))
    for level in ("medium", "low"):
        x = report["levels"][level]
        assert x["conditionRecall"] == 1.0 and x["groupingAccuracy"] == 1.0 and x["repairRate"] == 0
        assert x["attemptTotals"]["attempts"] == 2 and len(x["attemptTotals"]["thinkingTokensPerCall"]) == 2


@pytest.mark.parametrize("bad", ["medium", "medium,medium", "medium,ultra", ""])
def test_levels_argument_is_validated(bad: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        parse_levels(bad)


@pytest.mark.parametrize("bad", ["0", "-1", "1.5"])
def test_total_cap_argument_is_validated(bad: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        parse_cap(bad)
    assert parse_cap("0.60") == 0.60
