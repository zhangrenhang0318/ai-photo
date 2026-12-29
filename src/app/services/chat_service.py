"""对话业务：线程归属校验、消息落库、历史读取与清空。"""

from __future__ import annotations

import logging
import re

from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.message import Message
from ..models.thread import ChatThread
from ..utils import to_iso, utcnow

logger = logging.getLogger(__name__)


def serialize_message(msg: Message) -> dict:
    return {
        "id": msg.id,
        "role": msg.role,
        "content": msg.content,
        "image_url": msg.image_url,
        "created_at": to_iso(msg.created_at),
    }


async def ensure_thread(db: AsyncSession, thread_id: str, user_id: int) -> ChatThread:
    """确认 thread_id 归属当前用户；不存在则创建，属于其他用户则返回 404。"""
    thread = await db.get(ChatThread, thread_id)
    if thread is not None:
        if thread.user_id != user_id:
            raise HTTPException(404, "对话不存在")
        thread.updated_at = utcnow()
        await db.commit()
        return thread

    thread = ChatThread(thread_id=thread_id, user_id=user_id)
    db.add(thread)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        thread = await db.get(ChatThread, thread_id)
        if thread is None:
            raise HTTPException(500, "创建对话失败") from None
        if thread.user_id != user_id:
            raise HTTPException(404, "对话不存在") from None
    return thread


async def add_message(
    db: AsyncSession,
    *,
    user_id: int,
    thread_id: str,
    role: str,
    content: str,
    image_url: str | None = None,
) -> Message:
    msg = Message(
        user_id=user_id,
        thread_id=thread_id,
        role=role,
        content=content,
        image_url=image_url,
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    return msg


async def list_messages(db: AsyncSession, user_id: int, thread_id: str) -> list[dict]:
    thread = await db.get(ChatThread, thread_id)
    if thread is not None and thread.user_id != user_id:
        raise HTTPException(404, "对话不存在")
    if thread is None:
        return []

    rows = (
        (
            await db.execute(
                select(Message)
                .where(Message.thread_id == thread_id, Message.user_id == user_id)
                .order_by(Message.id.asc())
            )
        )
        .scalars()
        .all()
    )
    return [serialize_message(row) for row in rows]


async def clear_messages(db: AsyncSession, user_id: int, thread_id: str) -> int:
    """清空当前用户指定 thread 的消息与归属记录；越权返回 404。"""
    thread = await db.get(ChatThread, thread_id)
    if thread is not None and thread.user_id != user_id:
        raise HTTPException(404, "对话不存在")
    if thread is None:
        return 0

    result = await db.execute(
        delete(Message).where(Message.thread_id == thread_id, Message.user_id == user_id)
    )
    await db.delete(thread)
    await db.commit()
    return int(result.rowcount or 0)


_CONTROL_PATTERNS = (
    re.compile(r"(把|将|帮我).{0,20}收藏"),
    re.compile(r"(加入|加到|添加到|放进|放入|存入|记入|保存到).{0,12}收藏"),
    re.compile(r"(查看|看看|显示|列出|打开|查询).{0,10}收藏"),
    re.compile(r"我的收藏"),
    re.compile(r"收藏(列表|夹|的题|题目|这道|刚才|一下|起来|它)"),
    re.compile(r"收藏.{0,6}(一次|一下)"),
    re.compile(r"(删除|移除|取消|清空|清除).{0,12}收藏"),
    re.compile(r"收藏.{0,8}(删除|移除|取消|清空)"),
)


def is_favorite_command(text: str | None) -> bool:
    """判断一条用户消息是否是收藏管理指令（而非真正的题目）。"""
    content = (text or "").strip()
    if not content:
        return False
    return any(pattern.search(content) for pattern in _CONTROL_PATTERNS)


async def get_latest_exchange(
    db: AsyncSession,
    user_id: int,
    thread_id: str | None,
    exclude_message_id: int | None = None,
) -> dict | None:
    """取该会话最近一组「用户提问 + 助手解析」，供 add_favorite 工具使用。

    跳过当前正在处理的这条用户消息（通常是「把刚才这道题加入收藏」指令），
    也跳过收藏管理类指令轮次，避免把指令文本当成题目收藏。
    """
    if not thread_id:
        return None
    rows = (
        (
            await db.execute(
                select(Message)
                .where(Message.thread_id == thread_id, Message.user_id == user_id)
                .order_by(Message.id.asc())
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return None

    exchanges: list[dict] = []
    current: dict | None = None
    for msg in rows:
        if msg.role == "user":
            current = {
                "user_id": msg.id,
                "question": msg.content,
                "image_url": msg.image_url,
                "answer": None,
            }
            exchanges.append(current)
        elif msg.role == "assistant" and current is not None and current["answer"] is None:
            current["answer"] = msg.content

    for item in reversed(exchanges):
        if exclude_message_id is not None and item["user_id"] == exclude_message_id:
            continue
        if is_favorite_command(item["question"]):
            continue
        return {
            "question": item["question"],
            "image_url": item["image_url"],
            "answer": item["answer"],
        }
    return None
