import asyncio

import pytest
from sqlalchemy import make_url, text

from app.core.config import Settings, settings
from app.storage.database import create_database


def test_postgres_url_preserves_special_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    password = "example:/?#[]@!%& +"
    monkeypatch.setenv("POSTGRES_PASSWORD", password)

    url = Settings(_env_file=None).postgres_url()

    assert make_url(url.render_as_string(hide_password=False)).password == password
    assert password not in str(url)


def test_postgres_connection() -> None:
    if not settings.postgres_password:
        pytest.skip("POSTGRES_PASSWORD is required for the PostgreSQL connection test")

    async def select_one() -> None:
        engine, sessions = create_database()
        try:
            async with sessions() as session:
                assert await session.scalar(text("SELECT 1")) == 1
        finally:
            await engine.dispose()

    asyncio.run(select_one())
