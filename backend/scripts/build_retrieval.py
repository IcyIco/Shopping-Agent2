"""Build and atomically publish the selected environment's retrieval index."""
import argparse
import asyncio
import json

import httpx
from sqlalchemy import text

from app.core.config import Settings, load_test_settings
from app.retrieval.index import VectorIndex, build_index
from app.retrieval.models import LocalModels
from app.storage.database import create_database


async def run(env):
    config = load_test_settings() if env == "test" else Settings()
    if env != "test" and config.app_env != env:
        raise ValueError("expected a development database")
    engine, sessions = create_database(config)
    try:
        async with engine.connect() as connection, httpx.AsyncClient(
                base_url=f"http://{config.qdrant_host}:{config.qdrant_port}", timeout=30, trust_env=False) as client:
            # Session-level advisory lock: serialize publishers without an open database transaction during inference.
            acquired = await connection.scalar(text("SELECT pg_try_advisory_lock(77241628)"))
            await connection.commit()
            if not acquired:
                raise RuntimeError("本环境已有索引构建任务")
            try:
                index = VectorIndex(client, f"shopping_{config.app_env}")
                result = await build_index(sessions, index, LocalModels(config.retrieval_model_dir))
                print(json.dumps(result, ensure_ascii=False))
            finally:
                await connection.execute(text("SELECT pg_advisory_unlock(77241628)"))
                await connection.commit()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument("--env", choices=["development", "test", "production"], required=True)
    asyncio.run(run(parser.parse_args().env))
