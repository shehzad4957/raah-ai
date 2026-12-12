"""Loads and cross-checks the Education Context Layer (`ai-service/education-context/`, D-043).

The files are reviewed, version-controlled meaning: which words name an education level, which phrases name a field,
which districts lie in a region, and operational limits. Runtime opportunity data is NOT here (it lives in SQL Server).
Loading fails closed: any invalid, unexpected or contradictory file raises `ContextError` listing every problem, and the
modules that read the context do so at import time, so the service does not start on a broken context.
"""

from dataclasses import dataclass
from datetime import timedelta
from functools import lru_cache
from pathlib import Path
from typing import TypeVar, get_args

import yaml
from pydantic import BaseModel, ValidationError

from app.context.models import (
    ContextFile, EducationLevelsFile, FieldsFile, OperationalPoliciesFile, OpportunityTypesFile, PlaceAliasesFile, RegionFile,
    StudyStagesFile, normalize_term,
)
from app.schemas.enums import EducationLevel, OpportunityType
from app.sources.registry import FieldName

CONTEXT_ROOT = Path(__file__).resolve().parents[2] / "education-context"
MAX_FILE_BYTES = 256 * 1024

REQUIRED_FILES: dict[str, type[ContextFile]] = {
    "terminology/education-levels.yaml": EducationLevelsFile,
    "terminology/opportunity-types.yaml": OpportunityTypesFile,
    "terminology/fields.yaml": FieldsFile,
    "terminology/study-stages.yaml": StudyStagesFile,
    "terminology/place-aliases.yaml": PlaceAliasesFile,
    "operational/policies.yaml": OperationalPoliciesFile,
}
REGION_FOLDER = "regional-policies"
# Levels after which study is undergraduate when named in an opportunity's text; the rest are postgraduate.
_UNDERGRADUATE_LEVELS = {EducationLevel.MATRIC, EducationLevel.INTERMEDIATE, EducationLevel.DIPLOMA, EducationLevel.BACHELORS}

M = TypeVar("M", bound=BaseModel)


