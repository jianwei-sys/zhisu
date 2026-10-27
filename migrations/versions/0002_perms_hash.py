"""add sys_user.perms_hash

手写迁移：基线 0001_initial 为空（38 张表已存在，仅作 stamp），
禁止盲跑 `alembic revision --autogenerate`（会与空基线产生错误 diff）。
本迁移仅给 sys_user 增加权限快照列，供 P0-2b perms_hash 即时失效使用。
存量用户 perms_hash 为 NULL，deps 比对时会跳过，不影响旧 token。
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0002_perms_hash"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "sys_user",
        sa.Column(
            "perms_hash",
            sa.String(length=64),
            nullable=True,
            comment="权限快照哈希，用于令牌即时失效（P0-2b）",
        ),
    )


def downgrade() -> None:
    op.drop_column("sys_user", "perms_hash")
