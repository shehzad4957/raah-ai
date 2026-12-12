"""Local check for Google Application Default Credentials (ADC), kept separate from configuration completeness.

`google.auth.default()` only looks for credentials (GOOGLE_APPLICATION_CREDENTIALS, the gcloud ADC file, or the Cloud Run /
GCE metadata server). It does not call Vertex AI and does not prove the credentials are valid: an expired or revoked login,
a missing IAM role or a disabled API only shows up on the first real request. So the status is "found", never "valid".
"""

import logging
from collections.abc import Callable
from enum import StrEnum

import google.auth
from google.auth import exceptions as auth_exceptions

from app.config import Settings

logger = logging.getLogger(__name__)

CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


class CredentialStatus(StrEnum):
    NOT_CHECKED = "not-checked"  # Vertex AI configuration incomplete, so there was nothing to check for
    FOUND = "found"  # credentials located locally; not yet verified by Google
    MISSING = "missing"


CredentialProbe = Callable[[], CredentialStatus]


def find_adc() -> CredentialStatus:
    try:
        google.auth.default(scopes=[CLOUD_PLATFORM_SCOPE])  # type: ignore[no-untyped-call]
    except auth_exceptions.DefaultCredentialsError:
        logger.warning("Google Application Default Credentials not found; AI components are disabled. "
                       "Run: gcloud auth application-default login")
        return CredentialStatus.MISSING
    except Exception as exc:  # unreadable or malformed credentials: reported by type only, never by content
        logger.warning("Google Application Default Credentials could not be loaded (%s); AI components are disabled.",
                       type(exc).__name__)
        return CredentialStatus.MISSING
    return CredentialStatus.FOUND


def credential_status(settings: Settings, probe: CredentialProbe = find_adc) -> CredentialStatus:
    if not settings.llm_config_complete:
        return CredentialStatus.NOT_CHECKED
    # Gemini API (D-047): the key itself is the credential; ADC is not used.
    return CredentialStatus.FOUND if settings.llm_provider == "gemini-api" else probe()
