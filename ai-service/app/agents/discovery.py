"""Agent 1 — Opportunity Discovery.

1. Deterministic crawl of the configured entry pages of every official source (works without an LLM).
2. Optional Gemini Google-Search grounding for additional pages; hits are kept only if on the allowlist.
3. Deterministic, explainable relevance scoring and duplicate removal.
Every fetch and search is a recorded step; failures are reported, never hidden.
"""

import re
from dataclasses import dataclass

from app.agents.search import GroundingRedirectResolver, SearchProvider
from app.llm.gemini import error_label, is_budget_error, is_quota_error
from app.relevance.filter import fields_in
from app.schemas.discovery import DiscoveredSource, DiscoveryResult, FoundVia
from app.schemas.enums import AgentName, WorkflowState
from app.schemas.profile import StudentProfile
from app.schemas.tools import FetchResult, PageText
from app.sources.registry import OfficialSource, SourceRegistry
from app.tools.html_text import extract_page_text
from app.tools.safe_fetch import SafeFetcher
from app.tools.text import url_hash
from app.workflow.events import StepRecorder

TERM_WEIGHTS: dict[str, int] = {
    "scholarship": 3, "scholarships": 3, "criteria": 3, "eligibility": 3,
    "nomination": 2, "nominations": 2, "merit": 2, "stipend": 2, "admission": 2, "admissions": 2, "need": 1,
    "announcement": 2, "announcements": 2,
    "undergraduate": 1, "advertisement": 1, "notice": 1, "notices": 1, "apply": 1, "seats": 1, "downloads": 1,
}
EXCLUDED_TERMS = {"login", "register", "signin", "signup", "contact", "contactus", "privacy", "terms", "sitemap",
                  "facebook", "twitter", "youtube", "instagram", "linkedin", "jobs", "careers", "tender", "tenders"}
STOP_WORDS = {"bs", "ba", "the", "and", "for", "of", "in", "degree", "program", "programme"}
MIN_LINK_SCORE = 3
# Merit, selection and result lists name admitted candidates; they are not opportunities and only waste the reading budget
# (2026-11-24: a UHS merit list took one of six slots). Matched on squashed text: URLs like "1publicmeritlist2026.php".
_CANDIDATE_LISTS = ("meritlist", "selectionlist", "orderofmerit", "waitinglist", "entrytestresult", "testresult", "resultof")


def is_candidate_list(text: str | None, url: str) -> bool:
    squashed = re.sub(r"[^a-z0-9]", "", f"{text or ''} {url}".lower())
    return any(marker in squashed for marker in _CANDIDATE_LISTS)
_TOKEN = re.compile(r"[a-z0-9]+")
_VIA_PRIORITY: dict[FoundVia, int] = {"entry_page": 0, "link": 1, "search": 2}


@dataclass(frozen=True)
class DiscoveryLimits:
    max_candidates: int = 20
    max_search_queries: int = 3


def _tokens(*texts: str | None) -> set[str]:
    return {t for text in texts if text for t in _TOKEN.findall(text.lower())}


def profile_terms(profile: StudentProfile | None) -> set[str]:
    if profile is None:
        return set()
    words = _tokens(profile.desired_degree, profile.region, profile.district)
    return {w for w in words if len(w) >= 3 and w not in STOP_WORDS}


def score(text: str | None, url: str, boosts: set[str], is_pdf: bool) -> tuple[int, list[str]]:
    tokens = _tokens(text, url)
    if tokens & EXCLUDED_TERMS or is_candidate_list(text, url):
        return 0, []
    matched = sorted(t for t in tokens if t in TERM_WEIGHTS)
    total = sum(TERM_WEIGHTS[t] for t in matched)
    profile_hits = sorted(tokens & boosts)
    total += 2 * len(profile_hits) + (1 if is_pdf else 0)
    return total, matched + profile_hits


def selected_sources(profile: StudentProfile | None, registry: SourceRegistry) -> list[OfficialSource]:
    """Named universities, or the top universities for the student's field (from the desired degree), plus bodies."""
    if profile is None:
        return registry.sources_for(None)
    return registry.sources_for(profile.target_institution, fields_in(profile.desired_degree),
                                profile.region or profile.domicile or profile.district)


