"""Drive the built storefront against the real isolated services using a scripted chat model.

Run tests/browser_storefront.py from backend with PYTHONPATH set to that directory. Playwright can be supplied
by PLAYWRIGHT_MODULE, and a local Chromium browser by BROWSER_EXECUTABLE.
"""
import asyncio
import json
import os
from pathlib import Path
from secrets import randbelow, token_urlsafe
import shutil
import socket
import subprocess
from uuid import uuid4

from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
import uvicorn

from app.agent.protocol import Decision
from app.core.config import PROJECT_ROOT, load_test_settings
from app.core.security import hash_password
from app.factory import create_app
from app.models import Coupon, Order, OrderItem, Product, User
from app.retrieval.index import build_index
from scripts.seed_catalog import load_seed
from test_agent_chat import call


class BrowserModel:
    async def decide(self, messages, tools, trace, *, json_mode=False):
        if json_mode:
            content = messages[-1]["content"]
            tasks = ([{"expert": "support", "goal": "准备售后申请"}] if "换货" in content else
                     [{"expert": "guide", "goal": "比较商品"}, {"expert": "support", "goal": "核对尺寸退换政策"},
                      {"expert": "pricing", "goal": "计算优惠", "depends_on": [0]}])
            return Decision(content=json.dumps({"intent": "mixed", "tasks": tasks}))
        if messages[-1]["role"] == "tool":
            return Decision(content="查询完成")
        args = json.loads(messages[-1]["content"])
        if "换货" in args["request"]:
            return call("prepare_after_sale", {"order_id": self.order, "kind": "换货", "reason": "尺寸不合适"})
        if args["task"] == "比较商品":
            return call("compare_products", {"ids": ["P101", "P102"]})
        if args["task"] == "计算优惠":
            return call("quote_coupons", {"product_id": "P101", "quantity": 2})
        return call("retrieve", {"query": "尺寸选错后如何退换货", "kind": "knowledge", "limit": 2})

    async def stream(self, messages, emit, trace):
        data = json.loads(messages[-1]["content"])
        await emit("**已核对**")
        await asyncio.sleep(1.4)
        refs = " ".join("[" + key + "]" for key in data["available_ids"])
        brands = (data.get("confirmed_memory") or {}).get("preferences", {}).get("brands", [])
        rest = " " + "、".join(brands) + " " + refs
        await emit(rest)
        return "**已核对**" + rest


async def run():
    app = create_app(load_test_settings())
    frontend = PROJECT_ROOT / "frontend"
    if not (frontend / "dist/index.html").is_file():
        raise RuntimeError("Run npm run build first")
    identifier = uuid4().hex[:14]
    username, owner = "ui_" + identifier, "order_" + identifier
    password = token_urlsafe(25)
    order = "TB" + str(10000000000 + randbelow(80000000000))
    model = BrowserModel()
    model.order = order
    node = shutil.which("node")
    async with app.router.lifespan_context(app):
        factory = app.state.sessions
        app.state.chat.model = model
        retrieval = app.state.retrieval
        retrieval.index.alias = "p4_ui_" + identifier
        created, server, serving, vite = {}, None, None, None
        uid, oid = uuid4(), uuid4()
        try:
            seed = load_seed("full")
            async with factory.begin() as db:
                for table, rows in [(Product, seed.products), (Coupon, seed.coupons)]:
                    values = [dict(public_code=r.id, **r.model_dump(exclude={"id"})) for r in rows]
                    stmt = insert(table).values(values).on_conflict_do_nothing().returning(table.id)
                    created[table] = list(await db.scalars(stmt))
                db.add(User(id=uid, username=owner, password_hash=await hash_password(SecretStr(password))))
                await db.flush()
                db.add(Order(id=oid, user_id=uid, public_code=order, status="已签收", tracking=[]))
                await db.flush()
                p = seed.products[0]
                db.add(OrderItem(order_id=oid, product_code=p.id, product_name=p.name, quantity=1, unit_price=p.price))
            await build_index(factory, retrieval.index, retrieval.models)
            with socket.socket() as backend_sock, socket.socket() as frontend_sock:
                backend_sock.bind(("127.0.0.1", 0))
                frontend_sock.bind(("127.0.0.1", 0))
                port = frontend_sock.getsockname()[1]
                frontend_sock.close()
                target = "http://127.0.0.1:" + str(backend_sock.getsockname()[1])
                env = dict(os.environ, SHOP_API_TARGET=target, P4_WEB="http://127.0.0.1:" + str(port),
                           P4_USER=username, P4_OWNER=owner, P4_PASS=password, P4_ORDER=order)
                server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False, log_level="warning"))
                serving = asyncio.create_task(server.serve(sockets=[backend_sock.dup()]))
                while not server.started:
                    if serving.done():
                        await serving
                        raise RuntimeError("Test server did not start")
                    await asyncio.sleep(.02)
                vite = subprocess.Popen([node, "node_modules/vite/bin/vite.js", "preview", "--host", "127.0.0.1",
                                         "--port", str(port), "--strictPort"], cwd=frontend, env=env)
                browser = await asyncio.create_subprocess_exec(node, "tests/storefront.cjs", cwd=frontend, env=env)
                if await browser.wait():
                    raise RuntimeError("Browser acceptance failed")
        finally:
            if vite:
                vite.terminate()
                vite.wait(timeout=10)
            if server:
                server.should_exit = True
            if serving:
                await serving
            async with factory.begin() as db:
                await db.execute(delete(Order).where(Order.id == oid, Order.user_id == uid))
                await db.execute(delete(User).where(User.username.in_([username, owner])))
                for table, ids in created.items():
                    if ids:
                        await db.execute(delete(table).where(table.id.in_(ids)))
            generation = await retrieval.index.current()
            if generation and generation.startswith(retrieval.index.alias + "_"):
                await retrieval.index.request("DELETE", "/collections/" + generation)


if __name__ == "__main__":
    asyncio.run(run())
