"""Vertex AI wiring (decision D-032), verified offline: clients are constructed but never called. conftest blocks real
credentials, so no test here can reach Google even by mistake."""

import asyncio

import pytest

from app.config import Settings
from app.llm.credentials import CredentialStatus
from app.llm.gemini import error_label, gemini_model, genai_client, http_options, is_auth_error, is_quota_error, \
    sdk_retry_options, vertex_client_kwargs

KEY = "k" * 32
VERTEX = {"google_cloud_project": "test-project", "google_cloud_location": "global", "llm_model": "gemini-test-model"}


def vertex_settings(**overrides: object) -> Settings:
    return Settings(service_api_key=KEY, **{**VERTEX, **overrides})  # type: ignore[arg-type]


def test_the_only_model_api_key_setting_is_gemini_api_key_and_vertex_never_uses_it() -> None:
    # D-047 replaces "no API key setting exists" (D-032): the Gemini API provider needs one key, read only from settings.
    assert [n for n in Settings.model_fields if "api_key" in n and n != "service_api_key"] == ["gemini_api_key"]
    assert "api_key" not in vertex_client_kwargs(vertex_settings(gemini_api_key="unused-key"))


def test_default_timeout_is_45000_ms_and_the_sdk_makes_one_attempt_per_request() -> None:
    # D-039: retries moved from google-genai into attempt_call (3 attempts in total, see test_usage.py) so the ledger sees
    # every attempt. The SDK must not retry on its own, or hidden attempts could be billed without being recorded.
    settings = vertex_settings()
    assert settings.llm_timeout_seconds == 45 and settings.llm_max_retries == 2
    assert http_options(settings).timeout == 45000
    assert http_options(settings).retry_options == sdk_retry_options() and sdk_retry_options().attempts == 1


def test_default_fallback_model_list_is_empty() -> None:
    from app.llm.gemini import model_chain

    assert vertex_settings().llm_fallback_model_list == [] and model_chain(vertex_settings()) == ["gemini-test-model"]


def test_client_kwargs_select_vertex_ai_with_project_and_location_and_no_api_key() -> None:
    kwargs = vertex_client_kwargs(vertex_settings())
    assert kwargs["enterprise"] is True
    assert (kwargs["project"], kwargs["location"]) == ("test-project", "global")
    assert "api_key" not in kwargs and "credentials" not in kwargs  # ADC is resolved by google-auth at request time


def test_client_kwargs_refuse_incomplete_configuration() -> None:
    with pytest.raises(ValueError, match="Vertex AI is not configured"):
        vertex_client_kwargs(Settings(service_api_key=KEY))


def test_genai_client_targets_the_global_vertex_endpoint_even_if_an_api_key_is_in_the_environment(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "leftover-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "leftover-key")

    api = genai_client(vertex_settings())._api_client

    assert api.vertexai is True and api.api_key is None
    assert (api.project, api.location) == ("test-project", "global")
    assert api._http_options.base_url == "https://aiplatform.googleapis.com/"
    assert api._http_options.timeout == 45000 and api._http_options.retry_options.attempts == 1


def test_regional_location_uses_the_regional_endpoint() -> None:
    api = genai_client(vertex_settings(google_cloud_location="us-central1"))._api_client
    assert api._http_options.base_url == "https://us-central1-aiplatform.googleapis.com/"


def test_adk_gemini_model_uses_vertex_ai_with_timeout_and_retries() -> None:
    async def build():  # type: ignore[no-untyped-def]
        return gemini_model(vertex_settings()).api_client._api_client  # ADK caches the client per event loop

    api = asyncio.run(build())
    assert api.vertexai is True and api.api_key is None and api.location == "global"
    assert api._http_options.timeout == 45000 and api._http_options.retry_options.attempts == 1


def test_ocr_and_structured_llm_build_offline_from_vertex_settings() -> None:
    from app.llm.structured import GeminiStructuredLlm
    from app.tools.ocr import GeminiOcr

    assert GeminiOcr(vertex_settings())._client._api_client.vertexai is True
    llm = GeminiStructuredLlm(vertex_settings())
    assert llm.model_name == "gemini-test-model"
    assert llm.usage == {"calls": 0, "promptTokens": 0, "outputTokens": 0, "thinkingTokens": 0, "estimatedCostUsd": 0}
    with pytest.raises(ValueError):
        GeminiOcr(Settings(service_api_key=KEY))


def test_missing_credentials_disable_every_ai_component() -> None:
    from app.workflow.deps import settings_deps_factory

    async def build(status: CredentialStatus):  # type: ignore[no-untyped-def]
        async with settings_deps_factory(vertex_settings(), status)() as deps:
            return deps.llm, deps.ocr, deps.search

    assert asyncio.run(build(CredentialStatus.MISSING)) == (None, None, None)
    llm, ocr, search = asyncio.run(build(CredentialStatus.FOUND))
    assert llm is not None and ocr is not None and search is not None


class _ClientError(Exception):
    def __init__(self, code: int) -> None:
        super().__init__("message that may echo request content")
        self.code = code


class RefreshError(Exception):
    """Same class name as google.auth.exceptions.RefreshError (expired or revoked login)."""


class TransportError(Exception):
    """Same class name as httpx.TransportError: a network failure, not an authentication failure."""


def test_error_labels_carry_type_and_status_but_never_the_message() -> None:
    assert error_label(_ClientError(403)) == "_ClientError 403"
    assert error_label(RefreshError("token=abc")) == "RefreshError"
    assert "echo" not in error_label(_ClientError(500))


@pytest.mark.parametrize(("exc", "auth", "quota"), [
    (RefreshError(), True, False),
    (_ClientError(401), True, False),
    (_ClientError(403), True, False),
    (_ClientError(429), False, True),
    (_ClientError(404), False, False),
    (_ClientError(503), False, False),
    (TransportError(), False, False),
])
def test_errors_are_classified(exc: Exception, auth: bool, quota: bool) -> None:
    label = f"extraction failed: {error_label(exc)}"
    assert is_auth_error(label) is auth and is_quota_error(label) is quota


def test_credential_failures_are_explained_as_a_service_problem() -> None:
    from app.agents.extraction import ExtractionAgent, ExtractionLimits
    from app.schemas.discovery import DiscoveredSource, DiscoveryResult
    from app.schemas.tools import PageSection, PageText
    from app.workflow.events import StepRecorder

    class _ExpiredLogin:
        model_name = "fake"

        async def generate(self, *, name, instruction, prompt, schema):  # type: ignore[no-untyped-def]
            raise RefreshError("invalid_grant")

    url = "https://www.hec.gov.pk/a"
    page = PageText(url=url, title="Scholarship", sections=[PageSection(heading=None, text="Applicants must be from GB. " * 20)])
    discovery = DiscoveryResult(candidates=[DiscoveredSource(url=url, title="Scholarship", source_id="hec", is_pdf=False,
                                                             found_via="entry_page", score=5)], pages=[page],
                                search_performed=False)
    result = asyncio.run(ExtractionAgent(None, StepRecorder(), _ExpiredLogin(),  # type: ignore[arg-type]
                                         limits=ExtractionLimits()).run(discovery))

    assert any("credentials were missing, expired or not permitted" in n for n in result.notes)
    assert not any("temporarily unavailable" in n or "usage limit" in n for n in result.notes)
    assert all("invalid_grant" not in s.reason for s in result.skipped)
