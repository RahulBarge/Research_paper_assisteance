from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from app.core.config import get_settings


def test_initial_migration_upgrades_and_downgrades_sqlite(tmp_path: Path, monkeypatch) -> None:
    database_file = tmp_path / "migration-test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{database_file.as_posix()}")
    get_settings.cache_clear()
    alembic_config = Config(str(Path(__file__).parents[1] / "alembic.ini"))

    try:
        command.upgrade(alembic_config, "head")
        engine = create_engine(f"sqlite:///{database_file.as_posix()}")
        tables = set(inspect(engine).get_table_names())
        assert {
            "users",
            "document_collections",
            "documents",
            "document_chunks",
            "processing_jobs",
            "conversations",
            "messages",
            "citations",
            "evaluation_runs",
            "alembic_version",
        } <= tables
        command.check(alembic_config)

        command.downgrade(alembic_config, "base")
        assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    finally:
        if "engine" in locals():
            engine.dispose()
        get_settings.cache_clear()
