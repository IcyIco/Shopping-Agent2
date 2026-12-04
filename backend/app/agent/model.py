"""DeepSeek's non-thinking chat protocol. No raw prompts, completions or headers are logged."""
import asyncio
from collections.abc import Awaitable, Callable
from decimal import Decimal
import json
from time import monotonic
from typing import Protocol

import httpx

from app.agent.protocol import Decision
from app.core.telemetry import estimate


class ModelError(Exception):
    def __init__(self, message, *, temporary=False):
        super().__init__(message)
        self.temporary = temporary


class ChatModel(Protocol):
    async def decide(self, messages, tools, trace, *, json_mode=False) -> Decision: ...
    async def stream(self, messages, emit: Callable[[str], Awaitable[None]], trace) -> str: ...


class Circuit:
    def __init__(self):
        self.failures = 0
        self.until = 0.

    def open(self):
        return monotonic() < self.until

    def failed(self):
        self.failures += 1
        if self.failures >= 3:
            self.until = monotonic() + 30
            self.failures = 0

    def success(self):
        self.failures = 0
        self.until = 0.


class DeepSeek:
    def __init__(self, client, config):
        self.client = client
        self.key = config.deepseek_api_key
        self.name = config.deepseek_model
        self.circuit = Circuit()
        self.prices = (getattr(config, "input_hit_usd_per_million", Decimal("0.006")),
                       getattr(config, "input_miss_usd_per_million", Decimal("0.30")),
                       getattr(config, "output_usd_per_million", Decimal("1.20")))

    def _status(self, response):
        code = response.status_code
        if code >= 400:
            raise ModelError(f"模型服务返回 HTTP {code}", temporary=code == 429 or 500 <= code < 600)

    async def _call(self, messages, tools, json_mode, emit, trace):
        if not self.key or not self.key.get_secret_value().strip():
            raise ModelError("尚未配置 DeepSeek 密钥")
        if self.circuit.open():
            raise ModelError("模型服务暂时熔断")
        body = dict(model=self.name, messages=messages, thinking={"type": "disabled"}, temperature=0, max_tokens=900)
        if tools:
            body["tools"] = tools
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if emit is not None:
            body.update(stream=True, stream_options={"include_usage": True})
        headers = {"Authorization": "Bearer " + self.key.get_secret_value()}
        for attempt in (1, 2):
            start, sent, usage, status = monotonic(), False, {}, "failed"
            resolved_model = None
            try:
                async with asyncio.timeout(25):
                    async with self.client.stream("POST", "https://api.deepseek.com/chat/completions",
                                                  headers=headers, json=body) as response:
                        self._status(response)
                        if emit is None:
                            data = json.loads(await response.aread())
                            usage = data.get("usage") or {}
                            resolved_model = data.get("model")
                            choice = data["choices"][0]
                            if choice["finish_reason"] not in ("stop", "tool_calls"):
                                raise ModelError("模型输出未完成")
                            raw = choice["message"]
                            result = Decision(content=raw.get("content"), tool_calls=raw.get("tool_calls") or [])
                        else:
                            chunks, finish, done = [], None, False
                            async for line in response.aiter_lines():
                                if not line.startswith("data:"):
                                    continue
                                value = line[5:].strip()
                                if value == "[DONE]":
                                    done = True
                                    break
                                data = json.loads(value)
                                usage = data.get("usage") or usage
                                resolved_model = data.get("model") or resolved_model
                                for choice in data.get("choices", []):
                                    delta = choice.get("delta", {}).get("content")
                                    if delta:
                                        sent = True
                                        chunks.append(delta)
                                        await emit(delta)
                                    finish = choice.get("finish_reason") or finish
                            if not done or finish != "stop" or not chunks:
                                raise ModelError("模型回答流未完整结束", temporary=not sent)
                            result = "".join(chunks)
                self.circuit.success()
                status = "ok"
                return result
            except (TimeoutError, httpx.RequestError) as exc:
                error = ModelError("模型请求超时或连接中断", temporary=True)
                error.__cause__ = exc
            except ModelError as exc:
                error = exc
            except (KeyError, ValueError, TypeError, IndexError) as exc:
                raise ModelError("模型响应格式无效") from exc
            finally:
                counts = {k: v for k, v in (usage if isinstance(usage, dict) else {}).items() if k in (
                    "prompt_tokens", "completion_tokens", "total_tokens", "prompt_cache_hit_tokens",
                    "prompt_cache_miss_tokens") and type(v) is int and v >= 0}
                trace({"model": self.name, "provider_model": resolved_model, "attempt": attempt, "status": status, "ms": round((monotonic()-start)*1000),
                       "usage": counts, "estimated_usd": estimate(counts, self.prices)})
            if error.temporary:
                self.circuit.failed()
            if sent or not error.temporary or attempt == 2 or self.circuit.open():
                raise error
            await asyncio.sleep(0.25)

    async def decide(self, messages, tools, trace, *, json_mode=False):
        return await self._call(messages, tools, json_mode, None, trace)

    async def stream(self, messages, emit, trace):
        return await self._call(messages, None, False, emit, trace)