def build_search_queries(profile: StudentProfile | None, registry: SourceRegistry, limit: int) -> list[str]:
    """Deterministic queries: profile terms are only region/degree words (no personal identifiers).
    Targeted universities come first so the query budget is spent on the student's chosen institution."""
    degree = (profile.desired_degree if profile and profile.desired_degree else "undergraduate")
    region = (profile.region if profile and profile.region else "Pakistan")
    sources = sorted(selected_sources(profile, registry), key=lambda s: s.kind != "university")
    queries: list[str] = []
    for source in sources:
        site = source.hosts[0].removeprefix("www.")
        queries.append(f"{degree} scholarship {region} site:{site}")
    queries.append(f"need based scholarship {degree} {region} official")
    return queries[:limit]


def _rank_key(c: DiscoveredSource) -> tuple[int, int, str]:
    return (-c.score, _VIA_PRIORITY[c.found_via], c.url)


def _fair_top(candidates: list[DiscoveredSource], limit: int) -> list[DiscoveredSource]:
    """Round-robin across sources (each source's list best-first) so one large site cannot crowd out the others,
    then present the selection ranked by score."""
    by_source: dict[str, list[DiscoveredSource]] = {}
    for c in sorted(candidates, key=_rank_key):
        by_source.setdefault(c.source_id, []).append(c)
    selected: list[DiscoveredSource] = []
    queues = list(by_source.values())
    while queues and len(selected) < limit:
        for queue in list(queues):
            if len(selected) >= limit:
                break
            selected.append(queue.pop(0))
            if not queue:
                queues.remove(queue)
    return sorted(selected, key=_rank_key)


def _page_summary_text(page: PageText) -> str:
    return " ".join([page.title or ""] + [s.heading or "" for s in page.sections])


