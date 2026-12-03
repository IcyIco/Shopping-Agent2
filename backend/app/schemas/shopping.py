from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.schemas.catalog import CatalogModel, Category, CouponCode, CouponData, Label, ProductCode, ProductDetail, QueryMoney


class Preferences(CatalogModel):
    categories: list[Category] = Field(default_factory=list, max_length=6)
    brands: list[Label] = Field(default_factory=list, max_length=12)
    budget: QueryMoney | None = None
    note: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def distinct_categories(self):
        if len(set(self.categories)) != len(self.categories):
            raise ValueError("类目重复")
        if len({s.casefold() for s in self.brands}) != len(self.brands):
            raise ValueError("品牌重复")
        return self


class Compare(CatalogModel):
    ids: list[ProductCode] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def distinct_ids(self):
        if len(set(self.ids)) != len(self.ids):
            raise ValueError("请选择不同商品")
        return self


class Compared(CatalogModel):
    product: ProductDetail
    strengths: list[str]
    considerations: list[str]


class Quote(CatalogModel):
    product_id: ProductCode
    quantity: int = Field(default=1, ge=1, le=99)
    coupons: list[CouponCode] | None = Field(default=None, max_length=2)

    @model_validator(mode="after")
    def distinct_coupons(self):
        if self.coupons and len(set(self.coupons)) != len(self.coupons):
            raise ValueError("同一张券只能使用一次")
        return self


class PriceQuote(CatalogModel):
    product_id: str
    quantity: int
    unit_price: str
    subtotal: str
    discount: str
    payable: str
    applied: list[CouponData]
    eligible: list[CouponData]


class Application(CatalogModel):
    kind: Literal["仅退款","退货退款","换货"]
    reason: str = Field(min_length=1, max_length=300)


class SaleAction(CatalogModel):
    action: Literal["advance","cancel"]
    expected_stage: Literal["已提交","处理中"]


class SaleView(CatalogModel):
    id: UUID
    kind: str
    reason: str
    stage: str
    created_at: datetime
    updated_at: datetime


class SaleStatus(CatalogModel):
    order_id: str
    available: list[str]
    case: SaleView | None


class Feedback(CatalogModel):
    rating: Literal["useful","unhelpful"] | None
