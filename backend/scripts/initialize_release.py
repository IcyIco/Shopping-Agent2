"""Idempotent, one-shot release initialization before API startup."""
import asyncio
from alembic import command
from alembic.config import Config

from app.core.config import Settings
from scripts.build_retrieval import run as build
from scripts.fetch_retrieval_models import fetch
from scripts.grant_app_access import grant
from scripts.seed_catalog import main as seed


def main():
    config = Settings()
    if config.app_env != "production" or not config.retrieval_model_dir:
        raise ValueError("expected release configuration and model directory")
    command.upgrade(Config("alembic.ini"), "head")
    asyncio.run(grant(config))
    asyncio.run(seed("full", "production"))
    fetch(config.retrieval_model_dir, "https://huggingface.co")
    asyncio.run(build("production"))


if __name__ == "__main__":
    main()
