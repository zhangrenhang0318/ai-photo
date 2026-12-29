"""收藏接口出入参（REST 为扩展能力，核心收藏能力由 Agent 工具提供）。"""

from __future__ import annotations

from pydantic import BaseModel


class FavoriteOut(BaseModel):
    id: int
    question: str
    answer: str
    image_url: str | None = None
    thread_id: str | None = None
    created_at: str
