"""通用小工具：UTC 时间与 ISO 8601 序列化。"""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """当前 UTC 时间（naive，便于 MySQL DATETIME 存储）。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def to_iso(dt: datetime | None) -> str | None:
    """转成前端可解析的 ISO 8601 UTC 字符串，例如 2026-12-26T02:00:00Z。"""
    if dt is None:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.isoformat(timespec="seconds") + "Z"
