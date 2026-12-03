"""Persist account preferences, saved products and simulated after-sales."""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from alembic import op

revision = "p4_0001"
down_revision = "p1d_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("user_preferences",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("settings", JSONB(), nullable=False))
    op.create_table("favorites",
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_table("after_sales",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("kind", sa.String(12), nullable=False), sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("stage", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("stage IN ('已提交','处理中','已完成','已撤销')", name="ck_after_sales_stage"),
        sa.CheckConstraint("kind IN ('仅退款','退货退款','换货')", name="ck_after_sales_kind"))


def downgrade():
    op.drop_table("after_sales")
    op.drop_table("favorites")
    op.drop_table("user_preferences")
