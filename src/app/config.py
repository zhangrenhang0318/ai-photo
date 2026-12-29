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

# AI 对话
ENABLE_AGENT: bool = os.getenv("ENABLE_AGENT", "true").strip().lower() in {"1", "true", "yes"}
LLM_API_KEY: str = (os.getenv("LLM_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or "").strip()
LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "https://api.deepseek.com").rstrip("/")
LLM_MODEL: str = os.getenv("LLM_MODEL", "deepseek-v4-pro")
LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "4096"))
AGENT_DB: str = str(ROOT_DIR / os.getenv("AGENT_DB", "data/agent.sqlite"))

# 联网搜索（Tavily 优先；未配置或失败时降级 DuckDuckGo）
TAVILY_API_KEY: str = (os.getenv("TAVILY_API_KEY") or "").strip()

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

# 图片上传：默认使用本地目录 + 预签名 PUT（无需 OSS 也能跑通前端直传流程）
UPLOAD_DIR: Path = ROOT_DIR / os.getenv("UPLOAD_DIR", "data/uploads")
UPLOAD_URL_PREFIX: str = "/uploads"
MAX_UPLOAD_BYTES: int = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
PRESIGN_EXPIRE_SECONDS: int = int(os.getenv("PRESIGN_EXPIRE_SECONDS", "3600"))
PUBLIC_BASE_URL: str = (os.getenv("PUBLIC_BASE_URL") or "").rstrip("/")

# 阿里云 OSS（可选）：配置齐全时 /oss/presign 返回 OSS 预签名直传地址
OSS_ACCESS_KEY_ID: str = (os.getenv("OSS_ACCESS_KEY_ID") or "").strip()
OSS_ACCESS_KEY_SECRET: str = (os.getenv("OSS_ACCESS_KEY_SECRET") or "").strip()
OSS_BUCKET: str = (os.getenv("OSS_BUCKET") or "").strip()
OSS_ENDPOINT: str = (os.getenv("OSS_ENDPOINT") or "").strip()
OSS_PUBLIC_BASE_URL: str = (os.getenv("OSS_PUBLIC_BASE_URL") or "").rstrip("/")
