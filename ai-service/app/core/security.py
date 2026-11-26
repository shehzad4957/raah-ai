import hmac

from fastapi import Depends, Header, HTTPException, status

from app.config import Settings, get_settings

SERVICE_KEY_HEADER = "X-Service-Key"


def require_service_key(
    x_service_key: str | None = Header(default=None, alias=SERVICE_KEY_HEADER),
    settings: Settings = Depends(get_settings),
) -> None:
    """Rejects any caller that does not present the shared service key (constant-time comparison)."""
    expected = settings.service_api_key.get_secret_value()
    if not x_service_key or not hmac.compare_digest(x_service_key.encode(), expected.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or missing service key.")
