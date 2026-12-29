"""对话路由：/api/v1/chat（历史消息、清空历史、纯文本流式解题）。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from ..database import SessionLocal
from ..dependencies import CurrentUser, DbSession
from ..schemas.chat import ChatRequest
from ..services import chat_service, oss_service
from ..services.oss_service import UploadError
from .service import stream_reply

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/chat", tags=["拍照识题"])

_DEFAULT_IMAGE_PROMPT = "请识别图片中的题目并给出详细解析"


@router.get("/messages")
async def get_messages(
    user: CurrentUser,
    db: DbSession,
    thread_id: str = Query(..., min_length=1, max_length=64),
) -> dict[str, Any]:
    messages = await chat_service.list_messages(db, user.id, thread_id)
    return {"messages": messages}


@router.delete("/messages")
async def clear_messages(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    thread_id: str = Query(..., min_length=1, max_length=64),
) -> dict[str, Any]:
    await chat_service.clear_messages(db, user.id, thread_id)
    saver = getattr(request.app.state, "agent_saver", None)
    if saver is not None:
        try:
            await saver.adelete_thread(thread_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[chat] 删除 checkpointer 线程失败 thread_id=%s: %s", thread_id, exc)
    return {"ok": True}


@router.post("/stream")
async def chat_stream(request: Request, body: ChatRequest, user: CurrentUser) -> StreamingResponse:
    agent = getattr(request.app.state, "agent", None)
    if agent is None:
        raise HTTPException(503, "AI 模块未就绪：请在 .env 配置 LLM_API_KEY 后重启服务")

    thread_id = body.thread_id.strip()
    if not thread_id:
        raise HTTPException(400, "thread_id 不能为空")

    message = (body.message or "").strip()
    image_url = (body.image_url or "").strip() or None
    try:
        image_url = oss_service.ingest_data_url(image_url)
    except UploadError as exc:
        raise HTTPException(exc.status_code, exc.detail) from None

    if not message and image_url:
        message = _DEFAULT_IMAGE_PROMPT
    if not message:
        raise HTTPException(400, "请输入题目内容或上传题目图片")
    if len(message) > 16000:
        raise HTTPException(400, "题目内容过长，请精简后重试")

    # 先完成线程归属校验与用户消息落库，再建立流式响应
    async with SessionLocal() as db:
        await chat_service.ensure_thread(db, thread_id, user.id)
        user_msg = await chat_service.add_message(
            db,
            user_id=user.id,
            thread_id=thread_id,
            role="user",
            content=message,
            image_url=image_url,
        )

    model_image_url = await oss_service.to_model_image_url(image_url) if image_url else None

    async def generator():
        async for piece in stream_reply(
            agent,
            user_id=user.id,
            username=user.username,
            thread_id=thread_id,
            message=message,
            model_image_url=model_image_url,
            current_message_id=user_msg.id,
        ):
            yield piece

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
