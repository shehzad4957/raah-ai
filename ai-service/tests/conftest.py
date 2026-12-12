"""Unit tests never read the developer's ai-service/.env, real environment settings or real Google credentials: every test
passes its settings explicitly. Without this, a filled-in local .env flips 'AI configured' expectations, and real
Application Default Credentials would let an accidental call reach Vertex AI and spend credit."""

import google.auth
import pytest
from google.auth import exceptions as auth_exceptions

from app.config import Settings

Settings.model_config["env_file"] = None

_SETTING_ENV_VARS = (
    "SERVICE_API_KEY", "LLM_MODEL", "LLM_PROVIDER", "LLM_FALLBACK_MODELS", "EMBEDDING_MODEL", "ENVIRONMENT",
    "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION", "LLM_DAILY_REQUEST_LIMIT",
    "LLM_DAILY_USAGE_FILE",
    # Read directly by google-genai / ADK from the process environment; any of them could change the backend or the auth.
    "GOOGLE_GENAI_USE_ENTERPRISE", "GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_API_KEY", "GEMINI_API_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS",
)


def _no_real_credentials(*args: object, **kwargs: object) -> object:
    raise auth_exceptions.DefaultCredentialsError("unit tests never load real Google credentials")


@pytest.fixture(autouse=True)
def _no_real_settings_or_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _SETTING_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(google.auth, "default", _no_real_credentials)
