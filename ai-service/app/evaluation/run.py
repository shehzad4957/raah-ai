"""Run the evaluation suites and write a timestamped JSON report.

    python -m app.evaluation.run --suite eligibility                  # no LLM needed
    python -m app.evaluation.run --suite extraction --llm gold-replay # offline self-check of the scoring pipeline
    python -m app.evaluation.run --suite extraction --llm gemini      # real Gemini run on Vertex AI (needs GOOGLE_CLOUD_PROJECT,
                                                                      # GOOGLE_CLOUD_LOCATION, LLM_MODEL and ADC); costs credit
    python -m app.evaluation.run --suite extraction-ab --llm gemini --levels medium,low --total-cap 0.60
                                                                      # A/B of extraction thinking levels; one shared ledger whose
                                                                      # cap is the TOTAL for the whole comparison; costs credit
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from app.config import get_settings
from app.evaluation import dataset as datasets
from app.evaluation.suites import GoldReplayLlm, run_eligibility, run_extraction, run_extraction_ab
from app.llm.gemini import prices
from app.llm.structured import GeminiStructuredLlm
from app.llm.usage import UsageLedger

RESULTS = Path(__file__).resolve().parents[2] / "evaluation" / "results"
THINKING_LEVELS = ("minimal", "low", "medium", "high")
MAX_TOTAL_CAP_USD = 1.00  # guards against a mistyped cap; raise deliberately if ever needed


def parse_levels(text: str) -> list[str]:
    levels = [x.strip().lower() for x in text.split(",") if x.strip()]
    if len(levels) < 2 or len(set(levels)) != len(levels) or any(x not in THINKING_LEVELS for x in levels):
        raise argparse.ArgumentTypeError(f"--levels needs two or more distinct values from {', '.join(THINKING_LEVELS)}")
    return levels


def parse_cap(text: str) -> float:
    value = float(text)
    if not 0 < value <= MAX_TOTAL_CAP_USD:
        raise argparse.ArgumentTypeError(f"--total-cap must be > 0 and <= {MAX_TOTAL_CAP_USD}")
    return value


def build_ab_llms(levels: list[str], total_cap: float) -> dict[str, GeminiStructuredLlm]:
    base = get_settings()
    ledger = UsageLedger(prices(base), total_cap)  # shared: the cap covers every call of every level
    return {level: GeminiStructuredLlm(base.model_copy(update={"llm_thinking_extraction": level}), ledger) for level in levels}


def main() -> None:
    parser = argparse.ArgumentParser(description="RAAH evaluation")
    parser.add_argument("--suite", choices=["eligibility", "extraction", "extraction-ab", "all"], default="eligibility")
    parser.add_argument("--llm", choices=["gemini", "gold-replay"], default="gold-replay")
    parser.add_argument("--dataset", default="v1")
    parser.add_argument("--levels", type=parse_levels, default=["medium", "low"])
    parser.add_argument("--total-cap", type=parse_cap, default=0.60)
    args = parser.parse_args()
    if args.suite == "extraction-ab" and args.llm != "gemini":
        parser.error("--suite extraction-ab compares real thinking levels and needs --llm gemini")

    data = datasets.load(args.dataset)
    report: dict = {"dataset": data.version, "reviewStatus": data.review_status, "ranAt": datetime.now(UTC).isoformat(timespec="seconds")}
    if args.suite in ("eligibility", "all"):
        report["eligibility"] = run_eligibility(data)
    if args.suite in ("extraction", "all"):
        llm = GeminiStructuredLlm(get_settings()) if args.llm == "gemini" else GoldReplayLlm(data)
        report["extraction"] = asyncio.run(run_extraction(data, llm))
        if args.llm == "gemini":
            s = get_settings()
            report["extraction"]["llmSettings"] = {"model": s.llm_model, "location": s.google_cloud_location,
                                                   "thinkingExtraction": s.llm_thinking_extraction or "model default",
                                                   "maxRunCostUsd": s.llm_max_run_cost_usd}
    if args.suite == "extraction-ab":
        s = get_settings()
        report["extractionAb"] = asyncio.run(run_extraction_ab(data, build_ab_llms(args.levels, args.total_cap),
                                                               [c for c in data.cases if not c.synthetic]))
        report["extractionAb"]["llmSettings"] = {"model": s.llm_model, "location": s.google_cloud_location}

    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"{args.suite}-{args.llm if args.suite != 'eligibility' else 'engine'}-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.json"
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")

    if "eligibility" in report:
        e = report["eligibility"]
        print(f"eligibility: {e['cases']} cases, accuracy {e['accuracy']:.2%}, false-eligible {len(e['falseEligible'])}, "
              f"mismatches {len(e['mismatches'])}, dataset problems {len(e['datasetProblems'])}")
        for m in e["mismatches"]:
            print(f"  mismatch {m['case']}: expected {m['expected']}, got {m['predicted']}")
        for p in e["datasetProblems"]:
            print(f"  dataset problem: {p}")
    if "extraction" in report:
        print_extraction("extraction", report["extraction"])
    if "extractionAb" in report:
        ab = report["extractionAb"]
        for level, x in ab["levels"].items():
            print_extraction(f"thinking={level}", x)
        t = ab["ledger"]["total"]
        print(f"ledger total: {t['attempts']} attempts, {t['promptTokens']} in / {t['outputTokens']} out / "
              f"{t['thinkingTokens']} thinking, estimated ${t['estimatedCostUsd']:.4f} of cap ${ab['totalCapUsd']:.2f}"
              f"{' — STOPPED BY CAP' if ab['stoppedByCap'] else ''}")
    print(f"report: {out}")


def print_extraction(label: str, x: dict) -> None:
    print(f"{label} ({x['model']}): {x['documents']} documents, condition recall {x['conditionRecall']:.2%}, precision "
          f"{x['conditionPrecision']:.2%}, structure {x['structureAccuracy']:.2%}, grouping {x['groupingAccuracy']:.2%}, "
          f"evidence {x['evidenceCorrectness']:.2%}, unsupported claims {x['unsupportedClaims']}, hallucinated fields "
          f"{len(x['hallucinatedFields'])}, repair rate {x['repairRate']}, thinking per call "
          f"{x['attemptTotals']['thinkingTokensPerCall']}{' — STOPPED BY CAP' if x['stoppedByCap'] else ''}")


if __name__ == "__main__":
    main()
