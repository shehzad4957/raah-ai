"""Agent 2 — Information Extraction.

Pipeline per candidate source:
  text (reuse discovery page | fetch HTML | fetch PDF + OCR flagged pages) → delimited prompt → Gemini structured output
  (`LlmExtraction`, simple schema) → deterministic conversion into the strict `ExtractedOpportunity`.
The conversion never guesses: unparseable dates/types/URLs become null, rule-breaking conditions become 'Other', and
quotes are located in the source text (an unlocatable quote keeps locator=None and is noted for verification).
"""

import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import ValidationError

from app.llm.gemini import error_label, is_auth_error, is_budget_error, is_quota_error, is_truncation_error
from app.llm.structured import LlmOutputError, StructuredLlm
from app.schemas.discovery import DiscoveredSource, DiscoveryResult
from app.schemas.enum_text import parse_education_level, parse_opportunity_type
from app.schemas.enums import AgentName, ConditionOperator, ConditionType, EducationLevel, OpportunityType, WorkflowState
from app.schemas.extraction import ExtractionResult, LlmCondition, LlmExtraction, SkippedSource, SourceText, TextSegment
from app.schemas.opportunity import (
    ConditionNode,
    Evidence,
    ExtractedField,
    ExtractedOpportunity,
    GroupNode,
    LevelSetValue,
    NumberValue,
    RequiredDocument,
    TextSetValue,
    iter_conditions,
)
from app.schemas.tools import PageText, PdfText
from app.tools.html_text import extract_page_text
from app.tools.ocr import OcrProvider, apply_ocr
from app.tools.pdf_text import PdfExtractionError, extract_pdf_text
from app.tools.safe_fetch import SafeFetcher
from app.tools.text import canonical_url, normalize_text
from app.verification.evidence import DocumentIndex
from app.workflow.events import StepRecorder

PROMPT_VERSION = "extraction.v3"
PROMPT_FILE = Path(__file__).resolve().parents[2] / "prompts" / f"{PROMPT_VERSION}.md"
BEGIN, END = "BEGIN_UNTRUSTED_SOURCE", "END_UNTRUSTED_SOURCE"
_MARKER = re.compile(r"(BEGIN|END)_UNTRUSTED_SOURCE", re.IGNORECASE)


@dataclass(frozen=True)
class ExtractionLimits:
    max_documents: int = 6
    max_chars_per_document: int = 30_000
    max_ocr_pages: int = 10


def load_instruction() -> str:
    return PROMPT_FILE.read_text(encoding="utf-8")


# ---- source text ---------------------------------------------------------------------------------------------


def source_from_page(page: PageText, content_hash: str | None = None, retrieved_at: datetime | None = None) -> SourceText:
    segments = [TextSegment(locator=s.heading, text=s.text) for s in page.sections if s.text.strip()]
    return SourceText(url=page.url, kind="html", title=page.title, segments=segments,
                      content_hash=content_hash or page.content_hash, retrieved_at=retrieved_at or page.fetched_at,
                      content_type="text/html")


def source_from_pdf(pdf: PdfText, content_hash: str | None = None, retrieved_at: datetime | None = None) -> SourceText:
    segments = [TextSegment(locator=f"page {p.page_number}", text=p.text) for p in pdf.pages if p.text.strip()]
    return SourceText(url=pdf.url, kind="pdf", segments=segments, content_hash=content_hash, retrieved_at=retrieved_at,
                      content_type="application/pdf")


def truncate_source(source: SourceText, max_chars: int) -> SourceText:
    kept: list[TextSegment] = []
    used = 0
    for segment in source.segments:
        if used + len(segment.text) > max_chars:
            remaining = max_chars - used
            if remaining > 200:
                kept.append(segment.model_copy(update={"text": segment.text[:remaining]}))
            return source.model_copy(update={"segments": kept, "truncated": True})
        kept.append(segment)
        used += len(segment.text)
    return source


def build_prompt(source: SourceText) -> str:
    """Untrusted text is fenced; any marker text inside the content is neutralised so it cannot close the fence."""
    body = "\n\n".join(
        (f"[{_MARKER.sub('[marker removed]', s.locator)}]\n" if s.locator else "") + _MARKER.sub("[marker removed]", s.text)
        for s in source.segments
    )
    title = _MARKER.sub("[marker removed]", source.title or "")
    return (f"Source URL: {source.url}\nSource title: {title}\nDocument type: {source.kind}\n\n"
            f"{BEGIN}\n{body}\n{END}\n\nExtract the opportunity described above.")


# ---- conversion (deterministic) ------------------------------------------------------------------------------


