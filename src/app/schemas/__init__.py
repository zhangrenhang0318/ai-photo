"""出入参契约层（pydantic），新增后在这里统一导出。"""

from .auth import LoginRequest, RegisterRequest, UserPublic
from .chat import ChatRequest, MessageOut
from .favorite import FavoriteOut
from .oss import PresignOut

__all__ = [
    "ChatRequest",
    "FavoriteOut",
    "LoginRequest",
    "MessageOut",
    "PresignOut",
    "RegisterRequest",
    "UserPublic",
]
