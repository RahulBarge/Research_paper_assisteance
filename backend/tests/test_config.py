import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_settings_accept_phase_zero_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.chunk_size == 700
    assert settings.chunk_overlap == 100
    assert settings.gemini_api_key is None


def test_settings_reject_overlap_equal_to_chunk_size() -> None:
    with pytest.raises(ValidationError, match="CHUNK_OVERLAP must be smaller than CHUNK_SIZE"):
        Settings(_env_file=None, chunk_size=100, chunk_overlap=100)


def test_production_requires_database_url_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(ValidationError, match="DATABASE_URL must be explicitly configured"):
        Settings(_env_file=None)


def test_production_accepts_explicit_database_url_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    database_url = "postgresql+psycopg://test_user:test_password@localhost:5432/test_db"
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", database_url)

    settings = Settings(_env_file=None)

    assert settings.database_url == database_url


def test_development_keeps_localhost_database_default() -> None:
    settings = Settings(_env_file=None)

    assert settings.app_env == "development"
    assert "@localhost:5432/" in settings.database_url
