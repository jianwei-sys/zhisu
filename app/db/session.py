"""异步数据库会话。

关键：expire_on_commit=False。
漏掉它，commit 之后访问对象属性会触发同步懒加载，抛 MissingGreenlet ——
异步 SQLAlchemy 的头号踩坑点，报错信息还不会直接指出根因。
"""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

engine = create_async_engine(
    settings.MYSQL_DSN,
    echo=settings.APP_ENV == "dev",
    pool_pre_ping=True,
    pool_recycle=3600,
)

SessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：每个请求一个会话，结束时自动关闭。"""
    async with SessionLocal() as session:
        yield session
