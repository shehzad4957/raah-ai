from fastapi import APIRouter, Depends, Request

from app import __version__
from app.config import Settings, get_settings
from app.core.security import require_service_key
from app.schemas.common import HealthResponse, ServiceInfo
from app.workflow.deps import ai_enabled

public_router = APIRouter(tags=["health"])
protected_router = APIRouter(prefix="/v1", tags=["service"], dependencies=[Depends(require_service_key)])


@public_router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="Healthy")


@protected_router.get("/info", response_model=ServiceInfo, response_model_by_alias=True)
def info(request: Request, settings: Settings = Depends(get_settings)) -> ServiceInfo:
    # Reports configuration and credential presence separately, never credential contents or other secrets.
    # "found" means credentials were located locally; they are only proven valid by a successful Vertex AI call.
    credentials = request.app.state.llm_credentials
    return ServiceInfo(
        service="raah-ai-service",
        version=__version__,
        llm_provider=settings.llm_provider,
        llm_configured=ai_enabled(settings, credentials),
        llm_config_complete=settings.llm_config_complete,
        llm_credentials=credentials,
    )
