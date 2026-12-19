import logging

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import configure_logging
from app.main import app


def test_health_check() -> None:
    """GET /api/v1/health returns 200 and status ok."""
    client = TestClient(app)
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_settings_database_urls() -> None:
    """Settings builds async and sync PostgreSQL URLs from POSTGRES_* fields."""
    settings = Settings(
        POSTGRES_USER="u",
        POSTGRES_PASSWORD="p",
        POSTGRES_HOST="db",
        POSTGRES_PORT=5432,
        POSTGRES_DB="yt",
    )

    assert settings.async_database_url == "postgresql+asyncpg://u:p@db:5432/yt"
    assert settings.sync_database_url == "postgresql+psycopg://u:p@db:5432/yt"


def test_configure_logging_sets_level_and_silences_sqlalchemy() -> None:
    """configure_logging applies requested level and keeps sqlalchemy.engine at WARNING."""
    configure_logging("DEBUG")
    assert logging.getLogger().level == logging.DEBUG
    assert logging.getLogger("sqlalchemy.engine").level == logging.WARNING

    configure_logging("INFO")
    assert logging.getLogger().level == logging.INFO
