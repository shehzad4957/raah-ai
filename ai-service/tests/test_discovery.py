import asyncio
from pathlib import Path

import httpx
import pytest
from google.adk.events import Event
from google.genai import types

from app.agents.discovery import DiscoveryAgent, build_search_queries, profile_terms, score
from app.agents.search import GeminiGroundedSearch, GroundingRedirectResolver, RawHit, hits_from_events
from app.config import Settings
from app.schemas.enums import AgentName, StepStatus
from app.schemas.profile import StudentProfile
from app.sources.registry import SourceRegistry, get_registry

# The captured fixture pages cover the scholarship bodies; university selection is tested with the full registry below.
BODIES = SourceRegistry(sources=[s for s in get_registry().sources if s.kind == "scholarship_body"])
from app.tools.safe_fetch import FetchPolicy, SafeFetcher
from app.workflow.events import StepRecorder

FIXTURES = Path(__file__).parent / "fixtures" / "pages"
HTML = {"content-type": "text/html; charset=utf-8"}
PROFILE = StudentProfile(region="Gilgit-Baltistan", district="Ghanche", desired_degree="BS Computer Science")
REDIRECT = "https://vertexaisearch.cloud.google.com/grounding-api-redirect/abc123"


def fixture_site(request: httpx.Request) -> httpx.Response:
    """Serves the captured official pages; criteria pages share the real general-criteria fixture; downloads is down."""
    url = str(request.url)
    if request.url.path == "/robots.txt":
        return httpx.Response(404)
    if url.endswith("/sitedownloads"):
        return httpx.Response(503)
    if url == "https://www.hec.gov.pk/english/Pages/default.aspx":
        return httpx.Response(200, headers=HTML, content=(FIXTURES / "hec_home.html").read_bytes())
    if url == "https://www.hec.gov.pk/english/HECAnnouncements/Pages/Announcements.aspx":
        return httpx.Response(200, headers=HTML, content=(FIXTURES / "hec_announcements.html").read_bytes())
    if url == "https://www.doecgb.gov.pk/scholarships/apply-online":
        return httpx.Response(200, headers=HTML, content=(FIXTURES / "doecgb_scholarships_apply_online.html").read_bytes())
    if "doecgb.gov.pk/nominations" in url:
        return httpx.Response(200, headers=HTML, content=(FIXTURES / "doecgb_general_criteria.html").read_bytes())
    if url.endswith("/newsandnotices"):
        return httpx.Response(200, headers=HTML, content=b"<html><head><title>News</title></head><body><p>No notices</p></body></html>")
    if request.url.host == "vertexaisearch.cloud.google.com":
        return httpx.Response(302, headers={"location": "https://www.hec.gov.pk/english/scholarshipsgrants/Pages/default.aspx"})
    return httpx.Response(404)


class FakeSearch:
    def __init__(self, hits: list[RawHit] | None = None, fail: bool = False) -> None:
        self.hits = hits or []
        self.fail = fail
        self.queries: list[str] = []

    async def search(self, query: str) -> list[RawHit]:
        self.queries.append(query)
        if self.fail:
            raise RuntimeError("provider down")
        return self.hits


def make_agent(search: FakeSearch | None = None, registry: SourceRegistry = BODIES) -> tuple[DiscoveryAgent, StepRecorder]:
    client = httpx.AsyncClient(transport=httpx.MockTransport(fixture_site))

    async def resolver(host: str) -> list[str]:
        return ["111.68.100.163"]

    async def no_sleep(_: float) -> None:
        return None

    fetcher = SafeFetcher(get_registry(), client, FetchPolicy(retries=1), resolver=resolver, sleep=no_sleep)
    recorder = StepRecorder()
    agent = DiscoveryAgent(fetcher, registry, recorder, search=search, resolver=GroundingRedirectResolver(client))
    return agent, recorder


def test_crawl_without_llm_finds_official_criteria_pages_and_records_failures() -> None:
    agent, recorder = make_agent()

    result = asyncio.run(agent.run(PROFILE))

    urls = [c.url for c in result.candidates]
    assert "https://www.doecgb.gov.pk/nominations/general/criteria" in urls
    assert "https://www.doecgb.gov.pk/nominations/engineering/criteria" in urls
    assert all(get_registry().is_official_url(u) for u in urls)
    assert not any("login" in u or "register" in u for u in urls)
    assert len(urls) == len(set(urls))
    # The unavailable downloads page is reported, not silently skipped.
    assert [f.requested_url for f in result.failures] == ["https://www.doecgb.gov.pk/sitedownloads"]
    assert not result.search_performed and any("not used" in n for n in result.notes)
    skipped = [e for e in recorder.events if e.tool == "search_official_sources"]
    assert skipped[-1].status == StepStatus.SKIPPED


def test_hec_scholarship_announcements_are_discovered_from_the_real_announcements_page() -> None:
    agent, _ = make_agent()

    result = asyncio.run(agent.run(PROFILE))

    hec = [c for c in result.candidates if c.source_id == "hec" and c.found_via == "link"]
    assert any("Scholarship" in c.url for c in hec)