class _Converter:
    def __init__(self, source: SourceText) -> None:
        self.source = source
        self.notes: list[str] = []
        self._index = DocumentIndex(source)

    def evidence(self, quote: str | None, field: str) -> Evidence | None:
        if not quote or not quote.strip():
            return None
        found, locator = self._index.locate(quote)
        if not found:
            self.notes.append(f"{field}: quoted passage not found verbatim in the source")
        return Evidence(source_url=self.source.url, passage=normalize_text(quote)[:4000], locator=locator)

    def text(self, value: str | None, quote: str | None, field: str) -> ExtractedField[str]:
        value = normalize_text(value) if value else None
        return ExtractedField[str](value=value or None, evidence=self.evidence(quote, field) if value else None)

    def date(self, value: str | None, quote: str | None, field: str) -> ExtractedField[date]:
        if not value:
            return ExtractedField[date]()
        try:
            parsed = date.fromisoformat(value.strip())
        except ValueError:
            self.notes.append(f"{field}: '{value[:40]}' is not an ISO date; left unknown")
            return ExtractedField[date]()
        return ExtractedField[date](value=parsed, evidence=self.evidence(quote, field))

    def url(self, value: str | None, quote: str | None) -> ExtractedField[str]:
        if not value:
            return ExtractedField[str]()
        parts = urlsplit(value.strip())
        if parts.scheme not in ("http", "https") or not parts.hostname:
            self.notes.append("application_url: not an absolute http(s) URL; left unknown")
            return ExtractedField[str]()
        return ExtractedField[str](value=value.strip(), evidence=self.evidence(quote, "application_url"))

    def opportunity_type(self, value: str | None, quote: str | None) -> ExtractedField[OpportunityType]:
        if not value:
            return ExtractedField[OpportunityType]()
        parsed = parse_opportunity_type(value)
        if parsed is None:
            self.notes.append(f"opportunity_type: unknown value '{value[:40]}'; left unknown")
            return ExtractedField[OpportunityType]()
        return ExtractedField[OpportunityType](value=parsed, evidence=self.evidence(quote, "opportunity_type"))

    def levels(self, values: list[str], field: str) -> list[EducationLevel]:
        levels: list[EducationLevel] = []
        for value in values:
            parsed = parse_education_level(value)
            if parsed is None:
                self.notes.append(f"{field}: unknown education level '{value[:40]}' ignored")
            else:
                levels.append(parsed)
        return list(dict.fromkeys(levels))

    def condition(self, raw: LlmCondition) -> ConditionNode:
        evidence = self.evidence(raw.quote, f"condition '{raw.description[:40]}'")
        description = normalize_text(raw.description)[:1000] or "Unspecified requirement"
        try:
            condition_type = ConditionType(raw.condition_type)
            if condition_type == ConditionType.OTHER:
                return ConditionNode(condition_type=condition_type, description=description,
                                     is_mandatory=raw.mandatory, evidence=evidence)
            return ConditionNode(
                condition_type=condition_type,
                operator=ConditionOperator(raw.operator) if raw.operator else None,
                value=self._value(condition_type, raw),
                description=description,
                is_mandatory=raw.mandatory,
                evidence=evidence,
            )
        except (ValueError, ValidationError):
            # Never coerce a requirement into a guessed structure: keep it, unstructured, for human/verification review.
            self.notes.append(f"condition '{description[:60]}' could not be structured; recorded as Other")
            return ConditionNode(condition_type=ConditionType.OTHER, description=description,
                                 is_mandatory=raw.mandatory, evidence=evidence)

    def _value(self, condition_type: ConditionType, raw: LlmCondition):  # type: ignore[no-untyped-def]
        if condition_type == ConditionType.EDUCATION_LEVEL:
            levels = [parse_education_level(v) for v in raw.levels]
            if any(level is None for level in levels):
                raise ValueError("unknown education level")  # recorded as Other, never guessed
            return LevelSetValue(levels=[level for level in levels if level is not None])
        if condition_type in (ConditionType.NATIONALITY, ConditionType.DOMICILE, ConditionType.REGION,
                              ConditionType.DEGREE_PROGRAM, ConditionType.UNIVERSITY):
            return TextSetValue(values=[normalize_text(v) for v in raw.text_values if v.strip()])
        if raw.number_value is None or raw.unit is None:
            raise ValueError("numeric condition without value or unit")
        return NumberValue(value=str(raw.number_value), unit=raw.unit,
                           out_of=str(raw.out_of) if raw.out_of is not None else None)

    def requirements(self, conditions: list[LlmCondition]) -> GroupNode | None:
        """Top level is AND. Conditions sharing an any_of_group label form one OR group, placed where the group first appears."""
        if not conditions:
            return None
        slots: list[ConditionNode | str] = []
        groups: dict[str, list[ConditionNode]] = {}
        for raw in conditions:
            node = self.condition(raw)
            if raw.any_of_group:
                if raw.any_of_group not in groups:
                    groups[raw.any_of_group] = []
                    slots.append(raw.any_of_group)
                groups[raw.any_of_group].append(node)
            else:
                slots.append(node)

        children: list[ConditionNode | GroupNode] = []
        for slot in slots:
            if isinstance(slot, ConditionNode):
                children.append(slot)
                continue
            members = groups[slot]
            children.append(members[0] if len(members) == 1 else GroupNode(
                node_type="Or", children=members, is_mandatory=any(m.is_mandatory for m in members)))
        return GroupNode(node_type="And", children=children)


