from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings


def create_database(config: Settings) -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(
        config.postgres_url(), pool_pre_ping=True, pool_timeout=config.dependency_timeout,
        connect_args={"timeout": config.dependency_timeout},
    )
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Write services commit their transaction before returning a successful response."""
    async with request.app.state.sessions() as session:
        yield session
