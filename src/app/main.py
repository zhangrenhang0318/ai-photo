"""应用主入口：装配 CORS、统一异常、路由；启动时建表并初始化 Agent。"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config, models  # noqa: F401  导入一次，模型才会注册进 Base.metadata
from .agent.router import router as chat_router
from .database import Base, engine, ensure_database
from .routers import auth, favorites, oss

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    await ensure_database()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # AsyncExitStack 负责需要异步收尾的资源（如 agent 的 sqlite 连接）
    async with AsyncExitStack() as stack:
        try:
            from .agent.runtime import setup_agent

            await setup_agent(app, stack)
        except Exception as exc:  # noqa: BLE001
            logger.error("Agent 初始化失败：%s", exc)
            app.state.agent = None
            app.state.agent_saver = None

        yield

    await engine.dispose()


app = FastAPI(
    title=config.APP_NAME,
    description="拍照识题 Agent 后端：JWT 登录 / 图片上传 / 联网搜索解题 / 收藏工具 / SQLite 会话记忆 / 流式输出",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


def _detail(status_code: int, detail: Any) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return _detail(exc.status_code, exc.detail)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    errors = exc.errors()
    if errors:
        first = errors[0]
        loc = ".".join(str(part) for part in first.get("loc", []) if part not in ("body", "query"))
        msg = first.get("msg", "参数不合法")
        detail = f"请求参数错误：{loc} {msg}".strip() if loc else f"请求参数错误：{msg}"
    else:
        detail = "请求参数错误"
    return _detail(400, detail)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    import traceback

    traceback.print_exc()
    return _detail(500, "服务器内部错误")


app.include_router(auth.router)
app.include_router(oss.router)
app.include_router(favorites.router)
app.include_router(chat_router)

config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
app.mount(
    config.UPLOAD_URL_PREFIX,
    StaticFiles(directory=str(config.UPLOAD_DIR)),
    name="uploads",
)


@app.get("/", tags=["默认"])
async def index(request: Request) -> dict[str, Any]:
    return {
        "msg": f"{config.APP_NAME}已启动，接口文档见 /docs，端口 {config.PORT}",
        "data": {
            "agent_enabled": getattr(request.app.state, "agent", None) is not None,
            "model": config.LLM_MODEL,
        },
    }
