from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.core.database import DatabaseManager
from app.models import Base, MessageRole, VideoStatus


def test_database_manager_creates_async_and_sync_sessions() -> None:
    """DatabaseManager factory produces AsyncSession and sync Session instances."""
    manager = DatabaseManager(
        async_url="postgresql+asyncpg://u:p@localhost:5432/db",
        sync_url="postgresql+psycopg://u:p@localhost:5432/db",
    )

    async_session = manager.create_async_session()
    sync_session = manager.create_sync_session()

    assert isinstance(async_session, AsyncSession)
    assert isinstance(sync_session, Session)

    sync_session.close()
    manager.dispose_sync()


def test_metadata_registers_all_five_tables() -> None:
    """Base.metadata contains all five finalized tables from SCHEMA.md."""
    expected_tables = {
        "users",
        "conversations",
        "videos",
        "transcript_chunks",
        "messages",
    }
    assert set(Base.metadata.tables.keys()) == expected_tables


def test_cascade_delete_foreign_keys_configured() -> None:
    """Foreign keys use ON DELETE CASCADE as required by SCHEMA.md and API_DESIGN.md."""
    conversations_fks = list(Base.metadata.tables["conversations"].foreign_keys)
    videos_fks = list(Base.metadata.tables["videos"].foreign_keys)
    chunks_fks = list(Base.metadata.tables["transcript_chunks"].foreign_keys)
    messages_fks = list(Base.metadata.tables["messages"].foreign_keys)

    assert all(fk.ondelete == "CASCADE" for fk in conversations_fks)
    assert all(fk.ondelete == "CASCADE" for fk in videos_fks)
    assert all(fk.ondelete == "CASCADE" for fk in chunks_fks)
    assert all(fk.ondelete == "CASCADE" for fk in messages_fks)


def test_status_and_role_enums_match_schema() -> None:
    """Enum values match the allowed status and role constraints."""
    assert [s.value for s in VideoStatus] == ["QUEUED", "PROCESSING", "READY", "FAILED"]
    assert [r.value for r in MessageRole] == ["USER", "ASSISTANT"]
