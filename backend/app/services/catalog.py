"""Public catalog queries shared by HTTP and future agent callers."""
import re
from decimal import Decimal

from sqlalchemy import and_, literal, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.models import Coupon, Product
from app.storage.cache import read_cached, write_cached
from app.schemas.catalog import (
    CouponData, CouponLookup, CouponResult, ProductDetail, ProductSummary, Search, SearchResult,
)


async def search_products(db: AsyncSession, query: Search) -> SearchResult:
    keyword = (query.keyword or "").casefold()
    exact = False
    categories = {query.category.casefold()} if query.category else set()
    terms = []
    if keyword:
        # Resolve names and split compound keywords against the entire catalog, even with filters.
        vocabulary = (await db.execute(select(Product.public_code, Product.name, Product.category, Product.tags))).all()
        exact = any(keyword in (code.casefold(), name.casefold()) for code, name, _, _ in vocabulary)
        if not exact:
            known_categories = {row.category.casefold() for row in vocabulary}
            labels = known_categories | {tag.casefold() for row in vocabulary for tag in row.tags if tag}
            alternatives = "|".join(re.escape(label) for label in sorted(labels, key=lambda s: (-len(s), s)))
            parts = re.split(f"({alternatives})", keyword) if alternatives else [keyword]
            for part in parts:
                for word in part.split():
                    if word in known_categories:
                        categories.add(word)
                    else:
                        terms.append(word)
    terms.extend(tag.casefold() for tag in query.tags)
    patterns = []
    for term in terms:
        left = r"(?<![a-z0-9])" if term[0].isascii() and term[0].isalnum() else ""
        right = r"(?![a-z0-9])" if term[-1].isascii() and term[-1].isalnum() else ""
        patterns.append(re.compile(left + re.escape(term) + right))

    price_checks = []
    if query.min_price is not None:
        price_checks.append(Product.price >= query.min_price)
    if query.max_price is not None:
        price_checks.append(Product.price <= query.max_price)
    in_budget = and_(*price_checks) if price_checks else literal(True)
    stmt = select(Product, in_budget).options(load_only(
        Product.public_code, Product.name, Product.category, Product.price, Product.stock,
        Product.sales, Product.rating, Product.tags, Product.colors,
    ))
    for category in categories:
        stmt = stmt.where(Product.category == category)
    if query.spec:
        stmt = stmt.where(Product.specifications.contains(dict(s.split("=", 1) for s in query.spec)))
    sort_keys = {
        "price_asc": (Product.price,), "price_desc": (Product.price.desc(),),
        "sales_desc": (Product.sales.desc(), Product.price),
        "rating_desc": (Product.rating.desc(), Product.price),
    }
    stmt = stmt.order_by(*sort_keys[query.sort], Product.public_code)
    offset = (query.page - 1) * query.page_size
    total, found_before_budget = 0, False
    items = []
    for product, affordable in await db.execute(stmt):
        if exact and keyword not in (product.name.casefold(), product.public_code.casefold()):
            continue
        searchable = " ".join([product.public_code, product.name, *product.tags]).casefold()
        if not all(pattern.search(searchable) for pattern in patterns):
            continue
        found_before_budget = True
        if affordable:
            if offset <= total < offset + query.page_size:
                items.append(ProductSummary.model_validate(product))
            total += 1
    status = "ok" if total else ("budget_mismatch" if found_before_budget else "no_match")
    return SearchResult(status=status, total=total, page=query.page, page_size=query.page_size, items=items)


async def get_product_detail(db: AsyncSession, public_code: str, cache=None) -> ProductDetail | None:
    condition = Product.public_code == public_code
    version = literal_column("xmin::text")
    if cache is not None:
        identity = (await db.execute(select(Product.id, version).where(condition))).one_or_none()
        if identity is None:
            return None
        key = f"shopping:product:{identity[0]}:{identity[1]}"
        cached = await read_cached(cache, key, ProductDetail.model_validate_json)
        if cached is not None:
            return cached
    row = (await db.execute(select(Product, version).where(condition))).one_or_none()
    if row is None:
        return None
    product, current_version = row
    detail = ProductDetail.model_validate(product)
    await write_cached(cache, f"shopping:product:{product.id}:{current_version}", detail.model_dump_json(), 300)
    return detail


async def list_coupons(db: AsyncSession, query: CouponLookup) -> list[CouponResult]:
    stmt = select(Coupon).order_by(Coupon.min_spend, Coupon.public_code)
    if query.category:
        stmt = stmt.where(or_(Coupon.category.is_(None), Coupon.category == query.category))
    if query.eligible_only:
        stmt = stmt.where(Coupon.min_spend <= query.amount)
    result = []
    for coupon in await db.scalars(stmt):
        data = CouponData.model_validate(coupon).model_dump()
        if query.amount is not None:
            data.update(amount=query.amount, eligible=query.amount >= coupon.min_spend,
                        shortfall=max(Decimal("0.00"), coupon.min_spend - query.amount))
        result.append(CouponResult(**data))
    return result
