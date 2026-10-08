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
