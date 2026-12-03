import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings, load_test_settings
from app.models import Base

options = context.get_x_argument(as_dictionary=True)
target = options.get("env", "development")
if target == "test":
    settings = load_test_settings()
elif target == "development":
    settings = Settings()
else:
    raise ValueError("expected -x env=test or -x env=development")

url = settings.postgres_url(migration=True)


def migrate(connection):
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


async def online():
    engine = create_async_engine(url, poolclass=pool.NullPool,
                                 connect_args={"timeout": settings.dependency_timeout})
    try:
        async with engine.connect() as connection:
            await connection.run_sync(migrate)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    context.configure(dialect_name="postgresql", target_metadata=Base.metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    asyncio.run(online())
