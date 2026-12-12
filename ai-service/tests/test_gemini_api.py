"""Gemini Developer API provider and the daily request limit (D-047), verified offline: clients are built but never called."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings
from app.llm.credentials import CredentialStatus, credential_status
from app.llm.gemini import (CallGate, DailyRequestLimit, ModelReply, Operation, QuotaExhaustedError, attempt_call,
                            daily_limit, error_label, gemini_model, genai_client, is_quota_error, new_ledger,
                            vertex_client_kwargs)

KEY = "k" * 32


def api_settings(**overrides: object) -> Settings:
    values = {"llm_provider": "gemini-api", "gemini_api_key": "test-gemini-key", "llm_model": "gemini-test-model"}
    return Settings(service_api_key=KEY, **{**values, **overrides})  # type: ignore[arg-type]


# ---- provider configuration ----------------------------------------------------------------------------------------

def test_key_and_model_complete_the_configuration_without_a_cloud_project() -> None:
    settings = api_settings()
    assert settings.llm_config_complete and settings.google_cloud_project is None


def test_key_without_model_fails_at_startup() -> None:
    with pytest.raises(ValidationError, match="LLM_MODEL"):
        api_settings(llm_model=None)


def test_no_key_means_ai_is_off_not_an_error() -> None:
    settings = api_settings(gemini_api_key=None)
    assert not settings.llm_config_complete
    assert credential_status(settings) == CredentialStatus.NOT_CHECKED
    with pytest.raises(ValueError, match="Gemini API is not configured"):
        vertex_client_kwargs(settings)


def test_the_key_is_the_credential_and_adc_is_never_probed() -> None:
    def probe() -> CredentialStatus:
        raise AssertionError("ADC must not be checked for the Gemini API")

    assert credential_status(api_settings(), probe) == CredentialStatus.FOUND


def test_key_is_secret_in_settings_output() -> None:
    assert "test-gemini-key" not in repr(api_settings()) and "test-gemini-key" not in str(api_settings().model_dump())


def test_clients_use_the_gemini_api_even_when_the_environment_asks_for_vertex(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "leftover-project")
    monkeypatch.setenv("GEMINI_API_KEY", "leftover-key")

    api = genai_client(api_settings())._api_client
    assert api.vertexai is False and api.api_key == "test-gemini-key"
    assert api._http_options.timeout == 45000 and api._http_options.retry_options.attempts == 1

    async def build():  # type: ignore[no-untyped-def]
        return gemini_model(api_settings()).api_client._api_client

    adk = asyncio.run(build())
    assert adk.vertexai is False and adk.api_key == "test-gemini-key"


# ---- daily request limit -------------------------------------------------------------------------------------------

class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def test_limit_allows_exactly_n_requests_then_refuses_with_a_quota_error(tmp_path: Path) -> None:
    limit = DailyRequestLimit(3, tmp_path / "usage.json")
    for _ in range(3):
        limit.take()
    with pytest.raises(QuotaExhaustedError) as refused:
        limit.take()
    assert is_quota_error(error_label(refused.value)) and limit.remaining() == 0


def test_count_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "usage.json"
    DailyRequestLimit(2, path).take()
    restarted = DailyRequestLimit(2, path)
    assert restarted.remaining() == 1


def test_day_starts_at_midnight_utc_minus_8(tmp_path: Path) -> None:
    clock = Clock(datetime(2026, 12, 12, 7, 59, tzinfo=UTC))  # 23:59 on 11 Dec at UTC-8
    limit = DailyRequestLimit(1, tmp_path / "usage.json", now=clock)
    limit.take()
    with pytest.raises(QuotaExhaustedError):
        limit.take()
    clock.at += timedelta(minutes=1)  # 00:00 on 12 Dec at UTC-8
    limit.take()
    assert json.loads((tmp_path / "usage.json").read_text())["day"] == "2026-12-12"


def test_zero_means_no_limit_and_writes_nothing(tmp_path: Path) -> None:
    limit = DailyRequestLimit(0, tmp_path / "usage.json")
    for _ in range(50):
        limit.take()
    assert not (tmp_path / "usage.json").exists()


def test_unreadable_counter_file_counts_from_zero(tmp_path: Path) -> None:
    path = tmp_path / "usage.json"
    path.write_text("not json")
    assert DailyRequestLimit(5, path).remaining() == 5


def test_every_attempt_including_retries_counts_and_nothing_is_sent_once_used_up(tmp_path: Path) -> None:
    settings = api_settings(llm_daily_request_limit=2, llm_daily_usage_file=str(tmp_path / "usage.json"))
    sent = [0]

    class Busy(Exception):
        code = 503

    async def call() -> ModelReply:
        sent[0] += 1
        raise Busy()

    async def no_sleep(_: float) -> None:
        return None

    async def go() -> None:
        await attempt_call(settings=settings, ledger=new_ledger(settings), operation=Operation.EXTRACTION, model="m",
                           gate=CallGate(0), input_chars=100, call=call, sleep=no_sleep)

    with pytest.raises(QuotaExhaustedError):
        asyncio.run(go())  # 3 attempts allowed by retries, but the third is refused by the daily limit
    assert sent[0] == 2 and daily_limit(settings).remaining() == 0
