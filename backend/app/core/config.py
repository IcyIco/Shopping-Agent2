from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from dotenv import dotenv_values
from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

PROJECT_ROOT = Path(__file__).resolve().parents[3]
Port = Annotated[int, Field(ge=1, le=65535)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8",
        extra="ignore", hide_input_in_errors=True,
    )

    app_name: str = "Shopping Agent"
    app_env: Literal["development", "testing", "production"] = "development"
    postgres_host: str = "127.0.0.1"
    postgres_port: Port = 5432
    postgres_db: str = "shopping_agent"
    postgres_user: str = "shopping_agent"
    postgres_password: SecretStr | None = None
    postgres_app_user: str | None = None
    postgres_app_password: SecretStr | None = None
    redis_host: str = "127.0.0.1"
    redis_port: Port = 6379
    redis_password: SecretStr | None = None
    seed_demo_a_password: SecretStr | None = None
    seed_demo_b_password: SecretStr | None = None
    jwt_secret_key: SecretStr | None = None
    jwt_access_minutes: int = Field(default=30, ge=1, le=10080)
    deepseek_api_key: SecretStr | None = None
    deepseek_model: str = Field(default="deepseek-flash", min_length=1, max_length=80)
    chat_requests_per_minute: int = Field(default=12, ge=1, le=600)
    input_hit_usd_per_million: Decimal = Field(default=Decimal("0.006"), ge=0, allow_inf_nan=False)
    input_miss_usd_per_million: Decimal = Field(default=Decimal("0.30"), ge=0, allow_inf_nan=False)
    output_usd_per_million: Decimal = Field(default=Decimal("1.20"), ge=0, allow_inf_nan=False)
    qdrant_host: str = "127.0.0.1"
    qdrant_port: Port = 6333
    retrieval_model_dir: Path | None = None
    dependency_timeout: float = Field(default=2.0, gt=0, le=30)

    @field_validator("jwt_secret_key")
    @classmethod
    def check_jwt_key(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            key = value.get_secret_value()
            if key != key.strip() or len(key.encode("utf-8")) < 32 or key.startswith("replace-with-"):
                raise ValueError("set a private JWT signing key of at least 32 bytes")
        return value

    @field_validator("postgres_password", "postgres_app_password", "redis_password")
    @classmethod
    def check_password(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None:
            raw = value.get_secret_value()
            if not raw.strip() or raw.startswith("replace-with-"):
                raise ValueError("set a local password")
        return value

    @model_validator(mode="after")
    def check_app_credentials(self):
        if bool(self.postgres_app_user) != bool(self.postgres_app_password):
            raise ValueError("set both POSTGRES_APP_USER and POSTGRES_APP_PASSWORD")
        if self.postgres_app_user == self.postgres_user:
            raise ValueError("application and migration logins must be different")
        return self

    def postgres_url(self, *, migration: bool = False) -> URL:
        if migration:
            user, password = self.postgres_user, self.postgres_password
            if password is None:
                raise ValueError("POSTGRES_PASSWORD is required for migrations")
        else:
            user, password = self.postgres_app_user, self.postgres_app_password
            if not user or password is None:
                raise ValueError("POSTGRES_APP_USER and POSTGRES_APP_PASSWORD are required for the application")
        return URL.create("postgresql+asyncpg", username=user, password=password.get_secret_value(),
                          host=self.postgres_host, port=self.postgres_port, database=self.postgres_db)


def load_test_settings(path: Path = PROJECT_ROOT / ".env.test") -> Settings:
    if not path.is_file():
        raise ValueError("missing .env.test; run scripts/init_test_env.py")
    values = {k.lower(): v for k, v in dotenv_values(path, interpolate=False).items()}
    required = {"app_env", "postgres_host", "postgres_port", "postgres_db", "postgres_user",
                "postgres_password", "postgres_app_user", "postgres_app_password",
                "redis_host", "redis_port", "redis_password", "jwt_secret_key"}
    if not all(values.get(k) for k in required):
        raise ValueError("incomplete .env.test")
    values.setdefault("qdrant_port", "16333")
    config = Settings(_env_file=None, **values)
    if config.app_env != "testing" or config.postgres_db != "shopping_agent_test":
        raise ValueError("expected the dedicated shopping_agent_test database")
    if config.postgres_host != "127.0.0.1" or config.redis_host != "127.0.0.1":
        raise ValueError("expected local Compose test instances")
    if config.postgres_port == 5432 or config.redis_port == 6379 or config.qdrant_port == 6333:
        raise ValueError("set dedicated test ports")
    return config
