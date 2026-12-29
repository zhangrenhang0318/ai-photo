"""对话接口出入参。"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = ""
    image_url: str | None = None
    thread_id: str = Field(min_length=1, max_length=64)


class MessageOut(BaseModel):
    id: int
    role: str
    content: str
    image_url: str | None = None
    created_at: str