class DiscoveryAgent:
    def __init__(self, fetcher: SafeFetcher, registry: SourceRegistry, recorder: StepRecorder,
                 search: SearchProvider | None = None, resolver: GroundingRedirectResolver | None = None,
                 limits: DiscoveryLimits = DiscoveryLimits()) -> None:
        self._fetcher = fetcher
        self._registry = registry
        self._recorder = recorder
        self._search = search
        self._resolver = resolver
        self._limits = limits

    async def run(self, profile: StudentProfile | None) -> DiscoveryResult:
        sources = selected_sources(profile, self._registry)
        field_names = fields_in(profile.desired_degree if profile else None)
        not_offering = [s.name for s in self._registry.named_universities(profile.target_institution if profile else None)
                        if s not in sources]
        entry_total = sum(len(s.entry_pages) for s in sources)
        overall = self._recorder.start(WorkflowState.DISCOVERY_RUNNING, AgentName.DISCOVERY,
                                       input_summary=f"{len(sources)} official sources, {entry_total} entry pages")
        boosts = profile_terms(profile)
        found: dict[str, DiscoveredSource] = {}
        pages: list[PageText] = []
        failures: list[FetchResult] = []
        notes: list[str] = []
        if not_offering and field_names:
            notes.append(f"Not searched: {', '.join(not_offering)} — RAAH's source list shows no {', '.join(sorted(field_names))} "
                         "programmes there.")

        for source in sources:
            for entry in source.entry_pages:
                await self._crawl_entry(source.id, entry, boosts, found, pages, failures)

        search_performed = await self._run_search(profile, boosts, found, notes)

        candidates = _fair_top(list(found.values()), self._limits.max_candidates)
        if failures:
            notes.append(f"{len(failures)} official page(s) could not be retrieved; see failures.")

        summary = (f"{len(candidates)} candidate sources; {len(pages)}/{entry_total} entry pages retrieved; "
                   f"{len(failures)} failed; search {'used' if search_performed else 'not used'}")
        if not pages and not any(c.found_via == "search" for c in candidates):
            overall.fail("No official source could be reached. " + summary)
        else:
            overall.succeed(summary, [c.url for c in candidates])
        return DiscoveryResult(candidates=candidates, pages=pages, failures=failures,
                               search_performed=search_performed, notes=notes)

    async def _crawl_entry(self, source_id: str, entry: str, boosts: set[str], found: dict[str, DiscoveredSource],
                           pages: list[PageText], failures: list[FetchResult]) -> None:
        step = self._recorder.start(WorkflowState.DISCOVERY_RUNNING, AgentName.DISCOVERY, tool="fetch_official_page",
                                    input_summary=entry)
        fetched = await self._fetcher.fetch(entry, expect="html")
        if not fetched.result.ok or fetched.body is None:
            failures.append(fetched.result)
            step.fail(fetched.result.failure_reason or "fetch failed", [entry])
            return

        page = extract_page_text(fetched.body, fetched.result.final_url or entry).model_copy(
            update={"fetched_at": fetched.result.fetched_at, "content_hash": fetched.result.content_hash})
        pages.append(page)
        entry_score, entry_terms = score(_page_summary_text(page), page.url, boosts, is_pdf=False)
        self._add(found, DiscoveredSource(url=page.url, title=page.title, source_id=source_id, is_pdf=False,
                                          found_via="entry_page", score=entry_score, matched_terms=entry_terms))
        relevant = 0
        for link in page.links:
            if self._registry.source_for_url(link.url) is None:
                continue
            link_score, terms = score(link.text, link.url, boosts, link.is_pdf)
            if link_score >= MIN_LINK_SCORE:
                relevant += 1
                self._add(found, DiscoveredSource(url=link.url, title=link.text or None, source_id=source_id,
                                                  is_pdf=link.is_pdf, found_via="link", score=link_score, matched_terms=terms))
        step.succeed(f"{len(page.links)} links, {relevant} relevant official links", [page.url])

    async def _run_search(self, profile: StudentProfile | None, boosts: set[str], found: dict[str, DiscoveredSource],
                          notes: list[str]) -> bool:
        if self._search is None:
            self._recorder.start(WorkflowState.DISCOVERY_RUNNING, AgentName.DISCOVERY, tool="search_official_sources") \
                .skip("Web search off (Gemini not configured or SEARCH_ENABLED=false): read the official sources directly")
            notes.append("Web search was not used; the official sources were read directly.")
            return False

        performed = False
        queries = build_search_queries(profile, self._registry, self._limits.max_search_queries)
        for index, query in enumerate(queries):
            step = self._recorder.start(WorkflowState.DISCOVERY_RUNNING, AgentName.DISCOVERY,
                                        tool="search_official_sources", input_summary=query)
            try:
                hits = await self._search.search(query)
            except Exception as exc:  # provider errors are recorded and the run continues with other sources
                step.fail(f"search failed: {error_label(exc)}")
                budget = is_budget_error(error_label(exc))
                if budget or is_quota_error(error_label(exc)):
                    # Each further query would hit the same limit (quota retries take about a minute each) and fail again.
                    limit = "AI spending limit for this run" if budget else "Search usage limit"
                    for skipped in queries[index + 1:]:
                        self._recorder.start(WorkflowState.DISCOVERY_RUNNING, AgentName.DISCOVERY, tool="search_official_sources",
                                             input_summary=skipped).skip(f"{limit} reached; query not sent")
                    notes.append(f"Web search stopped early: the {'AI spending limit for this run' if budget else 'AI search usage limit'}"
                                 " was reached. The official sources were still read directly.")
                    break
                continue
            performed = True
            kept: list[str] = []
            for hit in hits:
                url = await self._resolver.resolve(hit.url) if self._resolver else hit.url
                source = self._registry.source_for_url(url) if url else None
                if url is None or source is None:
                    continue
                is_pdf = url.lower().split("?")[0].endswith(".pdf")
                hit_score, terms = score(hit.title, url, boosts, is_pdf)
                self._add(found, DiscoveredSource(url=url, title=hit.title, source_id=source.id, is_pdf=is_pdf,
                                                  found_via="search", score=hit_score, matched_terms=terms))
                kept.append(url)
            step.succeed(f"{len(hits)} results, {len(kept)} on official allowlist", kept)
        return performed

    @staticmethod
    def _add(found: dict[str, DiscoveredSource], candidate: DiscoveredSource) -> None:
        key = url_hash(candidate.url)
        existing = found.get(key)
        if existing is None:
            found[key] = candidate
            return
        best_score = max(existing.score, candidate.score)
        preferred = existing if _VIA_PRIORITY[existing.found_via] <= _VIA_PRIORITY[candidate.found_via] else candidate
        found[key] = preferred.model_copy(update={
            "score": best_score,
            "matched_terms": sorted(set(existing.matched_terms) | set(candidate.matched_terms)),
            "title": preferred.title or existing.title or candidate.title,
        })
