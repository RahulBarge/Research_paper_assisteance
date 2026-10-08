"""Cached service clients for readiness checks and future application services."""

from functools import lru_cache

from redis import Redis
from qdrant_client import QdrantClient
from google import genai

from app.core.config import get_settings


@lru_cache
def get_redis_client() -> Redis:
    settings = get_settings()
    return Redis.from_url(
        settings.redis_url,
        socket_connect_timeout=settings.redis_timeout_seconds,
        socket_timeout=settings.redis_timeout_seconds,
        health_check_interval=30,
    )


@lru_cache
def get_qdrant_client() -> QdrantClient:
    settings = get_settings()
    return QdrantClient(url=settings.qdrant_url, timeout=settings.qdrant_timeout_seconds)


@lru_cache
def get_gemini_client() -> genai.Client:
    settings = get_settings()
    if settings.gemini_api_key is None or not settings.gemini_api_key.get_secret_value():
        raise RuntimeError("GEMINI_API_KEY is required for model-backed features")
    return genai.Client(api_key=settings.gemini_api_key.get_secret_value())


def close_service_clients() -> None:
    """Release cached network clients on application shutdown."""
    if get_redis_client.cache_info().currsize:
        get_redis_client().close()
    get_redis_client.cache_clear()
    if get_qdrant_client.cache_info().currsize:
        get_qdrant_client().close()
    get_qdrant_client.cache_clear()
    if get_gemini_client.cache_info().currsize:
        get_gemini_client().close()
    get_gemini_client.cache_clear()
