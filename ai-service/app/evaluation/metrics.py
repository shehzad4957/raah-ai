"""Deterministic scoring for the evaluation suites."""

from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from app.schemas.enums import ConditionType, EligibilityClassification as C
from app.schemas.extraction import LlmCondition, LlmExtraction
from app.schemas.opportunity import (ConditionNode, ExtractedOpportunity, GroupNode, LevelSetValue, NumberValue, RequirementNode,
                                     TextSetValue, iter_conditions)
from app.verification.evidence import word_string

# ---- eligibility --------------------------------------------------------------------------------------------------


@dataclass
class ClassificationScores:
    total: int
    correct: int
    confusion: dict[str, dict[str, int]]
    per_class: dict[str, dict[str, float | None]]
    false_eligible: list[str]
    mismatches: list[dict[str, str]]

    @property
    def accuracy(self) -> float:
        return self.correct / self.total if self.total else 0.0


def score_classifications(pairs: list[tuple[str, C, C]]) -> ClassificationScores:
    """pairs: (case label, expected, predicted). False 'Eligible' is reported separately: it is the costliest error."""
    confusion: dict[str, dict[str, int]] = {e.value: {p.value: 0 for p in C} for e in C}
    for _, expected, predicted in pairs:
        confusion[expected.value][predicted.value] += 1

    per_class: dict[str, dict[str, float | None]] = {}
    for cls in C:
        tp = confusion[cls.value][cls.value]
        predicted_n = sum(confusion[e.value][cls.value] for e in C)
        actual_n = sum(confusion[cls.value].values())
        per_class[cls.value] = {
            "precision": tp / predicted_n if predicted_n else None,
            "recall": tp / actual_n if actual_n else None,
            "support": float(actual_n),
        }

    return ClassificationScores(
        total=len(pairs),
        correct=sum(1 for _, e, p in pairs if e == p),
        confusion=confusion,
        per_class=per_class,
        false_eligible=[label for label, e, p in pairs if p == C.ELIGIBLE and e != C.ELIGIBLE],
        mismatches=[{"case": label, "expected": e.value, "predicted": p.value} for label, e, p in pairs if e != p],
    )


# ---- extraction ---------------------------------------------------------------------------------------------------


@dataclass
class ExtractionScores:
    gold_conditions: int = 0
    extracted_conditions: int = 0
    matched_conditions: int = 0
    acceptable_extras: int = 0
    structurally_correct: int = 0
    evidence_total: int = 0
    evidence_verified: int = 0
    unsupported_claims: int = 0
    # AND/OR: pairs of matched gold conditions whose grouping (same OR group or not) the extraction got right / wrong.
    grouping_pairs: int = 0
    grouping_errors: int = 0
    hallucinated_fields: list[str] = field(default_factory=list)
    detail: list[str] = field(default_factory=list)

    @property
    def grouping_accuracy(self) -> float:
        return (self.grouping_pairs - self.grouping_errors) / self.grouping_pairs if self.grouping_pairs else 1.0

    @property
    def condition_recall(self) -> float:
        return self.matched_conditions / self.gold_conditions if self.gold_conditions else 1.0

    @property
    def condition_precision(self) -> float:
        good = self.matched_conditions + self.acceptable_extras
        return good / self.extracted_conditions if self.extracted_conditions else 1.0

    @property
    def structure_accuracy(self) -> float:
        return self.structurally_correct / self.matched_conditions if self.matched_conditions else 1.0

    @property
    def evidence_correctness(self) -> float:
        return self.evidence_verified / self.evidence_total if self.evidence_total else 1.0

    def add(self, other: "ExtractionScores") -> "ExtractionScores":
        return ExtractionScores(
            **{k: getattr(self, k) + getattr(other, k) for k in (
                "gold_conditions", "extracted_conditions", "matched_conditions", "acceptable_extras", "structurally_correct",
                "evidence_total", "evidence_verified", "unsupported_claims", "grouping_pairs", "grouping_errors")},
            hallucinated_fields=self.hallucinated_fields + other.hallucinated_fields,
            detail=self.detail + other.detail,
        )


def _overlaps(a: str, b: str) -> bool:
    x, y = f" {word_string(a)} ", f" {word_string(b)} "
    return len(x.split()) >= 2 and len(y.split()) >= 2 and (x in y or y in x)