class ContextError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("Education context is invalid:\n- " + "\n- ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class EducationContext:
    """Normalized, read-only lookups built from the validated files. Keys are `normalize_term` forms."""

    level_synonyms: dict[str, EducationLevel]
    type_synonyms: dict[str, OpportunityType]
    field_phrases: dict[str, tuple[str, ...]]
    undergraduate_phrases: tuple[str, ...]
    postgraduate_phrases: tuple[str, ...]
    postgraduate_after_levels: frozenset[EducationLevel]
    place_aliases: dict[str, str]
    district_region: dict[str, str]
    freshness: timedelta
    max_documents_per_run: int
    policies: OperationalPoliciesFile
    draft_files: tuple[str, ...]


def _read(path: Path, model: type[M], name: str, problems: list[str]) -> M | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            problems.append(f"{name}: larger than {MAX_FILE_BYTES} bytes")
            return None
        data = yaml.safe_load(path.read_text(encoding="utf-8"))  # safe_load: no arbitrary Python objects from YAML tags
    except FileNotFoundError:
        problems.append(f"{name}: missing")
        return None
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        problems.append(f"{name}: unreadable ({type(exc).__name__})")
        return None
    if not isinstance(data, dict):
        problems.append(f"{name}: must be a mapping")
        return None
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        for error in exc.errors():
            where = ".".join(str(p) for p in error["loc"]) or "(file)"
            problems.append(f"{name}: {where}: {error['msg']}")
        return None


def load_context(root: Path = CONTEXT_ROOT) -> EducationContext:
    problems: list[str] = []
    if not root.is_dir():
        raise ContextError([f"context folder not found: {root}"])

    loaded: dict[str, ContextFile] = {}
    for name, model in REQUIRED_FILES.items():
        if (parsed := _read(root / name, model, name, problems)) is not None:
            loaded[name] = parsed

    regions: dict[str, RegionFile] = {}
    for path in sorted((root / REGION_FOLDER).glob("*.yaml")):
        name = path.relative_to(root).as_posix()
        if (region := _read(path, RegionFile, name, problems)) is not None:
            regions[name] = region

    known = set(REQUIRED_FILES) | {p.relative_to(root).as_posix() for p in (root / REGION_FOLDER).glob("*.yaml")}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.suffix.lower() in (".yaml", ".yml", ".json") and relative not in known:
            problems.append(f"{relative}: not a recognised context file (an ignored file would be a silent mistake)")

    if problems:
        raise ContextError(problems)
    return _build(loaded, regions)


def _build(files: dict[str, ContextFile], regions: dict[str, RegionFile]) -> EducationContext:
    levels = files["terminology/education-levels.yaml"]
    types = files["terminology/opportunity-types.yaml"]
    fields = files["terminology/fields.yaml"]
    stages = files["terminology/study-stages.yaml"]
    places = files["terminology/place-aliases.yaml"]
    policies = files["operational/policies.yaml"]
    assert isinstance(levels, EducationLevelsFile) and isinstance(types, OpportunityTypesFile) and isinstance(fields, FieldsFile)
    assert isinstance(stages, StudyStagesFile) and isinstance(places, PlaceAliasesFile)
    assert isinstance(policies, OperationalPoliciesFile)

    problems: list[str] = []
    level_synonyms = {normalize_term(s): t.level for t in levels.levels for s in t.synonyms}

    # A stage phrase that is also a level word must agree with that level (e.g. "msc" cannot be an undergraduate phrase).
    level_of = {normalize_term(m.value): m for m in EducationLevel} | level_synonyms
    for phrase, stage in [(p, "undergraduate") for p in stages.undergraduate_phrases] + [(p, "postgraduate") for p in stages.postgraduate_phrases]:
        level = level_of.get(normalize_term(phrase))
        if level is not None and (level in _UNDERGRADUATE_LEVELS) != (stage == "undergraduate"):
            problems.append(f"study-stages: '{phrase}' is listed as {stage} but names the level {level.value}")

    registry_fields = set(get_args(FieldName)) - {"General"}
    context_fields = {f.name for f in fields.fields}
    if registry_fields != context_fields:
        problems.append(f"fields: families {sorted(context_fields)} differ from the source registry's {sorted(registry_fields)}")

    place_aliases: dict[str, str] = {}
    district_region: dict[str, str] = {}
    owner: dict[str, str] = {}

    def claim(term: str, where: str) -> str:
        key = normalize_term(term)
        if key in owner and owner[key] != where:
            problems.append(f"place '{term}' is defined in both {owner[key]} and {where}")
        owner[key] = where
        return key

    for name, region in regions.items():
        canonical = claim(region.name, name)
        place_aliases[canonical] = canonical
        for alias in region.aliases:
            place_aliases[claim(alias, name)] = canonical
        for district in region.districts:
            district_region[claim(district, name)] = canonical
    for alias in places.aliases:
        place_aliases[claim(alias.alias, "terminology/place-aliases.yaml")] = normalize_term(alias.canonical)

    if problems:
        raise ContextError(problems)

    all_files: dict[str, ContextFile] = {**files, **regions}
    return EducationContext(
        level_synonyms=level_synonyms,
        type_synonyms={normalize_term(s): t.type for t in types.types for s in t.synonyms},
        field_phrases={f.name: tuple(normalize_term(p) for p in f.phrases) for f in fields.fields},
        undergraduate_phrases=tuple(normalize_term(p) for p in stages.undergraduate_phrases),
        postgraduate_phrases=tuple(normalize_term(p) for p in stages.postgraduate_phrases),
        postgraduate_after_levels=frozenset(stages.completed_levels_meaning_postgraduate),
        place_aliases=place_aliases,
        district_region=district_region,
        freshness=timedelta(days=policies.freshness_days),
        max_documents_per_run=policies.max_documents_per_run,
        policies=policies,
        draft_files=tuple(sorted(n for n, f in all_files.items() if f.review_status == "draft")),
    )


@lru_cache
def get_context() -> EducationContext:
    return load_context()
