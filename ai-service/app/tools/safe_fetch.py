"""The only way agents retrieve web content.

Guarantees, per request and per redirect hop:
  * host must be on the official allowlist (exact match), http(s), default port, no credentials;
  * every resolved IP must be globally routable (blocks loopback, private, link-local, metadata, reserved ranges);
  * robots.txt honoured per RFC 9309 (2xx parse; 4xx = no restrictions; 5xx/unreachable = disallow everything);
  * at most `max_redirects` redirects, followed manually so each hop is re-validated;
  * per-host minimum interval between requests;
  * response size capped while streaming; content type checked;
  * transient failures (timeouts, connection errors, 5xx) retried with backoff; 4xx never retried.
Failures are returned as data (FetchResult.ok=False with a reason) so a failed source is recorded, never hidden.

Residual risk (documented in docs/SECURITY.md): DNS is resolved for validation and again by the HTTP client, so a
rebinding attack between the two lookups is theoretically possible. Exposure is limited because only allowlisted
government hosts are ever requested.
"""

import asyncio
import ipaddress
import socket
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.schemas.tools import FetchResult
from app.sources.registry import SourceRegistry
from app.tools.text import sha256_hex

Resolver = Callable[[str], Awaitable[list[str]]]
Sleep = Callable[[float], Awaitable[None]]
Expect = Literal["html", "pdf", "any"]

_HTML_TYPES = ("text/html", "application/xhtml+xml")
_TRANSIENT_STATUS = {500, 502, 503, 504}
_REDIRECT_STATUS = {301, 302, 303, 307, 308}


@dataclass(frozen=True)
class FetchPolicy:
    user_agent: str = "RaahAI-ResearchBot/0.1 (student education project; respects robots.txt)"
    timeout_seconds: float = 20.0
    min_interval_seconds: float = 1.0
    max_redirects: int = 3
    max_html_bytes: int = 3_000_000
    max_pdf_bytes: int = 15_000_000
    retries: int = 2
    backoff_seconds: float = 0.5


@dataclass
class FetchedResponse:
    result: FetchResult
    body: bytes | None = None


class FetchRefused(Exception):
    """A policy violation (not retried)."""


