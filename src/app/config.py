"""全局配置：统一从 .env 读取。"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR: Path = Path(__file__).resolve().parents[2]
load_dotenv(ROOT_DIR / ".env")

# 数据库（业务表：users / threads / messages / favorites）
DB_NAME: str = os.getenv("DB_NAME", "fastapi_template")
DB_USERNAME: str = os.getenv("DB_USERNAME", "root")
DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")
DB_HOST: str = os.getenv("DB_HOST", "localhost")
DB_PORT: str = os.getenv("DB_PORT", "3306")

APP_NAME: str = os.getenv("APP_NAME", "拍照识题 Agent")

HOST: str = os.getenv("HOST", "127.0.0.1")
PORT: int = int(os.getenv("PORT", "8001"))

# JWT：优先读 .env 的 JWT_SECRET；没有则生成并持久化到 data/.jwt_secret
JWT_EXPIRE_DAYS: int = int(os.getenv("JWT_EXPIRE_DAYS", "7"))
JWT_SECRET_FILE: Path = ROOT_DIR / "data" / ".jwt_secret"


def _load_or_create_jwt_secret() -> str:
    env_secret = (os.getenv("JWT_SECRET") or "").strip()
    if env_secret:
        return env_secret
    try:
        if JWT_SECRET_FILE.exists():
            saved = JWT_SECRET_FILE.read_text(encoding="utf-8").strip()
            if saved:
                return saved
        secret = secrets.token_urlsafe(48)
        JWT_SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
        JWT_SECRET_FILE.write_text(secret, encoding="utf-8")
        return secret
    except OSError:
        # 极端情况下目录不可写，退化为进程级随机密钥（重启后需重新登录）
        return secrets.token_urlsafe(48)


JWT_SECRET: str = _load_or_create_jwt_secret()