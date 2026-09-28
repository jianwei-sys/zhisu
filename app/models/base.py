"""ORM 公共基础。

对照 sql/01_schema.sql 的建表约定：
- 主键 / 外键统一 bigint unsigned（MySQL BIGINT UNSIGNED）
- 时间字段用 datetime(3)（毫秒精度），由数据库端维护默认值与 ON UPDATE
- is_deleted 用 Boolean 映射 tinyint(1)（逻辑删除）
- 状态 / 类型等 tinyint 在模型里用 SmallInteger（MySQL 会编译成 TINYINT）
- tinyint(1) 的布尔标记（is_urgent / has_aircon 等）用 Boolean 映射
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, text
from sqlalchemy.dialects.mysql import BIGINT as MYSQL_BIGINT, DATETIME as MYSQL_DATETIME
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# 主键与所有外键的统一类型
BIGUINT = MYSQL_BIGINT(unsigned=True)
# 与 DDL 的 datetime(3) 对齐
DT3 = MYSQL_DATETIME(fsp=3)


class Base(DeclarativeBase):
    """所有 ORM 模型的声明基类。"""


class CreateMixin:
    """create_time：插入时由数据库端写入 CURRENT_TIMESTAMP(3)。"""
    create_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class UpdateMixin:
    """update_time：插入与更新都由数据库端维护。"""
    update_time: Mapped[datetime] = mapped_column(
        DT3,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        server_onupdate=text("CURRENT_TIMESTAMP(3)"),
    )


class TimestampMixin(CreateMixin, UpdateMixin):
    """create_time + update_time 同时存在的表用这个。"""


class SoftDeleteMixin:
    """is_deleted 逻辑删除标记（tinyint(1)）。"""
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
