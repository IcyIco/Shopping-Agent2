"""Public retrieval service for HTTP and future agent tools."""
import json
import re

from pydantic import TypeAdapter, conlist
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, TimeoutError as SQLTimeout

from app.models import Product
from app.retrieval.corpus import clean, digest, passage, product_version, sparse, token_counts
from app.retrieval.models import MODEL_VERSION, RetrievalUnavailable
from app.schemas.retrieval import Evidence, RetrievalQuery, RetrievalResult
from app.storage.cache import read_cached, write_cached

VECTOR = TypeAdapter(conlist(float, min_length=512, max_length=512))
MIN_RELEVANCE = 0.15


class RetrievalService:
    def __init__(self, sessions, cache, index, models):
        self.sessions = sessions
        self.cache = cache
        self.index = index
        self.models = models

    async def _products(self, query, exact_code):
        if query.kind == "knowledge":
            return {}
        stmt = select(Product.public_code, Product.price, Product.stock, product_version())
        if query.category:
            stmt = stmt.where(Product.category == query.category)
        if query.min_price is not None:
            stmt = stmt.where(Product.price >= query.min_price)
        if query.max_price is not None:
            stmt = stmt.where(Product.price <= query.max_price)
        if exact_code:
            stmt = stmt.where(Product.public_code == exact_code)
        async with self.sessions() as db:
            return {code: (format(price, ".2f"), stock, version)
                    for code, price, stock, version in await db.execute(stmt)}

    async def search(self, query: RetrievalQuery) -> RetrievalResult:
        text = clean(query.query)
        exact_code = text.upper() if re.fullmatch(r"p[0-9]{3,8}", text, re.I) else None
        generation = await self.index.current()
        if not generation:
            raise RetrievalUnavailable("检索索引尚未发布")
        try:
            products = await self._products(query, exact_code)
        except (OperationalError, SQLTimeout, OSError, TimeoutError) as exc:
            raise RetrievalUnavailable("商品事实库暂时不可用") from exc
        allow_knowledge = (query.kind != "product" and not exact_code
                           and query.min_price is None and query.max_price is None)
        should = []
        if products:
            should.append({"key": "version", "match": {"any": [v[2] for v in products.values()]}})
        if allow_knowledge:
            must = [{"key": "kind", "match": {"value": "knowledge"}}]
            if query.category:
                must.append({"key": "category", "match": {"value": query.category}})
            should.append({"must": must})
        empty = RetrievalResult(status="no_match", index_version=generation, items=[])
        words = token_counts(text)
        if not should or not words:
            return empty
        params = query.model_dump(mode="json")
        params["query"] = text
        key = "shopping:retrieval:result:" + digest([generation, MODEL_VERSION, MIN_RELEVANCE, params, products])
        cached = await read_cached(self.cache, key, RetrievalResult.model_validate_json, "retrieval")
        if cached is not None:
            return cached.model_copy(update={"cache_hit": True})
        vec_key = "shopping:retrieval:query:" + digest([MODEL_VERSION, text])
        vector = await read_cached(self.cache, vec_key, VECTOR.validate_json, "embedding")
        if vector is None:
            vector = await self.models.query(text)
            await write_cached(self.cache, vec_key, json.dumps(vector), 86400)
        candidates = await self.index.candidates(generation, vector, sparse(words), {"should": should},
                                                max(16, query.limit * 3))
        items = []
        if candidates:
            scores = await self.models.rerank(text, [passage(c) for c in candidates])
            ranked = sorted(zip(scores, candidates, strict=True), key=lambda pair: (
                -pair[0], pair[1]["source_id"], pair[1]["start"]))
            seen = set()
            for score, c in ranked:
                sid = c["source_id"]
                if sid in seen or (not exact_code and score < MIN_RELEVANCE):
                    continue
                facts = products.get(sid) if c["kind"] == "product" else None
                if c["kind"] == "product" and (facts is None or facts[2] != c["version"]):
                    continue
                citation = f"{c['kind']}:{sid}@{c['version']}#{c['start']}-{c['end']}"
                items.append(Evidence(**{k: c[k] for k in ("kind", "source_id", "title", "category", "excerpt", "start", "end")},
                                      citation=citation, score=round(score, 6), price=facts[0] if facts else None,
                                      stock=facts[1] if facts else None))
                seen.add(sid)
                if len(items) == query.limit:
                    break
        result = RetrievalResult(status="ok" if items else "no_match", index_version=generation, items=items)
        await write_cached(self.cache, key, result.model_dump_json(), 300)
        return result
