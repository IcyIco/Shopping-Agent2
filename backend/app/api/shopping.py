from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.auth import CurrentUser
from app.schemas.catalog import OrderCode, ProductCode, ProductSummary
from app.schemas.shopping import Application, Compare, Compared, Feedback, Preferences, PriceQuote, Quote, SaleAction, SaleStatus
from app.services import shopping
from app.storage.database import get_session

router = APIRouter(tags=["选购与个人中心"])
Database = Annotated[AsyncSession, Depends(get_session)]


async def shopping_error(request: Request, exc: Exception):
    return JSONResponse({"detail": str(exc)}, status_code=404 if isinstance(exc, shopping.Missing) else 409)


@router.post("/compare", summary="按所选顺序对比 2 至 4 件商品")
async def compare(data: Compare, db: Database) -> list[Compared]:
    return await shopping.compare(db, data)


@router.post("/coupons/quote", summary="按当前目录与券规则试算")
async def quote(data: Quote, db: Database) -> PriceQuote:
    return await shopping.quote(db, data)


@router.get("/me/preferences")
async def preferences(user: CurrentUser, db: Database) -> Preferences:
    return await shopping.preferences(db, user.id)


@router.put("/me/preferences")
async def save_preferences(data: Preferences, user: CurrentUser, db: Database) -> Preferences:
    return await shopping.save_preferences(db, user.id, data)


@router.delete("/me/preferences", status_code=204)
async def clear_preferences(user: CurrentUser, db: Database) -> Response:
    await shopping.delete_preferences(db, user.id)
    return Response(status_code=204)


@router.get("/me/favorites")
async def favorites(user: CurrentUser, db: Database) -> list[ProductSummary]:
    return await shopping.favorites(db, user.id)


@router.put("/me/favorites/{code}", status_code=204)
async def favorite(code: ProductCode, user: CurrentUser, db: Database) -> Response:
    await shopping.set_favorite(db, user.id, code, True)
    return Response(status_code=204)


@router.delete("/me/favorites/{code}", status_code=204)
async def unfavorite(code: ProductCode, user: CurrentUser, db: Database) -> Response:
    await shopping.set_favorite(db, user.id, code, False)
    return Response(status_code=204)


@router.get("/orders/{code}/after-sale")
async def sale_status(code: OrderCode, user: CurrentUser, db: Database) -> SaleStatus:
    return await shopping.sale_status(db, user.id, code)


@router.post("/orders/{code}/after-sale")
async def apply(code: OrderCode, data: Application, user: CurrentUser, db: Database) -> SaleStatus:
    return await shopping.apply_sale(db, user.id, code, data)


@router.patch("/orders/{code}/after-sale")
async def progress(code: OrderCode, data: SaleAction, user: CurrentUser, db: Database) -> SaleStatus:
    return await shopping.change_sale(db, user.id, code, data)


@router.put("/sessions/{sid}/messages/{mid}/feedback", status_code=204)
async def feedback(sid: UUID, mid: UUID, data: Feedback, user: CurrentUser, db: Database) -> Response:
    await shopping.feedback(db, user.id, sid, mid, data.rating)
    return Response(status_code=204)