async def system_resolver(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


def is_public_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


@dataclass
class _HostState:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_request: float | None = None
    robots: RobotFileParser | None = None
    robots_disallow_all: bool = False
    robots_loaded: bool = False


class SafeFetcher:
    def __init__(
        self,
        registry: SourceRegistry,
        client: httpx.AsyncClient,
        policy: FetchPolicy = FetchPolicy(),
        resolver: Resolver = system_resolver,
        sleep: Sleep = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._registry = registry
        self._client = client
        self._policy = policy
        self._resolver = resolver
        self._sleep = sleep
        self._monotonic = monotonic
        self._hosts: dict[str, _HostState] = {}

    async def fetch(self, url: str, expect: Expect = "any") -> FetchedResponse:
        fetched_at = datetime.now(UTC)
        try:
            return await self._fetch_with_retries(url, expect, fetched_at)
        except FetchRefused as refused:
            return self._failure(url, fetched_at, str(refused))

    # ---- internals ---------------------------------------------------------------------------------------

    async def _fetch_with_retries(self, url: str, expect: Expect, fetched_at: datetime) -> FetchedResponse:
        attempt = 0
        while True:
            try:
                return await self._fetch_once(url, expect, fetched_at)
            except _Transient as transient:
                attempt += 1
                if attempt > self._policy.retries:
                    return self._failure(url, fetched_at, f"{transient} (after {attempt} attempts)")
                await self._sleep(self._policy.backoff_seconds * (2 ** (attempt - 1)))

    async def _fetch_once(self, url: str, expect: Expect, fetched_at: datetime) -> FetchedResponse:
        current = url
        for _ in range(self._policy.max_redirects + 1):
            host = await self._validate(current)
            if not await self._robots_allows(host, current):
                raise FetchRefused(f"disallowed by robots.txt for {host}")
            response = await self._request(host, current)
            try:
                if response.status_code in _REDIRECT_STATUS:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchRefused(f"redirect without Location from {current}")
                    current = urljoin(current, location)
                    continue
                if response.status_code in _TRANSIENT_STATUS:
                    raise _Transient(f"HTTP {response.status_code} from {current}")
                if response.status_code != 200:
                    return self._failure(url, fetched_at, f"HTTP {response.status_code}", final_url=current,
                                         status_code=response.status_code)
                body = await self._read_capped(response, expect)
                content_type = response.headers.get("content-type", "").split(";")[0].strip().lower() or None
                self._check_type(content_type, body, expect)
                return FetchedResponse(
                    result=FetchResult(
                        requested_url=url, final_url=current, ok=True, status_code=200, content_type=content_type,
                        content_hash=sha256_hex(body), size_bytes=len(body), fetched_at=fetched_at,
                    ),
                    body=body,
                )
            finally:
                await response.aclose()
        raise FetchRefused(f"more than {self._policy.max_redirects} redirects")

    async def _validate(self, url: str) -> str:
        source = self._registry.source_for_url(url)
        if source is None:
            raise FetchRefused(f"not on the official-source allowlist: {urlsplit(url).hostname or url}")
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
        try:
            addresses = await self._resolver(host)
        except OSError as exc:
            raise _Transient(f"DNS lookup failed for {host}: {exc}") from exc
        if not addresses:
            raise _Transient(f"DNS returned no addresses for {host}")
        blocked = [a for a in addresses if not is_public_ip(a)]
        if blocked:
            raise FetchRefused(f"{host} resolves to non-public address {blocked[0]}")
        return host

    async def _request(self, host: str, url: str, *, rate_limit: bool = True) -> httpx.Response:
        state = self._hosts.setdefault(host, _HostState())
        if rate_limit:
            async with state.lock:
                if state.last_request is not None:
                    wait = self._policy.min_interval_seconds - (self._monotonic() - state.last_request)
                    if wait > 0:
                        await self._sleep(wait)
                state.last_request = self._monotonic()
        try:
            request = self._client.build_request("GET", url, headers={"User-Agent": self._policy.user_agent},
                                                 timeout=self._policy.timeout_seconds)
            return await self._client.send(request, stream=True, follow_redirects=False)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise _Transient(f"{type(exc).__name__} contacting {host}") from exc

    async def _robots_allows(self, host: str, url: str) -> bool:
        state = self._hosts.setdefault(host, _HostState())
        if not state.robots_loaded:
            await self._load_robots(host, url, state)
        if state.robots_disallow_all:
            return False
        return state.robots is None or state.robots.can_fetch(self._policy.user_agent, url)

    async def _load_robots(self, host: str, url: str, state: _HostState) -> None:
        scheme = urlsplit(url).scheme
        robots_url = f"{scheme}://{host}/robots.txt"
        try:
            response = await self._request(host, robots_url)
            try:
                if 200 <= response.status_code < 300:
                    text = (await self._read_raw(response, 500_000)).decode("utf-8", errors="replace")
                    parser = RobotFileParser()
                    parser.parse(text.splitlines())
                    state.robots = parser
                elif 400 <= response.status_code < 500:
                    state.robots = None  # RFC 9309 §2.3.1.3: unavailable → no restrictions
                else:
                    state.robots_disallow_all = True  # RFC 9309 §2.3.1.4: unreachable → assume complete disallow
            finally:
                await response.aclose()
        except _Transient:
            state.robots_disallow_all = True
        state.robots_loaded = True

    async def _read_capped(self, response: httpx.Response, expect: Expect) -> bytes:
        limit = self._policy.max_pdf_bytes if expect == "pdf" else self._policy.max_html_bytes
        declared = response.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit:
            raise FetchRefused(f"response too large ({declared} bytes > {limit})")
        return await self._read_raw(response, limit)

    async def _read_raw(self, response: httpx.Response, limit: int) -> bytes:
        chunks: list[bytes] = []
        size = 0
        try:
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > limit:
                    raise FetchRefused(f"response exceeded {limit} bytes")
                chunks.append(chunk)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise _Transient(f"{type(exc).__name__} while reading response") from exc
        return b"".join(chunks)

    @staticmethod
    def _check_type(content_type: str | None, body: bytes, expect: Expect) -> None:
        if expect == "html" and content_type not in _HTML_TYPES:
            raise FetchRefused(f"expected HTML but got {content_type}")
        # Some servers label PDFs application/octet-stream; the magic bytes are authoritative.
        if expect == "pdf" and not body.startswith(b"%PDF-"):
            raise FetchRefused(f"expected a PDF but content is not a PDF ({content_type})")

    @staticmethod
    def _failure(url: str, fetched_at: datetime, reason: str, *, final_url: str | None = None,
                 status_code: int | None = None) -> FetchedResponse:
        return FetchedResponse(result=FetchResult(
            requested_url=url, final_url=final_url, ok=False, status_code=status_code, fetched_at=fetched_at,
            failure_reason=reason[:500],
        ))


class _Transient(Exception):
    """A failure worth retrying (timeouts, connection errors, 5xx)."""
