import asyncio
from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from pydantic import SecretStr

from app.core.config import Settings
from app.schemas.auth import AccessToken

_passwords = PasswordHasher(type=Type.ID)
_issuer = "shopping-agent"


async def hash_password(password: SecretStr) -> str:
    return await asyncio.to_thread(_passwords.hash, password.get_secret_value())


async def verify_password(password: SecretStr, encoded: str | None) -> bool:
    if encoded is None:
        # Pay the same Argon2 cost for an unknown username.
        await hash_password(password)
        return False
    try:
        return await asyncio.to_thread(_passwords.verify, encoded, password.get_secret_value())
    except (InvalidHashError, VerificationError):
        return False


class AccessTokens:
    def __init__(self, config: Settings):
        if config.jwt_secret_key is None:
            raise ValueError("JWT_SECRET_KEY is required to start the application")
        self._key = config.jwt_secret_key
        self._lifetime = timedelta(minutes=config.jwt_access_minutes)

    def issue(self, user_id: UUID) -> AccessToken:
        now = datetime.now(UTC)
        token = jwt.encode(
            {"sub": str(user_id), "iss": _issuer, "iat": now, "exp": now + self._lifetime},
            self._key.get_secret_value(), algorithm="HS256",
        )
        return AccessToken(access_token=token, expires_in=int(self._lifetime.total_seconds()))

    def user_id(self, token: str) -> UUID | None:
        try:
            claims = jwt.decode(token, self._key.get_secret_value(), algorithms=["HS256"],
                                issuer=_issuer, options={"require": ["sub", "iss", "iat", "exp"]})
            return UUID(claims["sub"])
        except (jwt.InvalidTokenError, TypeError, ValueError, OverflowError):
            return None
