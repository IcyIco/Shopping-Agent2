from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password
from app.models import User
from app.schemas.auth import Login, Registration, UserInfo


async def register_user(db: AsyncSession, data: Registration) -> UserInfo | None:
    encoded = await hash_password(data.password)
    stmt = (insert(User).values(username=data.username, password_hash=encoded)
            .on_conflict_do_nothing(index_elements=[User.username])
            .returning(User.id, User.username, User.created_at))
    async with db.begin():
        row = (await db.execute(stmt)).one_or_none()
    return UserInfo.model_validate(row) if row is not None else None


async def authenticate(db: AsyncSession, data: Login) -> UUID | None:
    stmt = select(User.id, User.password_hash).where(User.username == data.username)
    async with db.begin():
        row = (await db.execute(stmt)).one_or_none()
    if await verify_password(data.password, row.password_hash if row else None):
        return row.id
    return None


async def find_user(db: AsyncSession, user_id: UUID) -> UserInfo | None:
    row = (await db.execute(select(User.id, User.username, User.created_at)
                            .where(User.id == user_id))).one_or_none()
    return UserInfo.model_validate(row) if row is not None else None
