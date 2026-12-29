"""对话路由：/api/v1/chat（历史消息、清空历史）。"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Query, Request

from ..dependencies import CurrentUser, DbSession
from ..services import chat_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/chat", tags=["拍照识题"])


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