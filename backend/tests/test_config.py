import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pydantic import ValidationError


@pytest.fixture(autouse=True)
def clear_app_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in tuple(os.environ):
        if name.upper() in {"APP_NAME", "APP_ENV"}:
            monkeypatch.delenv(name)


@pytest.fixture
def settings_class(monkeypatch: pytest.MonkeyPatch):
    # The first import initializes the shared instance before isolated instances are tested.
    with monkeypatch.context() as startup_env:
        startup_env.setenv("APP_ENV", "testing")
        from app.core.config import Settings

    return Settings


def test_settings_use_defaults_without_dotenv(tmp_path: Path, settings_class) -> None:
    settings = settings_class(_env_file=tmp_path / ".env")

    assert settings.app_name == "Shopping Agent"
    assert settings.app_env == "development"


@pytest.mark.parametrize("app_env", ["development", "testing", "production"])
def test_settings_load_valid_app_env_from_dotenv(
    tmp_path: Path, settings_class, app_env: str
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text(
        f'APP_NAME="本地导购"\nAPP_ENV={app_env}\nUNUSED_VALUE=ignored\n',
        encoding="utf-8",
    )

    settings = settings_class(_env_file=dotenv)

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
    settings_class,
    key: str,
    value: str,
    expected: tuple[str, str],
) -> None:
    dotenv = tmp_path / ".env"
    dotenv.write_text('APP_NAME="File Name"\nAPP_ENV=testing\n', encoding="utf-8")
    monkeypatch.setenv(key, value)

    settings = settings_class(_env_file=dotenv)

    assert (settings.app_name, settings.app_env) == expected


@pytest.mark.parametrize("source", ["dotenv", "environment"])
def test_settings_reject_invalid_app_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, settings_class, source: str
) -> None:
    dotenv = tmp_path / ".env"
    if source == "environment":
        dotenv.write_text("APP_ENV=testing\n", encoding="utf-8")
        monkeypatch.setenv("APP_ENV", "staging")
    else:
        dotenv.write_text("APP_ENV=staging\n", encoding="utf-8")

    with pytest.raises(ValidationError) as exc:
        settings_class(_env_file=dotenv)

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
from app.core.config import settings

expected_title = sys.argv[1]
assert main.settings is settings
assert main.app.title == settings.app_name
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
