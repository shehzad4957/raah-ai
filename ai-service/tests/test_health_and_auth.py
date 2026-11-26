import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.config import Settings
from app.main import create_app

TEST_KEY = "test-service-key-0123456789abcdef0123"


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(Settings(service_api_key=TEST_KEY, max_request_bytes=1024)))


def test_health_is_public(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "Healthy"}
    assert response.headers["X-Request-Id"]


def test_protected_route_rejects_missing_key(client: TestClient) -> None:
    assert client.get("/v1/info").status_code == 401


def test_protected_route_rejects_wrong_key(client: TestClient) -> None:
    assert client.get("/v1/info", headers={"X-Service-Key": "wrong"}).status_code == 401


def test_protected_route_accepts_valid_key_and_hides_secrets(client: TestClient) -> None:
    response = client.get("/v1/info", headers={"X-Service-Key": TEST_KEY})
    assert response.status_code == 200
    body = response.json()
    assert body == {"service": "raah-ai-service", "version": "0.1.0", "llmProvider": "vertex-ai", "llmConfigured": False,
                    "llmConfigComplete": False, "llmCredentials": "not-checked"}
    assert TEST_KEY not in response.text


VERTEX = {"google_cloud_project": "test-project", "google_cloud_location": "global", "llm_model": "gemini-test-model"}


def test_vertex_config_complete_requires_project_location_and_model() -> None:
    assert not Settings(service_api_key=TEST_KEY).llm_config_complete
    assert Settings(service_api_key=TEST_KEY, **VERTEX).llm_config_complete


@pytest.mark.parametrize("missing", ["google_cloud_project", "google_cloud_location", "llm_model"])
def test_half_filled_vertex_config_refuses_to_start(missing: str) -> None:
    values = {k: v for k, v in VERTEX.items() if k != missing}
    with pytest.raises(ValidationError, match="incomplete Vertex AI configuration"):
        Settings(service_api_key=TEST_KEY, **values)


def test_api_key_provider_is_not_accepted() -> None:
    with pytest.raises(ValidationError):
        Settings(service_api_key=TEST_KEY, llm_provider="gemini")


def _info(probe) -> dict:  # type: ignore[no-untyped-def]
    app = create_app(Settings(service_api_key=TEST_KEY, **VERTEX), credential_probe=probe)
    return TestClient(app).get("/v1/info", headers={"X-Service-Key": TEST_KEY}).json()


def test_complete_config_without_credentials_is_not_reported_as_configured() -> None:
    from app.llm.credentials import CredentialStatus

    body = _info(lambda: CredentialStatus.MISSING)
    assert body["llmConfigComplete"] is True and body["llmCredentials"] == "missing" and body["llmConfigured"] is False


def test_found_credentials_are_reported_as_found_not_valid() -> None:
    from app.llm.credentials import CredentialStatus

    body = _info(lambda: CredentialStatus.FOUND)
    assert body["llmConfigured"] is True and body["llmCredentials"] == "found"
    assert "valid" not in str(body).lower()


def test_credentials_are_not_probed_when_config_is_incomplete() -> None:
    from app.llm.credentials import CredentialStatus, credential_status

    def probe() -> CredentialStatus:
        raise AssertionError("must not probe")

    assert credential_status(Settings(service_api_key=TEST_KEY), probe) == CredentialStatus.NOT_CHECKED


def test_real_probe_reports_missing_when_no_adc_is_available() -> None:
    # conftest replaces google.auth.default with one that raises DefaultCredentialsError, as on a machine without ADC.
    from app.llm.credentials import CredentialStatus, find_adc

    assert find_adc() == CredentialStatus.MISSING


def test_real_probe_reports_found_when_google_auth_locates_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    import google.auth

    from app.llm.credentials import CredentialStatus, find_adc

    monkeypatch.setattr(google.auth, "default", lambda **_: (object(), "p"))
    assert find_adc() == CredentialStatus.FOUND


def test_unreadable_credentials_are_reported_missing_without_content(monkeypatch: pytest.MonkeyPatch,
                                                                     caplog: pytest.LogCaptureFixture) -> None:
    import google.auth

    from app.llm.credentials import CredentialStatus, find_adc

    def broken(**_: object) -> object:
        raise ValueError("refresh_token=SECRET-VALUE")

    monkeypatch.setattr(google.auth, "default", broken)
    assert find_adc() == CredentialStatus.MISSING
    assert "SECRET-VALUE" not in caplog.text and "ValueError" in caplog.text


def test_oversized_request_is_rejected(client: TestClient) -> None:
    response = client.post("/v1/info", content=b"x" * 2048, headers={"X-Service-Key": TEST_KEY})
    assert response.status_code == 413


def test_service_refuses_to_start_without_strong_key() -> None:
    with pytest.raises(ValidationError):
        Settings(service_api_key="short")
