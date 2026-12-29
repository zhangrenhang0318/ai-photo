"""认证业务：注册、登录、查询用户。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.user import User
from ..schemas.auth import LoginRequest, RegisterRequest
from ..utils import to_iso
from .security import create_access_token, hash_password, verify_password


def _clean_username(username: str) -> str:
    return (username or "").strip()


async def register_user(payload: RegisterRequest, db: AsyncSession) -> dict:
    username = _clean_username(payload.username)
    password = payload.password or ""
    if not (3 <= len(username) <= 20):
        raise HTTPException(400, "用户名长度需在 3 到 20 位之间")
    if not (6 <= len(password) <= 32):
        raise HTTPException(400, "密码长度需在 6 到 32 位之间")

    existing = (
        await db.execute(select(User).where(User.username == username))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(409, "用户名已存在")

    user = User(username=username, password_hash=hash_password(password))
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(409, "用户名已存在") from None
    await db.refresh(user)
    return {"id": user.id, "username": user.username, "created_at": to_iso(user.created_at)}


async def authenticate_user(payload: LoginRequest, db: AsyncSession) -> dict:
    username = _clean_username(payload.username)
    password = payload.password or ""
    if not username or not password:
        raise HTTPException(401, "用户名或密码错误")

    user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if user is None or not verify_password(password, user.password_hash):
        raise HTTPException(401, "用户名或密码错误")

    token = create_access_token(user.id, user.username)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "username": user.username},
    }


async def get_user_by_id(db: AsyncSession, user_id: int) -> User | None:
    return await db.get(User, user_id)
