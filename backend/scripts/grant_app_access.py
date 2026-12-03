"""Provision a login for the seven business tables after upgrading the database."""
import argparse
import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import Settings, load_test_settings
from app.models import Base


async def grant(config: Settings) -> None:
    role = config.postgres_app_user
    if not role or not config.postgres_app_password or role == config.postgres_user:
        raise ValueError("configure a separate application login")
    engine = create_async_engine(config.postgres_url(migration=True), hide_parameters=True)
    try:
        async with engine.begin() as conn:
            role_info = (await conn.execute(text(
                "SELECT rolcanlogin, rolsuper, rolcreaterole, rolcreatedb, rolreplication, rolbypassrls "
                "FROM pg_roles WHERE rolname = :role"
            ), {"role": role})).one_or_none()
            if role_info is None:
                statement = await conn.scalar(text(
                    "SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', "
                    "CAST(:role AS text), CAST(:password AS text))"
                ), {"role": role, "password": config.postgres_app_password.get_secret_value()})
                # Server-side quoting handles special characters. Suppress credential-bearing SQL on failure.
                try:
                    await conn.exec_driver_sql(statement)
                except Exception:
                    raise RuntimeError("could not provision the application login") from None
            elif not role_info[0] or any(role_info[1:]):
                raise ValueError("expected an ordinary application login")

            # An existing owner or member of another role may bypass table-level grants.
            privileged = await conn.scalar(text(
                "SELECT EXISTS (SELECT FROM pg_auth_members WHERE member = r.oid) "
                "OR has_database_privilege(r.oid, current_database(), 'CREATE') "
                "OR has_schema_privilege(r.oid, 'public', 'CREATE') "
                "OR EXISTS (SELECT FROM pg_class WHERE relnamespace = 'public'::regnamespace "
                "AND relowner = r.oid) FROM pg_roles r WHERE rolname = :role"
            ), {"role": role})
            if privileged:
                raise ValueError("application login must not own schema objects or administrative privileges")

            quote = engine.dialect.identifier_preparer.quote_identifier
            identifier = quote(role)
            database = quote(config.postgres_db)
            # TEMP is granted to PUBLIC by default and cannot be denied to a single member.
            await conn.exec_driver_sql(f"REVOKE TEMPORARY ON DATABASE {database} FROM PUBLIC, {identifier}")
            await conn.exec_driver_sql(f"REVOKE ALL ON public.alembic_version FROM {identifier}")
            await conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {identifier}")
            for table in Base.metadata.sorted_tables:
                await conn.exec_driver_sql(f"REVOKE ALL ON public.{table.name} FROM {identifier}")
                await conn.exec_driver_sql(
                    f"GRANT SELECT, INSERT, UPDATE, DELETE ON public.{table.name} TO {identifier}"
                )
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", choices=("test", "development"), required=True)
    args = parser.parse_args()
    asyncio.run(grant(load_test_settings() if args.env == "test" else Settings()))
