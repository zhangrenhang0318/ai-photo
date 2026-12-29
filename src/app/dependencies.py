"""公共依赖：数据库会话、JWT 当前用户。"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from .database import SessionLocal
from .models.user import User
from .services.security import TokenError, decode_access_token

_UNAUTHORIZED_DETAIL = "未登录或登录已过期"


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """每个请求一个异步会话，请求结束自动关闭。"""
    async with SessionLocal() as db:
        yield db


DbSession = Annotated[AsyncSession, Depends(get_db)]


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=401,
        detail=_UNAUTHORIZED_DETAIL,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_user(
    db: DbSession,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """解析 Authorization: Bearer <JWT>；缺失/无效/过期统一返回 401。"""
    if not authorization:
        raise _unauthorized()
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise _unauthorized()
    try:
        payload = decode_access_token(token.strip())
        user_id = int(payload["sub"])
    except (TokenError, KeyError, TypeError, ValueError):
        raise _unauthorized() from None

    user = await db.get(User, user_id)
    if user is None:
        raise _unauthorized()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
