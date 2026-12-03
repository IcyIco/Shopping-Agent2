import os
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.fixture(autouse=True)
def clear_app_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in tuple(os.environ):
        if name.upper() in {"APP_NAME", "APP_ENV"}:
            monkeypatch.delenv(name)


def test_settings_use_defaults_without_dotenv(tmp_path: Path) -> None:
    settings = Settings(_env_file=tmp_path / ".env")

    assert settings.app_name == "Shopping Agent"
    assert settings.app_env == "development"


@pytest.mark.parametrize("app_env", ["development", "testing", "production"])
def test_settings_load_valid_app_env_from_dotenv(
    tmp_path: Path, app_env: str
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        f'APP_NAME="本地导购"\nAPP_ENV={app_env}\nUNUSED_VALUE=ignored\n',
        encoding="utf-8",
    )

    settings = Settings(_env_file=dotenv)

    assert settings.app_name == "本地导购"
    assert settings.app_env == app_env


@pytest.mark.parametrize(
    ("key", "value", "expected"),
    [
        ("APP_NAME", "Environment Name", ("Environment Name", "testing")),
        ("APP_ENV", "production", ("File Name", "production")),
    ],
)
def test_environment_variable_overrides_matching_dotenv_value(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    value: str,
    expected: tuple[str, str],
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text('APP_NAME="File Name"\nAPP_ENV=testing\n', encoding="utf-8")
    monkeypatch.setenv(key, value)

    settings = Settings(_env_file=dotenv)

    assert (settings.app_name, settings.app_env) == expected


@pytest.mark.parametrize("source", ["dotenv", "environment"])
def test_settings_reject_invalid_app_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str
) -> None:
    dotenv = tmp_path / ".env"
    if source == "environment":
        dotenv.write_text("APP_ENV=testing\n", encoding="utf-8")
        monkeypatch.setenv("APP_ENV", "staging")
    else:
        dotenv.write_text("APP_ENV=staging\n", encoding="utf-8")

    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=dotenv)

    error, = exc.value.errors()
    assert error["loc"] == ("app_env",)
    assert error["type"] == "literal_error"


@pytest.fixture
def isolated_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    project = tmp_path / "project"
    backend = project / "backend"
    app_source = Path(__file__).resolve().parents[1] / "app"
    shutil.copytree(app_source, backend / "app", ignore=shutil.ignore_patterns("__pycache__"))
    monkeypatch.setenv("PYTHONPATH", str(backend))
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_hex(32))
    monkeypatch.setenv("POSTGRES_APP_USER", "unit_app")
    monkeypatch.setenv("POSTGRES_APP_PASSWORD", "unit-test-pg")
    monkeypatch.setenv("REDIS_PASSWORD", "unit-test-redis")
    return project


def test_app_uses_shared_settings_after_restart_from_another_directory(
    tmp_path: Path, isolated_project: Path
) -> None:
    working_dir = tmp_path / "working"
    working_dir.mkdir()
    (working_dir / ".env").write_text('APP_NAME="Wrong directory"\n', encoding="utf-8")

    check_app_title = """
import sys

from fastapi.testclient import TestClient

from app import main

expected_title = sys.argv[1]
assert main.app.title == main.settings.app_name
with TestClient(main.app) as client:
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    assert schema.json()["info"]["title"] == expected_title
    docs = client.get("/docs")
    assert docs.status_code == 200
    assert f"<title>{expected_title} - Swagger UI</title>" in docs.text
"""
    for expected_title in ("Local Name", "Updated Name"):
        (isolated_project / ".env").write_text(f'APP_NAME="{expected_title}"\n', encoding="utf-8")
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-c", check_app_title, expected_title],
            cwd=working_dir,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        assert result.returncode == 0, result.stderr


def test_app_startup_rejects_invalid_app_env(tmp_path: Path, isolated_project: Path) -> None:
    (isolated_project / ".env").write_text("APP_ENV=staging\n", encoding="utf-8")
    check_invalid_startup = """
from pydantic import ValidationError

try:
    import app.main
except ValidationError as exc:
    error, = exc.errors()
    assert error["loc"] == ("app_env",)
    assert error["type"] == "literal_error"
else:
    raise AssertionError("app.main accepted an invalid APP_ENV")
"""
    result = subprocess.run(
        [sys.executable, "-B", "-X", "utf8", "-c", check_invalid_startup],
        cwd=tmp_path,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
