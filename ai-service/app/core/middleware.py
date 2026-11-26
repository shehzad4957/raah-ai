import logging
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

logger = logging.getLogger("raah.request")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assigns a request id, enforces the declared body size limit, and logs one line per request."""

    def __init__(self, app, max_request_bytes: int) -> None:  # type: ignore[no-untyped-def]
        super().__init__(app)
        self._max_request_bytes = max_request_bytes

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        request_id = request.headers.get("X-Request-Id") or uuid.uuid4().hex
        content_length = request.headers.get("content-length")
        if content_length is not None and (not content_length.isdigit() or int(content_length) > self._max_request_bytes):
            return JSONResponse({"detail": "Request body too large."}, status_code=413, headers={"X-Request-Id": request_id})

        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        logger.info(
            "request completed",
            extra={
                "request_id": request_id,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            },
        )
        return response
