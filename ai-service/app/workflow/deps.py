"""Builds per-run dependencies from settings. Gemini-backed components exist only when the Vertex AI configuration is complete
AND Application Default Credentials were found at startup (found is not the same as valid; see app/llm/credentials.py)."""

from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

import httpx

from app.agents.search import GeminiGroundedSearch, GroundingRedirectResolver
from app.config import Settings
from app.llm.credentials import CredentialStatus
from app.llm.gemini import new_ledger
from app.llm.structured import GeminiStructuredLlm
from app.sources.registry import get_registry
from app.tools.ocr import GeminiOcr
from app.tools.safe_fetch import SafeFetcher
from app.workflow.runner import WorkflowDeps


def ai_enabled(settings: Settings, credentials: CredentialStatus) -> bool:
    return settings.llm_config_complete and credentials == CredentialStatus.FOUND


def settings_deps_factory(settings: Settings,
                          credentials: CredentialStatus) -> Callable[[], AbstractAsyncContextManager[WorkflowDeps]]:
    enabled = ai_enabled(settings, credentials)

    @asynccontextmanager
    async def factory() -> AsyncIterator[WorkflowDeps]:
        ledger = new_ledger(settings) if enabled else None  # one per run: shared by every AI component, enforces the run cap
        async with httpx.AsyncClient() as client:
            yield WorkflowDeps(
                registry=get_registry(),
                fetcher=SafeFetcher(get_registry(), client),
                search=GeminiGroundedSearch(settings, ledger) if enabled and settings.search_enabled else None,
                resolver=GroundingRedirectResolver(client),
                llm=GeminiStructuredLlm(settings, ledger) if enabled else None,
                ocr=GeminiOcr(settings, ledger) if enabled else None,
                planning_ai_wording=settings.planning_ai_wording,
                ledger=ledger,
            )

    return factory
