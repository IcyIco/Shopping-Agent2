from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import CurrentUser
from app.schemas.catalog import OrderCode
from app.schemas.orders import OrderDetail, OrderPage, OrderPagination
from app.services.orders import get_order, list_orders
from app.storage.database import get_session

router = APIRouter(prefix="/orders", tags=["我的订单"])
Database = Annotated[AsyncSession, Depends(get_session)]


@router.get("")
async def orders(user: CurrentUser, db: Database, query: Annotated[OrderPagination, Query()]) -> OrderPage:
    return await list_orders(db, user.id, query)


@router.get("/{order_id}")
async def detail(order_id: OrderCode, user: CurrentUser, db: Database) -> OrderDetail:
    order = await get_order(db, user.id, order_id)
    if order is None:
        raise HTTPException(404, "订单不存在")
    return order
