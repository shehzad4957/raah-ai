"""Google Search via Gemini grounding (ADK built-in `google_search` tool).

Only URLs from the response's grounding metadata are used — the model's free text is ignored, so the agent cannot
introduce a URL that Google Search did not actually return. Grounding URLs are Google redirect links; they are resolved
here (reading only the Location header from the fixed Google redirect host) and then checked against the allowlist
by the caller.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx
from google.adk.agents import LlmAgent
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools import google_search
from google.genai import types

from app.config import Settings
from app.llm.gemini import NOT_CONFIGURED, ModelReply, Operation, attempt_call, call_gate, gemini_model, generation_config, \
    new_ledger
from app.llm.usage import UsageLedger, add_usage

GROUNDING_REDIRECT_HOST = "vertexaisearch.cloud.google.com"

SEARCH_INSTRUCTION = """You find official Pakistani education opportunity pages.
Use Google Search for the user's query. Prefer official government and university websites.
Answer with one short sentence. Do not invent URLs; only search results are used."""


@dataclass(frozen=True)
class RawHit:
    url: str
    title: str | None


class SearchProvider(Protocol):
    async def search(self, query: str) -> list[RawHit]: ...


def hits_from_events(events: Iterable[Event]) -> list[RawHit]:
    hits: list[RawHit] = []
    for event in events:
        metadata = event.grounding_metadata
        for chunk in (metadata.grounding_chunks or []) if metadata else []:
            if chunk.web and chunk.web.uri:
                hits.append(RawHit(url=chunk.web.uri, title=chunk.web.title))
    return hits


class GroundingRedirectResolver:
    """Resolves Google grounding redirect links without fetching the target or any body."""

    def __init__(self, client: httpx.AsyncClient, timeout_seconds: float = 10.0) -> None:
        self._client = client
        self._timeout = timeout_seconds

    async def resolve(self, url: str) -> str | None:
        parts = urlsplit(url)
        if parts.hostname != GROUNDING_REDIRECT_HOST:
            return url
        if parts.scheme != "https" or not parts.path.startswith("/grounding-api-redirect/"):
            return None
        try:
            request = self._client.build_request("GET", url, timeout=self._timeout)
            response = await self._client.send(request, stream=True, follow_redirects=False)
            await response.aclose()
        except (httpx.TimeoutException, httpx.TransportError):
            return None
        location = response.headers.get("location")
        return location if response.status_code in (301, 302, 303, 307, 308) and location else None


class GeminiGroundedSearch:
    """ADK LlmAgent with the built-in google_search tool, on Vertex AI."""

    def __init__(self, settings: Settings, ledger: UsageLedger | None = None) -> None:
        if not settings.llm_config_complete or settings.llm_model is None:
            raise ValueError(NOT_CONFIGURED)
        self._settings = settings
        self._model = settings.llm_model
        self.agent = LlmAgent(name="discovery_search", model=gemini_model(settings), instruction=SEARCH_INSTRUCTION,
                              tools=[google_search], generate_content_config=generation_config(settings, Operation.SEARCH))
        self._gate = call_gate(settings)
        self._runner = Runner(app_name="raah-discovery", agent=self.agent, session_service=InMemorySessionService(),
                              auto_create_session=True)
        self.ledger = ledger or new_ledger(settings)

    async def search(self, query: str) -> list[RawHit]:
        await self._gate.wait()
        events: list[Event] = []

        async def request() -> ModelReply:
            events.clear()  # a retried attempt starts afresh
            usage = None
            finish = None
            message = types.Content(role="user", parts=[types.Part(text=query)])
            async for event in self._runner.run_async(user_id="discovery", session_id=uuid.uuid4().hex, new_message=message):
                events.append(event)
                usage = add_usage(usage, event.usage_metadata)
                if event.finish_reason is not None and finish != types.FinishReason.MAX_TOKENS:
                    finish = event.finish_reason
            return ModelReply("", usage, finish)

        await attempt_call(settings=self._settings, ledger=self.ledger, operation=Operation.SEARCH, model=self._model,
                           gate=self._gate, input_chars=len(SEARCH_INSTRUCTION) + len(query), call=request)
        return hits_from_events(events)
