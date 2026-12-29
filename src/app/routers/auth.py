"""认证接口：注册、登录、获取当前用户。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from ..dependencies import CurrentUser, DbSession
from ..schemas.auth import LoginRequest, RegisterRequest
from ..services import auth_service

router = APIRouter(prefix="/api/v1/auth", tags=["认证"])


@router.post("/register", status_code=201)
async def register(body: RegisterRequest, db: DbSession) -> dict[str, Any]:
    return await auth_service.register_user(body, db)


@router.post("/login")
async def login(body: LoginRequest, db: DbSession) -> dict[str, Any]:
    return await auth_service.authenticate_user(body, db)


@router.get("/me")
async def me(user: CurrentUser) -> dict[str, Any]:
    return {"id": user.id, "username": user.username}