def test_candidates_are_ranked_by_deterministic_relevance() -> None:
    agent, _ = make_agent()

    result = asyncio.run(agent.run(PROFILE))

    scores = [c.score for c in result.candidates]
    assert scores == sorted(scores, reverse=True)
    criteria = next(c for c in result.candidates if c.url.endswith("/general/criteria"))
    assert "criteria" in criteria.matched_terms


def test_every_step_has_a_start_and_one_terminal_event_in_sequence() -> None:
    agent, recorder = make_agent()

    asyncio.run(agent.run(PROFILE))

    assert [e.sequence for e in recorder.events] == list(range(1, len(recorder.events) + 1))
    assert all(e.agent == AgentName.DISCOVERY for e in recorder.events)
    started = sum(e.status == StepStatus.STARTED for e in recorder.events)
    terminal = sum(e.status != StepStatus.STARTED for e in recorder.events)
    assert started == terminal
    failed = [e for e in recorder.events if e.status == StepStatus.FAILED]
    assert len(failed) == 1 and "sitedownloads" in failed[0].input_summary


def test_search_hits_are_resolved_and_only_official_ones_kept() -> None:
    search = FakeSearch([RawHit(REDIRECT, "HEC Scholarships"), RawHit("https://scholarship-blog.example/gb", "Unofficial blog")])
    agent, recorder = make_agent(search)

    result = asyncio.run(agent.run(PROFILE))

    via_search = [c for c in result.candidates if c.found_via == "search"]
    assert [c.url for c in via_search] == ["https://www.hec.gov.pk/english/scholarshipsgrants/Pages/default.aspx"]
    assert result.search_performed and len(search.queries) == 3
    assert not any("blog.example" in c.url for c in result.candidates)


def test_search_provider_failure_is_recorded_and_crawl_results_survive() -> None:
    agent, recorder = make_agent(FakeSearch(fail=True))

    result = asyncio.run(agent.run(PROFILE))

    assert result.candidates and not result.search_performed
    assert any(e.tool == "search_official_sources" and e.status == StepStatus.FAILED for e in recorder.events)


def test_candidate_cap_is_shared_fairly_between_sources() -> None:
    from app.agents.discovery import _fair_top
    from app.schemas.discovery import DiscoveredSource

    big = [DiscoveredSource(url=f"https://www.doecgb.gov.pk/p{i}", source_id="doec-gb", is_pdf=False, found_via="link", score=10)
           for i in range(10)]
    small = [DiscoveredSource(url="https://www.hec.gov.pk/a", source_id="hec", is_pdf=False, found_via="link", score=2)]

    top = _fair_top(big + small, limit=4)

    assert len(top) == 4 and "https://www.hec.gov.pk/a" in [c.url for c in top]
    assert [c.score for c in top] == sorted((c.score for c in top), reverse=True)


def test_queries_use_region_and_degree_only() -> None:
    queries = build_search_queries(PROFILE, BODIES, limit=3)

    assert queries[0] == "BS Computer Science scholarship Gilgit-Baltistan site:hec.gov.pk"
    assert queries[1] == "BS Computer Science scholarship Gilgit-Baltistan site:doecgb.gov.pk"
    assert profile_terms(PROFILE) == {"computer", "science", "gilgit", "baltistan", "ghanche"}


def test_scoring_excludes_account_and_social_links() -> None:
    assert score("Login", "https://www.doecgb.gov.pk/users/login", set(), False)[0] == 0
    assert score("Scholarships", "https://www.doecgb.gov.pk/scholarships/apply-online", set(), False)[0] >= 3


def test_grounding_hits_are_read_from_adk_event_metadata_only() -> None:
    event = Event(
        author="discovery_search",
        content=types.Content(role="model", parts=[types.Part(text="See https://made-up.example")]),
        grounding_metadata=types.GroundingMetadata(grounding_chunks=[
            types.GroundingChunk(web=types.GroundingChunkWeb(uri=REDIRECT, title="hec.gov.pk", domain="hec.gov.pk"))]),
    )

    assert hits_from_events([event, Event(author="x")]) == [RawHit(REDIRECT, "hec.gov.pk")]


def test_redirect_resolver_only_touches_the_google_redirect_host() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(fixture_site))
    resolver = GroundingRedirectResolver(client)

    assert asyncio.run(resolver.resolve(REDIRECT)) == "https://www.hec.gov.pk/english/scholarshipsgrants/Pages/default.aspx"
    assert asyncio.run(resolver.resolve("https://www.hec.gov.pk/x")) == "https://www.hec.gov.pk/x"
    assert asyncio.run(resolver.resolve("http://vertexaisearch.cloud.google.com/grounding-api-redirect/x")) is None


def test_gemini_search_requires_configuration_and_builds_an_adk_agent() -> None:
    with pytest.raises(ValueError):
        GeminiGroundedSearch(Settings(service_api_key="k" * 32))

    search = GeminiGroundedSearch(Settings(service_api_key="k" * 32, google_cloud_project="test-project",
                                           google_cloud_location="global", llm_model="gemini-test-model"))
    assert search.agent.name == "discovery_search"
    assert [getattr(t, "name", None) for t in search.agent.tools] == ["google_search"]


