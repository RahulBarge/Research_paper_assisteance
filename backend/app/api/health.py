"""Service liveness and dependency readiness endpoints."""

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait

from fastapi import APIRouter
from fastapi.responses import JSONResponse
import httpx
from sqlalchemy import text

from app.core.clients import get_redis_client
from app.core.config import get_settings
from app.core.database import get_engine
from app.schemas.health import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])
logger = logging.getLogger(__name__)


@router.get("/health")
async def health() -> HealthResponse:
    """Report that the API process is responding."""
    return HealthResponse(status="ok", service="researchgpt-api")


def _database_ready() -> bool:
    with get_engine().connect() as connection:
        connection.execute(text("SELECT 1"))
    return True


def _redis_ready() -> bool:
    return bool(get_redis_client().ping())


def _qdrant_ready() -> bool:
    settings = get_settings()
    url = f"{settings.qdrant_url.rstrip('/')}/readyz"
    with httpx.Client(timeout=settings.qdrant_timeout_seconds, trust_env=False) as client:
        response = client.get(url)
        response.raise_for_status()
    return True


def _probe(name: str, check: Callable[[], bool]) -> str:
    try:
        return "ok" if check() else "unavailable"
    except Exception:
        logger.warning("Readiness check failed for %s", name)
        return "unavailable"


@router.get(
    "/health/ready",
    response_model=ReadinessResponse,
    responses={503: {"model": ReadinessResponse}},
)
def readiness() -> ReadinessResponse | JSONResponse:
    """Report readiness only when PostgreSQL, Redis, and Qdrant respond."""
    checks = {
        "postgresql": _database_ready,
        "redis": _redis_ready,
        "qdrant": _qdrant_ready,
    }
    # Dependency checks run concurrently so an unavailable service does not
    # make the endpoint wait for each service timeout in sequence.
    executor = ThreadPoolExecutor(max_workers=len(checks))
    futures = {executor.submit(_probe, name, check): name for name, check in checks.items()}
    settings = get_settings()
    timeout = max(
        settings.database_connect_timeout_seconds * 2,
        settings.redis_timeout_seconds,
        settings.qdrant_timeout_seconds,
    ) + 1
    completed, pending = wait(futures, timeout=timeout)
    components = {name: "unavailable" for name in checks}
    for future in completed:
        components[futures[future]] = future.result()
    for future in pending:
        logger.warning("Readiness check timed out for %s", futures[future])
        future.cancel()
    executor.shutdown(wait=False, cancel_futures=True)
    status = "ready" if all(value == "ok" for value in components.values()) else "not_ready"
    response = ReadinessResponse(status=status, components=components)
    if status == "not_ready":
        return JSONResponse(status_code=503, content=response.model_dump())
    return response
