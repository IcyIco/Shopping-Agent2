"""Personal shopping and order-scoped, simulated after-sales."""
from decimal import Decimal

from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert

from app.models import AfterSale, ChatSession, Coupon, Favorite, Message, Order, Product, UserPreference
from app.schemas.catalog import CouponData, ProductDetail, ProductSummary
from app.schemas.shopping import Compared, Preferences, PriceQuote, SaleStatus, SaleView


class Missing(LookupError):
    pass


class Conflict(ValueError):
    pass


async def preferences(db, uid):
    row = await db.get(UserPreference, uid)
    return Preferences.model_validate(row.settings if row else {})


async def save_preferences(db, uid, data):
    values = data.model_dump(mode="json")
    async with db.begin():
        stmt = insert(UserPreference).values(user_id=uid, settings=values)
        await db.execute(stmt.on_conflict_do_update(index_elements=[UserPreference.user_id], set_={"settings": values}))
    return data


async def delete_preferences(db, uid):
    async with db.begin():
        await db.execute(delete(UserPreference).where(UserPreference.user_id == uid))


async def favorites(db, uid, limit=None):
    stmt = (select(Product).join(Favorite, Favorite.product_id == Product.id).where(Favorite.user_id == uid)
            .order_by(Favorite.created_at.desc(), Product.public_code))
    if limit is not None:
        stmt = stmt.limit(limit)
    return [ProductSummary.model_validate(p) for p in await db.scalars(stmt)]


async def set_favorite(db, uid, code, enabled):
    async with db.begin():
        pid = await db.scalar(select(Product.id).where(Product.public_code == code))
        if pid is None:
            raise Missing("商品不存在")
        if enabled:
            await db.execute(insert(Favorite).values(user_id=uid, product_id=pid).on_conflict_do_nothing())
        else:
            await db.execute(delete(Favorite).where(Favorite.user_id == uid, Favorite.product_id == pid))


async def user_memory(factory, uid):
    async with factory() as db:
        preferences_data = (await preferences(db, uid)).model_dump(mode="json", exclude_defaults=True)
        saved = [{"id": p.id, "name": p.name} for p in await favorites(db, uid, 12)]
    return {"preferences": preferences_data, "favorites": saved} if preferences_data or saved else {}


async def compare(db, data):
    rows = {p.public_code: p for p in await db.scalars(select(Product).where(Product.public_code.in_(data.ids)))}
    if len(rows) != len(data.ids):
        raise Missing("对比商品不存在")
    cheapest = min(p.price for p in rows.values())
    expensive = max(p.price for p in rows.values())
    results = []
    for code in data.ids:
        p = rows[code]
        good = [s["text"] for s in p.selling_points[:2]]
        tradeoffs = [p.review_summary] if p.review_summary else []
        if cheapest < expensive and p.price == cheapest:
            good.insert(0, "本组中价格最低")
        if p.price > cheapest:
            tradeoffs.insert(0, f"比本组最低价高 {p.price-cheapest:.2f} 元")
        if p.stock == 0:
            tradeoffs.insert(0, "当前无库存")
        results.append(Compared(product=ProductDetail.model_validate(p), strengths=good, considerations=tradeoffs))
    return results


async def quote(db, data):
    p = await db.scalar(select(Product).where(Product.public_code == data.product_id))
    if p is None:
        raise Missing("商品不存在")
    subtotal = p.price * data.quantity
    eligible = list(await db.scalars(select(Coupon).where(
        Coupon.min_spend <= subtotal, (Coupon.category.is_(None) | (Coupon.category == p.category))
    ).order_by(Coupon.discount.desc(), Coupon.public_code)))
    if data.coupons is None:
        groups = {}
        for c in eligible:
            groups.setdefault(c.category, c)
        chosen = list(groups.values())
    else:
        lookup = {c.public_code: c for c in eligible}
        if any(code not in lookup for code in data.coupons):
            raise Conflict("所选券不满足类目或金额门槛")
        chosen = [lookup[code] for code in data.coupons]
        if len({c.category for c in chosen}) != len(chosen):
            raise Conflict("每组优惠券最多使用一张")
    discount = min(subtotal, sum((c.discount for c in chosen), Decimal("0.00")))
    return PriceQuote(product_id=p.public_code, quantity=data.quantity, unit_price=f"{p.price:.2f}",
                      subtotal=f"{subtotal:.2f}", discount=f"{discount:.2f}", payable=f"{subtotal-discount:.2f}",
                      applied=[CouponData.model_validate(c) for c in chosen], eligible=[CouponData.model_validate(c) for c in eligible])


async def _order(db, uid, code, lock=False):
    stmt = select(Order).where(Order.user_id == uid, Order.public_code == code)
    order = await db.scalar(stmt.with_for_update() if lock else stmt)
    if order is None:
        raise Missing("订单不存在")
    case = await db.scalar(select(AfterSale).where(AfterSale.order_id == order.id))
    kinds = [] if order.status == "已取消" else ["仅退款"]
    if order.status == "已签收":
        kinds += ["退货退款", "换货"]
    return order, case, kinds


def _status(code, case, kinds):
    return SaleStatus(order_id=code, available=kinds if case is None or case.stage == "已撤销" else [],
                      case=SaleView.model_validate(case) if case else None)


async def sale_status(db, uid, code):
    _, case, kinds = await _order(db, uid, code)
    return _status(code, case, kinds)


async def apply_sale(db, uid, code, data):
    async with db.begin():
        order, case, kinds = await _order(db, uid, code, True)
        if data.kind not in kinds:
            raise Conflict("当前订单状态不支持此售后类型")
        if case is not None and case.stage != "已撤销":
            if case.kind == data.kind and case.reason == data.reason:
                return _status(code, case, kinds)
            raise Conflict("该订单已有售后申请")
        if case is None:
            case = AfterSale(order_id=order.id)
            db.add(case)
        else:
            case.created_at = func.now()
        case.kind, case.reason, case.stage, case.updated_at = data.kind, data.reason, "已提交", func.now()
        await db.flush()
        await db.refresh(case)
        return _status(code, case, kinds)


async def change_sale(db, uid, code, data):
    async with db.begin():
        _, case, kinds = await _order(db, uid, code, True)
        if case is None:
            raise Missing("售后申请不存在")
        if case.stage != data.expected_stage:
            raise Conflict("进度已变更，请刷新后重试")
        case.stage = "已撤销" if data.action == "cancel" else {"已提交": "处理中", "处理中": "已完成"}[case.stage]
        case.updated_at = func.now()
        await db.flush()
        await db.refresh(case)
        return _status(code, case, kinds)


async def feedback(db, uid, sid, mid, rating):
    async with db.begin():
        owned = select(ChatSession.id).where(ChatSession.user_id == uid, ChatSession.id == sid)
        stmt = (select(Message).where(Message.id == mid, Message.session_id.in_(owned), Message.role == "assistant",
                                      Message.content.is_not(None)).with_for_update())
        msg = await db.scalar(stmt)
        if msg is None:
            raise Missing("回答不存在")
        msg.payload = {**msg.payload, "feedback": rating}
