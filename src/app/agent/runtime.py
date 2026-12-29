"""Agent 运行时装配：打开 SQLite 会话记忆、构建 agent，挂到 app.state。"""

from __future__ import annotations

import logging
from contextlib import AsyncExitStack
from pathlib import Path

from fastapi import FastAPI

from .. import config
from .service import build_agent

logger = logging.getLogger(__name__)


async def setup_agent(app: FastAPI, stack: AsyncExitStack) -> None:
    """初始化持久化 checkpointer（SQLite）与 Agent；缺少 API Key 时服务仍可启动。"""
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

    db_path = Path(config.AGENT_DB)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # AsyncSqliteSaver 是异步上下文管理器，交给 lifespan 的 stack 统一收尾
    saver = await stack.enter_async_context(AsyncSqliteSaver.from_conn_string(str(db_path)))
    await saver.setup()
    app.state.agent_saver = saver
    app.state.agent = None

    try:
        app.state.agent = build_agent(saver)
        logger.info("拍照识题 Agent 已启用：模型=%s，SQLite 记忆库=%s", config.LLM_MODEL, db_path)
    except Exception as exc:  # noqa: BLE001
        logger.error("Agent 初始化失败（聊天接口将返回 503）：%s", exc)
