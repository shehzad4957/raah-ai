"""Deterministic relevance filter: keeps only opportunities that fit the student's goal.

Three independent checks, each explainable:
  * study stage  - an Intermediate student targets undergraduate study, so Master's/PhD-only opportunities are dropped
                   (and the reverse for graduates);
  * field        - an opportunity limited to other fields (MBBS for a Computer Science student) is dropped;
                   an opportunity that names no field (a general need-based scholarship) is kept;
  * institution  - when the student names a university, admissions published by a *different* university are dropped;
                   scholarship bodies (HEC, DOEC GB) are institution-neutral and kept.

Anything that cannot be judged is KEPT: the filter only removes on positive evidence of a mismatch, so it can hide noise but
never a real opportunity on a guess. The LLM plays no part. Every removal is reported with its reason.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal
from urllib.parse import unquote, urlsplit

from app.schemas.discovery import DiscoveredSource
from app.schemas.enums import ConditionOperator, ConditionType, EducationLevel
from app.schemas.opportunity import LevelSetValue, OpportunityRecord, TextSetValue, iter_conditions
from app.schemas.profile import StudentProfile
from app.sources.registry import SourceRegistry

Stage = Literal["undergraduate", "postgraduate"]

# Phrases are matched as whole-word sequences on lower-cased, punctuation-free text ("Pharm-D" -> "pharm d").
# Deliberately no bare two-letter tokens like "it", "be" or "ai": they occur as ordinary words.
FIELD_PHRASES: dict[str, tuple[str, ...]] = {
    "Computing": ("computer science", "computing", "software engineering", "information technology", "artificial intelligence",
                  "data science", "cyber security", "cybersecurity", "computer engineering", "bscs", "bsse", "bsit",
                  "bs cs", "bs se", "bs it", "bs ai", "computer sciences"),
    "Engineering": ("engineering", "bsc engineering", "b sc engineering"),
    "Medical and health": ("mbbs", "bds", "medical", "medicine", "dental", "pharm d", "pharmd", "pharmacy", "dpt",
                           "physiotherapy", "physical therapy", "nursing", "bsn", "dvm", "veterinary", "allied health"),
    "Agriculture": ("agriculture", "agricultural"),
    "Business": ("business administration", "bba", "mba", "commerce", "accounting", "management sciences"),
    "Law": ("llb", "law"),
}
POSTGRADUATE_PHRASES = ("master", "masters", "master s", "ms", "msc", "mphil", "m phil", "phd", "ph d", "doctoral",
                        "doctorate", "postgraduate", "post graduate", "graduate")
UNDERGRADUATE_PHRASES = ("undergraduate", "under graduate", "bachelor", "bachelors", "bachelor s", "bs", "bsc", "ba", "bba",
                         "mbbs", "bds", "intermediate", "hssc", "fsc", "matric", "first year")
_POSTGRAD_LEVELS = {EducationLevel.BACHELORS, EducationLevel.MASTERS, EducationLevel.MPHIL, EducationLevel.PHD}
_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def _words(*texts: str | None) -> str:
    return " " + " ".join(_NON_ALNUM.sub(" ", unquote(t).lower()).strip() for t in texts if t) + " "


def _has(words: str, phrases: Iterable[str]) -> bool:
    return any(f" {p} " in words for p in phrases)


def fields_in(*texts: str | None) -> set[str]:
    words = _words(*texts)
    return {name for name, phrases in FIELD_PHRASES.items() if _has(words, phrases)}


def stages_in(*texts: str | None) -> set[Stage]:
    words = _words(*texts)
    stages: set[Stage] = set()
    if _has(words, UNDERGRADUATE_PHRASES):
        stages.add("undergraduate")
    if _has(words, POSTGRADUATE_PHRASES):
        stages.add("postgraduate")
    return stages


def _url_words(url: str) -> str:
    """Host is ignored (a university's domain says nothing about the field); the path and query carry the topic."""
    parts = urlsplit(url)
    return f"{parts.path} {parts.query}"


@dataclass(frozen=True)
class StudentGoal:
    stage: Stage
    degree: str | None
    fields: frozenset[str]
    target: str | None
    target_source_ids: frozenset[str]

    def describe(self) -> str:
        goal = self.degree or ("undergraduate study" if self.stage == "undergraduate" else "postgraduate study")
        return goal + (f" at {self.target}" if self.target else "")


def build_goal(profile: StudentProfile, registry: SourceRegistry) -> StudentGoal:
    level = profile.education_level
    stage: Stage = "postgraduate" if level in _POSTGRAD_LEVELS else "undergraduate"
    target = (profile.target_institution or "").strip() or None
    targeted = {s.id for s in registry.named_universities(target)}
    return StudentGoal(stage=stage, degree=profile.desired_degree, fields=frozenset(fields_in(profile.desired_degree)),
                       target=target, target_source_ids=frozenset(targeted))


@dataclass(frozen=True)
class Verdict:
    relevant: bool
    reason: str | None = None


def judge(goal: StudentGoal, *, texts: Iterable[str | None], source_ids: Iterable[str], registry: SourceRegistry,
          required_levels: Iterable[EducationLevel] = ()) -> Verdict:
    text_list = list(texts)

    stages = stages_in(*text_list)
    levels = set(required_levels)
    if levels and levels <= _POSTGRAD_LEVELS:
        stages.add("postgraduate")  # requiring a completed degree means the opportunity is for graduates
    if stages and goal.stage not in stages:
        label = "Master's/PhD study" if goal.stage == "undergraduate" else "undergraduate study"
        return Verdict(False, f"for {label}, not {goal.stage} study")

    if goal.fields:
        fields = fields_in(*text_list)
        if fields and not fields & goal.fields:
            return Verdict(False, f"{', '.join(sorted(fields))}, not {', '.join(sorted(goal.fields))}")

    if goal.target_source_ids:  # only a recognised target; an unknown name must not hide field-picked universities
        by_id = {s.id: s for s in registry.sources}
        universities = {i for i in source_ids if i in by_id and by_id[i].kind == "university"}
        if universities and not universities & goal.target_source_ids:
            names = ", ".join(sorted(by_id[i].name for i in universities))
            return Verdict(False, f"published by {names}, not {goal.target}")

    return Verdict(True)


Skipped = tuple[str, str]  # (title, reason)


def filter_candidates(goal: StudentGoal, candidates: list[DiscoveredSource],
                      registry: SourceRegistry) -> tuple[list[DiscoveredSource], list[Skipped]]:
    """Before extraction: judged on link text and URL path only, so irrelevant pages are never sent to Gemini."""
    kept: list[DiscoveredSource] = []
    dropped: list[tuple[DiscoveredSource, str]] = []
    for c in candidates:
        verdict = judge(goal, texts=[c.title, _url_words(c.url)], source_ids=[c.source_id], registry=registry)
        if verdict.relevant:
            kept.append(c)
        else:
            dropped.append((c, verdict.reason or "not relevant"))
    # Sites often give every page the same title ("Nominations Criteria"); the URL path then tells the pages apart.
    titles = [c.title for c, _ in dropped]
    skipped = [(c.url if not c.title else f"{c.title} ({urlsplit(c.url).path})" if titles.count(c.title) > 1 else c.title, reason)
               for c, reason in dropped]
    return kept, skipped


def _record_inputs(record: OpportunityRecord) -> tuple[list[str | None], list[EducationLevel]]:
    texts: list[str | None] = [record.name]
    levels: list[EducationLevel] = []
    if record.cycle.requirements is not None:
        for node in iter_conditions(record.cycle.requirements):
            if node.condition_type == ConditionType.DEGREE_PROGRAM and isinstance(node.value, TextSetValue) and node.operator != ConditionOperator.NOT_IN:
                texts.extend(node.value.values)
            if (node.condition_type == ConditionType.EDUCATION_LEVEL and isinstance(node.value, LevelSetValue)
                    and node.operator != ConditionOperator.NOT_IN and node.is_mandatory):
                levels.extend(node.value.levels)
    return texts, levels


def filter_records(goal: StudentGoal, records: list[OpportunityRecord],
                   registry: SourceRegistry) -> tuple[list[OpportunityRecord], list[Skipped]]:
    """After extraction: judged on the opportunity name, its degree-programme conditions and its required education levels."""
    kept: list[OpportunityRecord] = []
    skipped: list[Skipped] = []
    for record in records:
        texts, levels = _record_inputs(record)
        source_ids = [s.id for doc in record.sources if (s := registry.source_for_url(doc.url)) is not None]
        verdict = judge(goal, texts=texts, source_ids=source_ids, registry=registry, required_levels=levels)
        if verdict.relevant:
            kept.append(record)
        else:
            skipped.append((record.name, verdict.reason or "not relevant"))
    return kept, skipped


def skipped_note(goal: StudentGoal, skipped: list[Skipped], *, before_reading: bool) -> str | None:
    if not skipped:
        return None
    when = "pages skipped before reading" if before_reading else "opportunities left out"
    items = "; ".join(f"{title} ({reason})" for title, reason in skipped[:12])
    more = f"; and {len(skipped) - 12} more" if len(skipped) > 12 else ""
    return f"Not relevant to {goal.describe()}: {len(skipped)} {when}: {items}{more}."
