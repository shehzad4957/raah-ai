"""Deterministic verification checks and status derivation. No LLM is involved in any decision here."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

from app.schemas.enums import ConditionType, VerificationCheckName as Check, VerificationStatus
from app.schemas.extraction import SourceText
from app.schemas.opportunity import ConditionNode, Evidence, ExtractedOpportunity, NumberValue, iter_conditions
from app.schemas.verification import VerificationCheck
from app.sources.registry import SourceRegistry
from app.verification.evidence import DocumentIndex, word_string

APPLICATION_URL = "application_url"


def _check(check: Check, passed: bool, detail: str, field: str | None = None) -> VerificationCheck:
    return VerificationCheck(check=check, passed=passed, detail=detail[:1000], field=field[:100] if field else None)


def labelled_evidence(extracted: ExtractedOpportunity) -> list[tuple[str, Evidence]]:
    items: list[tuple[str, Evidence | None]] = [
        ("name", extracted.name.evidence),
        ("sponsor", extracted.sponsor.evidence),
        ("opportunity_type", extracted.opportunity_type.evidence),
        ("cycle_label", extracted.cycle_label.evidence),
        ("education_levels", extracted.education_levels.evidence),
        ("opens_on", extracted.opens_on.evidence),
        ("closes_on", extracted.closes_on.evidence),
        (APPLICATION_URL, extracted.application_url.evidence),
        ("procedure", extracted.procedure.evidence),
        ("participating_universities", extracted.participating_universities.evidence),
    ]
    items += [(f"document: {d.name}", d.evidence) for d in extracted.required_documents]
    items += [(f"condition: {c.description}", c.evidence) for c in _conditions(extracted)]
    return [(label, ev) for label, ev in items if ev is not None]


def _conditions(extracted: ExtractedOpportunity) -> list[ConditionNode]:
    return [] if extracted.requirements is None else list(iter_conditions(extracted.requirements))


def check_sources(extracted: ExtractedOpportunity, documents: dict[str, SourceText]) -> list[VerificationCheck]:
    missing = [u for u in extracted.source_urls if u not in documents]
    if missing:
        return [_check(Check.SOURCE_REACHABLE, False, f"source not retrieved in this run: {missing[0]}")]
    return [_check(Check.SOURCE_REACHABLE, True, f"{len(extracted.source_urls)} source(s) retrieved")]


def check_domains(extracted: ExtractedOpportunity, registry: SourceRegistry) -> list[VerificationCheck]:
    checks: list[VerificationCheck] = []
    urls = set(extracted.source_urls) | {ev.source_url for _, ev in labelled_evidence(extracted)}
    unofficial = sorted(u for u in urls if not registry.is_official_url(u))
    checks.append(_check(Check.OFFICIAL_DOMAIN, not unofficial,
                         f"not an official source: {unofficial[0]}" if unofficial else "all sources on the official allowlist"))
    application = extracted.application_url.value
    if application and not registry.is_official_url(application):
        # Application portals can legitimately live on other official hosts (e.g. a university); a human must confirm.
        host = urlsplit(application).hostname or application
        checks.append(_check(Check.OFFICIAL_DOMAIN, False, f"application link host {host} is not on the allowlist; needs review",
                             APPLICATION_URL))
    return checks


def check_evidence(extracted: ExtractedOpportunity, documents: dict[str, SourceText]) -> tuple[list[VerificationCheck], set[str]]:
    """One check per evidence passage. Returns the checks and the labels whose evidence was found verbatim."""
    indexes = {url: DocumentIndex(doc) for url, doc in documents.items()}
    checks: list[VerificationCheck] = []
    matched: set[str] = set()
    for label, evidence in labelled_evidence(extracted):
        index = indexes.get(evidence.source_url)
        found = index.locate(evidence.passage)[0] if index else False
        if found:
            matched.add(label)
        checks.append(_check(Check.EVIDENCE_MATCHED, found,
                             "passage found verbatim in the source" if found else "passage not found verbatim in the cited source",
                             label))
    return checks, matched


def check_required_evidence(extracted: ExtractedOpportunity) -> list[VerificationCheck]:
    problems: list[tuple[str, str]] = []
    if extracted.name.value is None:
        problems.append(("name", "opportunity name not stated"))
    fields = {"name": extracted.name, "sponsor": extracted.sponsor, "opportunity_type": extracted.opportunity_type,
              "opens_on": extracted.opens_on, "closes_on": extracted.closes_on, APPLICATION_URL: extracted.application_url}
    problems += [(f, "value has no supporting passage") for f, v in fields.items() if v.value is not None and v.evidence is None]
    problems += [(f"condition: {c.description}", "requirement has no supporting passage")
                 for c in _conditions(extracted) if c.evidence is None]
    if not problems:
        return [_check(Check.REQUIRED_FIELDS_EVIDENCED, True, "all stated values and requirements cite evidence")]
    return [_check(Check.REQUIRED_FIELDS_EVIDENCED, False, detail, field) for field, detail in problems]


def check_dates(extracted: ExtractedOpportunity) -> list[VerificationCheck]:
    opens, closes = extracted.opens_on.value, extracted.closes_on.value
    if opens and closes and closes < opens:
        return [_check(Check.DATES_CONSISTENT, False, f"closing date {closes} is before opening date {opens}", "closes_on")]
    return [_check(Check.DATES_CONSISTENT, True, "dates consistent" if opens or closes else "no dates stated")]


def check_expiry(extracted: ExtractedOpportunity, today: date, closes_evidence_matched: bool) -> list[VerificationCheck]:
    closes = extracted.closes_on.value
    if closes is None:
        return [_check(Check.NOT_EXPIRED, True, "deadline not stated in the source (unknown)")]
    if not closes_evidence_matched:
        return [_check(Check.NOT_EXPIRED, True, "not assessed: the deadline's evidence could not be verified")]
    if closes < today:
        return [_check(Check.NOT_EXPIRED, False, f"closed on {closes}", "closes_on")]
    return [_check(Check.NOT_EXPIRED, True, f"open until {closes}")]


def check_freshness(extracted: ExtractedOpportunity, documents: dict[str, SourceText], now: datetime,
                    max_age: timedelta) -> list[VerificationCheck]:
    for url in extracted.source_urls:
        retrieved = documents[url].retrieved_at if url in documents else None
        if retrieved is None:
            return [_check(Check.FRESH, False, f"retrieval time unknown for {url}")]
        if now - retrieved > max_age:
            return [_check(Check.FRESH, False, f"{url} last retrieved {retrieved:%Y-%m-%d}; older than {max_age.days} days")]
    return [_check(Check.FRESH, True, "sources retrieved recently")]


def find_conflicts(items: list[ExtractedOpportunity]) -> dict[int, list[str]]:
    """Same opportunity (by normalized name) described by different sources with different deadlines or thresholds."""
    groups: dict[str, list[int]] = defaultdict(list)
    for i, item in enumerate(items):
        if item.name.value:
            groups[word_string(item.name.value)].append(i)

    conflicts: dict[int, list[str]] = defaultdict(list)
    for indices in groups.values():
        if len({items[i].source_urls[0] for i in indices}) < 2:
            continue
        deadlines = {items[i].closes_on.value for i in indices} - {None}
        if len(deadlines) > 1:
            for i in indices:
                conflicts[i].append(f"sources disagree on the closing date: {sorted(str(d) for d in deadlines)}")
        for condition_type in (ConditionType.MIN_PERCENTAGE, ConditionType.MIN_MARKS):
            values = {c.value.value for i in indices for c in _conditions(items[i])
                      if c.condition_type == condition_type and isinstance(c.value, NumberValue)}
            if len(values) > 1:
                for i in indices:
                    conflicts[i].append(f"sources disagree on {condition_type}: {sorted(str(v) for v in values)}")
    return dict(conflicts)


def derive_status(checks: list[VerificationCheck]) -> VerificationStatus:
    failed = [c for c in checks if not c.passed]
    evidence = [c for c in checks if c.check == Check.EVIDENCE_MATCHED]
    rejected = (
        any(c.check == Check.SOURCE_REACHABLE for c in failed)
        or any(c.check == Check.OFFICIAL_DOMAIN and c.field != APPLICATION_URL for c in failed)
        or (bool(evidence) and not any(c.passed for c in evidence))
    )
    if rejected:
        return VerificationStatus.REJECTED
    if any(c.check == Check.NOT_EXPIRED for c in failed):
        return VerificationStatus.EXPIRED
    if any(c.check == Check.FRESH for c in failed):
        return VerificationStatus.RECHECK_REQUIRED
    if failed:
        return VerificationStatus.NEEDS_REVIEW
    return VerificationStatus.VERIFIED
