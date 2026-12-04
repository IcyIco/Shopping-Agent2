import asyncio
from contextlib import suppress
from dataclasses import dataclass, field
from decimal import Decimal
from app.core.telemetry import event, trace_id
from time import monotonic
from uuid import UUID, uuid4

from anyio import CancelScope
from langsmith import tracing_context

from app.agent.model import ModelError
from app.agent.workflow import Turn, collect, create_graph, factual_fallback
from app.schemas.sessions import MessageInput
from app.services.shopping import user_memory
from app.services.sessions import SessionChanged, append_messages, recent_context



class Busy(Exception):
    pass


@dataclass
class Run:
    id: UUID
    owner: UUID
    session_id: UUID
    message: str
    history: list
    position: int
    queue: asyncio.Queue = field(default_factory=lambda: asyncio.Queue(maxsize=16))
    task: asyncio.Task | None = None
    cancelled: bool = False
    committing: bool = False
    started: float = field(default_factory=monotonic)

    async def emit(self, name, data):
        await self.queue.put((name, data))


class ChatService:
    def __init__(self, sessions, model, tools):
        self.sessions, self.model, self.tools = sessions, model, tools
        self.graph = create_graph()
        self.active = {}

    async def prepare(self, owner, request):
        position, history = await recent_context(self.sessions, owner, request.session_id, self.tools.cache)
        if request.session_id in self.active:
            raise Busy
        run = Run(uuid4(), owner, request.session_id, request.message, history, position)
        self.active[run.session_id] = run
        return run

    def cancel(self, owner, run_id):
        run = next((r for r in self.active.values() if r.id == run_id and r.owner == owner), None)
        if run is None:
            raise LookupError
        if run.committing or (run.task and run.task.done()):
            raise Busy
        run.cancelled = True
        if run.task:
            run.task.cancel()

    async def _execute(self, run):
        turn = Turn(str(run.id), run.owner, run.message, run.history, self.model, self.tools, run.emit,
                    memory_loader=lambda: user_memory(self.sessions, run.owner))
        try:
            try:
                with tracing_context(enabled=False):
                    async with asyncio.timeout(95):
                        state = await self.graph.ainvoke({"finished": {}}, context=turn, config={"recursion_limit": 12})
            except (ModelError, TimeoutError) as exc:
                reason = str(exc) if isinstance(exc, ModelError) else "本轮执行超时"
                turn.trace("degraded", {"reason": reason})
                state = {"finished": turn.bundles}
                _, _, known = collect(state)
                text, references = factual_fallback(known) if known else (reason + "，暂时无法完成回答。", [])
                await run.emit("replace", {"text": text})
                state.update(answer=text, references=references, degraded=True)
            tool_messages, _, sources = collect(state)
            used = [sources[r] for r in state["references"]]
            cards = [s["card"] for s in used if "card" in s]
            citations = [{k: s[k] for k in ("id", "citation", "title", "excerpt")} for s in used if "citation" in s]
            calls = [record for record in turn.traces if "model" in record]
            usage = {k: sum(r["usage"][k] for r in calls if k in r.get("usage", {}))
                     for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                     if any(k in r.get("usage", {}) for r in calls)}
            usage.update(attempts=len(calls), measured=sum("total_tokens" in r.get("usage", {}) for r in calls))
            estimates = [Decimal(r["estimated_usd"]) for r in calls if r.get("estimated_usd") is not None]
            usage["priced_attempts"] = len(estimates)
            usage["known_estimated_usd"] = str(sum(estimates)) if estimates else None
            meta = {"trace_id": trace_id.get(), "run_id": str(run.id), "cards": cards, "citations": citations, "usage": usage,
                    "actions": [s["action"] for s in used if "action" in s],
                    "comparisons": [s["comparison"] for s in used if "comparison" in s],
                    "quotes": [s["quote"] for s in used if "quote" in s],
                    "source_ids": state["references"], "degraded": state["degraded"]}
            payload = dict(meta, trace=turn.traces)
            if "plan" in state:
                payload["plan"] = state["plan"].model_dump()
            entries = [MessageInput(role="user", content=run.message), *tool_messages,
                       MessageInput(role="assistant", content=state["answer"], payload=payload)]
            run.committing = True
            rows = await append_messages(self.sessions, run.owner, run.session_id, entries, expected_position=run.position)
            turn.trace("complete", {"position": rows[-1].position, "degraded": meta["degraded"],
                                    "ms": round((monotonic()-run.started)*1000), "usage_summary": usage})
            return "done", {**meta, "position": rows[-1].position}
        except asyncio.CancelledError:
            turn.trace("cancel", {"status": "cancelled"})
            raise
        except (LookupError, SessionChanged):
            return "error", {"code": "session_changed", "discard_partial": True}
        except Exception as exc:
            event("agent", run_id=str(run.id), stage="error", error=type(exc).__name__)
            return "error", {"code": "turn_failed", "discard_partial": True}

    async def events(self, run):
        pending = None
        try:
            if not run.cancelled:
                run.task = asyncio.create_task(self._execute(run))
            yield "start", {"run_id": str(run.id)}
            if run.task:
                while not run.task.done() or not run.queue.empty():
                    if not run.queue.empty():
                        yield run.queue.get_nowait()
                        continue
                    pending = asyncio.create_task(run.queue.get())
                    done, _ = await asyncio.wait((pending, run.task), timeout=8, return_when=asyncio.FIRST_COMPLETED)
                    if pending in done:
                        yield pending.result()
                    else:
                        pending.cancel()
                        with suppress(asyncio.CancelledError):
                            await pending
                        if not done:
                            yield "ping", {}
                    pending = None
            if run.cancelled or (run.task and run.task.cancelled()):
                yield "cancelled", {"discard_partial": True}
            elif run.task:
                yield run.task.result()
        finally:
            with CancelScope(shield=True):
                try:
                    if pending:
                        pending.cancel()
                        await asyncio.gather(pending, return_exceptions=True)
                    if run.task and not run.task.done():
                        if not run.committing:
                            run.task.cancel()
                        await asyncio.gather(run.task, return_exceptions=True)
                finally:
                    self.active.pop(run.session_id, None)
