"""PostgreSQL business schema used by the application and Alembic."""
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Entity:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class Created:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Entity, Created, Base):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)


class Product(Entity, Base):
    __tablename__ = "products"
    __table_args__ = (
        CheckConstraint("price >= 0 AND stock >= 0 AND sales >= 0", name="ck_product_amounts"),
        CheckConstraint(
            "price NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_products_price_finite",
        ),
        CheckConstraint("rating BETWEEN 0 AND 100", name="ck_product_rating"),
        Index("ix_products_category_price_code", "category", "price", "public_code"),
    )
    public_code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(64))
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    stock: Mapped[int]
    sales: Mapped[int]
    rating: Mapped[int]
    tags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    colors: Mapped[list[str]] = mapped_column(JSONB, default=list)
    specifications: Mapped[dict] = mapped_column(JSONB, default=dict)
    description: Mapped[str | None] = mapped_column(Text)
    review_summary: Mapped[str | None] = mapped_column(Text)
    selling_points: Mapped[list] = mapped_column(JSONB, default=list)


class Coupon(Entity, Base):
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint(
            "min_spend NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_coupons_min_spend_finite",
        ),
        CheckConstraint(
            "discount NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_coupons_discount_finite",
        ),
        CheckConstraint("min_spend > 0 AND discount > 0", name="ck_coupon_amounts"),
    )
    public_code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str | None] = mapped_column(String(64))
    min_spend: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    discount: Mapped[Decimal] = mapped_column(Numeric(12, 2))


class Order(Entity, Created, Base):
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_user_created", "user_id", "created_at"),)
    public_code: Mapped[str] = mapped_column(String(32), unique=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    status: Mapped[str] = mapped_column(String(64))
    tracking: Mapped[list] = mapped_column(JSONB, default=list)


class OrderItem(Entity, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint(
            "unit_price NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
            name="ck_order_items_unit_price_finite",
        ),
        CheckConstraint("quantity > 0 AND unit_price >= 0", name="ck_order_item_amounts"),
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    product_id: Mapped[UUID | None] = mapped_column(ForeignKey("products.id", ondelete="SET NULL"))
    product_code: Mapped[str] = mapped_column(String(32))
    product_name: Mapped[str] = mapped_column(String(200))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    quantity: Mapped[int]


class ChatSession(Entity, Created, Base):
    __tablename__ = "sessions"
    __table_args__ = (Index("ix_sessions_user_activity_id", "user_id", "last_active_at", "id"),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    title: Mapped[str | None] = mapped_column(String(200))
    last_active_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Entity, Created, Base):
    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("session_id", "position", name="uq_messages_session_position"),
        CheckConstraint("position > 0", name="ck_message_position"),
        CheckConstraint("role IN ('user','assistant','system','tool')", name="ck_message_role"),
    )
    session_id: Mapped[UUID] = mapped_column(ForeignKey("sessions.id", ondelete="CASCADE"))
    position: Mapped[int]
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)


class UserPreference(Base):
    __tablename__ = "user_preferences"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    settings: Mapped[dict] = mapped_column(JSONB, default=dict)


class Favorite(Created, Base):
    __tablename__ = "favorites"
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    product_id: Mapped[UUID] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)


class AfterSale(Entity, Created, Base):
    __tablename__ = "after_sales"
    __table_args__ = (
        CheckConstraint("stage IN ('已提交','处理中','已完成','已撤销')", name="ck_after_sales_stage"),
        CheckConstraint("kind IN ('仅退款','退货退款','换货')", name="ck_after_sales_kind"),
    )
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), unique=True)
    kind: Mapped[str] = mapped_column(String(12))
    reason: Mapped[str] = mapped_column(String(300))
    stage: Mapped[str] = mapped_column(String(12))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
