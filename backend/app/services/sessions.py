"""Owner-scoped sessions and short, atomic message appends for server-side callers."""
import json
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import ChatSession, Message
from app.storage.cache import read_cached, write_cached
from app.schemas.sessions import HistoryPage, MessageInput, MessageView, SessionPage, SessionView


def _owned(user_id: UUID, session_id: UUID):
    return and_(ChatSession.id == session_id, ChatSession.user_id == user_id)


async def create_session(db: AsyncSession, user_id: UUID, title: str | None) -> SessionView:
    async with db.begin():
        chat = ChatSession(user_id=user_id, title=title)
        db.add(chat)
        await db.flush()
        result = SessionView.model_validate(chat)
    return result


async def list_sessions(db: AsyncSession, user_id: UUID, page: int, page_size: int) -> SessionPage:
    owner = ChatSession.user_id == user_id
    total = await db.scalar(select(func.count()).select_from(ChatSession).where(owner))
    offset = (page - 1) * page_size
    items = []
    if offset < total:
        stmt = (select(ChatSession).where(owner)
                .order_by(ChatSession.last_active_at.desc(), ChatSession.id.desc())
                .offset(offset).limit(page_size))
        items = [SessionView.model_validate(chat) for chat in await db.scalars(stmt)]
    return SessionPage(total=total, page=page, page_size=page_size, items=items)


async def get_session_info(db: AsyncSession, user_id: UUID, session_id: UUID) -> SessionView | None:
    chat = await db.scalar(select(ChatSession).where(_owned(user_id, session_id)))
    return SessionView.model_validate(chat) if chat is not None else None


async def rename_session(db: AsyncSession, user_id: UUID, session_id: UUID, title: str) -> SessionView | None:
    async with db.begin():
        stmt = (update(ChatSession).where(_owned(user_id, session_id))
                .values(title=title, last_active_at=func.greatest(ChatSession.last_active_at, func.clock_timestamp()))
                .returning(ChatSession))
        chat = await db.scalar(stmt)
        return SessionView.model_validate(chat) if chat is not None else None


async def delete_session(db: AsyncSession, user_id: UUID, session_id: UUID) -> bool:
    async with db.begin():
        stmt = delete(ChatSession).where(_owned(user_id, session_id)).returning(ChatSession.id)
        return await db.scalar(stmt) is not None


async def read_history(db: AsyncSession, user_id: UUID, session_id: UUID,
                       after_position: int = 0, limit: int = 50) -> HistoryPage | None:
    # The outer join distinguishes an empty page in an owned session from an inaccessible session.
    stmt = (select(ChatSession.id, Message).outerjoin(Message, and_(
                Message.session_id == ChatSession.id, Message.position > after_position))
            .where(_owned(user_id, session_id)).order_by(Message.position).limit(limit + 1))
    rows = (await db.execute(stmt)).all()
    if not rows:
        return None
    items = [MessageView.model_validate(row[1]) for row in rows[:limit] if row[1] is not None]
    return HistoryPage(items=items, next_after=items[-1].position if len(rows) > limit else None)


async def _check_tool_links(db: AsyncSession, session_id: UUID, entries: Sequence[MessageInput]) -> None:
    # Resolve only IDs referenced by this append. Call IDs are scoped to one locked session.
    ids = {call["id"] for entry in entries for call in entry.payload.get("tool_calls", [])}
    ids.update(entry.payload["tool_call_id"] for entry in entries if entry.role == "tool")
    if not ids:
        return
    filters = [Message.payload.contains({"tool_calls": [{"id": code}]}) for code in ids]
    filters.extend(Message.payload.contains({"tool_call_id": code}) for code in ids)
    stmt = select(Message.role, Message.payload).where(Message.session_id == session_id, or_(*filters))
    called, resolved = set(), set()
    for role, payload in await db.execute(stmt):
        if role == "assistant":
            called.update(call["id"] for call in payload.get("tool_calls", []) if isinstance(call, dict) and isinstance(call.get("id"), str))
        elif role == "tool":
            resolved.add(payload.get("tool_call_id"))
    for entry in entries:
        for call in entry.payload.get("tool_calls", []):
            if call["id"] in called:
                raise ValueError("duplicate tool call ID in session")
            called.add(call["id"])
        if entry.role == "tool":
            code = entry.payload["tool_call_id"]
            if code not in called or code in resolved:
                raise ValueError("tool result requires an earlier unresolved call in this session")
            resolved.add(code)


class SessionChanged(Exception):
    """Another turn committed after this request took its history snapshot."""


async def recent_context(sessions, user_id: UUID, session_id: UUID, cache=None):
    async with sessions() as db:
        if cache is not None:
            head = (select(func.max(Message.position)).where(Message.session_id == session_id).scalar_subquery())
            row = (await db.execute(select(ChatSession.id, head).where(_owned(user_id, session_id)))).one_or_none()
            if row is None:
                raise LookupError("会话不存在")
            position = row[1] or 0
            cached = await read_cached(cache, f"shopping:context:{user_id}:{session_id}:{position}", json.loads, "context")
            if isinstance(cached, list):
                return position, cached
        stmt = (select(ChatSession.id, Message).outerjoin(Message, Message.session_id == ChatSession.id)
                .where(_owned(user_id, session_id)).order_by(Message.position.desc()).limit(48))
        rows = (await db.execute(stmt)).all()
        if not rows:
            raise LookupError("会话不存在")
        messages = [msg for _, msg in reversed(rows) if msg is not None]
        last = messages[-1].position if messages else 0
        # Preserve displayed card order for ordinal follow-ups. Fresh tools verify business facts.
        context = []
        for msg in messages:
            if msg.role == "user":
                context.append({"role": "user", "content": (msg.content or "")[:1200]})
            elif msg.role == "assistant" and msg.content and not msg.payload.get("tool_calls"):
                ids = [r.get("id", "") for r in msg.payload.get("cards", []) if isinstance(r, dict)]
                suffix = "（展示顺序 " + ", ".join(ids[:8]) + "）" if ids else ""
                context.append({"role": "assistant", "content": msg.content[:1200] + suffix})
        context = context[-10:]
    await write_cached(cache, f"shopping:context:{user_id}:{session_id}:{last}",
                       json.dumps(context, ensure_ascii=False), 300)
    return last, context


async def append_messages(sessions: async_sessionmaker[AsyncSession], user_id: UUID, session_id: UUID,
                          entries: Sequence[MessageInput], *, expected_position: int | None = None) -> list[MessageView]:
    """Persist a prepared batch; return only after commit, releasing the owner row lock."""
    if not entries:
        raise ValueError("message batch must not be empty")
    async with sessions.begin() as db:
        owner = await db.scalar(select(ChatSession.id).where(_owned(user_id, session_id)).with_for_update())
        if owner is None:
            raise LookupError("会话不存在")
        await _check_tool_links(db, session_id, entries)
        last = await db.scalar(select(func.max(Message.position)).where(Message.session_id == session_id))
        if expected_position is not None and expected_position != (last or 0):
            raise SessionChanged
        rows = [Message(session_id=session_id, position=i, role=entry.role, content=entry.content,
                        payload=entry.payload) for i, entry in enumerate(entries, start=(last or 0) + 1)]
        db.add_all(rows)
        await db.flush()
        await db.execute(update(ChatSession).where(_owned(user_id, session_id)).values(
            last_active_at=func.greatest(ChatSession.last_active_at, func.clock_timestamp())))
        result = [MessageView.model_validate(row) for row in rows]
    return result
