from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request

from app.retrieval.models import RetrievalUnavailable
from app.schemas.retrieval import RetrievalQuery, RetrievalResult

router = APIRouter(tags=["知识检索"])


@router.get("/retrieval", summary="检索商品与商城知识并返回可引用的原文",
            responses={503: {"description": "索引尚未发布、向量库或模型暂时不可用"}})
async def retrieve(query: Annotated[RetrievalQuery, Query()], request: Request) -> RetrievalResult:
    try:
        return await request.app.state.retrieval.search(query)
    except RetrievalUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
