from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Order, OrderItem
from app.schemas.orders import OrderDetail, OrderLine, OrderPage, OrderPagination, OrderSummary


async def list_orders(db: AsyncSession, user_id: UUID, query: OrderPagination) -> OrderPage:
    owned = Order.user_id == user_id
    total = await db.scalar(select(func.count()).select_from(Order).where(owned))
    offset = (query.page - 1) * query.page_size
    if offset >= total:
        return OrderPage(total=total, page=query.page, page_size=query.page_size, items=[])
    stmt = (select(Order.public_code, Order.status, Order.created_at).where(owned)
            .order_by(Order.created_at.desc(), Order.public_code)
            .offset(offset).limit(query.page_size))
    rows = await db.execute(stmt)
    return OrderPage(total=total, page=query.page, page_size=query.page_size,
                     items=[OrderSummary.model_validate(row) for row in rows])


async def get_order(db: AsyncSession, user_id: UUID, code: str) -> OrderDetail | None:
    stmt = (select(Order, OrderItem).outerjoin(OrderItem, OrderItem.order_id == Order.id)
            .where(Order.user_id == user_id, Order.public_code == code)
            .order_by(OrderItem.product_code, OrderItem.id))
    rows = (await db.execute(stmt)).all()
    if not rows:
        return None
    order = rows[0][0]
    return OrderDetail(public_code=order.public_code, status=order.status, created_at=order.created_at,
                       tracking=order.tracking,
                       items=[OrderLine.model_validate(line) for _, line in rows if line is not None])
