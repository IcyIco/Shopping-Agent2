"""Require finite amounts on all four monetary columns."""

from alembic import op

revision = "p1a_0002"
down_revision = "p1a_0001"
branch_labels = None
depends_on = None

AMOUNT_COLUMNS = (
    ("products", "price"),
    ("coupons", "min_spend"),
    ("coupons", "discount"),
    ("order_items", "unit_price"),
)


def upgrade() -> None:
    for table, column in AMOUNT_COLUMNS:
        op.create_check_constraint(
            f"ck_{table}_{column}_finite", table,
            f"{column} NOT IN ('NaN'::numeric, 'Infinity'::numeric, '-Infinity'::numeric)",
        )


def downgrade() -> None:
    for table, column in reversed(AMOUNT_COLUMNS):
        op.drop_constraint(f"ck_{table}_{column}_finite", table, type_="check")
