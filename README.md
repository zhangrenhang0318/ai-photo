# FastAPI 后端模板

一个"只剩骨架"的 FastAPI 起手工程：**分层目录 + 统一响应 + 统一异常 + SQLAlchemy 异步（MySQL 自动建库）**，
外加一个默认关闭的可选 AI 对话模块（LangChain Agent + SSE）。

**没有**登录鉴权、**没有**用户模块、**没有**任何业务表 —— 干净到可以直接开始写你的第一个模块。

## 快速开始

```powershell
cd D:\桌面\练习\FastAPI模板
uv sync
uv run python run.py
# Swagger: http://127.0.0.1:8001/docs
```

启动时自动建库（`fastapi_template`），表结构按你自己的模型生成，不用手写 SQL。

## 目录结构

```
FastAPI模板/
├─ .env                 # 真实配置（已忽略提交）
├─ .env.example         # 配置模板
├─ pyproject.toml       # uv 项目 + 可选依赖 + ruff 配置
├─ requirements.txt     # uv export 生成，给不用 uv 的机器
├─ run.py               # 开发启动（uvicorn reload）
└─ src/app/
   ├─ config.py         # 从 .env 读全部配置
   ├─ database.py       # 异步引擎 + 自动建库 + Base + SessionLocal
   ├─ dependencies.py   # get_db（请求级数据库会话）
   ├─ main.py           # 应用装配：CORS、统一异常、路由注册
   ├─ models/           # ① 表定义        （空，等你加）
   ├─ schemas/          # ② 出入参契约    （空，等你加）
   ├─ services/         # ③ 业务逻辑      （空，等你加）
   ├─ routers/          # ④ 接口          （空，等你加）
   └─ agent/            # 可选模块：AI 对话（默认不注册）
      ├─ router.py      #   /api/chat/stream、/messages
      ├─ service.py     #   提示词 + 模型 + 流式事件
      ├─ tools.py       #   工具样板（server_time，附查库写法注释）
      ├─ schemas.py     #   对话契约
      └─ runtime.py     #   打开 sqlite 记忆、构建 agent
```

每个层的 `__init__.py` 里都写了"新增模块后怎么在这里挂上"的注释，照抄即可。

## 现在有什么接口

只有一个健康检查：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | 返回启动信息 + `agent_enabled` 状态 |

业务接口要你自己加，下面就是完整流程。

## 加第一个模块（5 步，以 `item` 为例）

**① `models/item.py`** —— 定义表

```python
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class Item(Base):
    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
```

**② `models/__init__.py`** 里挂上（不挂就不会建表）

```python
from .item import Item
__all__ = ["Item"]
```

**③ `schemas/item.py`** —— 出入参

```python
from pydantic import BaseModel, Field


class ItemCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class ItemResponse(BaseModel):
    id: int
    name: str
```

**④ `services/item_service.py`** + `routers/item.py` —— 业务与接口

```python
# services/item_service.py
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.item import Item
from ..schemas.item import ItemCreate


async def get_list(db: AsyncSession):
    rows = (await db.execute(select(Item).order_by(Item.id))).scalars().all()
    return {"code": 200, "data": [{"id": r.id, "name": r.name} for r in rows]}


async def add(body: ItemCreate, db: AsyncSession):
    item = Item(name=body.name)
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return {"code": 200, "msg": "添加成功", "data": {"id": item.id, "name": item.name}}
```

```python
# routers/item.py
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ..dependencies import get_db
from ..schemas.item import ItemCreate
from ..services import item_service

router = APIRouter(prefix="/api/items", tags=["示例"])

DbSession = Annotated[AsyncSession, Depends(get_db)]


@router.get("")
async def get_list(db: DbSession) -> dict[str, Any]:
    return await item_service.get_list(db)


@router.post("")
async def add(body: ItemCreate, db: DbSession) -> dict[str, Any]:
    return await item_service.add(body, db)
```

**⑤ `main.py`** 注册

```python
from .routers import item
...
app.include_router(item.router)
```

重启后 `/api/items` 就出现在 Swagger 里，`items` 表也会自动建好。

## 统一响应约定

