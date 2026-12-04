import asyncio
import json
from contextlib import asynccontextmanager

import pytest
from sqlalchemy import select

from app.agent.protocol import Decision
from app.core.config import load_test_settings
from app.factory import create_app
from app.models import Coupon, User
from shop_fixtures import catalog_database, put
from test_agent_chat import call, events

pytestmark = pytest.mark.integration


@asynccontextmanager
async def shop():
    app = create_app(load_test_settings())
    async with app.router.lifespan_context(app), catalog_database(app) as (sessions, client):
        await put(sessions, "original")
        app.state.chat.sessions = app.state.chat.tools.sessions = sessions
        async with sessions() as db:
            ids = list(await db.scalars(select(User.id).order_by(User.username)))
        headers = [{"Authorization": "Bearer " + app.state.access_tokens.issue(uid).access_token} for uid in ids]
        yield app.state.chat, sessions, client, ids, headers


def test_comparison_and_coupon_combinations():
    async def run():
        async with shop() as (_, sessions, client, _, _):
            r = await client.post("/compare", json={"ids": ["P102", "P101"]})
            a, b = r.json()
            assert [a["product"]["id"], b["product"]["id"]] == ["P102", "P101"]
            assert a["product"]["specifications"] and b["strengths"] and a["considerations"]
            assert (await client.post("/compare", json={"ids": ["P101", "P101"]})).status_code == 422
            assert (await client.post("/compare", json={"ids": ["P101", "P999"]})).status_code == 404

            async def price(**values):
                return await client.post("/coupons/quote", json={"product_id": "P101", "quantity": 2, **values})
            best = (await price()).json()
            assert (best["subtotal"], best["discount"], best["payable"]) == ("258.00", "35.00", "223.00")
            assert [c["id"] for c in best["applied"]] == ["C001", "C002"]
            assert (await price(coupons=[])).json()["payable"] == "258.00"
            assert (await price(coupons=["C002"])).json()["discount"] == "15.00"
            assert (await price(coupons=["C003"])).status_code == 409
            assert (await price(quantity=1, coupons=["C002"])).status_code == 409
            assert (await price(coupons=["C001", "C001"])).status_code == 422
            async with sessions() as db, db.begin():
                db.add(Coupon(public_code="C991", name="边界测试", category=None, min_spend=258, discount=260))
            assert (await price(coupons=["C991", "C001"])).status_code == 409
            capped = (await price()).json()
            assert capped["payable"] == "0.00" and capped["applied"][0]["id"] == "C991"
    asyncio.run(run())


def test_confirmed_memory_across_sessions_feedback_and_account_isolation():
    class MemoryModel:
        def __init__(self):
            self.memory = []

        async def decide(self, messages, tools, trace, *, json_mode=False):
            if json_mode:
                return Decision(content='{"intent":"recommend","tasks":[{"expert":"guide","goal":"查询收藏"}]}')
            if messages[-1]["role"] == "tool":
                return Decision(content="已查询")
            self.memory.append(json.loads(messages[-1]["content"])["confirmed_memory"])
            return call("my_favorites", {})

        async def stream(self, messages, emit, trace):
            assert json.loads(messages[-1]["content"])["confirmed_memory"] == self.memory[-1]
            text = "{{P101.name}}。" if self.memory[-1] else "想先挑一件看看吗？"
            await emit(text)
            return text

    async def run():
        async with shop() as (chat, _, client, _, (a, b)):
            model = MemoryModel()
            chat.model = model
            prefs = {"brands": ["微岚"], "categories": ["耳机"], "budget": "259.50", "note": ""}
            assert (await client.put("/me/preferences", json=prefs, headers=a)).json() == prefs
            assert (await client.put("/me/preferences", json={"brands": ["ID", "id"]}, headers=a)).status_code == 422
            assert (await client.put("/me/preferences", json={"budget": "NaN"}, headers=a)).status_code == 422
            for _ in range(2):
                assert (await client.put("/me/favorites/P101", headers=a)).status_code == 204
            assert len((await client.get("/me/favorites", headers=a)).json()) == 1
            assert (await client.get("/me/favorites", headers=b)).json() == []
            assert (await client.get("/me/preferences", headers=b)).json()["brands"] == []
            assert (await client.get("/me/favorites")).status_code == 401
            for h in [a, a, b]:
                sid = (await client.post("/sessions", headers=h, json={})).json()["id"]
                frames = events(await client.post("/chat/stream", headers=h, json={"session_id": sid, "message": "这次想看键盘"}))
                assert frames[-1][0] == "done"
                if h is a:
                    history = (await client.get(f"/sessions/{sid}/messages", headers=h)).json()["items"]
                    url = f"/sessions/{sid}/messages/{history[-1]['id']}/feedback"
                    assert (await client.put(url, headers=b, json={"rating": "useful"})).status_code == 404
                    assert (await client.put(url, headers=a, json={"rating": "useful"})).status_code == 204
                    assert (await client.get(f"/sessions/{sid}/messages", headers=a)).json()["items"][-1]["payload"]["feedback"] == "useful"
            assert model.memory[0] == model.memory[1] and model.memory[2] == {}
            assert model.memory[0]["preferences"]["categories"] == ["耳机"]
            assert model.memory[0]["favorites"][0]["id"] == "P101"
            assert (await client.delete("/me/preferences", headers=a)).status_code == 204
            assert (await client.delete("/me/favorites/P101", headers=a)).status_code == 204
            assert (await client.get("/me/preferences", headers=a)).json()["budget"] is None
            assert (await client.get("/me/favorites", headers=a)).json() == []
    asyncio.run(run())


def test_after_sale_confirmation_progress_and_order_ownership():
    async def run():
        async with shop() as (chat, _, client, ids, (a, b)):
            url = "/orders/TB1004/after-sale"
            application = {"kind": "换货", "reason": "商品尺寸不合适"}
            change = {"action": "advance", "expected_stage": "已提交"}
            draft = call("prepare_after_sale", {"order_id": "TB1004", **application}).tool_calls[0]
            assert (await chat.tools.execute("support", draft, ids[0])).status == "not_found"
            outcome = await chat.tools.execute("support", draft, ids[1])
            assert outcome.sources["TB1004"]["action"]["kind"] == "换货"
            assert (await client.get(url, headers=b)).json()["case"] is None
            for verb, body in [("GET", None), ("POST", application), ("PATCH", change)]:
                other = await client.request(verb, url, headers=a, json=body)
                absent = await client.request(verb, "/orders/TB9999/after-sale", headers=a, json=body)
                assert other.status_code == absent.status_code == 404 and other.json() == absent.json()
            assert (await client.post("/orders/TB1005/after-sale", headers=a, json=application)).status_code == 409
            assert (await client.post("/orders/TB1001/after-sale", headers=a, json=application)).status_code == 409
            created = (await client.post(url, headers=b, json=application)).json()["case"]
            assert created["stage"] == "已提交"
            assert (await client.post(url, headers=b, json=application)).json()["case"]["id"] == created["id"]
            assert (await client.patch(url, headers=b, json={**change, "action": "cancel"})).json()["case"]["stage"] == "已撤销"
            assert (await client.post(url, headers=b, json=application)).json()["case"]["stage"] == "已提交"
            assert (await client.patch(url, headers=b, json=change)).json()["case"]["stage"] == "处理中"
            assert (await client.patch(url, headers=b, json=change)).status_code == 409
            status = (await client.patch(url, headers=b, json={**change, "expected_stage": "处理中"})).json()
            assert status["case"]["stage"] == "已完成" and status["available"] == []
    asyncio.run(run())
