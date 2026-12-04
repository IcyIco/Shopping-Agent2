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
        async def suggest(messages, emit, trace):
            data = json.loads(messages[-1]["content"])
            assert [r["status"] for r in data["evidence"]] == ["no_match"] * 2
            await emit("愿意换个搜索条件吗？")
            return "愿意换个搜索条件吗？"
        model.stream.side_effect = suggest
        context = Turn("fixture", None, "查询商品", [], model, store, AsyncMock())
        state = await create_graph().ainvoke({"finished": {}}, context=context, config={"recursion_limit": 12})
        assert model.decide.await_count == 3 and store.execute.await_count == 2
        assert not state["references"] and state["answer"] == "愿意换个搜索条件吗？"
        model.stream.assert_awaited_once()
    asyncio.run(run())


def test_router_can_answer_social_and_clarification_turns_without_an_expert():
    async def run():
        history = [{"role": "user", "content": "打算送给同事"}]
        for plan, response in [
            ({"intent": "direct", "reply": "晚上好！随时可以聊聊你的想法。"}, "晚上好！随时可以聊聊你的想法。"),
            ({"intent": "clarify", "question": "你希望这件礼物更实用，还是更有纪念意义？"}, "你希望这件礼物更实用，还是更有纪念意义？"),
        ]:
            model, store = AsyncMock(), AsyncMock()
            model.decide.return_value = Decision(content=json.dumps(plan, ensure_ascii=False))
            ctx = Turn("fixture", None, "帮我想想", history, model, store, AsyncMock())
            result = await create_graph().ainvoke({"finished": {}}, context=ctx)
            assert result["answer"] == response and not result["references"] and not result["degraded"]
            assert history[0] in model.decide.await_args.args[0]
            model.decide.assert_awaited_once()
            model.stream.assert_not_awaited()
            store.execute.assert_not_awaited()
    asyncio.run(run())


def test_partial_results_budget_and_grounding_are_scoped_to_each_statement():
    from app.agent.grounding import CHECK
    from app.agent.workflow import Bundle, answer
    from langgraph.runtime import Runtime

    async def run():
        card = {"id": "P731", "name": "旅行键盘", "stock": 8, "price": "49.00", "category": "键盘"}
        proof = {"P731": {"card": card}, "K402": {"excerpt": "换货需先核对订单。"}}
        records = [{"name": "search_products", "status": "budget_mismatch", "arguments": {"max_price": "30"}},
                   {"name": "quote_coupons", "status": "unavailable"},
                   {"name": "product_detail", "status": "ok", "source_ids": ["P731"]},
                   {"expert": "guide", "status": "expert_note", "note": "预算内未找到，保留已核实的备选。"}]
        plan = Plan(intent="mixed", tasks=[{"expert": "guide", "goal": "查询备选"}, {"expert": "pricing", "goal": "试算"}])
        model, emit = AsyncMock(), AsyncMock()
        ctx = Turn("partial", None, "刚才那款呢，能再算一下优惠吗？",
                   [{"role": "user", "content": "预算30元"}], model, None, emit)

        async def write(messages, send, trace):
            packet = json.loads(messages[-1]["content"])
            assert packet["evidence"][-1]["note"] == records[-1]["note"] and ctx.history[0] in messages
            assert {r["status"] for r in packet["evidence"]} >= {"budget_mismatch", "unavailable"}
            for token in ("{{P731.pr", "ice}}。库存49件 [P731]。", "两件合计为 98.00 元 [P731]。两件只要 81 元 [P731]。可以免审换货 [K402]。",
                          "没有找到预算内的选项 [1]。", "优惠暂时没算出来。", "愿意放宽预算吗？"):
                await send(token)
            return ""

        async def verify(messages, tools, trace, **kwargs):
            assert messages[0]["content"] == CHECK
            p = json.loads(messages[-1]["content"])
            assert p["sources"]["K402"]["excerpt"] == proof["K402"]["excerpt"]
            assert p["executions"][0]["arguments"] == {"max_price": "30"}
            assert all("库存49" not in s["text"] for s in p["sentences"].values())
            return Decision(content=json.dumps({"keep": [int(i) for i, s in p["sentences"].items()
                                                          if s["refs"] != ["K402"]],
                                                "explained": {"quote_coupons": next(int(i) for i, s in p["sentences"].items()
                                                                                   if "优惠暂时" in s["text"])}}))

        model.stream.side_effect, model.decide.side_effect = write, verify
        result = await answer({"plan": plan, "finished": {0: Bundle(observations=records, sources=proof)}}, Runtime(context=ctx))
        wire = "".join(a.args[1]["text"] for a in emit.await_args_list if a.args[0] == "token").strip()
        assert wire == result["answer"] and result["references"] == ["P731"] and result["degraded"]
        assert "49.00" in wire and "优惠暂时" in wire and "放宽预算" in wire
        assert not any(bad in wire for bad in ("库存49", "98.00", "81 元", "免审", "[K402]", "[1]"))
        model.decide.assert_awaited_once()

        # Even a fact-only draft must surface the unavailable part of a mixed request.
        from app.agent.grounding import AnswerStream
        partial = AnswerStream(ctx, proof, records)
        await partial.feed("{{P731.stock}}。")
        text, refs = await partial.finish()
        assert refs == ["P731"] and "8" in text and "用券试算暂时不可用" in text
        model.decide.assert_awaited_once()
    asyncio.run(run())
