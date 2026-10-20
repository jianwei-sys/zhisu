"""
按当前 ORM 模型重建 Phase 8/9 新增表的 schema。

背景：这些表本机最初用旧版模型 create_all 建立，之后模型新增了
create_by / update_by（以及 kb_chunk 的 is_deleted）等列，但数据库未同步，
导致 seed_kb 报 "Unknown column 'kb_document.create_by'"。

本脚本会 DROP 下列表后用 Base.metadata.create_all 按当前模型重建。
⚠️ 仅在你确认这些表没有需要保留的业务数据时运行。

运行：
    (venv) python -m app.scripts.sync_schema
"""
import asyncio

from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import settings
from app.models import Base

# Phase 8/9 新增、且本机库结构已落后于模型的表
TABLES = [
    "kb_chunk",
    "kb_document",
    "kb_category",
    "student_profile",
    "teacher_profile",
    "class_info",
    "college",
]


async def main() -> None:
    engine = create_async_engine(settings.MYSQL_DSN, echo=False)
    async with engine.begin() as conn:
        # 关闭外键检查，允许任意顺序 DROP
        await conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        for t in TABLES:
            await conn.exec_driver_sql(f"DROP TABLE IF EXISTS {t}")
        await conn.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")
        # 只重建上面 DROP 掉的表（其余 31 张已存在，checkfirst 跳过）
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
    print("OK: 已按当前模型重建", TABLES)


if __name__ == "__main__":
    asyncio.run(main())