def _crawled(recorder: StepRecorder) -> set[str]:
    return {e.input_summary for e in recorder.events if e.tool == "fetch_official_page" and e.status == StepStatus.STARTED}


def test_without_a_named_university_the_top_universities_for_the_field_are_crawled() -> None:
    # Changed 2026-11-24 (user request): universities are chosen by the student's field when none is named.
    agent, recorder = make_agent(registry=get_registry())

    asyncio.run(agent.run(PROFILE))  # BS Computer Science, Gilgit-Baltistan, no target

    crawled = _crawled(recorder)
    assert any("nu.edu.pk" in u for u in crawled) and any("comsats" in u for u in crawled)
    assert any("kiu.edu.pk" in u for u in crawled)  # home-region university for the field
    assert not any("kemu.edu.pk" in u or "uhs.edu.pk" in u for u in crawled)  # medical sources only for medical students


def test_medical_students_get_medical_universities_and_the_admission_body() -> None:
    agent, recorder = make_agent(registry=get_registry())

    asyncio.run(agent.run(PROFILE.model_copy(update={"desired_degree": "MBBS"})))

    crawled = _crawled(recorder)
    assert any("kemu.edu.pk" in u for u in crawled) and any("uhs.edu.pk" in u for u in crawled)
    assert not any("nu.edu.pk" in u or "comsats" in u for u in crawled)


def test_targeted_university_entry_pages_are_crawled_alongside_scholarship_bodies() -> None:
    agent, recorder = make_agent(registry=get_registry())
    profile = PROFILE.model_copy(update={"target_institution": "COMSATS"})

    asyncio.run(agent.run(profile))

    crawled = _crawled(recorder)
    comsats = next(s for s in get_registry().sources if s.id == "comsats")
    assert set(comsats.entry_pages) <= crawled
    assert "https://www.hec.gov.pk/english/Pages/default.aspx" in crawled
    assert not any("nust.edu.pk" in u for u in crawled)


def test_search_queries_start_with_the_targeted_university() -> None:
    profile = PROFILE.model_copy(update={"target_institution": "COMSATS"})

    queries = build_search_queries(profile, get_registry(), limit=3)

    assert queries[0] == "BS Computer Science scholarship Gilgit-Baltistan site:lahore.comsats.edu.pk"
    assert not any("nust" in q for q in queries)


class _ResourceExhaustedError(Exception):
    pass


class QuotaSearch(FakeSearch):
    async def search(self, query: str) -> list[RawHit]:
        self.queries.append(query)
        raise _ResourceExhaustedError("429")


def test_search_stops_after_a_quota_error_instead_of_retrying_every_query() -> None:
    search = QuotaSearch()
    agent, recorder = make_agent(search)  # type: ignore[arg-type]

    result = asyncio.run(agent.run(PROFILE))

    assert len(search.queries) == 1
    skipped = [e for e in recorder.events if e.tool == "search_official_sources" and e.status == StepStatus.SKIPPED]
    assert len(skipped) == 2
    assert any("usage limit" in n for n in result.notes) and result.candidates


@pytest.mark.parametrize(
    ("text", "url", "excluded"),
    [
        (None, "https://www.uhs.edu.pk/1publicmeritlist2026.php", True),  # real 2026-11-24 case
        ("Updated Final Order of Merit for Admission", "https://www.uhs.edu.pk/finalpublicmeritlist2026.php", True),
        ("First Selection List for Admission", "https://www.uhs.edu.pk/1selectionlistfugadmissionp3.php", True),
        ("3rd Entry Test Result", "https://admissions.uaar.edu.pk/admissions/entrytest.php", True),
        ("Merit Scholarships", "https://qau.edu.pk/merit-scholarships-fellowships/", False),  # merit scholarship is real
        ("Centralized Admissions MBBS/BDS", "https://numspak.edu.pk/news-detail/centralized-admissions-mbbs-bds-session-2026-27", False),
    ],
)
def test_merit_and_selection_lists_are_not_candidates(text: str | None, url: str, excluded: bool) -> None:
    from app.agents.discovery import is_candidate_list

    assert is_candidate_list(text, url) is excluded
    if excluded:
        assert score(text, url, set(), False)[0] == 0


def test_named_university_without_the_students_field_is_skipped_with_a_note() -> None:
    agent, recorder = make_agent(registry=get_registry())
    profile = PROFILE.model_copy(update={"desired_degree": "MBBS",
                                         "target_institution": "King Edward Medical University, Quad azam university"})

    result = asyncio.run(agent.run(profile))

    crawled = _crawled(recorder)
    assert any("kemu.edu.pk" in u for u in crawled) and not any("qau.edu.pk" in u for u in crawled)
    assert any(n.startswith("Not searched: Quaid-i-Azam University") for n in result.notes)
