"""One Qdrant collection per published corpus. Readers pin the concrete generation."""
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx
from sqlalchemy import select

from app.models import Product
from app.retrieval.corpus import (INDEX_FORMAT, chunks, digest, load_knowledge, passage, product_source,
                                  product_version, sparse, token_counts)
from app.retrieval.models import EMBED_VERSION, MODEL_VERSION, RetrievalUnavailable


class VectorIndex:
    def __init__(self, client: httpx.AsyncClient, alias: str):
        self.client = client
        self.alias = alias

    async def request(self, method, path, body=None):
        try:
            response = await self.client.request(method, path, json=body)
            response.raise_for_status()
            return response.json()["result"]
        except httpx.HTTPError as exc:
            raise RetrievalUnavailable("Qdrant 请求失败") from exc

    async def current(self):
        entries = (await self.request("GET", "/aliases"))["aliases"]
        return next((row["collection_name"] for row in entries if row["alias_name"] == self.alias), None)

    async def candidates(self, generation, vector, words, filters, limit):
        branches = [{"query": vector, "using": "dense", "filter": filters, "limit": limit * 2}]
        if words["indices"]:
            branches.append({"query": words, "using": "bm25", "filter": filters, "limit": limit * 2})
        query = {"prefetch": branches, "query": {"fusion": "rrf"}, "limit": limit, "with_payload": True}
        data = await self.request("POST", f"/collections/{generation}/points/query", query)
        return [point["payload"] for point in data["points"]]


async def build_index(sessions, index, models, knowledge=None):
    async with sessions() as db:
        stmt = select(Product, product_version()).order_by(Product.public_code)
        products = [product_source(row, version) for row, version in await db.execute(stmt)]
    if not products:
        raise ValueError("请先向目标环境导入商城种子数据")
    articles = load_knowledge() if knowledge is None else knowledge
    sources = products + sorted(articles, key=lambda s: s.source_id)
    fingerprint = digest([INDEX_FORMAT, MODEL_VERSION, [(s.source_id, s.version) for s in sources]])[:24]
    prefix = f"{index.alias}_{fingerprint}_"
    payloads = [chunk for source in sources for chunk in chunks(source)]
    old = await index.current()
    report = dict(products=len(products), knowledge=len(articles), chunks=len(payloads))
    if old and old.startswith(prefix):
        count = await index.request("POST", f"/collections/{old}/points/count", {"exact": True})
        if count["count"] == len(payloads):
            return dict(report, generation=old, rebuilt=False, embedded=0, reused=len(payloads))
    name = prefix + uuid4().hex[:12]
    await index.request("PUT", f"/collections/{name}", {
        "vectors": {"dense": {"size": 512, "distance": "Cosine"}}, "sparse_vectors": {"bm25": {"modifier": "idf"}}})
    try:
        embedded = await _fill_collection(index, name, old, payloads, models)
    except Exception:
        # Publication has not been attempted yet, so readers cannot be using this staging collection.
        try:
            await index.request("DELETE", f"/collections/{name}")
        except RetrievalUnavailable:
            pass
        raise
    actions = [{"delete_alias": {"alias_name": index.alias}}] if old else []
    actions.append({"create_alias": {"alias_name": index.alias, "collection_name": name}})
    await index.request("POST", "/collections/aliases", {"actions": actions})
    return dict(report, generation=name, rebuilt=True, embedded=embedded, reused=len(payloads)-embedded)


async def _fill_collection(index, name, old, payloads, models):
    embedded = 0
    counts = [token_counts(passage(p)) for p in payloads]
    avg = sum(sum(c.values()) for c in counts) / len(counts)
    for start in range(0, len(payloads), 8):
        batch = payloads[start:start+8]
        ids = [str(uuid5(NAMESPACE_URL, f"shopping/{p['kind']}/{p['source_id']}/{p['start']}")) for p in batch]
        texts = [passage(p) for p in batch]
        keys = [digest([EMBED_VERSION, text]) for text in texts]
        known = {}
        if old:
            previous = await index.request("POST", f"/collections/{old}/points", {
                "ids": ids, "with_payload": ["embedding_key"], "with_vector": ["dense"]})
            known = {p["payload"].get("embedding_key"): p["vector"]["dense"] for p in previous}
        missing = [i for i, key in enumerate(keys) if key not in known]
        if missing:
            vectors = await models.embeddings([texts[i] for i in missing])
            known.update((keys[i], vector) for i, vector in zip(missing, vectors, strict=True))
            embedded += len(missing)
        points = []
        for offset, (point_id, payload, key) in enumerate(zip(ids, batch, keys, strict=True)):
            points.append({"id": point_id, "payload": {**payload, "embedding_key": key},
                           "vector": {"dense": known[key], "bm25": sparse(counts[start+offset], avg)}})
        await index.request("PUT", f"/collections/{name}/points?wait=true", {"points": points})
    stored = await index.request("POST", f"/collections/{name}/points/count", {"exact": True})
    if stored["count"] != len(payloads):
        raise RetrievalUnavailable("索引片段数量校验失败")
    return embedded
