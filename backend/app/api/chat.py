from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import StreamingResponse

from app.agent.chat import Busy
from app.agent.protocol import ChatInput
from app.agent.workflow import compact
from app.api.auth import CurrentUser
from app.api.rate_limit import check_chat_limit

router = APIRouter(prefix="/chat", tags=["导购对话"], responses={401: {"description": "需要登录"}})


@router.post("/stream", summary="在本人会话中开始一轮 SSE 对话", response_class=StreamingResponse,
             responses={200: {"content": {"text/event-stream": {}}}, 404: {"description": "会话不存在"},
                        409: {"description": "该会话上一轮仍在运行"}})
async def stream(data: ChatInput, user: CurrentUser, request: Request):
    await check_chat_limit(request.app.state.cache, user.id, request.app.state.chat_limit)
    service = request.app.state.chat
    try:
        run = await service.prepare(user.id, data)
    except LookupError:
        raise HTTPException(404, "会话不存在")
    except Busy:
        raise HTTPException(409, "该会话上一轮仍在运行")

    async def body():
        events = service.events(run)
        try:
            async for name, payload in events:
                yield f"event: {name}\ndata: {compact(payload)}\n\n"
        finally:
            await events.aclose()

    return StreamingResponse(body(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/{run_id}/cancel", status_code=204, summary="中断本人正在生成的回答")
async def cancel(run_id: UUID, user: CurrentUser, request: Request) -> Response:
    try:
        request.app.state.chat.cancel(user.id, run_id)
    except LookupError:
        raise HTTPException(404, "执行不存在")
    except Busy:
        raise HTTPException(409, "回答已经进入提交阶段")
    return Response(status_code=204)
