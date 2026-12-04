import asyncio
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest
from pydantic import ValidationError
from redis.exceptions import ConnectionError as RedisUnavailable
from sqlalchemy import update

from app.core.config import load_test_settings
from app.factory import create_app
from app.models import Product
from app.retrieval.corpus import Source, chunks, clean, load_knowledge, sparse, token_counts
from app.retrieval.index import build_index
from app.retrieval.models import RetrievalUnavailable
from app.schemas.retrieval import RetrievalQuery
from shop_fixtures import catalog_database, put

CASES = json.loads((Path(__file__).resolve().parents[2] / "data/evaluation/retrieval.json").read_text(encoding="utf-8"))


def test_clean_windows_offsets_sparse_weights_and_duplicates(tmp_path):
    body = clean(" Ｐ１０１\n  轻便耳机 " * 30)
    s = Source("product", "P101", "耳机", "耳机", body, "v1")
    windows = list(chunks(s, 36, 7))
    assert len(windows) > 1 and windows[-1]["end"] == len(body)
    assert all(c["excerpt"] == body[c["start"]:c["end"]] for c in windows)
    assert all(a["end"] - b["start"] == 7 for a, b in zip(windows, windows[1:]))
    assert clean(" Ｐ１０１\n  轻便耳机 ") == "P101 轻便耳机"
    count = token_counts("P101 P101 耳机")
    assert count == token_counts("ｐ１０１ p101 耳机")
    assert set(sparse(count)["values"]) == {1.0}
    assert max(sparse(count, 5)["values"]) > max(sparse(count, 2)["values"])
    assert len(load_knowledge()) == 36
    row = {"id": "K999", "category": None, "title": "规则", "body": "一段文本"}
    path = tmp_path / "docs.json"
    path.write_text(json.dumps([row, dict(row, id="K998")]), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_knowledge(path)


def test_invalid_retrieval_filters():
    for params in ({"query": " "}, {"min_price": "NaN"}, {"min_price": 99, "max_price": 10},
                   {"kind": "knowledge", "max_price": 10}, {"limit": 11}):
        with pytest.raises(ValidationError):
            RetrievalQuery(**{"query": "通勤", **params})


@pytest.mark.integration
def test_real_index_quality_cache_and_postgres_facts():
    async def run():
        app = create_app(load_test_settings())
        async with app.router.lifespan_context(app), catalog_database(app) as (sessions, client):
            await put(sessions, "full")
            service = app.state.retrieval
            service.sessions = sessions
            index, models = service.index, service.models
            index.alias = "p2_test_" + uuid4().hex
            try:
                async def query(**params):
                    response = await client.get("/retrieval", params={"limit": 3, **params})
                    assert response.status_code == 200, response.text
                    return response.json()

                response = await client.get("/retrieval", params={"query": "规则"})
                assert response.status_code == 503
                built = await build_index(sessions, index, models)
                assert built["products"] == 120 and built["knowledge"] == 36 and built["chunks"] > 156
                with patch.object(models, "embeddings", AsyncMock(side_effect=AssertionError("unexpected encoding"))):
                    repeat = await build_index(sessions, index, models)
                assert repeat == {**built, "rebuilt": False, "embedded": 0, "reused": built["chunks"]}
                sources = {s.source_id: s for s in load_knowledge()}
                for case in CASES:
                    result = await query(**case["params"])
                    rows = result["items"]
                    if case["expected"]:
                        assert len(rows) <= 3
                        assert any(row["source_id"] in case["expected"] for row in rows), (case["name"], rows)
                    else:
                        assert result["status"] == "no_match" and not rows, case["name"]
                    for row in rows:
                        assert row["citation"].startswith(f"{row['kind']}:{row['source_id']}@")
                        if row["kind"] == "knowledge":
                            assert row["excerpt"] == sources[row["source_id"]].body[row["start"]:row["end"]]
                        else:
                            assert row["price"] is not None and row["stock"] is not None
                with patch.object(models, "rerank", AsyncMock(side_effect=AssertionError("unexpected rerank"))):
                    assert (await query(query="P101"))["cache_hit"]

                # Change price and stock without rebuilding. Both cached API surfaces must report live facts.
                before = (await client.get("/products/P101")).json()
                async with sessions.begin() as db:
                    await db.execute(update(Product).where(Product.public_code == "P101").values(price=888, stock=0))
                after = (await client.get("/products/P101")).json()
                assert before["price"] != after["price"] == "888.00" and after["stock"] == 0
                changed = await query(query="P101")
                assert not changed["cache_hit"] and changed["items"][0]["price"] == "888.00"
                assert changed["items"][0]["stock"] == 0
                assert (await query(query="P101", max_price="887.99"))["status"] == "no_match"
                assert (await query(query="P101", min_price="888", max_price="888"))["items"]

                async with sessions.begin() as db:
                    await db.execute(update(Product).where(Product.public_code == "P101").values(name="新版轻便耳机"))
                assert (await query(query="P101"))["status"] == "no_match"
                with patch.object(models, "embeddings", AsyncMock(side_effect=RetrievalUnavailable("model unavailable"))):
                    with pytest.raises(RetrievalUnavailable):
                        await build_index(sessions, index, models)
                assert await index.current() == built["generation"]
                rebuilt = await build_index(sessions, index, models)
                assert rebuilt["rebuilt"] and rebuilt["generation"] != built["generation"]
                assert 0 < rebuilt["embedded"] < 5 and rebuilt["reused"] + rebuilt["embedded"] == rebuilt["chunks"]
                result = await query(query="P101")
                assert result["items"][0]["title"] == "新版轻便耳机" and not result["cache_hit"]
                assert not (await query(**CASES[3]["params"]))["cache_hit"]

                with patch.object(service.cache, "get", AsyncMock(side_effect=RedisUnavailable())), \
                     patch.object(service.cache, "set", AsyncMock(side_effect=RedisUnavailable())):
                    assert (await query(query="P101"))["items"][0]["source_id"] == "P101"
                with patch.object(models, "rerank", AsyncMock(side_effect=RetrievalUnavailable("检索模型不可用"))):
                    response = await client.get("/retrieval", params={"query": "测试重排服务异常"})
                    assert response.status_code == 503
            finally:
                # Only collections created under this test's UUID prefix are disposable.
                collections = (await index.request("GET", "/collections"))["collections"]
                for item in collections:
                    if item["name"].startswith(index.alias + "_"):
                        await index.request("DELETE", "/collections/" + item["name"])
    asyncio.run(run())
