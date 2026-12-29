"""收藏业务：按 user_id 隔离的增删查清。"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.favorite import Favorite
from ..utils import to_iso


def serialize_favorite(fav: Favorite) -> dict:
    return {
        "id": fav.id,
        "question": fav.question,
        "answer": fav.answer,
        "image_url": fav.image_url,
        "thread_id": fav.thread_id,
        "created_at": to_iso(fav.created_at),
    }


async def add_favorite(
    db: AsyncSession,
    *,
    user_id: int,
    question: str,
    answer: str,
    image_url: str | None = None,
    thread_id: str | None = None,
) -> Favorite:
    fav = Favorite(
        user_id=user_id,
        question=question,
        answer=answer,
        image_url=image_url,
        thread_id=thread_id,
    )
    db.add(fav)
    await db.commit()
    await db.refresh(fav)
    return fav


async def list_favorites(db: AsyncSession, user_id: int) -> list[Favorite]:
    rows = (
        (
            await db.execute(
                select(Favorite).where(Favorite.user_id == user_id).order_by(Favorite.id.desc())
            )
        )
        .scalars()
        .all()
    )
    return list(rows)


async def delete_favorite(db: AsyncSession, user_id: int, favorite_id: int) -> bool:
    result = await db.execute(
        delete(Favorite).where(Favorite.id == favorite_id, Favorite.user_id == user_id)
    )
    await db.commit()
    return bool(result.rowcount)


async def clear_favorites(db: AsyncSession, user_id: int) -> int:
    result = await db.execute(delete(Favorite).where(Favorite.user_id == user_id))
    await db.commit()
    return int(result.rowcount or 0)
