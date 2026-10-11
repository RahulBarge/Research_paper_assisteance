import json

import pytest

from app.core import cache as cache_module
from app.core.cache import RedisCacheService, cache_key


class FakeRedis:
    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.counters: dict[str, int] = {}
        self.ttls: dict[str, int] = {}

    def get(self, key):
        return self.data.get(key)

    def setex(self, key, ttl, value):
        self.data[key] = value
        self.ttls[key] = ttl
        return True

    def set(self, key, value, ex):
        self.data[key] = value
        self.ttls[key] = ex
        return True

    def delete(self, *keys):
        removed = 0
        for key in keys:
            removed += int(self.data.pop(key, None) is not None)
        return removed

    def scan_iter(self, match, count):
        prefix = match.removesuffix("*")
        return iter(key for key in self.data if key.startswith(prefix))

    def incr(self, key):
        self.counters[key] = self.counters.get(key, 0) + 1
        return self.counters[key]

    def expire(self, key, ttl):
        self.ttls[key] = ttl
        return True


def test_cache_keys_are_stable_and_json_cache_honors_ttl(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeRedis()
    monkeypatch.setattr(cache_module, "get_redis_client", lambda: fake)
    service = RedisCacheService()
    first = cache_key("answer", {"question": "What?", "collection": "id"})
    second = cache_key("answer", {"collection": "id", "question": "What?"})

    assert first == second
    assert service.set_json(first, {"answer": "42"}, 120)
    assert service.get_json(first) == {"answer": "42"}
    assert fake.ttls[first] == 120


def test_cache_invalidates_answer_namespace_and_stores_temporary_state(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeRedis()
    monkeypatch.setattr(cache_module, "get_redis_client", lambda: fake)
    service = RedisCacheService()
    answer_key = cache_key("answer", {"q": "x"})
    service.set_json(answer_key, {"answer": "cached"}, 50)
    service.set_temporary_state("job-1", {"stage": "embedding"}, 30)

    assert service.get_temporary_state("job-1") == {"stage": "embedding"}
    assert service.invalidate_answers() == 1
    assert service.get_json(answer_key) is None


def test_rate_limit_counts_and_cache_degrades_open_on_redis_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeRedis()
    monkeypatch.setattr(cache_module, "get_redis_client", lambda: fake)
    service = RedisCacheService()
    assert service.allow_request("127.0.0.1", limit=2, window_seconds=10)
    assert service.allow_request("127.0.0.1", limit=2, window_seconds=10)
    assert not service.allow_request("127.0.0.1", limit=2, window_seconds=10)

    def unavailable():
        raise OSError("redis down")

    monkeypatch.setattr(cache_module, "get_redis_client", unavailable)
    assert service.get_json("key") is None
    assert service.allow_request("127.0.0.2", limit=1, window_seconds=10)
    from app.core import config

    monkeypatch.setattr(
        config,
        "get_settings",
        lambda: config.Settings(
            app_env="production",
            database_url="postgresql+psycopg://test_user:test_password@localhost:5432/test_db",
        ),
    )
    assert not service.allow_request("127.0.0.3", limit=1, window_seconds=10)
