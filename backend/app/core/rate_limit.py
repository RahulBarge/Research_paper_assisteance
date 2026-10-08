"""Redis-backed per-client API rate limiting middleware."""

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.core.cache import RedisCacheService
from app.core.config import get_settings


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        settings = get_settings()
        if (
            not settings.rate_limit_enabled
            or request.method == "OPTIONS"
            or request.url.path in {"/api/health", "/api/health/ready"}
        ):
            return await call_next(request)
        identity = request.client.host if request.client else "unknown"
        if not RedisCacheService().allow_request(
            identity,
            limit=settings.rate_limit_requests,
            window_seconds=settings.rate_limit_window_seconds,
        ):
            return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded; retry later"})
        return await call_next(request)
