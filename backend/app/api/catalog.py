from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.catalog import CouponLookup, CouponResult, ProductCode, ProductDetail, Search, SearchResult
from app.services import catalog
from app.storage.database import get_session

router = APIRouter(tags=["商城"])
Database = Annotated[AsyncSession, Depends(get_session)]


@router.get("/products", summary="搜索、筛选和分页浏览商品")
async def products(query: Annotated[Search, Query()], db: Database) -> SearchResult:
    return await catalog.search_products(db, query)


@router.get("/products/{product_id}", summary="读取商品详情", responses={404: {"description": "商品不存在"}})
async def detail(product_id: ProductCode, db: Database, request: Request) -> ProductDetail:
    product = await catalog.get_product_detail(db, product_id, getattr(request.app.state, "cache", None))
    if product is None:
        raise HTTPException(404, detail="商品编号不存在")
    return product


@router.get("/coupons", response_model_exclude_none=False, summary="查询优惠券、门槛及差额")
async def coupons(query: Annotated[CouponLookup, Query()], db: Database) -> list[CouponResult]:
    return await catalog.list_coupons(db, query)
