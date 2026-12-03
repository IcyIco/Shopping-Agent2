from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.catalog import Money


class OrderPagination(BaseModel):
    model_config = ConfigDict(extra="forbid")
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)


class OrderSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str = Field(validation_alias="public_code")
    status: str
    created_at: datetime


class OrderPage(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[OrderSummary]


class OrderLine(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    product_code: str
    product_name: str
    unit_price: Money
    quantity: int


class TrackingEvent(BaseModel):
    time: str
    detail: str


class OrderDetail(OrderSummary):
    tracking: list[TrackingEvent]
    items: list[OrderLine]
