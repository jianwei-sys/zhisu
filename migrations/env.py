"""Alembic 运行环境（异步 SQLAlchemy 2.x）。

对接项目现有：
- app.core.config.settings.MYSQL_DSN  —— 异步 MySQL 连接串（来自 .env）
- app.models.Base                     —— 导入即注册全部 38 张表

连接串在运行期从 settings 读取，alembic.ini 里的 sqlalchemy.url 仅占位。
"""
import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.core.config import settings
from app.models import Base  # noqa: F401  必须导入，确保全部模型注册到 metadata

config = context.config
# 用项目真实连接串覆盖 alembic.ini 的占位符
config.set_main_option("sqlalchemy.url", settings.MYSQL_DSN)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """离线模式：只生成 SQL 不连库。"""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """在线模式：连库执行迁移（异步引擎）。"""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
