"""Request correlation, structured JSON logging, and low-risk security headers."""

from contextvars import ContextVar
from datetime import UTC, datetime
import json
import logging
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from app.core.config import get_settings

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        event: dict[str, object] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", request_id_var.get()),
        }
        for key in ("method", "path", "status_code", "latency_ms", "document_id", "query_id", "conversation_id", "stage", "cache_result", "error_type"):
            if hasattr(record, key):
                event[key] = getattr(record, key)
        if record.exc_info:
            event["exception"] = self.formatException(record.exc_info)
        return json.dumps(event, ensure_ascii=False, separators=(",", ":"))


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next) -> Response:
        supplied = request.headers.get("x-request-id", "")
        try:
            request_id = str(UUID(supplied))
        except (ValueError, AttributeError):
            request_id = str(uuid4())
        token = request_id_var.set(request_id)
        started = perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:
            logging.getLogger("researchgpt.http").error(
                "request failed", extra={"method": request.method, "path": request.url.path, "error_type": type(exc).__name__}
            )
            raise
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/api/documents/") and request.url.path.endswith("/file"):
            ancestors = " ".join(get_settings().cors_allowed_origins)
            response.headers["Content-Security-Policy"] = f"frame-ancestors 'self' {ancestors}"
        else:
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        logging.getLogger("researchgpt.http").info(
            "request complete",
            extra={"request_id": request_id, "method": request.method, "path": request.url.path,
                   "status_code": response.status_code, "latency_ms": round((perf_counter() - started) * 1000, 2)},
        )
        return response
