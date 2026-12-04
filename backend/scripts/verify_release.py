"""Exercise the release through Nginx from the quality container."""
import asyncio
import json
from uuid import UUID

import httpx
from sqlalchemy import select

from app.core.config import Settings
from app.models import ChatSession
from app.storage.database import create_database


async def verify():
    cfg = Settings()
    if cfg.app_env != "production":
        raise RuntimeError("run in the isolated release quality service")
    engine, sessions = create_database(cfg)
    try:
        async with httpx.AsyncClient(base_url="http://web:8080", timeout=36, trust_env=False) as web:
            home = await web.get("/")
            home.raise_for_status()
            assert "/assets/" in home.text
            spec = (await web.get("/api/openapi.json")).json()
            assert any(s["url"] == "/api" for s in spec["servers"])
            assert (await web.get("/guide")).text == home.text
            assert (await web.get("/media/catalog/headphones.png")).content.startswith(b"\x89PNG")
            ready = await web.get("/api/ready")
            assert ready.json()["status"] == "ready"
            assert (await web.get("/api/products")).json()["total"] == 120
            price = await web.post("/api/coupons/quote", json={"product_id":"P101","quantity":2})
            assert price.json()["payable"] == "223.00"
            params = {"kind":"product","query":"P101","limit":3}
            for _ in range(2):
                found = (await web.get("/api/retrieval", params=params)).json()
                assert found["items"][0]["source_id"] == "P101"
            assert found["cache_hit"]
            auth = {}
            for name, secret in [("demo_a",cfg.seed_demo_a_password),("demo_b",cfg.seed_demo_b_password)]:
                login = await web.post("/api/auth/login", json={"username":name,"password":secret.get_secret_value()})
                login.raise_for_status()
                auth[name] = {"Authorization":"Bearer "+login.json()["access_token"]}
            a, b = auth.values()
            assert (await web.get("/api/orders/TB1001", headers=a)).status_code == 200
            assert (await web.get("/api/orders/TB1001", headers=b)).status_code == 404
            created = await web.post("/api/sessions", headers=a, json={"title":"发布网关验收"})
            created.raise_for_status()
            sid = created.json()["id"]
            streaming = "use smoke_agent for configured provider"
            try:
                assert (await web.get("/api/sessions/"+sid, headers=b)).status_code == 404
                if not cfg.deepseek_api_key or not cfg.deepseek_api_key.get_secret_value().strip():
                    # Block only the final commit on this newly created session. Receiving start
                    # while the lock is held proves the real proxy did not buffer until completion.
                    async with sessions() as db:
                        await db.scalar(select(ChatSession.id).where(ChatSession.id == UUID(sid)).with_for_update())
                        async with asyncio.timeout(20), web.stream("POST","/api/chat/stream", headers=a,
                                json={"session_id":sid,"message":"请介绍 P101"}) as response:
                            response.raise_for_status()
                            assert response.headers["content-type"].startswith("text/event-stream")
                            lines = response.aiter_lines()
                            assert await anext(lines) == "event: start"
                            run = json.loads((await anext(lines)).removeprefix("data: "))["run_id"]
                            await db.rollback()
                            remainder = [line async for line in lines]
                            assert "event: replace" in remainder and "event: done" in remainder
                    final = (await web.get(f"/api/sessions/{sid}/messages",headers=a)).json()["items"][-1]
                    assert final["payload"]["degraded"] and final["payload"]["run_id"] == run
                    assert final["payload"]["trace_id"] == response.headers["x-request-id"]
                    streaming = "first event before commit; no-key fallback saved; trace matched"
            finally:
                (await web.delete("/api/sessions/"+sid, headers=a)).raise_for_status()
            return {"frontend":"ok","ready":"ok","items":120,"quote":"223.00","retrieval":"hit",
                    "account_isolation":"ok","sse":streaming}
    finally:
        await engine.dispose()


if __name__ == "__main__":
    print(json.dumps(asyncio.run(verify()),ensure_ascii=False))
