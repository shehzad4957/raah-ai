"""Loads the labelled evaluation dataset (ai-service/evaluation/datasets/<version>/). Evaluation code only — never imported by the API."""

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

from app.schemas.enums import EligibilityClassification
from app.schemas.extraction import LlmExtraction, SourceText, TextSegment
from app.schemas.profile import StudentProfile
from app.tools.html_text import extract_page_text

DATASETS = Path(__file__).resolve().parents[2] / "evaluation" / "datasets"


@dataclass(frozen=True)
class Scoring:
    name_keywords: list[str]
    type_any_of: list[str | None]
    required_document_keywords: list[str]
    acceptable_extra_passages: list[str]


@dataclass(frozen=True)
class Case:
    id: str
    synthetic: bool
    source: SourceText
    gold: LlmExtraction
    scoring: Scoring | None


@dataclass(frozen=True)
class Dataset:
    version: str
    reference_date: date
    review_status: str
    cases: list[Case]
    profiles: dict[str, StudentProfile]
    expected: dict[str, dict[str, EligibilityClassification]]

    @property
    def reference_time(self) -> datetime:
        return datetime.combine(self.reference_date, time(12, 0), tzinfo=UTC)


def load_source(folder: Path, manifest: dict, item: dict) -> SourceText:
    """A captured official page as the extraction agent would see it. `sectionHeadings` (optional) keeps only those sections,
    for pages that describe many programmes when the schema extracts one opportunity per document."""
    meta = manifest[item["document"]]
    page = extract_page_text((folder / "documents" / item["document"]).read_bytes(), meta["url"])
    keep = item.get("sectionHeadings")
    sections = [s for s in page.sections if s.text.strip() and (keep is None or s.heading in keep)]
    if keep is not None and len(sections) != len(keep):
        raise ValueError(f"{item['id']}: sectionHeadings not all found in {item['document']}")
    return SourceText(url=page.url, kind="html", title=page.title, content_hash=meta["sha256"],
                      retrieved_at=datetime.fromisoformat(meta["fetchedAt"]),
                      segments=[TextSegment(locator=s.heading, text=s.text) for s in sections])


def load(version: str = "v1", root: Path = DATASETS) -> Dataset:
    folder = root / version
    spec = json.loads((folder / "opportunities.json").read_text(encoding="utf-8"))
    manifest = json.loads((folder / "documents" / "manifest.json").read_text(encoding="utf-8"))
    reference = date.fromisoformat(spec["referenceDate"])

    cases: list[Case] = []
    for item in spec["opportunities"]:
        if item["synthetic"]:
            # Synthetic cases use a non-web scheme so they can never be mistaken for an official URL.
            source = SourceText(url=f"synthetic://evaluation/{item['id']}", kind="html", title=item["gold"]["name"],
                                segments=[TextSegment(locator=None, text=item["syntheticText"])],
                                retrieved_at=datetime.combine(reference, time(9, 0), tzinfo=UTC))
        else:
            source = load_source(folder, manifest, item)
        scoring = item.get("scoring")
        cases.append(Case(
            id=item["id"], synthetic=item["synthetic"], source=source, gold=LlmExtraction.model_validate(item["gold"]),
            scoring=None if scoring is None else Scoring(scoring["nameKeywords"], scoring["typeAnyOf"],
                                                         scoring["requiredDocumentKeywords"], scoring["acceptableExtraPassages"]),
        ))

    profiles_spec = json.loads((folder / "profiles.json").read_text(encoding="utf-8"))
    expected_spec = json.loads((folder / "expected_eligibility.json").read_text(encoding="utf-8"))
    return Dataset(
        version=spec["version"],
        reference_date=reference,
        review_status=spec["reviewStatus"],
        cases=cases,
        profiles={p["id"]: StudentProfile.model_validate(p["profile"]) for p in profiles_spec["profiles"]},
        expected={pid: {oid: EligibilityClassification(c) for oid, c in row.items()} for pid, row in expected_spec["expected"].items()},
    )