def convert(llm: LlmExtraction, source: SourceText) -> tuple[ExtractedOpportunity, list[str]]:
    c = _Converter(source)
    levels = c.levels(llm.education_levels, "education_levels")
    extracted = ExtractedOpportunity(
        name=c.text(llm.name, llm.name_quote, "name"),
        sponsor=c.text(llm.sponsor, llm.sponsor_quote, "sponsor"),
        opportunity_type=c.opportunity_type(llm.opportunity_type, llm.opportunity_type_quote),
        cycle_label=c.text(llm.cycle_label, llm.cycle_label_quote, "cycle_label"),
        education_levels=ExtractedField[list[EducationLevel]](
            value=levels or None, evidence=c.evidence(llm.education_levels_quote, "education_levels") if levels else None),
        opens_on=c.date(llm.opens_on, llm.opens_on_quote, "opens_on"),
        closes_on=c.date(llm.closes_on, llm.closes_on_quote, "closes_on"),
        application_url=c.url(llm.application_url, llm.application_url_quote),
        procedure=ExtractedField[list[str]](
            value=[normalize_text(s) for s in llm.procedure_steps if s.strip()] or None,
            evidence=c.evidence(llm.procedure_quote, "procedure") if llm.procedure_steps else None),
        participating_universities=ExtractedField[list[str]](
            value=[normalize_text(u) for u in llm.participating_universities if u.strip()] or None,
            evidence=c.evidence(llm.universities_quote, "participating_universities") if llm.participating_universities else None),
        required_documents=[
            RequiredDocument(name=normalize_text(d.name)[:300], evidence=c.evidence(d.quote, f"document '{d.name[:40]}'"))
            for d in llm.required_documents if d.name.strip()
        ],
        requirements=c.requirements(llm.conditions),
        source_urls=[source.url],
    )
    return extracted, c.notes


# ---- agent ---------------------------------------------------------------------------------------------------


