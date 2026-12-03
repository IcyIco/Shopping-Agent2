from decimal import Decimal
from typing import Annotated, Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, PlainSerializer, field_validator, model_validator

Category = Literal["耳机", "键盘", "鼠标", "背包", "水杯", "充电宝"]
ProductCode = Annotated[str, Field(pattern=r"^P[0-9]{3,8}$")]
CouponCode = Annotated[str, Field(pattern=r"^C[0-9]{3,8}$")]
OrderCode = Annotated[str, Field(pattern=r"^TB[0-9]{4,12}$")]
Money = Annotated[
    Decimal, Field(ge=0, allow_inf_nan=False, max_digits=12, decimal_places=2),
    PlainSerializer(lambda value: format(value, ".2f"), return_type=str, when_used="json"),
]
PositiveMoney = Annotated[Money, Field(gt=0)]
QueryMoney = Annotated[Money, Field(le=1000000)]
Label = Annotated[str, Field(min_length=1, max_length=70)]


class CatalogModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, from_attributes=True)


class Search(CatalogModel):
    category: Label | None = None
    keyword: Label | None = None
    min_price: QueryMoney | None = None
    max_price: QueryMoney | None = None
    tags: list[Label] = Field(default_factory=list, max_length=6)
    spec: list[str] = Field(default_factory=list, max_length=12, description="可重复传入：规格名=值")
    sort: Literal["price_asc", "price_desc", "sales_desc", "rating_desc"] = "price_asc"
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=6, ge=1, le=100)

    @field_validator("spec")
    @classmethod
    def validate_specs(cls, filters: list[str]) -> list[str]:
        keys = set()
        result = []
        for item in filters:
            key, sep, value = item.partition("=")
            key, value = key.strip(), value.strip()
            if not sep or not key or not value or key in keys or len(item) > 150:
                raise ValueError("规格须为不重复的 规格名=值")
            keys.add(key)
            result.append(f"{key}={value}")
        return result

    @model_validator(mode="after")
    def check_range(self):
        if self.min_price is not None and self.max_price is not None and self.min_price > self.max_price:
            raise ValueError("最低价应小于或等于最高价")
        return self


class CouponLookup(CatalogModel):
    category: Category | None = None
    amount: QueryMoney | None = None
    eligible_only: bool = False

    @model_validator(mode="after")
    def check_amount(self):
        if self.eligible_only and self.amount is None:
            raise ValueError("仅查可用券时必须提供消费金额")
        return self


class ProductSummary(CatalogModel):
    id: ProductCode = Field(validation_alias=AliasChoices("public_code", "id"))
    name: Annotated[str, Field(min_length=1, max_length=200)]
    category: Category
    price: Money
    stock: int = Field(ge=0)
    sales: int = Field(ge=0)
    rating: int = Field(ge=0, le=100)
    tags: list[Label]
    colors: list[Label]


class SellingPoint(CatalogModel):
    title: Label
    text: str = Field(min_length=1)
    image: str = Field(pattern=r"^/media/catalog/[a-z0-9_-]+\.png$")
    alt: str = Field(min_length=1)


class ProductContent(CatalogModel):
    specifications: dict[Label, Label]
    description: str = Field(min_length=1)
    review_summary: str = Field(min_length=1)
    selling_points: list[SellingPoint] = Field(min_length=1)


class ProductDetail(ProductSummary):
    specifications: dict[str, str]
    description: str | None
    review_summary: str | None
    selling_points: list[SellingPoint]


class SearchResult(CatalogModel):
    status: Literal["ok", "no_match", "budget_mismatch"]
    total: int
    page: int
    page_size: int
    items: list[ProductSummary]


class CouponData(CatalogModel):
    id: CouponCode = Field(validation_alias=AliasChoices("public_code", "id"))
    name: Label
    category: Category | None
    min_spend: PositiveMoney
    discount: PositiveMoney


class CouponResult(CouponData):
    amount: Money | None = None
    eligible: bool | None = None
    shortfall: Money | None = None
