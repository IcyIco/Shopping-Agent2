from pathlib import Path

import pytest
from pydantic import ValidationError
from sqlalchemy import make_url

from app.core.config import Settings, load_test_settings


def test_postgres_url_preserves_special_characters(monkeypatch: pytest.MonkeyPatch) -> None:
    password = "example:/?#[]@!%& +"
    monkeypatch.setenv("POSTGRES_PASSWORD", password)
    url = Settings(_env_file=None).postgres_url(migration=True)
    assert make_url(url.render_as_string(hide_password=False)).password == password
    assert password not in str(url)


@pytest.mark.parametrize("environment", ["development", "testing", "production"])
def test_app_cannot_use_migration_login(monkeypatch, environment):
    for key in ("POSTGRES_APP_USER", "POSTGRES_APP_PASSWORD"):
        monkeypatch.delenv(key, raising=False)
    config = Settings(_env_file=None, app_env=environment, postgres_user="owner",
                      postgres_password="example-owner-pass")
    assert config.postgres_url(migration=True).username == "owner"
    with pytest.raises(ValueError, match="POSTGRES_APP_USER"):
        config.postgres_url()


def test_missing_test_config_never_uses_dev_settings(tmp_path: Path):
    with pytest.raises(ValueError, match="missing .env.test"):
        load_test_settings(tmp_path / "absent")
    path = tmp_path / ".env.test"
    path.write_text("APP_ENV=testing\n", encoding="utf-8")
    with pytest.raises(ValueError, match="incomplete"):
        load_test_settings(path)


@pytest.mark.parametrize("values", [
    {"redis_password": "replace-with-local-redis-password"},
    {"postgres_password": "  "}, {"redis_port": 65536}, {"postgres_port": 0},
    {"postgres_app_user": "without-password"},
    {"postgres_user": "owner", "postgres_app_user": "owner", "postgres_app_password": "test"},
])
def test_invalid_connection_settings(values):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)
