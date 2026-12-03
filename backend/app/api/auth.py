from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.auth import AccessToken, Login, Registration, UserInfo
from app.services.auth import authenticate, find_user, register_user
from app.storage.database import get_session

router = APIRouter(prefix="/auth", tags=["身份认证"])
bearer = HTTPBearer(auto_error=False)
Database = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    request: Request, db: Database,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> UserInfo:
    subject = request.app.state.access_tokens.user_id(credentials.credentials) if credentials else None
    user = await find_user(db, subject) if subject else None
    if user is None:
        raise HTTPException(401, "登录凭据无效或已过期", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[UserInfo, Depends(get_current_user)]


@router.post("/register", status_code=201)
async def register(data: Registration, db: Database) -> UserInfo:
    user = await register_user(db, data)
    if user is None:
        raise HTTPException(409, "用户名已被使用")
    return user


@router.post("/login")
async def login(data: Login, db: Database, request: Request, response: Response) -> AccessToken:
    user_id = await authenticate(db, data)
    if user_id is None:
        raise HTTPException(401, "用户名或密码错误", headers={"WWW-Authenticate": "Bearer"})
    response.headers["Cache-Control"] = "no-store"
    return request.app.state.access_tokens.issue(user_id)


@router.get("/me")
async def me(user: CurrentUser) -> UserInfo:
    return user