def _or_groups(root: RequirementNode) -> dict[int, int]:
    """Maps each condition node (by id) to the id of the nearest enclosing OR group; conditions under AND only are absent."""
    result: dict[int, int] = {}

    def walk(node: RequirementNode, group: int | None) -> None:
        if isinstance(node, GroupNode):
            inner = id(node) if node.node_type == "Or" else group
            for child in node.children:
                walk(child, inner)
        elif group is not None:
            result[id(node)] = group

    walk(root, None)
    return result


def _same_structure(gold: LlmCondition, node: ConditionNode) -> bool:
    if node.condition_type.value != gold.condition_type or node.is_mandatory != gold.mandatory:
        return False
    if node.condition_type == ConditionType.OTHER:
        return True
    if (node.operator.value if node.operator else None) != gold.operator:
        return False
    value = node.value
    if isinstance(value, NumberValue):
        return gold.number_value is not None and abs(value.value - Decimal(str(gold.number_value))) < Decimal("0.01") \
            and value.unit == gold.unit
    if isinstance(value, TextSetValue):
        return {word_string(v) for v in value.values} == {word_string(v) for v in gold.text_values}
    if isinstance(value, LevelSetValue):
        return {lvl.value for lvl in value.levels} == set(gold.levels)
    return False


def score_extraction(case_id: str, gold: LlmExtraction, extracted: ExtractedOpportunity | None, verified_passages: set[str],
                     all_passages: list[str], acceptable_extras: list[str]) -> ExtractionScores:
    """verified_passages/all_passages: evidence passages of the extraction that were / were not found verbatim in the source."""
    scores = ExtractionScores(gold_conditions=len(gold.conditions))
    if extracted is None:
        scores.detail.append(f"{case_id}: no opportunity extracted")
        return scores

    nodes = list(iter_conditions(extracted.requirements)) if extracted.requirements else []
    scores.extracted_conditions = len(nodes)
    unmatched = list(nodes)
    or_group = _or_groups(extracted.requirements) if extracted.requirements else {}
    matched_pairs: list[tuple[LlmCondition, ConditionNode]] = []
    for g in gold.conditions:
        match = next((n for n in unmatched if n.evidence and g.quote and _overlaps(g.quote, n.evidence.passage)), None)
        if match is None:
            scores.detail.append(f"{case_id}: missed condition '{g.description}'")
            continue
        unmatched.remove(match)
        matched_pairs.append((g, match))
        scores.matched_conditions += 1
        if _same_structure(g, match):
            scores.structurally_correct += 1
        else:
            scores.detail.append(f"{case_id}: '{g.description}' extracted as {match.condition_type}/{match.operator}/{match.value}"
                                 f" mandatory={match.is_mandatory}")
    for i, (g1, n1) in enumerate(matched_pairs):
        for g2, n2 in matched_pairs[i + 1:]:
            gold_together = g1.any_of_group is not None and g1.any_of_group == g2.any_of_group
            extracted_together = or_group.get(id(n1)) is not None and or_group.get(id(n1)) == or_group.get(id(n2))
            scores.grouping_pairs += 1
            if gold_together != extracted_together:
                scores.grouping_errors += 1
                relation = "alternatives (OR)" if gold_together else "separate requirements (AND)"
                scores.detail.append(f"{case_id}: '{g1.description}' and '{g2.description}' should be {relation}")
    for node in unmatched:
        if node.evidence and any(_overlaps(extra, node.evidence.passage) for extra in acceptable_extras):
            scores.acceptable_extras += 1
        else:
            scores.detail.append(f"{case_id}: unexpected condition '{node.description}'")

    scores.evidence_total = len(all_passages)
    scores.evidence_verified = sum(1 for p in all_passages if p in verified_passages)
    # A claim is unsupported when a stated value or condition has no evidence, or its evidence is not in the source.
    stated = [extracted.name, extracted.sponsor, extracted.opportunity_type, extracted.opens_on, extracted.closes_on, extracted.application_url]
    scores.unsupported_claims = sum(1 for f in stated if f.value is not None and (f.evidence is None or f.evidence.passage not in verified_passages))
    scores.unsupported_claims += sum(1 for n in nodes if n.evidence is None or n.evidence.passage not in verified_passages)

    for name, gold_value in (("opens_on", gold.opens_on), ("closes_on", gold.closes_on), ("application_url", gold.application_url)):
        value = getattr(extracted, name).value
        if gold_value is None and value is not None:
            scores.hallucinated_fields.append(f"{case_id}: {name}={value} not stated in the source")
    return scores


def summarise_counter(values: list[str]) -> dict[str, int]:
    return dict(Counter(values))
