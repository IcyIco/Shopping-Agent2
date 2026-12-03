from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import CurrentUser
from app.schemas.pagination import Pagination
from app.schemas.sessions import HistoryPage, HistoryQuery, SessionCreate, SessionPage, SessionRename, SessionView
from app.services import sessions
from app.storage.database import get_session

router = APIRouter(prefix="/sessions", tags=["我的会话"], responses={401: {"description": "需要有效的 Bearer 令牌"}})
Database = Annotated[AsyncSession, Depends(get_session)]
NOT_FOUND = {404: {"description": "会话不存在或不属于当前用户"}}


@router.post("", status_code=201, summary="创建会话")
async def create(data: SessionCreate, user: CurrentUser, db: Database) -> SessionView:
    return await sessions.create_session(db, user.id, data.title)


@router.get("", summary="按最近活跃时间分页查询本人会话")
async def listing(user: CurrentUser, db: Database, query: Annotated[Pagination, Query()]) -> SessionPage:
    return await sessions.list_sessions(db, user.id, query.page, query.page_size)


@router.get("/{session_id}", responses=NOT_FOUND, summary="查询本人会话详情")
async def detail(session_id: UUID, user: CurrentUser, db: Database) -> SessionView:
    chat = await sessions.get_session_info(db, user.id, session_id)
    if chat is None:
        raise HTTPException(404, "会话不存在")
    return chat


@router.patch("/{session_id}", responses=NOT_FOUND, summary="修改会话标题并更新活跃时间")
async def rename(session_id: UUID, data: SessionRename, user: CurrentUser, db: Database) -> SessionView:
    chat = await sessions.rename_session(db, user.id, session_id, data.title)
    if chat is None:
        raise HTTPException(404, "会话不存在")
    return chat


@router.delete("/{session_id}", status_code=204, responses=NOT_FOUND, summary="删除会话及全部消息")
async def remove(session_id: UUID, user: CurrentUser, db: Database) -> Response:
    if not await sessions.delete_session(db, user.id, session_id):
        raise HTTPException(404, "会话不存在")
    return Response(status_code=204)


@router.get("/{session_id}/messages", responses=NOT_FOUND, summary="按序号升序读取本人会话历史")
async def history(session_id: UUID, user: CurrentUser, db: Database,
                  query: Annotated[HistoryQuery, Query()]) -> HistoryPage:
    """从 after_position 之后读取，next_after 为下一页游标，null 表示本次已读到末尾。"""
    page = await sessions.read_history(db, user.id, session_id, query.after_position, query.limit)
    if page is None:
        raise HTTPException(404, "会话不存在")
    return page
