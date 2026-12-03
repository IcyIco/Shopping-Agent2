"""One optional live acceptance turn, with an explicit six-request provider budget."""
import asyncio
import json
from uuid import uuid4

import httpx

from app.agent.model import ModelError
from app.core.config import Settings
from app.factory import create_app


async def run():
    config = Settings()
    if config.app_env != "development" or not config.deepseek_api_key or not config.seed_demo_a_password:
        raise SystemExit("请在二期开发配置中设置 DEEPSEEK_API_KEY 与模拟账号登录配置。")
    app = create_app(config)
    count = 0

    async def limit_provider_calls(_):
        nonlocal count
        if count >= 6:
            raise ModelError("已达到本次真实验收的六次调用预算")
        count += 1

    async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        app.state.chat.model.client.event_hooks["request"].append(limit_provider_calls)
        login = await client.post("/auth/login", json={"username": "demo_a",
                                  "password": config.seed_demo_a_password.get_secret_value()})
        login.raise_for_status()
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        created = await client.post("/sessions", headers=headers, json={"title": f"P3 smoke {uuid4().hex[:8]}"})
        created.raise_for_status()
        sid = created.json()["id"]
        try:
            message = "推荐一款100到200元的通勤耳机；如果开箱时发现商品摔坏了，需拍哪些照片？请附依据。"
            response = await client.post("/chat/stream", headers=headers, json={"session_id": sid, "message": message})
            response.raise_for_status()
            history = await client.get(f"/sessions/{sid}/messages", headers=headers, params={"limit": 100})
            history.raise_for_status()
            rows = history.json()["items"]
            if not rows:
                raise RuntimeError("真实模型验收未生成完整轮次")
            final = rows[-1]
            meta = final["payload"]
            print(json.dumps({"requests": count, "usage": meta["usage"], "degraded": meta["degraded"],
                              "cards": meta["cards"], "sources": [s["id"] for s in meta["citations"]],
                              "answer": final["content"], "experts": [t["expert"] for t in meta.get("plan", {}).get("tasks", [])]},
                             ensure_ascii=False))
            if (meta["degraded"] or not meta["cards"] or not all(
                    c["category"] == "耳机" and 100 <= float(c["price"]) <= 200 for c in meta["cards"])
                    or not any(c["id"].startswith("K") for c in meta["citations"])):
                raise SystemExit("实际回答未满足全部验收条件")
        finally:
            removed = await client.delete(f"/sessions/{sid}", headers=headers)
            removed.raise_for_status()


if __name__ == "__main__":
    asyncio.run(run())
