"""收藏 REST 接口（扩展能力，按当前登录用户隔离）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from ..dependencies import CurrentUser, DbSession
from ..services import favorite_service

router = APIRouter(prefix="/api/v1/favorites", tags=["收藏"])


@router.get("")
async def list_favorites(user: CurrentUser, db: DbSession) -> dict[str, Any]:
    rows = await favorite_service.list_favorites(db, user.id)
    return {"favorites": [favorite_service.serialize_favorite(row) for row in rows]}


@router.delete("/{favorite_id}")
async def delete_favorite(favorite_id: int, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    ok = await favorite_service.delete_favorite(db, user.id, favorite_id)
    if not ok:
        raise HTTPException(404, "收藏不存在")
    return {"ok": True}


@router.delete("")
async def clear_favorites(user: CurrentUser, db: DbSession) -> dict[str, Any]:
    deleted = await favorite_service.clear_favorites(db, user.id)
    return {"ok": True, "deleted": deleted}

