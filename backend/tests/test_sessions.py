import asyncio
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete, event, func, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import Session

from app.core.config import load_test_settings
from app.factory import create_app
from app.models import ChatSession, Message, User
from app.schemas.sessions import MessageInput
from app.services.sessions import append_messages
from app.storage.database import get_session

pytestmark = pytest.mark.integration


@asynccontextmanager
async def session_api():
    # Committed, unique users let independent connections observe commits and compete for the same lock.
    app = create_app(load_test_settings())
    users = (uuid4(), uuid4())
    async with app.router.lifespan_context(app):
        factory = app.state.sessions
        try:
            async with factory.begin() as db:
                db.add_all(User(id=uid, username=f"session-test-{uid}", password_hash="disabled") for uid in users)
            headers = [{"Authorization": "Bearer " + app.state.access_tokens.issue(uid).access_token} for uid in users]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                yield app, client, users, headers
        finally:
            async with factory.begin() as db:
                await db.execute(delete(User).where(User.id.in_(users)))


def test_session_lifecycle_owner_scope_and_activity_pagination():
    async def run():
        async with session_api() as (app, client, users, headers):
            a, b = headers
            created = await client.post("/sessions", json={}, headers=a)
            assert created.status_code == 201 and created.json()["title"] is None
            first = created.json()["id"]
            second = (await client.post("/sessions", json={"title": " 比价 "}, headers=a)).json()
            assert second["title"] == "比价"
            other = (await client.post("/sessions", json={}, headers=b)).json()["id"]
            for method, suffix, body in [("GET", "", None), ("PATCH", "", {"title": "x"}),
                                        ("DELETE", "", None), ("GET", "/messages", None)]:
                foreign = await client.request(method, f"/sessions/{other}{suffix}", json=body, headers=a)
                absent = await client.request(method, f"/sessions/{uuid4()}{suffix}", json=body, headers=a)
                assert foreign.status_code == absent.status_code == 404 and foreign.json() == absent.json()
                assert (await client.request(method, f"/sessions/{first}{suffix}", json=body)).status_code == 401
            assert (await client.get("/sessions")).status_code == 401
            assert (await client.post("/sessions", json={})).status_code == 401
            assert (await client.patch(f"/sessions/{first}", json={"title": " "}, headers=a)).status_code == 422
            assert (await client.get("/sessions", params={"page_size": 101}, headers=a)).status_code == 422
            assert (await client.post(f"/sessions/{first}/messages", json={"role": "assistant"}, headers=a)).status_code == 405
            factory = app.state.sessions
            with pytest.raises(LookupError):
                await append_messages(factory, users[1], UUID(first), [MessageInput(role="user", content="跨用户")])
            tie = datetime(2000, 1, 1, tzinfo=UTC)
            async with factory.begin() as db:
                await db.execute(update(ChatSession).where(ChatSession.user_id == users[0]).values(last_active_at=tie))
            seen = []
            for page in (1, 2, 3):
                result = await client.get("/sessions", params={"page_size": 1, "page": page}, headers=a)
                assert result.status_code == 200 and result.json()["total"] == 2
                seen.extend(item["id"] for item in result.json()["items"])
            assert seen == sorted([first, second["id"]], reverse=True)
            renamed = await client.patch(f"/sessions/{first}", json={"title": "候选"}, headers=a)
            assert renamed.status_code == 200 and renamed.json()["title"] == "候选"
            assert (await client.get("/sessions", headers=a)).json()["items"][0] == renamed.json()
            assert (await client.get(f"/sessions/{first}", headers=a)).json() == renamed.json()
            sid = UUID(second["id"])
            await append_messages(factory, users[0], sid, [MessageInput(role="user", content="你好")])
            assert (await client.get("/sessions", headers=a)).json()["items"][0]["id"] == str(sid)
            deleted = await client.delete(f"/sessions/{sid}", headers=a)
            assert deleted.status_code == 204 and deleted.content == b""
            assert (await client.get(f"/sessions/{sid}/messages", headers=a)).status_code == 404
            async with factory() as db:
                assert await db.scalar(select(func.count()).select_from(Message).where(Message.session_id == sid)) == 0
            assert (await client.get(f"/sessions/{other}", headers=b)).status_code == 200
    asyncio.run(run())


