from fastapi import FastAPI

from app import __version__
from app.api.health import protected_router, public_router
from app.api.runs import DepsFactory
from app.api.runs import router as runs_router
from app.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.llm.credentials import CredentialProbe, credential_status, find_adc
from app.workflow.deps import settings_deps_factory


def create_app(settings: Settings | None = None, deps_factory: DepsFactory | None = None,
               credential_probe: CredentialProbe = find_adc) -> FastAPI:
    # Fails fast (pydantic ValidationError) when SERVICE_API_KEY is missing or the Vertex AI settings are half-filled.
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    # Checked once at startup, locally (no Vertex AI call). Re-login with gcloud requires a service restart.
    credentials = credential_status(settings, credential_probe)

    is_dev = settings.environment.lower() == "development"
    app = FastAPI(
        title="Raah AI Service",
        version=__version__,
        docs_url="/docs" if is_dev else None,
        redoc_url=None,
        openapi_url="/openapi.json" if is_dev else None,
    )
    app.dependency_overrides[get_settings] = lambda: settings
    app.state.llm_credentials = credentials
    app.state.deps_factory = deps_factory or settings_deps_factory(settings, credentials)
    app.add_middleware(RequestContextMiddleware, max_request_bytes=settings.max_request_bytes)
    app.include_router(public_router)
    app.include_router(protected_router)
    app.include_router(runs_router)
    return app
