from secrets import token_hex
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient

from app import factory
from app.core.config import Settings


def config():
    return Settings(_env_file=None, jwt_secret_key=token_hex(32), postgres_app_user="unit_app",
                    postgres_app_password="unit-test-pg", redis_password="unit-test-redis")


def test_health_returns_ok():
    with TestClient(factory.create_app(config())) as client:
        response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("cache_fails", [False, True])
def test_resource_cleanup_including_partial_startup(monkeypatch, cache_fails):
    engine = MagicMock(dispose=AsyncMock())
    redis = MagicMock(aclose=AsyncMock())
    monkeypatch.setattr(factory, "create_database", lambda _: (engine, object()))

    def make_cache(_):
        if cache_fails:
            raise ValueError("invalid cache configuration")
        return redis

    monkeypatch.setattr(factory, "create_cache", make_cache)
    if cache_fails:
        with pytest.raises(ValueError, match="invalid cache"), TestClient(factory.create_app(config())):
            pass
        redis.aclose.assert_not_awaited()
    else:
        with TestClient(factory.create_app(config())):
            pass
        redis.aclose.assert_awaited_once()
    engine.dispose.assert_awaited_once()