def test_history_replays_structured_messages_and_scopes_tool_calls():
    async def run():
        async with session_api() as (app, client, users, headers):
            user, auth = users[0], headers[0]
            sid, another = [UUID((await client.post("/sessions", json={}, headers=auth)).json()["id"]) for _ in range(2)]
            url = f"/sessions/{sid}/messages"
            assert (await client.get(url, headers=auth)).json() == {"items": [], "next_after": None}
            calls = [{"id": code, "type": "function", "function": {"name": name, "arguments": '{"分类":"耳机"}'}}
                     for code, name in [("c1", "search_products"), ("c2", "list_coupons")]]
            start = [MessageInput(role="system", content="导购"), MessageInput(role="user", content="查看耳机"),
                     MessageInput(role="assistant", payload={"tool_calls": calls})]
            end = [MessageInput(role="tool", payload={"tool_call_id": "c2", "result": []}),
                   MessageInput(role="tool", content="已找到", payload={"tool_call_id": "c1",
                                "result": {"products": ["P102", "P101"]}}),
                   MessageInput(role="assistant", content="请比较", payload={"cards": [{"id": "P102"}, {"id": "P101"}]})]
            factory = app.state.sessions
            await append_messages(factory, user, sid, start)
            with pytest.raises(ValueError):
                await append_messages(factory, user, another, [end[0]])
            with pytest.raises(ValueError):
                await append_messages(factory, user, sid, [start[-1]])
            await append_messages(factory, user, sid, end)
            with pytest.raises(ValueError):
                await append_messages(factory, user, sid, [end[1]])
            assert (await client.get(url, headers=auth, params={"limit": 0})).status_code == 422
            rows, cursor = [], 0
            for expected in (2, 4, None):
                page = (await client.get(url, headers=auth, params={"after_position": cursor, "limit": 2})).json()
                rows.extend(page["items"])
                assert page["next_after"] == expected
                cursor = expected
            assert [row["position"] for row in rows] == list(range(1, 7))
            assert [{key: row[key] for key in ("role", "content", "payload")} for row in rows] == [
                entry.model_dump() for entry in start + end]
            assert (await client.get(url, params={"after_position": 6}, headers=auth)).json() == {"items": [], "next_after": None}
    asyncio.run(run())


def test_concurrent_appends_and_failed_batch_release_the_lock():
    async def run():
        async with session_api() as (app, client, users, headers):
            uid, auth = users[0], headers[0]
            sid = UUID((await client.post("/sessions", json={}, headers=auth)).json()["id"])
            factory = app.state.sessions
            batches = [[MessageInput(role="user", content=f"{writer}/{offset}") for offset in range(2)]
                       for writer in range(8)]
            written = await asyncio.gather(*(append_messages(factory, uid, sid, batch) for batch in batches))
            for batch, result in zip(batches, written, strict=True):
                assert [row.content for row in result] == [entry.content for entry in batch]
                assert result[1].position == result[0].position + 1
            before = (await client.get(f"/sessions/{sid}", headers=auth)).json()
            with pytest.raises(DBAPIError):
                await append_messages(factory, uid, sid, [MessageInput(role="user", content="应回滚"),
                                                           MessageInput(role="assistant", content="invalid\x00text")])
            assert (await client.get(f"/sessions/{sid}", headers=auth)).json() == before
            call = MessageInput(role="assistant", payload={"tool_calls": [{"id": "race", "type": "function",
                                "function": {"name": "search_products", "arguments": "{}"}}]})
            assert (await append_messages(factory, uid, sid, [call]))[0].position == 17
            reply = MessageInput(role="tool", payload={"tool_call_id": "race", "result": []})
            results = await asyncio.gather(*(append_messages(factory, uid, sid, [reply]) for _ in range(2)),
                                           return_exceptions=True)
            assert sum(isinstance(result, ValueError) for result in results) == 1
            history = (await client.get(f"/sessions/{sid}/messages", headers=auth)).json()["items"]
            assert [r["position"] for r in history] == list(range(1, 19))
            assert [r["content"] for r in history[:16]] == [r.content for r in sorted(
                (row for batch in written for row in batch), key=lambda row: row.position)]
            assert history[-1]["payload"] == reply.payload
    asyncio.run(run())


def test_failed_request_rolls_back_before_a_fresh_request_reads():
    class FailedWrite(Session):
        pass

    @event.listens_for(FailedWrite, "after_flush_postexec")
    def fail_after_flush(*_):
        raise RuntimeError("private-failure-marker")

    async def run():
        async with session_api() as (app, client, _, headers):
            factory = async_sessionmaker(app.state.sessions.kw["bind"], sync_session_class=FailedWrite)

            async def failing_database():
                async with factory() as db:
                    yield db

            app.dependency_overrides[get_session] = failing_database
            try:
                failed = await client.post("/sessions", json={"title": "回滚"}, headers=headers[0])
                assert failed.status_code == 500 and failed.json() == {"detail": "服务暂时不可用"}
                assert UUID(failed.headers["x-request-id"])
            finally:
                del app.dependency_overrides[get_session]
            assert (await client.get("/sessions", headers=headers[0])).json()["total"] == 0
            created = await client.post("/sessions", json={"title": "提交"}, headers=headers[0])
            assert created.status_code == 201
            async with app.state.sessions() as db:
                assert (await db.get(ChatSession, UUID(created.json()["id"]))).title == "提交"
    asyncio.run(run())