- **成功**：`{"code": 200, "msg": "...", "data": {...}}`
- **业务异常**：`HTTPException(status, detail)` → `{"code": status, "msg": detail}`
- **参数校验失败**：`RequestValidationError` → `400 {"code": 400, "msg": "请求参数错误：..."}`
- **未捕获异常**：打印堆栈 → `500 {"code": 500, "msg": "服务器内部错误"}`

前端拦截器只认 `code` 就行，不用区分 422/400/500 的字段名差异。

## 可选模块：AI 对话

默认不启用，三步开启：

```powershell
uv sync --extra agent                    # 1. 装 LangChain 那套依赖
# 2. .env 里 ENABLE_AGENT=true，并填 LLM_API_KEY
uv run python run.py                     # 3. 重启
```

开启后多出的接口：

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/api/chat/stream` | SSE 流式，body：`{"message": "...", "thread_id": "default"}` |
| GET | `/api/chat/messages?thread_id=` | 读该会话历史 |
| DELETE | `/api/chat/messages?thread_id=` | 清空该会话记忆 |

SSE 事件：

```
start        {}                        连接建立
thinking     {delta}                   推理模型的思考增量
tool         {name}                    开始调用工具
tool_result  {name, content}           工具返回（截断 1200 字）
token        {delta}                   正文增量
done         {reply}                   完整回复
error        {msg}                     异常
```

工具现在只有一个 `server_time`（不依赖数据库）。要加"查库工具"，照下面写（`@tool(args_schema=...)` 会在进入函数体之前用 pydantic 校验入参，越界/类型错直接被拦下）：

```python
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..database import SessionLocal
from ..models.item import Item


class QueryItemArgs(BaseModel):
    keyword: str | None = Field(default=None, max_length=50, description="按名称模糊匹配")
    limit: int = Field(default=10, ge=1, le=50, description="最多几条")


@tool(args_schema=QueryItemArgs)
async def query_items(keyword: str | None = None, limit: int = 10) -> str:
    """查询数据库里的记录。用户问"库里有多少条/有没有某条"时调用。"""
    try:
        # 工具自己开会话：SSE 响应生命周期长于请求依赖，不能复用 get_db 的会话
        async with SessionLocal() as db:
            stmt = select(Item)
            if keyword:
                stmt = stmt.where(Item.name.like(f"%{keyword}%"))
            rows = (await db.execute(stmt.limit(limit))).scalars().all()
        return json.dumps({"ok": True, "total": len(rows)}, ensure_ascii=False)
    except Exception as exc:  # 工具内部不抛异常，把错误交回模型自愈
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
```

写完把它加进 `tools.py` 的 `build_tools()` 返回值即可。

`ENABLE_AGENT=true` 但没装依赖或没填 key：服务照常启动，聊天接口返回
`{"code": 503, "msg": "AI 模块未就绪：请在 .env 填 LLM_API_KEY 后重启"}`，不会把整个服务拖挂。
`LLM_API_KEY` 留空但 `DEEPSEEK_API_KEY` 有值时自动用后者。换模型只改 `.env`：

```ini
# 火山方舟（当前 .env 用的就是这个）
LLM_BASE_URL=https://ark.cn-beijing.volces.com/api/v3
LLM_MODEL=deepseek-v4-1-flash-261214

# 通义千问
LLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
LLM_MODEL=qwen3.5-plus

# DeepSeek 官方
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-v4-pro
```

## 换成别的数据库

只改 `database.py` 里的 `DATABASE_URL` 和驱动依赖：PostgreSQL 用 `asyncpg`，SQLite 用 `aiosqlite`
（`ensure_database()` 整段删掉）。模型层和业务层不用动。

## 刻意没放的东西

| 没放 | 需要时怎么做 |
|---|---|
| 登录 / JWT | 加 `routers/auth.py` + `dependencies.py` 里一个 `get_current_user`，接口签名加 `Depends` |
| 文件上传 | `routers/file.py` + `app.mount("/upload", StaticFiles(directory=...))` |
| 种子数据 | 写 `utils/seed.py`，在 lifespan 建表之后调用（幂等：非空跳过） |
| 分页 / 排序 | service 里加 `offset/limit` + schema 加 `PageResult` |
| 单元测试 | `tests/` + `httpx.ASGITransport` |