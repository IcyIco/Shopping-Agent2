"""Shared PostgreSQL transaction and ASGI client for public and private endpoint tests."""
from contextlib import asynccontextmanager
from secrets import token_urlsafe

import httpx
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import load_test_settings
from app.factory import create_app
from app.models import Base
from app.storage.database import create_database, get_session
from scripts.seed_catalog import import_seed, load_seed

PASSWORDS = {name: SecretStr(token_urlsafe(24)) for name in ("demo_a", "demo_b")}


@asynccontextmanager
async def catalog_database(app=None):
    # All fixture setup, service commits and HTTP requests share one outer rollback.
    config = load_test_settings()
    engine, _ = create_database(config)
    try:
        async with engine.connect() as connection:
            outer = await connection.begin()
            try:
                for table in reversed(Base.metadata.sorted_tables):
                    await connection.execute(delete(table))
                sessions = async_sessionmaker(connection, expire_on_commit=False,
                                             join_transaction_mode="create_savepoint")
                if app is None:
                    app = create_app(config)

                async def request_session():
                    async with sessions() as db:
                        yield db

                app.dependency_overrides[get_session] = request_session
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                             base_url="http://catalog.test") as client:
                    yield sessions, client
            finally:
                await outer.rollback()
    finally:
        await engine.dispose()


async def put(sessions, dataset):
    async with sessions() as db:
        return await import_seed(db, load_seed(dataset), PASSWORDS)
