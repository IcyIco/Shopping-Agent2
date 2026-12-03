"""Create a local Compose and application configuration for the isolated test stack."""
from pathlib import Path
from secrets import token_hex


if __name__ == "__main__":
    target = Path(__file__).resolve().parents[2] / ".env.test"
    contents = f"""APP_ENV=testing
JWT_SECRET_KEY={token_hex(32)}
JWT_ACCESS_MINUTES=30
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=15432
POSTGRES_DB=shopping_agent_test
POSTGRES_USER=shopping_test_owner
POSTGRES_PASSWORD={token_hex(24)}
POSTGRES_APP_USER=shopping_test_app
POSTGRES_APP_PASSWORD={token_hex(24)}
REDIS_HOST=127.0.0.1
QDRANT_PORT=16333
REDIS_PORT=16379
REDIS_PASSWORD={token_hex(24)}
"""
    try:
        with target.open("x", encoding="utf-8") as stream:
            stream.write(contents)
    except FileExistsError:
        print("Existing .env.test retained.")
