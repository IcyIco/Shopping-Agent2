"""Canonical text, evidence offsets and BM25 sparse weights shared by indexing and retrieval."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
from zlib import crc32

from sqlalchemy import Text, cast, func

from app.core.config import PROJECT_ROOT
from app.models import Product
from app.schemas.catalog import CatalogModel, Category
from pydantic import Field

KNOWLEDGE = PROJECT_ROOT / "data/knowledge/store.json"
INDEX_FORMAT = "p2-v2-window180-overlap32-bm25-1.2-0.75"


def clean(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def digest(value) -> str:
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def product_version():
    # Hash the indexed facts in PostgreSQL so a query need not transfer every description.
    fields = [Product.public_code, Product.name, Product.category, Product.tags, Product.colors,
              Product.specifications, Product.description, Product.review_summary, Product.selling_points]
    return func.md5(cast(func.jsonb_build_array(*fields), Text))


class Article(CatalogModel):
    id: str = Field(pattern=r"^K[0-9]{3,}$")
    title: str = Field(min_length=1, max_length=120)
    category: Category | None
    body: str = Field(min_length=1)


@dataclass(frozen=True)
class Source:
    kind: str
    source_id: str
    title: str
    category: str | None
    body: str
    version: str


def load_knowledge(path: Path = KNOWLEDGE) -> list[Source]:
    sources, ids, bodies = [], set(), set()
    for raw in json.loads(path.read_text(encoding="utf-8-sig")):
        article = Article.model_validate(raw)
        body, title = clean(article.body), clean(article.title)
        if not body or not title or article.id in ids or body in bodies:
            raise ValueError(f"empty or duplicate knowledge source: {article.id}")
        ids.add(article.id)
        bodies.add(body)
        sources.append(Source("knowledge", article.id, title, article.category, body,
                              digest([article.id, title, article.category, body])))
    if not sources:
        raise ValueError("empty knowledge corpus")
    return sources


def product_source(row: Product, version: str) -> Source:
    specs = "；".join(f"{k}：{v}" for k, v in sorted(row.specifications.items()))
    pieces = [f"{row.public_code} {row.name} {row.category}", " ".join(row.tags + row.colors), specs,
              row.description, row.review_summary]
    pieces.extend(f"{p['title']} {p['text']}" for p in row.selling_points)
    return Source("product", row.public_code, row.name, row.category, clean(" ".join(p for p in pieces if p)), version)


def chunks(source: Source, size=180, overlap=32):
    if not 0 <= overlap < size:
        raise ValueError("invalid overlap")
    start = 0
    while start < len(source.body):
        end = min(start + size, len(source.body))
        yield dict(kind=source.kind, source_id=source.source_id, version=source.version, title=source.title,
                   category=source.category, start=start, end=end, excerpt=source.body[start:end])
        if end == len(source.body):
            break
        start = end - overlap


def passage(chunk):
    return f"{chunk['source_id']} {chunk['title']} {chunk['excerpt']}"


def token_counts(text):
    terms = []
    for block in re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", clean(text).casefold()):
        if block.isascii():
            terms.append(block)
        else:
            terms.extend(block)
            terms.extend(block[i:i+2] for i in range(len(block) - 1))
    return Counter(crc32(term.encode()) for term in terms)


def sparse(counts, average_length=None):
    indices = sorted(counts)
    if average_length is None:
        values = [1.] * len(indices)
    else:
        length = sum(counts.values())
        norm = 1.2 * (0.25 + 0.75 * length / average_length)
        values = [2.2 * counts[i] / (counts[i] + norm) for i in indices]
    return {"indices": indices, "values": values}
