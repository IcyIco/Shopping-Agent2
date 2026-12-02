from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings


def create_database() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    """Build the engine and session factory. The caller must dispose the engine."""
    engine = create_async_engine(settings.postgres_url())
    return engine, async_sessionmaker(engine)
