"""Import the independent Phase I snapshot or the complete teaching catalog."""
import argparse
import asyncio
import json
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from argon2 import PasswordHasher
from pydantic import SecretStr, TypeAdapter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import PROJECT_ROOT, Settings, load_test_settings
from app.models import Coupon, Order, OrderItem, Product, User
from app.schemas.catalog import (
    CatalogModel, CouponData, Label, OrderCode, ProductCode, ProductContent, ProductSummary,
)
from app.storage.database import create_database


class SeedProduct(ProductSummary, ProductContent):
    pass


class TrackingEvent(CatalogModel):
    time: Label
    detail: Label


class SourceOrder(CatalogModel):
    id: OrderCode
    product_id: ProductCode
    status: Label
    tracking: list[TrackingEvent]


@dataclass
class CatalogSeed:
    products: list[SeedProduct]
    coupons: list[CouponData]
    orders: list[SourceOrder]


# Ownership and quantity are teaching assumptions, not facts from Phase I.
ORDER_OWNERS = {
    "TB1001": "demo_a", "TB1002": "demo_b", "TB1003": "demo_a",
    "TB1004": "demo_b", "TB1005": "demo_a",
}


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)


def load_seed(dataset: str, directory: Path = PROJECT_ROOT / "data" / "seed") -> CatalogSeed:
    if dataset not in {"original", "full"}:
        raise ValueError("unknown seed dataset")
    original = directory / "original"
    base = TypeAdapter(list[ProductSummary]).validate_python(read_json(original / "products.json"))
    details = TypeAdapter(dict[ProductCode, ProductContent]).validate_python(
        read_json(directory / "original_details.json")
    )
    if set(details) != {p.id for p in base}:
        raise ValueError("original detail codes differ from the original product codes")
    products = [
        SeedProduct(**p.model_dump(), **details[p.id].model_dump()) for p in base
    ]
    if dataset == "full":
        for asset in ("headphones", "keyboard", "mouse", "backpack", "bottle", "powerbank"):
            path = directory / "expanded" / f"{asset}.json"
            products.extend(TypeAdapter(list[SeedProduct]).validate_python(read_json(path)))
    coupons = TypeAdapter(list[CouponData]).validate_python(read_json(original / "coupons.json"))
    orders = TypeAdapter(list[SourceOrder]).validate_python(read_json(original / "orders.json"))
    for records in (products, coupons, orders):
        if len({row.id for row in records}) != len(records):
            raise ValueError("duplicate public code in seed data")
    base_ids = {p.id for p in base}
    if any(o.product_id not in base_ids for o in orders):
        raise ValueError("order references an unknown original product")
    if {o.id for o in orders} != ORDER_OWNERS.keys():
        raise ValueError("order ownership mapping differs from input")
    return CatalogSeed(products, coupons, orders)


def seed_id(table: str, key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"urn:shopping-agent:seed:{table}:{key}")


async def insert_rows(db: AsyncSession, model, rows: list[dict]) -> int:
    if not rows:
        return 0
    # Both primary-key and natural-key conflicts must be checked. A matching row is a safe retry.
    stmt = insert(model).values(rows).on_conflict_do_nothing().returning(model.id)
    added = set((await db.scalars(stmt)).all())
    skipped = {r["id"]: r for r in rows if r["id"] not in added}
    if skipped:
        existing = {r.id: r for r in await db.scalars(select(model).where(model.id.in_(skipped)))}
        for key, values in skipped.items():
            row = existing.get(key)
            if row is None or any(getattr(row, k) != v for k, v in values.items() if k != "password_hash"):
                raise ValueError(f"seed conflict in {model.__tablename__}: {values.get('public_code', key)}")
    return len(added)


async def import_seed(db: AsyncSession, seed: CatalogSeed, passwords: dict[str, SecretStr | None]) -> dict[str, int]:
    """Commit the complete batch or roll it back, including users and order snapshots."""
    async with db.begin():
        users = []
        for name in sorted(set(ORDER_OWNERS.values())):
            key = seed_id("users", name)
            existing = await db.get(User, key)
            if existing is not None:
                if existing.username != name:
                    raise ValueError(f"seed user conflict: {name}")
                continue
            secret = passwords.get(name)
            if secret is None or not secret.get_secret_value().strip():
                raise ValueError(f"set SEED_{name.upper()}_PASSWORD for first import")
            hashed = await asyncio.to_thread(PasswordHasher().hash, secret.get_secret_value())
            users.append(dict(id=key, username=name, password_hash=hashed))

        counts = {"users": await insert_rows(db, User, users)}
        for model, records in ((Product, seed.products), (Coupon, seed.coupons)):
            rows = [
                dict(id=seed_id(model.__tablename__, row.id), public_code=row.id,
                     **row.model_dump(exclude={"id"})) for row in records
            ]
            counts[model.__tablename__] = await insert_rows(db, model, rows)

        products = {p.id: p for p in seed.products}
        orders, lines = [], []
        for source in seed.orders:
            key = seed_id("orders", source.id)
            p = products[source.product_id]
            orders.append(dict(id=key, public_code=source.id, user_id=seed_id("users", ORDER_OWNERS[source.id]),
                               status=source.status, tracking=[event.model_dump() for event in source.tracking]))
            lines.append(dict(id=seed_id("order_items", source.id), order_id=key,
                              product_id=seed_id("products", p.id), product_code=p.id,
                              product_name=p.name, unit_price=p.price, quantity=1))
        counts["orders"] = await insert_rows(db, Order, orders)
        counts["order_items"] = await insert_rows(db, OrderItem, lines)
    return counts


async def main(dataset: str, env: str):
    config = load_test_settings() if env == "test" else Settings()
    if env == "development" and config.app_env != "development":
        raise ValueError("expected the development configuration")
    seed = load_seed(dataset)
    engine, sessions = create_database(config)
    try:
        async with sessions() as db:
            counts = await import_seed(db, seed, {"demo_a": config.seed_demo_a_password,
                                                 "demo_b": config.seed_demo_b_password})
            print(json.dumps({"dataset": dataset, "inserted": counts}))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, choices=["original", "full"])
    parser.add_argument("--env", required=True, choices=["development", "test"])
    args = parser.parse_args()
    asyncio.run(main(args.dataset, args.env))
