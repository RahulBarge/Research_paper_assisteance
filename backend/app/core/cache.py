"""Redis-backed JSON cache and temporary-state utilities with safe fallback."""

import json
import logging
from hashlib import sha256
from typing import Any

from app.core.clients import get_redis_client

logger = logging.getLogger(__name__)
KEY_PREFIX = "researchgpt:v1:"


def cache_key(namespace: str, value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return f"{KEY_PREFIX}{namespace}:{sha256(encoded).hexdigest()}"


class RedisCacheService:
    def get_json(self, key: str) -> Any | None:
        try:
            value = get_redis_client().get(key)
            logger.info("cache lookup", extra={"cache_result": "hit" if value else "miss"})
            return json.loads(value) if value else None
        except Exception:
            logger.warning("Redis cache read failed")
            return None

    def set_json(self, key: str, value: Any, ttl_seconds: int) -> bool:
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)
            return bool(get_redis_client().set(key, encoded, ex=ttl_seconds))
        except Exception:
            logger.warning("Redis cache write failed")
            return False

    def delete(self, key: str) -> bool:
        try:
            return bool(get_redis_client().delete(key))
        except Exception:
            logger.warning("Redis cache deletion failed")
            return False

    def invalidate_answers(self) -> int:
        try:
            client = get_redis_client()
            keys = list(client.scan_iter(match=f"{KEY_PREFIX}answer:*", count=200))
            return int(client.delete(*keys)) if keys else 0
        except Exception:
            logger.warning("Answer cache invalidation failed")
            return 0

    def set_temporary_state(self, key: str, value: dict[str, object], ttl_seconds: int = 3600) -> bool:
        return self.set_json(f"{KEY_PREFIX}state:{key}", value, ttl_seconds)

    def get_temporary_state(self, key: str) -> dict[str, object] | None:
        value = self.get_json(f"{KEY_PREFIX}state:{key}")
        return value if isinstance(value, dict) else None

    def allow_request(self, identity: str, *, limit: int, window_seconds: int) -> bool:
        try:
            client = get_redis_client()
            key = f"{KEY_PREFIX}rate:{sha256(identity.encode()).hexdigest()}"
            count = client.incr(key)
            if count == 1:
                client.expire(key, window_seconds)
            return count <= limit
        except Exception:
            logger.warning("Redis rate limit unavailable; allowing request")
            from app.core.config import get_settings

            return get_settings().app_env.lower() != "production"
