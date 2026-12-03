import asyncio
from contextlib import asynccontextmanager
from decimal import Decimal

import httpx
import pytest
from argon2 import PasswordHasher
from pydantic import SecretStr
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import load_test_settings
from app.factory import create_app
from app.models import Base, Coupon, Order, OrderItem, Product, User
from app.storage.database import create_database, get_session
from scripts.seed_catalog import import_seed, load_seed

pytestmark = pytest.mark.integration
PASSWORDS = {"demo_a": SecretStr("test-only-a"), "demo_b": SecretStr("test-only-b")}


@asynccontextmanager
async def catalog_database():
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


async def get(client, resource, **params):
    response = await client.get(resource, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_phase_one_public_queries_and_order_snapshot():
    async def run():
        async with catalog_database() as (sessions, client):
            counts = await put(sessions, "original")
            assert counts == dict(users=2, products=24, coupons=5, orders=5, order_items=5)
            headset = await get(client, "/products", category="耳机", keyword="蓝牙", max_price=200)
            assert [p["price"] for p in headset["items"]] == ["129.00", "199.00", "200.00"]
            assert (await get(client, "/products", keyword="蓝牙耳机", max_price=200)) == headset
            brand = await get(client, "/products", keyword="北栖蓝牙耳机")
            assert [p["id"] for p in brand["items"]] == ["P102"]
            filtered = await get(client, "/products", category="键盘", tags="机械", min_price=150, max_price=250)
            assert [p["id"] for p in filtered["items"]] == ["P201", "P202"]
            assert (await get(client, "/products", keyword="牙膏", max_price=20))["status"] == "no_match"
            assert (await get(client, "/products", keyword="微岚", max_price=100))["status"] == "budget_mismatch"
            assert (await get(client, "/products", category="未知类目"))["total"] == 0
            detail = await get(client, "/products/P102")
            assert detail["stock"] == 0 and detail["specifications"]["连接"] == "蓝牙"
            media = await client.get(detail["selling_points"][0]["image"])
            assert media.status_code == 200 and media.content.startswith(b"\x89PNG")
            assert (await client.get("/products/P999")).status_code == 404
            assert (await client.get("/products/not-a-code")).status_code == 422
            coupons = await get(client, "/coupons", category="耳机", amount="129")
            assert [(c["id"], c["eligible"], c["shortfall"]) for c in coupons] == [
                ("C002", False, "21.00"), ("C001", False, "71.00")]
            eligible = await get(client, "/coupons", category="耳机", amount="150.00", eligible_only="true")
            assert [(c["id"], c["shortfall"]) for c in eligible] == [("C002", "0.00")]
            assert (await get(client, "/coupons", category="耳机", amount="149.99"))[0]["shortfall"] == "0.01"
            assert all(c["eligible"] is None for c in await get(client, "/coupons"))
            for path, args in [
                ("/products", {"min_price": "300", "max_price": "100"}),
                ("/products", {"min_price": "NaN"}), ("/products", {"page": 0}),
                ("/products", {"spec": "missing-equals"}), ("/products", {"unknown": "x"}),
                ("/coupons", {"eligible_only": "true"}), ("/coupons", {"amount": "1.001"}),
                ("/coupons", {"amount": "Infinity"}),
            ]:
                assert (await client.get(path, params=args)).status_code == 422
            async with sessions() as db:
                owners = (await db.execute(select(Order.public_code, User.username).join(User))).all()
                assert dict(owners) == {"TB1001":"demo_a", "TB1002":"demo_b", "TB1003":"demo_a",
                                        "TB1004":"demo_b", "TB1005":"demo_a"}
                order, line = (await db.execute(select(Order, OrderItem).join(OrderItem)
                                                .where(Order.public_code == "TB1001"))).one()
                assert order.status == "运输中" and order.tracking[-1]["detail"] == "到达华东分拨中心"
                await db.execute(update(Product).where(Product.id == line.product_id).values(price=999))
                await db.refresh(line)
                assert (line.product_code, line.product_name, line.unit_price, line.quantity) == (
                    "P101", "微岚 Air Lite 蓝牙耳机", Decimal("129.00"), 1)
    asyncio.run(run())


def test_full_dataset_incremental_import_and_pagination():
    async def run():
        async with catalog_database() as (sessions, client):
            await put(sessions, "original")
            assert await put(sessions, "full") == dict(users=0, products=96, coupons=0, orders=0, order_items=0)
            async with sessions() as db:
                before = (await db.scalars(select(User).order_by(User.username))).all()
                hashes = [u.password_hash for u in before]
                assert all(PasswordHasher().verify(u.password_hash, PASSWORDS[u.username].get_secret_value())
                           for u in before)
            async with sessions() as db:
                assert not any((await import_seed(db, load_seed("full"), {})).values())
            async with sessions() as db:
                assert list(await db.scalars(select(User.password_hash).order_by(User.username))) == hashes
            assert (await get(client, "/products", page_size=1))["total"] == 120
            exact = await get(client, "/products", keyword="k68")
            assert [x["id"] for x in exact["items"]] == ["P201"]
            by_code = await get(client, "/products", keyword="p201")
            assert by_code["items"] == exact["items"]
            by_name = await get(client, "/products", keyword="微岚 Air Lite 蓝牙耳机")
            assert [x["id"] for x in by_name["items"]] == ["P101"]
            spec = await get(client, "/products", category="耳机", spec=["连接=蓝牙","佩戴结构=耳夹开放"])
            assert [x["name"] for x in spec["items"]] == ["耳畔 Clip C2 耳夹耳机"]
            # Derive the independent expected set from the seed, including rows beyond the first SQL page.
            expected = [p for p in load_seed("full").products if p.category == "键盘" and "机械" in p.tags]
            for sort, key in [
                ("price_asc", lambda p: (p.price, p.id)), ("price_desc", lambda p: (-p.price, p.id)),
                ("sales_desc", lambda p: (-p.sales, p.price, p.id)),
                ("rating_desc", lambda p: (-p.rating, p.price, p.id)),
            ]:
                codes = []
                for page in range(1, (len(expected)+2)//3 + 2):
                    result = await get(client, "/products", category="键盘", keyword="机械", sort=sort,
                                       page=page, page_size=3)
                    assert result["total"] == len(expected) and result["status"] == "ok"
                    codes.extend(p["id"] for p in result["items"])
                assert codes == [p.id for p in sorted(expected, key=key)]
            async with sessions() as db, db.begin():
                # Short and overlapping labels must not split the longer term.
                db.add_all([Product(public_code=code, name=name, category="耳机", tags=tags,
                                    price=20, sales=10, rating=95, stock=1)
                            for code,name,tags in [
                                ("P9901","样例甲",["主动降噪"]), ("P9902","主动 测试",["降噪"])]])
            result = await get(client, "/products", keyword="主动降噪耳机")
            assert [p["id"] for p in result["items"]] == ["P9901"]
    asyncio.run(run())


def test_seed_conflict_rolls_back_whole_import():
    async def run():
        async with catalog_database() as (sessions, _):
            async with sessions() as db, db.begin():
                db.add(Coupon(public_code="C005", name="预先存在的券", category=None, min_spend=1, discount=1))
            with pytest.raises(ValueError, match="seed conflict in coupons"):
                await put(sessions, "full")
            async with sessions() as db:
                for model in (User, Product, Order, OrderItem):
                    assert await db.scalar(select(func.count()).select_from(model)) == 0
                assert (await db.scalars(select(Coupon.name))).all() == ["预先存在的券"]
    asyncio.run(run())
