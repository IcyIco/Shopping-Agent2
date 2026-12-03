import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.agent.model import DeepSeek, ModelError
from app.agent.protocol import Decision, Plan, ToolCall
from app.agent.tools import Outcome, StoreTools
from app.agent.workflow import Turn, create_graph


def adapter(client):
    return DeepSeek(client, SimpleNamespace(deepseek_api_key=SecretStr("unit-only"), deepseek_model="test-chat"))


def frame(value):
    return "data: " + json.dumps(value) + "\n\n"


def test_model_retry_usage_stream_and_incomplete_stream():
    async def run():
        requests, trace, tokens = [], [], []
        async def handler(request):
            body = json.loads(request.content)
            requests.append(body)
            if len(requests) == 1:
                return httpx.Response(429)
            if not body.get("stream"):
                return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}],
                                                 "usage": {"total_tokens": 12}})
            complete = len(requests) == 3
            data = frame({"choices": [{"delta": {"reasoning_content": "private"}}]})
            for word in ("商品", "有货"):
                data += frame({"choices": [{"delta": {"content": word}}]})
            if complete:
                data += frame({"choices": [{"delta": {}, "finish_reason": "stop"}]})
                data += frame({"choices": [], "usage": {"total_tokens": 9}}) + "data: [DONE]\n\n"
            return httpx.Response(200, text=data)

        async def emit(token):
            tokens.append(token)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            model = adapter(client)
            assert (await model.decide([], [], trace.append)).content == "ok"
            assert [r["attempt"] for r in trace] == [1, 2] and trace[-1]["usage"]["total_tokens"] == 12
            assert await model.stream([], emit, trace.append) == "商品有货"
            assert tokens == ["商品", "有货"] and trace[-1]["usage"]["total_tokens"] == 9
            with pytest.raises(ModelError, match="完整"):
                await model.stream([], emit, trace.append)
            assert len(requests) == 4  # partial output is never replayed
    asyncio.run(run())


def test_circuit_and_model_contract():
    async def run():
        handler = AsyncMock(return_value=httpx.Response(503))
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            model = adapter(client)
            for _ in range(2):
                with pytest.raises(ModelError):
                    await model.decide([], [], lambda _: None)
            with pytest.raises(ModelError, match="熔断"):
                await model.decide([], [], lambda _: None)
            assert handler.await_count == 3
    asyncio.run(run())
    with pytest.raises(ValidationError):
        Plan(intent="mixed", tasks=[{"expert": "guide", "goal": "商品", "depends_on": [0]}])
    call = {"id": "a", "type": "function", "function": {"name": "retrieve", "arguments": "{}"}}
    with pytest.raises(ValidationError):
        Decision(tool_calls=[call, call])


def test_transient_tool_fault_and_repeated_model_calls_are_bounded():
    async def run():
        tool = ToolCall(id="a", type="function", function={"name": "product_detail", "arguments": '{"product_id":"P101"}'})
        store = StoreTools(None, None, None)
        store._read = AsyncMock(side_effect=TimeoutError)
        for _ in range(3):
            outcome = await store.execute("guide", tool, None)
            assert outcome.status == "unavailable"
        assert store._read.await_count == 3 and store.circuits["product_detail"].open()

        model = AsyncMock()
        plan = Decision(content='{"intent":"product","tasks":[{"expert":"guide","goal":"查询商品"}]}')
        model.decide.side_effect = [plan, Decision(tool_calls=[tool]), Decision(tool_calls=[tool])]
        store.execute = AsyncMock(return_value=Outcome("no_match"))
        context = Turn("fixture", None, "查询商品", [], model, store, AsyncMock())
        state = await create_graph().ainvoke({"finished": {}}, context=context, config={"recursion_limit": 12})
        assert model.decide.await_count == 3 and store.execute.await_count == 2
        assert not state["references"] and "没有查到" in state["answer"]
        model.stream.assert_not_awaited()
    asyncio.run(run())
