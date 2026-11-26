"""Run the evaluation suites and write a timestamped JSON report.

    python -m app.evaluation.run --suite eligibility                  # no LLM needed
    python -m app.evaluation.run --suite extraction --llm gold-replay # offline self-check of the scoring pipeline
    python -m app.evaluation.run --suite extraction --llm gemini      # real Gemini run on Vertex AI (needs GOOGLE_CLOUD_PROJECT,
                                                                      # GOOGLE_CLOUD_LOCATION, LLM_MODEL and ADC); costs credit
"""

import argparse
import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path

from app.config import get_settings
from app.evaluation import dataset as datasets
from app.evaluation.suites import GoldReplayLlm, run_eligibility, run_extraction
from app.llm.structured import GeminiStructuredLlm

RESULTS = Path(__file__).resolve().parents[2] / "evaluation" / "results"


def main() -> None:
    parser = argparse.ArgumentParser(description="RAAH evaluation")
    parser.add_argument("--suite", choices=["eligibility", "extraction", "all"], default="eligibility")
    parser.add_argument("--llm", choices=["gemini", "gold-replay"], default="gold-replay")
    parser.add_argument("--dataset", default="v1")
    args = parser.parse_args()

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
        x = report["extraction"]
        print(f"extraction ({x['model']}): {x['documents']} documents, condition recall {x['conditionRecall']:.2%}, precision "
              f"{x['conditionPrecision']:.2%}, structure {x['structureAccuracy']:.2%}, evidence {x['evidenceCorrectness']:.2%}, "
              f"unsupported claims {x['unsupportedClaims']}, hallucinated fields {len(x['hallucinatedFields'])}, "
              f"{x['meanSecondsPerDocument']} s/doc, repair rate {x['repairRate']}, tokens {x['tokenUsage']}")
    print(f"report: {out}")


if __name__ == "__main__":
    main()
