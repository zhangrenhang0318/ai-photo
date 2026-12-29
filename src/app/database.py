"""数据库连接：SQLAlchemy 2.0 异步引擎 + aiomysql。"""

from __future__ import annotations

import aiomysql
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from .config import DB_HOST, DB_NAME, DB_PASSWORD, DB_PORT, DB_USERNAME

DATABASE_URL = (
    f"mysql+aiomysql://{DB_USERNAME}:{DB_PASSWORD}"
    f"@{DB_HOST}:{DB_PORT}/{DB_NAME}?charset=utf8mb4"
)


async def ensure_database() -> None:
    """库不存在则创建；连库时不指定 database，避免库缺失导致连接失败。"""
    try:
        conn = await aiomysql.connect(
            host=DB_HOST,
            port=int(DB_PORT),
            user=DB_USERNAME,
            password=DB_PASSWORD,
            charset="utf8mb4",
            autocommit=True,
        )
        try:
            async with conn.cursor() as cur:
                await cur.execute(
                    "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA "
                    "WHERE SCHEMA_NAME = %s",
                    (DB_NAME,),
                )
                if not await cur.fetchone():
                    await cur.execute(
                        f"CREATE DATABASE `{DB_NAME}` DEFAULT CHARACTER SET utf8mb4"
                    )
        finally:
            conn.close()
    except Exception as exc:
        print(f"[database] 自动建库失败（{exc}），继续尝试建表...")


engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=3600,
)

SessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的声明式基类。"""