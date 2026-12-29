"""模型层：新建模型后必须在 __init__.py 里 import，否则不会被建表。"""

from .user import User

__all__ = ["User"]