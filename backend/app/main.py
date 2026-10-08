"""FastAPI application entry point."""

from contextlib import asynccontextmanager
from collections.abc import AsyncIterator

from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.documents import router as documents_router
from app.api.questions import router as questions_router
from app.api.collections import router as collections_router
from app.core.clients import close_service_clients
from app.core.config import get_settings
from app.core.database import dispose_database
from app.core.rate_limit import RateLimitMiddleware

settings = get_settings()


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
app.include_router(health_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
app.include_router(questions_router, prefix="/api")
app.include_router(collections_router, prefix="/api")
app.add_middleware(RateLimitMiddleware)


@app.get("/")
async def root() -> dict[str, str]:
    """Provide a small discoverable response at the service root."""
    return {"name": "ResearchGPT API", "environment": settings.app_env}
