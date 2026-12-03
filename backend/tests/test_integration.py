import asyncio
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Numeric, cast, insert, inspect, literal, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.config import load_test_settings
from app.factory import create_app
from app.models import ChatSession, Coupon, Message, Order, OrderItem, Product, User
from app.storage.cache import create_cache
from app.storage.database import create_database

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def config():
    return load_test_settings()


@pytest.mark.parametrize("failed", [None, "postgres", "redis"])
def test_readiness_with_real_credentials(config, failed):
    values = {}
    if failed:
        field = "postgres_app_password" if failed == "postgres" else "redis_password"
        values[field] = SecretStr("intentionally-invalid")
    with TestClient(create_app(config.model_copy(update=values))) as client:
        response = client.get("/ready")
        assert client.get("/health").json() == {"status": "ok"}
    assert response.status_code == (503 if failed else 200)
    assert response.json() == {
        "status": "unavailable" if failed else "ready",
        "dependencies": {k: "unavailable" if k == failed else "ok" for k in ("postgres", "redis")},
    }


def test_cache_read_expiry_delete(config):
    async def run():
        key = f"shopping:test:probe:{uuid4()}"
        async with create_cache(config) as cache:
            try:
                assert await cache.ping()
                assert await cache.set(key, "sample", ex=20)
                assert await cache.get(key) == "sample"
                assert 0 < await cache.ttl(key) <= 20
                assert await cache.delete(key) == 1
                assert await cache.get(key) is None
                await cache.set(key, "short-lived", px=50)
                async with asyncio.timeout(2):
                    while await cache.exists(key):
                        await asyncio.sleep(0.02)
            finally:
                await cache.delete(key)
    asyncio.run(run())


def test_migrated_schema_and_constraints(config):
    async def run():
        engine, sessions = create_database(config)
        try:
            async with engine.connect() as conn:
                tables = await conn.run_sync(lambda c: set(inspect(c).get_table_names()))
                assert tables == {"alembic_version", "users", "products", "coupons", "orders",
                                  "order_items", "sessions", "messages", "user_preferences", "favorites", "after_sales"}
                assert await conn.scalar(text("SELECT current_user")) == config.postgres_app_user
                assert not await conn.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname=current_user"))
                assert not await conn.scalar(text("SELECT has_table_privilege('alembic_version','UPDATE')"))

            async with sessions() as session:
                user = User(username=f"probe-{uuid4()}", password_hash="test-only")
                product = Product(public_code=f"P{uuid4().int % 100000000:08}", name="示例",
                                  category="耳机", price=Decimal("19.99"), stock=4, sales=0, rating=90)
                coupon = Coupon(public_code=uuid4().hex, name="通用券", min_spend=30, discount=5)
                session.add_all([user, product, coupon])
                await session.flush()
                order = Order(public_code=uuid4().hex, user_id=user.id, status="已发货")
                chat = ChatSession(user_id=user.id)
                session.add_all([order, chat])
                await session.flush()
                line = OrderItem(order_id=order.id, product_id=product.id, product_name=product.name,
                                 product_code=product.public_code, quantity=1, unit_price=product.price)
                session.add_all([line, Message(session_id=chat.id, role="user", position=1, content="你好")])
                await session.flush()
                product.price = Decimal("29.99")
                await session.flush()
                await session.refresh(line)
                assert line.unit_price == Decimal("19.99")
                with pytest.raises(IntegrityError):
                    async with session.begin_nested():
                        session.add(Message(session_id=chat.id, position=1, role="user", content="重复"))
                        await session.flush()
                with pytest.raises(IntegrityError):
                    async with session.begin_nested():
                        session.add(Order(public_code=order.public_code, user_id=user.id, status="重复"))
                        await session.flush()
                with pytest.raises(IntegrityError):
                    async with session.begin_nested():
                        line.quantity = 0
                        await session.flush()
                # Closing this transaction rolls back all temporary rows.
        finally:
            await engine.dispose()
    asyncio.run(run())


@pytest.mark.parametrize(("model", "field"), [
    (Product, "price"), (Coupon, "min_spend"), (Coupon, "discount"), (OrderItem, "unit_price"),
])
def test_money_accepts_only_finite_values(config, model, field):
    async def run():
        engine, sessions = create_database(config)
        try:
            async with sessions() as session:
                if model is Product:
                    values = dict(name="probe", category="test", stock=0, sales=0, rating=0)
                elif model is Coupon:
                    values = dict(name="probe", min_spend=Decimal("1"), discount=Decimal("1"))
                else:
                    user = User(username=uuid4().hex, password_hash="test")
                    session.add(user)
                    await session.flush()
                    order = Order(public_code=uuid4().hex, user_id=user.id, status="test")
                    session.add(order)
                    await session.flush()
                    values = dict(order_id=order.id, product_name="probe", product_code="P100", quantity=1)

                def statement(amount):
                    row = dict(values)
                    if model is not OrderItem:
                        row["public_code"] = uuid4().hex
                    row[field] = amount
                    return insert(model).values(**row).returning(getattr(model, field))

                minimum = Decimal("0.01") if model is Coupon else Decimal("0.00")
                for valid in (minimum, Decimal("19.99"), Decimal("9999999999.99")):
                    assert await session.scalar(statement(valid)) == valid

                invalid = ["NaN", "Infinity", "-Infinity", "-0.01"]
                if model is Coupon:
                    invalid.append("0.00")
                for value in invalid:
                    # Parse the text on PostgreSQL so the driver cannot normalize special values.
                    amount = cast(literal(value), Numeric)
                    with pytest.raises(DBAPIError) as caught:
                        async with session.begin_nested():
                            await session.execute(statement(amount))
                    state = caught.value.orig.sqlstate
                    if value == "NaN":
                        assert state == "23514"
                        expected = f"ck_{model.__tablename__}_{field}_finite"
                        assert caught.value.orig.__cause__.constraint_name == expected
                    elif value in ("Infinity", "-Infinity"):
                        assert state in ("22003", "23514")
                    else:
                        assert state == "23514"
        finally:
            await engine.dispose()
    asyncio.run(run())


def test_business_login_can_crud_but_cannot_administer(config):
    async def run():
        engine, sessions = create_database(config)
        try:
            async with sessions() as session:
                user = User(username=uuid4().hex, password_hash="probe")
                session.add(user)
                await session.flush()
                expected_name = uuid4().hex
                user.username = expected_name
                await session.flush()
                await session.refresh(user)
                assert user.username == expected_name
                user_id = user.id
                await session.delete(user)
                await session.flush()
                assert await session.get(User, user_id) is None

                for sql in (
                    "CREATE SCHEMA probe_permissions",
                    "CREATE TEMP TABLE probe_permissions (id int)",
                    "ALTER TABLE public.products ADD COLUMN probe_permissions integer",
                    "UPDATE public.alembic_version SET version_num = version_num WHERE false",
                ):
                    with pytest.raises(DBAPIError) as caught:
                        async with session.begin_nested():
                            await session.execute(text(sql))
                    assert caught.value.orig.sqlstate == "42501"
        finally:
            await engine.dispose()
    asyncio.run(run())
