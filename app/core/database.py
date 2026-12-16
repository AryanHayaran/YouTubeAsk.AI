from collections.abc import AsyncGenerator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


class DatabaseManager:
    """Factory for FastAPI async sessions and Celery synchronous sessions."""

    def __init__(self, async_url: str, sync_url: str, echo: bool = False) -> None:
        self._async_engine: AsyncEngine = create_async_engine(
            async_url,
            echo=echo,
            pool_pre_ping=True,
        )
        self._async_session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self._async_engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )

        self._sync_engine: Engine = create_engine(
            sync_url,
            echo=echo,
            pool_pre_ping=True,
        )
        self._sync_session_factory: sessionmaker[Session] = sessionmaker(
            bind=self._sync_engine,
            class_=Session,
            expire_on_commit=False,
        )

    def create_async_session(self) -> AsyncSession:
        """Create a new AsyncSession for FastAPI request handling."""
        return self._async_session_factory()

    def create_sync_session(self) -> Session:
        """Create a new synchronous Session for Celery worker tasks."""
        return self._sync_session_factory()

    async def dispose_async(self) -> None:
        """Dispose the async engine connection pool."""
        await self._async_engine.dispose()

    def dispose_sync(self) -> None:
        """Dispose the sync engine connection pool."""
        self._sync_engine.dispose()


@lru_cache
def get_database_manager() -> DatabaseManager:
    """Return cached DatabaseManager configured from application settings."""
    settings = get_settings()
    return DatabaseManager(
        async_url=settings.async_database_url,
        sync_url=settings.sync_database_url,
        echo=settings.DEBUG,
    )


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an AsyncSession per request."""
    db_manager = get_database_manager()
    async with db_manager.create_async_session() as session:
        yield session
