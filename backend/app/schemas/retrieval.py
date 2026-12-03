from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.catalog import CatalogModel, Category, Money, QueryMoney


class RetrievalQuery(CatalogModel):
    query: str = Field(min_length=1, max_length=240)
    kind: Literal["all", "product", "knowledge"] = "all"
    category: Category | None = None
    min_price: QueryMoney | None = None
    max_price: QueryMoney | None = None
    limit: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def consistent_filters(self):
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("最低价超过最高价")
        if self.kind == "knowledge" and (self.min_price is not None or self.max_price is not None):
            raise ValueError("价格筛选仅适用于商品")
        return self


class Evidence(BaseModel):
    kind: Literal["product", "knowledge"]
    source_id: str
    title: str
    category: str | None
    citation: str
    excerpt: str
    start: int
    end: int
    score: float
    price: Money | None = None
    stock: int | None = None


class RetrievalResult(BaseModel):
    status: Literal["ok", "no_match"]
    index_version: str
    cache_hit: bool = False
    items: list[Evidence]
