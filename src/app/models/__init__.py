"""模型层：新建模型后必须在 __init__.py 里 import，否则不会被建表。"""

from .favorite import Favorite
from .message import Message
from .thread import ChatThread
from .user import User

__all__ = ["Favorite", "Message", "ChatThread", "User"]
