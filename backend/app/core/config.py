from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Shopping Agent"
    app_env: Literal["development", "testing", "production"] = "development"

    postgres_host: str = "127.0.0.1"
    postgres_port: int = 5432
    postgres_db: str = "shopping_agent"
    postgres_user: str = "shopping_agent"
    postgres_password: SecretStr | None = None

    def postgres_url(self) -> URL:
        if not self.postgres_password:
            raise ValueError("POSTGRES_PASSWORD is required to connect to PostgreSQL")
        return URL.create(
            drivername="postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )


settings = Settings()
