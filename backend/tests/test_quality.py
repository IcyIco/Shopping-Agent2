import asyncio
from decimal import Decimal
from unittest.mock import AsyncMock
from uuid import UUID

from fastapi import HTTPException
import pytest
from redis.exceptions import ConnectionError as RedisUnavailable

from app.api.rate_limit import check_chat_limit
from app.core.telemetry import estimate
from app.schemas.sessions import MessageInput
from app.services.sessions import append_messages, recent_context
from scripts.evaluate import Judgment
from scripts.evaluation_rules import load_cases, report, score_answer
from scripts.metrics import summarize
from test_sessions import session_api


def test_pricing_and_event_aggregation_distinguish_missing_usage():
    rates = tuple(map(Decimal, ("0.006","0.30","1.20")))
    assert Decimal(estimate({"prompt_tokens":1000, "prompt_cache_hit_tokens":800, "completion_tokens":50},rates)) == Decimal(".0001248")
    assert estimate({"total_tokens":50}, rates) is None
    assert estimate({"prompt_tokens":1, "completion_tokens":0, "prompt_cache_hit_tokens":2},rates) is None
    import json
    lines = [json.dumps({"event":"agent","stage":"guide","model":"fixture","ms":10,"usage":{"total_tokens":4},
                         "estimated_usd":None}), json.dumps({"event":"cache","family":"context","status":"hit"})]
    stats = summarize(lines)
    assert stats["counts"]["unpriced_attempts"] == 1 and stats["cache"] == {"context.hit":1}
    assert stats["latency_ms"]["model fixture"]["mean"] == 10


def test_rule_scoring_rejects_unsupported_claims_and_separates_pending():
    case = next(c for c in load_cases() if c["id"] == "quote")
    final = {"content":"223 元 [P999]", "payload":{"source_ids":["P999"],"trace":[{"stage":"tool",
             "name":"quote_coupons","source_ids":["P101"],"status":"ok"}],"plan":{"intent":"coupon","tasks":[{"expert":"pricing"}]}}}
    facts = score_answer(case, final)
    assert facts["facts"] and facts["tools"] and not facts["grounded_ids"] and not facts["expected_references"]
    summary = report("live", "fixture", [{"id":"q","status":"fail","checks":facts},{"id":"p","status":"pending_key","checks":{}}])
    assert summary["evaluated"] == 1 and summary["passed"] == summary["judge_scored"] == 0
    assert summary["failures"][0]["id"] == "q"
    with pytest.raises(ValueError):
        Judgment.model_validate(dict(accuracy=5, retrieval=None, citations=4, fallback=None, note="ok"))


@pytest.mark.integration
def test_real_quota_context_cache_owner_version_and_outage():
    async def run():
        async with session_api() as (app, client, (owner, other), headers):
            cache = app.state.cache
            sid = UUID((await client.post("/sessions", json={}, headers=headers[0])).json()["id"])
            for _ in range(2):
                await check_chat_limit(cache, owner, 2)
            app.state.chat_limit = 2
            denied = await client.post("/chat/stream", headers=headers[0], json={"session_id":str(sid),"message":"你好"})
            assert denied.status_code == 429 and 0 < int(denied.headers["Retry-After"]) <= 60
            await check_chat_limit(cache, other, 2)
            with pytest.raises(HTTPException) as failed:
                await check_chat_limit(AsyncMock(eval=AsyncMock(side_effect=RedisUnavailable())), owner, 2)
            assert failed.value.status_code == 503
            factory = app.state.sessions
            assert await recent_context(factory, owner, sid, cache) == (0, [])
            await append_messages(factory, owner, sid, [MessageInput(role="user", content="喜欢小耳机")])
            for _ in range(2):
                pos, history = await recent_context(factory, owner, sid, cache)
                assert pos == 1 and history[0]["content"] == "喜欢小耳机"
            with pytest.raises(LookupError):
                await recent_context(factory, other, sid, cache)
            await client.delete(f"/sessions/{sid}", headers=headers[0])
            with pytest.raises(LookupError):
                await recent_context(factory, owner, sid, cache)
    asyncio.run(run())


@pytest.mark.integration
def test_judge_receives_turn_evidence_and_keeps_assessment_separate():
    from app.agent.protocol import Decision
    from app.core.config import load_test_settings
    from app.factory import create_app
    from scripts.evaluate import JUDGE, live
    from scripts.seed_catalog import seed_id
    from shop_fixtures import catalog_database, put
    from test_agent_chat import call
    import json

    class ControlledModel:
        async def decide(self, messages, tools, trace, *, json_mode=False):
            if messages[0]["content"] == JUDGE:
                packet = json.loads(messages[-1]["content"])
                assert packet["evidence"][0]["data"]["payable"] == "223.00"
                return Decision(content='{"accuracy":3,"retrieval":null,"citations":4,"fallback":null,"note":"已核对金额"}')
            if json_mode:
                return Decision(content='{"intent":"coupon","tasks":[{"expert":"pricing","goal":"试算"}]}')
            if messages[-1]["role"] == "tool":
                return Decision(content="完成")
            return call("quote_coupons", {"product_id":"P101","quantity":2})

        async def stream(self, messages, emit, trace):
            answer = "{{P101.quote}}。"
            await emit(answer)
            return answer

    async def run():
        app = create_app(load_test_settings())
        async with app.router.lifespan_context(app), catalog_database(app) as (sessions, client):
            await put(sessions, "original")
            chat = app.state.chat
            chat.sessions = chat.tools.sessions = sessions
            chat.model = ControlledModel()
            headers = {"Authorization":"Bearer " + app.state.access_tokens.issue(seed_id("users","demo_a")).access_token}
            case = next(c for c in load_cases() if c["id"] == "quote")
            checks, result = await live(app, client, case, headers, True)
            assert all(checks.values())
            assert result["judge"]["scores"]["accuracy"] == 3 and result["judge"]["scores"]["retrieval"] is None
    asyncio.run(run())
