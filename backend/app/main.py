"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI
from fastapi import Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import logging

from app.api.health import router as health_router
from app.api.documents import router as documents_router
from app.api.questions import router as questions_router
from app.api.collections import router as collections_router
from app.api.conversations import router as conversations_router
from app.api.evaluation import router as evaluation_router
from app.core.clients import close_service_clients
from app.core.config import get_settings
from app.core.database import dispose_database
from app.core.rate_limit import RateLimitMiddleware
from app.core.observability import ObservabilityMiddleware, configure_logging

settings = get_settings()
configure_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    yield
    close_service_clients()
    dispose_database()

app = FastAPI(
    title="ResearchGPT API",
    description="API foundation for the ResearchGPT research assistant.",
    version="0.1.0",
    lifespan=lifespan,
)
logger = logging.getLogger("researchgpt.errors")


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
    logger.error("unhandled request error", extra={"error_type": type(exc).__name__})
    return JSONResponse(status_code=500, content={"detail": "The request could not be completed"})


app.include_router(health_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
app.include_router(questions_router, prefix="/api")
app.include_router(collections_router, prefix="/api")
app.include_router(conversations_router, prefix="/api")
app.include_router(evaluation_router, prefix="/api")
app.add_middleware(RateLimitMiddleware)
app.add_middleware(ObservabilityMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)


@app.get("/")
async def root() -> dict[str, str]:
    """Provide a small discoverable response at the service root."""
    return {"name": "ResearchGPT API", "environment": settings.app_env}
