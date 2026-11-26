import asyncio
from collections.abc import Callable

import httpx
import pytest

from app.sources.registry import get_registry
from app.tools.safe_fetch import FetchPolicy, SafeFetcher, is_public_ip
from app.tools.text import sha256_hex

HEC = "https://www.hec.gov.pk"
DOEC = "https://www.doecgb.gov.pk"
PUBLIC_IP = "111.68.100.163"
HTML = {"content-type": "text/html; charset=utf-8"}


class Recorder:
    def __init__(self) -> None:
        self.sleeps: list[float] = []
        self.requests: list[str] = []
        self.clock = 0.0

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.clock += seconds

    def monotonic(self) -> float:
        return self.clock


def make_fetcher(handler: Callable[[httpx.Request], httpx.Response], *, ips: dict[str, list[str]] | None = None,
                 policy: FetchPolicy | None = None) -> tuple[SafeFetcher, Recorder]:
    recorder = Recorder()

    def wrapped(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(str(request.url))
        return handler(request)

    async def resolver(host: str) -> list[str]:
        return (ips or {}).get(host, [PUBLIC_IP])

    client = httpx.AsyncClient(transport=httpx.MockTransport(wrapped))
    fetcher = SafeFetcher(get_registry(), client, policy or FetchPolicy(), resolver=resolver,
                          sleep=recorder.sleep, monotonic=recorder.monotonic)
    return fetcher, recorder


def site(pages: dict[str, httpx.Response], robots: httpx.Response | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return robots or httpx.Response(404)
        return pages.get(str(request.url), httpx.Response(404))
    return handler


def run(coro):
    return asyncio.run(coro)


def test_successful_fetch_returns_body_hash_and_metadata() -> None:
    body = b"<html><body><p>Scholarships</p></body></html>"
    fetcher, recorder = make_fetcher(site({f"{DOEC}/x": httpx.Response(200, headers=HTML, content=body)}))

    fetched = run(fetcher.fetch(f"{DOEC}/x", expect="html"))

    assert fetched.result.ok and fetched.body == body
    assert fetched.result.content_hash == sha256_hex(body)
    assert fetched.result.content_type == "text/html" and fetched.result.size_bytes == len(body)
    assert recorder.requests == [f"{DOEC}/robots.txt", f"{DOEC}/x"]


def test_non_allowlisted_host_is_refused_without_any_request() -> None:
    fetcher, recorder = make_fetcher(site({}))

    fetched = run(fetcher.fetch("https://evil.example/scholarships"))

    assert not fetched.result.ok and "allowlist" in fetched.result.failure_reason
    assert recorder.requests == []


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.0.0.5", "192.168.1.10", "169.254.169.254", "::1", "::ffff:10.0.0.1", "100.64.0.1"])
def test_allowlisted_host_resolving_to_internal_address_is_refused(ip: str) -> None:
    fetcher, recorder = make_fetcher(site({}), ips={"www.hec.gov.pk": [PUBLIC_IP, ip]})

    fetched = run(fetcher.fetch(f"{HEC}/english/"))

    assert not fetched.result.ok and "non-public" in fetched.result.failure_reason
    assert recorder.requests == []


def test_public_ip_classification() -> None:
    assert is_public_ip(PUBLIC_IP) and is_public_ip("8.8.8.8")
    assert not is_public_ip("224.0.0.1")


def test_redirect_within_allowlist_is_followed_and_revalidated() -> None:
    pages = {
        f"{HEC}/": httpx.Response(302, headers={"location": "/english/Pages/default.aspx"}),
        f"{HEC}/english/Pages/default.aspx": httpx.Response(200, headers=HTML, content=b"<p>ok</p>"),
    }
    fetcher, _ = make_fetcher(site(pages))

    fetched = run(fetcher.fetch(f"{HEC}/"))

    assert fetched.result.ok and fetched.result.final_url == f"{HEC}/english/Pages/default.aspx"


def test_redirect_off_the_allowlist_is_refused() -> None:
    fetcher, recorder = make_fetcher(site({f"{HEC}/go": httpx.Response(302, headers={"location": "https://evil.example/"})}))

    fetched = run(fetcher.fetch(f"{HEC}/go"))

    assert not fetched.result.ok and "allowlist" in fetched.result.failure_reason
    assert not any("evil.example" in r for r in recorder.requests)


def test_redirect_loops_are_bounded() -> None:
    fetcher, _ = make_fetcher(site({f"{HEC}/a": httpx.Response(302, headers={"location": "/a"})}))

    fetched = run(fetcher.fetch(f"{HEC}/a"))

    assert not fetched.result.ok and "redirects" in fetched.result.failure_reason


def test_robots_disallow_is_honoured() -> None:
    robots = httpx.Response(200, headers={"content-type": "text/plain"}, text="User-agent: *\nDisallow: /private/\n")
    pages = {f"{DOEC}/private/x": httpx.Response(200, headers=HTML, content=b"secret"),
             f"{DOEC}/public": httpx.Response(200, headers=HTML, content=b"ok")}
    fetcher, recorder = make_fetcher(site(pages, robots))

    blocked = run(fetcher.fetch(f"{DOEC}/private/x"))
    allowed = run(fetcher.fetch(f"{DOEC}/public"))

    assert not blocked.result.ok and "robots.txt" in blocked.result.failure_reason
    assert allowed.result.ok
    assert recorder.requests.count(f"{DOEC}/robots.txt") == 1  # cached per host
    assert f"{DOEC}/private/x" not in recorder.requests


def test_robots_server_error_means_disallow_everything() -> None:
    fetcher, _ = make_fetcher(site({f"{DOEC}/x": httpx.Response(200, headers=HTML, content=b"ok")}, httpx.Response(503)))

    fetched = run(fetcher.fetch(f"{DOEC}/x"))

    assert not fetched.result.ok and "robots.txt" in fetched.result.failure_reason


def test_transient_errors_are_retried_then_succeed() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, headers=HTML, content=b"ok")

    fetcher, recorder = make_fetcher(handler)

    fetched = run(fetcher.fetch(f"{HEC}/x"))

    assert fetched.result.ok and calls["n"] == 3
    assert 0.5 in recorder.sleeps and 1.0 in recorder.sleeps  # exponential backoff


def test_retries_are_bounded_and_reported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ConnectTimeout("timed out", request=request)

    fetcher, _ = make_fetcher(handler, policy=FetchPolicy(retries=2))

    fetched = run(fetcher.fetch(f"{HEC}/x"))

    assert not fetched.result.ok and "after 3 attempts" in fetched.result.failure_reason


def test_client_errors_are_not_retried() -> None:
    fetcher, recorder = make_fetcher(site({}))

    fetched = run(fetcher.fetch(f"{HEC}/missing"))

    assert not fetched.result.ok and fetched.result.status_code == 404
    assert recorder.requests.count(f"{HEC}/missing") == 1


def test_oversized_responses_are_refused() -> None:
    policy = FetchPolicy(max_html_bytes=100)
    declared = httpx.Response(200, headers={**HTML, "content-length": "5000"}, content=b"x" * 5000)
    fetcher, _ = make_fetcher(site({f"{HEC}/big": declared}), policy=policy)
    assert "too large" in run(fetcher.fetch(f"{HEC}/big")).result.failure_reason

    async def chunks():  # no Content-Length: the cap must be enforced while streaming
        yield b"x" * 80
        yield b"x" * 80

    streamed = httpx.Response(200, headers=HTML, content=chunks())
    fetcher, _ = make_fetcher(site({f"{HEC}/stream": streamed}), policy=policy)
    assert "exceeded" in run(fetcher.fetch(f"{HEC}/stream")).result.failure_reason


def test_content_type_expectations() -> None:
    pages = {f"{HEC}/doc.pdf": httpx.Response(200, headers={"content-type": "application/octet-stream"}, content=b"%PDF-1.7 ..."),
             f"{HEC}/fake.pdf": httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"<html>not a pdf"),
             f"{HEC}/data": httpx.Response(200, headers={"content-type": "application/json"}, content=b"{}")}
    fetcher, _ = make_fetcher(site(pages))

    assert run(fetcher.fetch(f"{HEC}/doc.pdf", expect="pdf")).result.ok
    assert not run(fetcher.fetch(f"{HEC}/fake.pdf", expect="pdf")).result.ok
    assert not run(fetcher.fetch(f"{HEC}/data", expect="html")).result.ok


def test_requests_to_the_same_host_are_rate_limited() -> None:
    pages = {f"{DOEC}/a": httpx.Response(200, headers=HTML, content=b"a"), f"{DOEC}/b": httpx.Response(200, headers=HTML, content=b"b")}
    fetcher, recorder = make_fetcher(site(pages), policy=FetchPolicy(min_interval_seconds=1.0))

    async def both():
        await fetcher.fetch(f"{DOEC}/a")
        await fetcher.fetch(f"{DOEC}/b")

    run(both())

    # robots.txt, /a and /b are three requests to one host: two enforced waits of the full interval.
    assert recorder.sleeps == [1.0, 1.0]
