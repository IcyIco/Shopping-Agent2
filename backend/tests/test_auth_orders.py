import asyncio
from datetime import UTC, datetime, timedelta
from secrets import token_hex, token_urlsafe
from uuid import uuid4

import jwt
import pytest
from argon2 import PasswordHasher, Type, extract_parameters
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.config import Settings, load_test_settings
from app.models import Order, Product, User
from shop_fixtures import PASSWORDS, catalog_database, put


def test_signing_configuration_rejects_weak_key_and_invalid_lifetime():
    for values in ({"jwt_secret_key": "short"},
                   {"jwt_secret_key": "replace-with-a-random-private-signing-key"},
                   {"jwt_access_minutes": 0}):
        with pytest.raises(ValidationError):
            Settings(_env_file=None, **values)


async def login(client, username, password):
    response = await client.post("/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["token_type"] == "bearer"
    return data


@pytest.mark.integration
def test_registration_login_current_user_and_duplicate():
    async def run():
        async with catalog_database() as (sessions, client):
            username, password = "新用户_" + uuid4().hex, " " + token_urlsafe(24) + " "
            body = {"username": username, "password": password}
            # The registration result is read through a fresh request/Session.
            created = await client.post("/auth/register", json=body)
            assert created.status_code == 201
            public = created.json()
            assert set(public) == {"id", "username", "created_at"} and public["username"] == username
            duplicate = await client.post("/auth/register", json=body)
            assert duplicate.status_code == 409
            async with sessions() as db:
                encoded = await db.scalar(select(User.password_hash).where(User.username == username))
                assert extract_parameters(encoded).type == Type.ID and PasswordHasher().verify(encoded, password)
            data = await login(client, username, password)
            config = load_test_settings()
            claims = jwt.decode(data["access_token"], config.jwt_secret_key.get_secret_value(),
                                algorithms=["HS256"], issuer="shopping-agent")
            assert claims["sub"] == public["id"]
            assert claims["exp"] - claims["iat"] == data["expires_in"] == config.jwt_access_minutes * 60
            headers = {"Authorization": "Bearer " + data["access_token"]}
            me = await client.get("/auth/me", headers=headers)
            assert me.status_code == 200 and me.json() == public
            wrong = await client.post("/auth/login", json={**body, "password": password.strip()})
            absent = await client.post("/auth/login", json={**body, "username": "不存在"})
            assert wrong.status_code == absent.status_code == 401 and wrong.json() == absent.json()
            invalid = await client.post("/auth/register", json={"username": username, "password": "short!"})
            assert invalid.status_code == 422 and "short!" not in invalid.text
            async with sessions() as db, db.begin():
                user = await db.scalar(select(User).where(User.username == username))
                await db.delete(user)
            assert (await client.get("/auth/me", headers=headers)).status_code == 401
    asyncio.run(run())


@pytest.mark.integration
def test_signed_token_errors_and_missing_credentials():
    async def run():
        async with catalog_database() as (_, client):
            code = "t_" + uuid4().hex
            created = await client.post("/auth/register", json={"username": code, "password": token_urlsafe(24)})
            assert created.status_code == 201
            now = datetime.now(UTC)
            key = load_test_settings().jwt_secret_key.get_secret_value()
            claims = {"iss": "shopping-agent", "sub": created.json()["id"], "iat": now, "exp": now + timedelta(minutes=2)}
            invalid = [
                "invalid-token",
                jwt.encode(claims, token_hex(32), algorithm="HS256"),
                jwt.encode({**claims, "iat": now-timedelta(minutes=2), "exp": now-timedelta(seconds=1)}, key, algorithm="HS256"),
                jwt.encode({k: v for k,v in claims.items() if k != "exp"}, key, algorithm="HS256"),
                jwt.encode({**claims, "sub": "invalid-id"}, key, algorithm="HS256"),
                jwt.encode({**claims, "iss": "other"}, key, algorithm="HS256"),
            ]
            for token in invalid:
                response = await client.get("/auth/me", headers={"Authorization": "Bearer " + token})
                assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
            for path in ("/auth/me", "/orders", "/orders/TB1001"):
                assert (await client.get(path)).status_code == 401
    asyncio.run(run())


@pytest.mark.integration
def test_seed_logins_owned_orders_and_price_snapshots():
    async def run():
        async with catalog_database() as (sessions, client):
            await put(sessions, "original")
            headers = {}
            for username in ("demo_a", "demo_b"):
                result = await login(client, username, PASSWORDS[username].get_secret_value())
                headers[username] = {"Authorization": "Bearer " + result["access_token"]}
            # Combine a newer order with ties to verify both parts of the sort.
            async with sessions() as db, db.begin():
                await db.execute(update(Order).values(created_at=datetime(2020,1,1,tzinfo=UTC)))
                await db.execute(update(Order).where(Order.public_code == "TB1005")
                                 .values(created_at=datetime(2020,2,1,tzinfo=UTC)))
                await db.execute(update(Product).where(Product.public_code == "P101")
                                 .values(name="新目录商品名", price=999))
            for username, codes in (("demo_a", ["TB1005","TB1001","TB1003"]), ("demo_b", ["TB1002","TB1004"])):
                seen = []
                for page in range(1, len(codes)+2):
                    response = await client.get("/orders", params={"page_size":1, "page":page}, headers=headers[username])
                    assert response.status_code == 200
                    data = response.json()
                    assert data["total"] == len(codes) and data["page"] == page and data["page_size"] == 1
                    seen.extend(o["id"] for o in data["items"])
                assert seen == codes
            distant = await client.get("/orders", params={"page": 10**20}, headers=headers["demo_a"])
            assert distant.status_code == 200 and distant.json()["items"] == []
            own = await client.get("/orders/TB1001", headers=headers["demo_a"])
            assert own.status_code == 200
            order = own.json()
            assert order["id"] == "TB1001" and order["status"] == "运输中"
            assert order["tracking"] == [{"time":"11-18 10:06","detail":"模拟仓库已发货"},
                                         {"time":"11-19 09:35","detail":"到达华东分拨中心"}]
            assert order["items"] == [{"product_code":"P101", "product_name":"微岚 Air Lite 蓝牙耳机",
                                       "unit_price":"129.00", "quantity":1}]
            other = await client.get("/orders/TB1001", headers=headers["demo_b"])
            reverse = await client.get("/orders/TB1002", headers=headers["demo_a"])
            missing = await client.get("/orders/TB9999", headers=headers["demo_b"])
            assert other.status_code == reverse.status_code == missing.status_code == 404
            assert other.json() == reverse.json() == missing.json()
            empty_tracking = await client.get("/orders/TB1002", headers=headers["demo_b"])
            assert empty_tracking.status_code == 200 and empty_tracking.json()["tracking"] == []
            assert (await client.get("/orders", params={"page":0}, headers=headers["demo_a"])).status_code == 422
    asyncio.run(run())
