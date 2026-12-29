"""收藏表：按 user_id 隔离的题目收藏。"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from ..utils import utcnow

_LONG_TEXT = Text().with_variant(LONGTEXT, "mysql")


class Favorite(Base):
    __tablename__ = "favorites"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    question: Mapped[str] = mapped_column(_LONG_TEXT, nullable=False)
    answer: Mapped[str] = mapped_column(_LONG_TEXT, nullable=False)
    image_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    thread_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
