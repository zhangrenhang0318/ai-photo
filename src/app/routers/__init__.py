"""路由层，新增后在这里统一导出。"""

from . import auth, favorites, oss

__all__ = ["auth", "favorites", "oss"]
