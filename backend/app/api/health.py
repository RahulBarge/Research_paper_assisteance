"""Service health endpoints for local development and orchestration."""

from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    """Report that the API process is responding."""
    return {"status": "ok", "service": "researchgpt-api"}