class ExtractionAgent:
    def __init__(self, fetcher: SafeFetcher, recorder: StepRecorder, llm: StructuredLlm | None = None,
                 ocr: OcrProvider | None = None, limits: ExtractionLimits = ExtractionLimits()) -> None:
        self._fetcher = fetcher
        self._recorder = recorder
        self._llm = llm
        self._ocr = ocr
        self._limits = limits

    async def run(self, discovery: DiscoveryResult) -> ExtractionResult:
        selected = discovery.candidates[: self._limits.max_documents]
        overall = self._recorder.start(WorkflowState.EXTRACTION_RUNNING, AgentName.EXTRACTION,
                                       input_summary=f"{len(selected)} of {len(discovery.candidates)} candidate sources")
        result = ExtractionResult(model=getattr(self._llm, "model_name", None), prompt_version=PROMPT_VERSION)
        cached = {canonical_url(p.url): p for p in discovery.pages}

        for candidate in selected:
            source = await self._load(candidate, cached, result)
            if source is None:
                continue
            result.documents.append(source)
            if source.is_empty:
                result.skipped.append(SkippedSource(url=candidate.url, reason="no extractable text"))
                continue
            if self._llm is None:
                result.skipped.append(SkippedSource(url=candidate.url, reason="Gemini not configured"))
                continue
            await self._extract(source, result)

        if self._llm is None:
            result.notes.append("Structured extraction was not performed: Gemini is not configured.")
            overall.skip(f"Gemini not configured; {len(result.documents)} documents retrieved, none extracted")
        else:
            overall.succeed(f"{len(result.extracted)} opportunities extracted from {len(result.documents)} documents; "
                            f"{len(result.skipped)} skipped", [d.url for d in result.documents])
            quota = sum(is_quota_error(s.reason) for s in result.skipped)
            auth = sum(is_auth_error(s.reason) for s in result.skipped)
            budget = sum(is_budget_error(s.reason) for s in result.skipped)
            truncated = sum(is_truncation_error(s.reason) for s in result.skipped)
            provider = sum(s.reason.startswith("extraction failed") and not any(
                check(s.reason) for check in (is_quota_error, is_auth_error, is_budget_error, is_truncation_error))
                for s in result.skipped)
            if budget:
                result.notes.append(f"{budget} official document(s) were not read because this run's AI spending limit was "
                                    "reached. Results are based on the documents that were read.")
            if truncated:
                result.notes.append(f"{truncated} official document(s) could not be read completely: the AI reply hit its "
                                    "length limit, so nothing from those documents was used.")
            if quota:
                result.notes.append(f"{quota} official document(s) could not be read because the AI usage limit was reached. "
                                    "Run the search again later.")
            if auth:
                result.notes.append(f"{auth} official document(s) could not be read because the AI service credentials were "
                                    "missing, expired or not permitted. This is a service configuration problem, not a "
                                    "problem with the student's request.")
            if provider:
                result.notes.append(f"{provider} official document(s) could not be read because the AI service was temporarily "
                                    "unavailable. Run the search again later.")
        return result

    async def _load(self, candidate: DiscoveredSource, cached: dict[str, PageText],
                    result: ExtractionResult) -> SourceText | None:
        page = cached.get(canonical_url(candidate.url))
        if page is not None:
            return truncate_source(source_from_page(page), self._limits.max_chars_per_document)

        tool = "get_pdf_text" if candidate.is_pdf else "fetch_official_page"
        step = self._recorder.start(WorkflowState.EXTRACTION_RUNNING, AgentName.EXTRACTION, tool=tool, input_summary=candidate.url)
        fetched = await self._fetcher.fetch(candidate.url, expect="pdf" if candidate.is_pdf else "html")
        if not fetched.result.ok or fetched.body is None:
            reason = fetched.result.failure_reason or "fetch failed"
            result.skipped.append(SkippedSource(url=candidate.url, reason=reason))
            step.fail(reason, [candidate.url])
            return None

        url = fetched.result.final_url or candidate.url
        if not candidate.is_pdf:
            source = source_from_page(extract_page_text(fetched.body, url), fetched.result.content_hash, fetched.result.fetched_at)
            step.succeed(f"{len(source.segments)} text sections", [url])
            return truncate_source(source, self._limits.max_chars_per_document)

        try:
            pdf = extract_pdf_text(fetched.body, url)
        except PdfExtractionError as exc:
            result.skipped.append(SkippedSource(url=candidate.url, reason=str(exc)))
            step.fail(str(exc), [url])
            return None
        scanned = sum(p.needs_ocr for p in pdf.pages)
        if scanned:
            if self._ocr is None:
                result.notes.append(f"{url}: {scanned} scanned page(s) not OCR'd (Gemini not configured)")
            else:
                pdf, ocr_notes = await apply_ocr(fetched.body, pdf, self._ocr, self._limits.max_ocr_pages)
                result.notes.extend(f"{url}: {n}" for n in ocr_notes)
        step.succeed(f"{pdf.page_count} pages, {scanned} needed OCR", [url])
        return truncate_source(source_from_pdf(pdf, fetched.result.content_hash, fetched.result.fetched_at),
                               self._limits.max_chars_per_document)

    async def _extract(self, source: SourceText, result: ExtractionResult) -> None:
        assert self._llm is not None
        step = self._recorder.start(WorkflowState.EXTRACTION_RUNNING, AgentName.EXTRACTION, tool="extract_opportunity",
                                    input_summary=f"{source.url} ({sum(len(s.text) for s in source.segments)} chars)")
        try:
            raw = await self._llm.generate(name="extraction", instruction=load_instruction(), prompt=build_prompt(source),
                                           schema=LlmExtraction)
        except LlmOutputError as exc:
            result.skipped.append(SkippedSource(url=source.url, reason="model output invalid after repair"))
            step.fail(str(exc)[:500], [source.url])
            return
        except Exception as exc:  # provider/network errors: recorded, run continues with other sources
            result.skipped.append(SkippedSource(url=source.url, reason=f"extraction failed: {error_label(exc)}"))
            step.fail(f"extraction failed: {error_label(exc)}", [source.url])
            return

        if not raw.describes_specific_opportunity:
            result.skipped.append(SkippedSource(url=source.url, reason="does not describe a specific opportunity"))
            step.succeed("not a specific opportunity (index or general page)", [source.url])
            return

        extracted, notes = convert(raw, source)
        result.extracted.append(extracted)
        result.notes.extend(f"{source.url}: {n}" for n in notes)
        name = extracted.name.value or "unnamed opportunity"
        conditions = 0 if extracted.requirements is None else sum(1 for _ in iter_conditions(extracted.requirements))
        step.succeed(f"{name}: {conditions} conditions, {len(extracted.required_documents)} required documents"
                     + (f", {len(notes)} notes" if notes else ""), [source.url])
