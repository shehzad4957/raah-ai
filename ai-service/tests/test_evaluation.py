import asyncio

from app.evaluation import dataset as datasets
from app.evaluation.metrics import score_classifications
from app.evaluation.suites import GoldReplayLlm, run_eligibility, run_extraction
from app.schemas.enums import EligibilityClassification as C
from app.schemas.extraction import LlmCondition

DATA = datasets.load("v1")


def test_dataset_loads_real_pages_profiles_and_a_complete_expectation_grid() -> None:
    real = [c for c in DATA.cases if not c.synthetic]
    # 5 DOEC GB pages + the FAST-NUCES BS Computing case (approved 2026-11-26, AND/OR across sections).
    assert len(real) == 6
    assert sum(c.source.url.startswith("https://www.doecgb.gov.pk/") for c in real) == 5
    assert [c.source.url for c in real if c.id == "nu-bs-computing"] == ["https://nu.edu.pk/Admissions/EligibilityCriteria"]
    assert all(c.source.url.startswith("synthetic://") for c in DATA.cases if c.synthetic)
    assert set(DATA.expected) == set(DATA.profiles)
    assert all(set(row) == {c.id for c in DATA.cases} for row in DATA.expected.values())
    assert "DRAFT" in DATA.review_status


def test_engine_matches_hand_labels_with_no_false_eligible() -> None:
    report = run_eligibility(DATA)

    assert report["datasetProblems"] == []  # every gold quote verifies verbatim against the captured page
    assert report["falseEligible"] == []
    assert report["mismatches"] == [], report["mismatches"]
    assert report["cases"] == 63  # 7 profiles x 9 opportunities (was 56 before the FAST-NUCES case)


def test_gold_replay_scores_perfectly() -> None:
    report = asyncio.run(run_extraction(DATA, GoldReplayLlm(DATA)))

    assert report["documents"] == 6
    assert report["conditionRecall"] == report["conditionPrecision"] == report["structureAccuracy"] == 1.0
    assert report["groupingAccuracy"] == 1.0
    assert report["evidenceCorrectness"] == 1.0 and report["unsupportedClaims"] == 0 and report["hallucinatedFields"] == []
    assert report["verifiedRate"] == 1.0


class CorruptedLlm(GoldReplayLlm):
    """Simulates a poor model on the NEST page: misses a condition, misreads 50% as 55%, invents a deadline with a quote
    that is not on the page, and adds an unrelated requirement."""

    async def generate(self, *, name, instruction, prompt, schema):  # type: ignore[no-untyped-def]
        gold = await super().generate(name=name, instruction=instruction, prompt=prompt, schema=schema)
        if "nest-scholarships" not in prompt:
            return gold
        domicile, percentage, _university = gold.conditions
        return gold.model_copy(update={
            "closes_on": "2026-12-15",
            "closes_on_quote": "Last date for applications is 15 December 2026",
            "conditions": [
                domicile,
                percentage.model_copy(update={"number_value": 55}),
                LlmCondition(condition_type="Other", description="Must submit an essay", quote="Applicants must submit an essay"),
            ],
        })


def test_scorer_detects_misses_misreadings_hallucinations_and_fabricated_quotes() -> None:
    report = asyncio.run(run_extraction(DATA, CorruptedLlm(DATA)))
    nest = next(c for c in report["cases"] if c["case"] == "doec-nest")

    assert report["conditionRecall"] < 1.0  # university condition missed
    assert report["conditionPrecision"] < 1.0  # essay requirement is not on the page
    assert report["structureAccuracy"] < 1.0  # 55% instead of 50%
    assert report["evidenceCorrectness"] < 1.0  # fabricated deadline and essay quotes
    assert nest["unsupportedClaims"] >= 2
    assert nest["hallucinatedFields"] == ["doec-nest: closes_on=2026-12-15 not stated in the source"]
    assert nest["verification"] == "NeedsReview"  # fabricated quotes never verify
    assert any("missed condition" in d for d in nest["detail"]) and any("extracted as" in d for d in nest["detail"])


def test_classification_metrics_and_false_eligible_reporting() -> None:
    scores = score_classifications([
        ("a", C.ELIGIBLE, C.ELIGIBLE),
        ("b", C.POTENTIALLY_ELIGIBLE, C.ELIGIBLE),  # the dangerous error
        ("c", C.NOT_ELIGIBLE, C.NOT_ELIGIBLE),
        ("d", C.NOT_ELIGIBLE, C.POTENTIALLY_ELIGIBLE),
    ])

    assert scores.accuracy == 0.5
    assert scores.false_eligible == ["b"]
    assert scores.per_class["Eligible"]["precision"] == 0.5 and scores.per_class["Eligible"]["recall"] == 1.0
    assert scores.per_class["NotEligible"]["recall"] == 0.5
    assert scores.per_class["Unverified"]["precision"] is None  # never predicted: undefined, not zero
