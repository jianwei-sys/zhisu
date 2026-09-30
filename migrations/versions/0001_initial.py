"""initial schema (tables already exist, stamped)

项目初始化时 38 张表已通过模型/SQL 建好，本迁移为空，仅作为 Alembic
历史基线。执行 `alembic stamp head` 把当前库标记为已处于此版本，
后续 autogenerate 即可正确对比模型与库差异。

Revision ID: 0001_initial
Revises:
Create Date: 2026-09-30 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_initial"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 基线迁移：表已存在，不执行任何 DDL
    pass


def downgrade() -> None:
    pass
