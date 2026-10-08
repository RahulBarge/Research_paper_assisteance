"""FastAPI application entry point."""

from fastapi import FastAPI

from app.api.health import router as health_router
from app.core.config import get_settings

settings = get_settings()

app = FastAPI(
    title="ResearchGPT API",
    description="API foundation for the ResearchGPT research assistant.",
    version="0.1.0",
)
app.include_router(health_router, prefix="/api")


@app.get("/")
async def root() -> dict[str, str]:
    """Provide a small discoverable response at the service root."""
    return {"name": "ResearchGPT API", "environment": settings.app_env}
