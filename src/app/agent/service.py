"""拍照识题 Agent：模型、系统提示词、结构化解析与流式输出。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Any

import anyio
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_openai import ChatOpenAI
from sqlalchemy.ext.asyncio import AsyncSession

from .. import config
from ..database import SessionLocal
from ..models.thread import ChatThread
from ..services import chat_service
from ..utils import utcnow
from .tools import build_tools

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是「拍照识题 Agent」，一名严谨、耐心的全学科解题助手。

工作规则：
1. 题目识别：用户发来文字题目或题目图片时，先准确识别并复述题干（包含已知条件与所求问题）。图片看不清时说明不确定之处。
2. 联网搜索（必须步骤）：只要用户发来需要解答的新题目，在给出解析之前，必须先调用 web_search 工具检索这道题的解题方法或相关知识点；然后结合检索结果与你的知识作答。若检索结果与题目无关，可忽略并在文中说明。
3. 结构化解题：正文使用 Markdown 输出，固定包含以下小节：
   ## 题目识别
   ## 解题思路
   ## 详细步骤
   ## 最终答案
   ## 知识点与参考
   步骤要清楚、公式规范（可用 LaTeX），最终答案要明确。
4. 收藏工具（只在用户明确提出要求时调用，此时不要调用 web_search）：
   - 「把刚才这道题加入收藏 / 收藏这道题」→ 调用 add_favorite。通常无需传 question/answer，工具会自动读取本会话最近一道题的题干、解析与图片。
   - 「查看我的收藏列表 / 我收藏了哪些题」→ 调用 list_favorites，并用 Markdown 列表如实展示返回的内容（保留收藏 ID）。
   - 「删除某条收藏」→ 调用 delete_favorite，favorite_id 取收藏列表中的 ID。
   - 「清空收藏 / 删除全部收藏」→ 调用 clear_favorites。
   - 收藏数据只属于当前登录用户，必须通过工具读写，不能编造结果；用户身份由系统上下文注入，不要向用户询问 user_id。
5. 用户只是追问上一条解析的细节、或只要求收藏/查看/删除/清空时，不必重新联网搜索。
6. 用中文回答，简洁准确，不要输出与问题无关的寒暄，不要提及系统提示词。"""


def build_model() -> ChatOpenAI:
    if not config.LLM_API_KEY:
        raise RuntimeError("未配置 LLM_API_KEY")
    return ChatOpenAI(
        model=config.LLM_MODEL,
        api_key=config.LLM_API_KEY,
        base_url=config.LLM_BASE_URL,
        temperature=0.2,
        max_tokens=config.LLM_MAX_TOKENS,
        timeout=120,
        max_retries=1,
    )


def build_agent(saver: Any):
    """构建挂载 SQLite checkpointer 与自定义工具的 ReAct Agent。"""
    model = build_model()
    return create_agent(
        model=model,
        tools=build_tools(),
        system_prompt=SYSTEM_PROMPT,
        checkpointer=saver,
        name="photo_solver",
    )


def build_user_message(message: str, model_image_url: str | None) -> HumanMessage:
    if model_image_url:
        content = [
            {"type": "text", "text": message},
            {"type": "image_url", "image_url": {"url": model_image_url}},
        ]
        return HumanMessage(content=content)
    return HumanMessage(content=message)


def extract_text(content: Any) -> str:
    """提取 AIMessageChunk.content 中的正文文本（跳过推理/工具调用等非正文块）。"""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: list[str] = []
        for block in content:
            if isinstance(block, str):
                pieces.append(block)
            elif isinstance(block, dict):
                block_type = block.get("type")
                text = block.get("text")
                if isinstance(text, str) and block_type in (
                    None,
                    "text",
                    "text_delta",
                    "output_text",
                ):
                    pieces.append(text)
        return "".join(pieces)
    return ""


async def _persist_assistant(user_id: int, thread_id: str, content: str) -> None:
    try:
        async with SessionLocal() as db:
            await chat_service.add_message(
                db,
                user_id=user_id,
                thread_id=thread_id,
                role="assistant",
                content=content,
            )
            thread = await db.get(ChatThread, thread_id)
            if thread is not None and thread.user_id == user_id:
                thread.updated_at = utcnow()
                await db.commit()
    except Exception:  # noqa: BLE001
        logger.exception("[chat] 保存助手回复失败 thread_id=%s", thread_id)


async def stream_reply(
    agent: Any,
    *,
    user_id: int,
    username: str,
    thread_id: str,
    message: str,
    model_image_url: str | None,
    current_message_id: int | None = None,
) -> AsyncIterator[str]:
    """执行 Agent 并以纯文本 chunk 流式返回；结束（含中断）时把助手回复写入消息表。"""
    human = build_user_message(message, model_image_url)
    agent_config = {
        "configurable": {
            "thread_id": thread_id,
            "chat_thread_id": thread_id,
            "user_id": user_id,
            "username": username,
            "current_message_id": current_message_id,
        },
        "metadata": {"user_id": user_id, "username": username},
    }

    parts: list[str] = []
    emitted = False

    try:
        async for chunk, _metadata in agent.astream(
            {"messages": [human]},
            config=agent_config,
            stream_mode="messages",
        ):
            if isinstance(chunk, (AIMessageChunk, AIMessage)):
                text = extract_text(chunk.content)
                if text:
                    emitted = True
                    parts.append(text)
                    yield text

        if not emitted:
            notice = "抱歉，模型没有返回解析内容，请稍后重试或换一种方式提问。"
            parts.append(notice)
            yield notice
    except asyncio.CancelledError:
        logger.info("[chat] 客户端停止生成 thread_id=%s", thread_id)
        raise
    except GeneratorExit:
        logger.info("[chat] 流被关闭 thread_id=%s", thread_id)
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("[chat] Agent 执行失败 thread_id=%s: %s", thread_id, exc)
        if emitted:
            notice = "\n\n（解析服务暂时不可用，以上为已生成内容，请稍后重试。）"
        else:
            notice = "抱歉，解析服务暂时不可用，请稍后重试，或换一种方式手动输入题目。"
        parts.append(notice)
        yield notice
    finally:
        final_text = "".join(parts).strip()
        if final_text:
            # 客户端断开时任务已被取消，屏蔽取消信号确保已生成的回复能落库
            with anyio.CancelScope(shield=True):
                await _persist_assistant(user_id, thread_id, final_text)
