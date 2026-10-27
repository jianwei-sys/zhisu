"""业务编号生成（工单号 / 账单号 / 会话号）。

历史实现是「时间戳 + 三位随机数」，例如 `R20261027153012123`：同一秒内并发创建
只有 900 个取值空间，会撞号；而这几张表都没有唯一索引兜底，撞了就是重号单据。

改为「日期 + 数据库自增主键」：主键本身唯一且单调，编号直接由记录推导，
既不需要 Redis 计数器，也不需要额外的序列表。调用方先 flush 拿到主键，
再回填编号列即可（这些列都是 NOT NULL，允许先写空串占位）。
"""
from __future__ import annotations

from datetime import datetime


def make_serial_no(
    prefix: str,
    pk: int,
    width: int = 6,
    date_part: str | None = None,
) -> str:
    """拼出一个确定性业务编号，如 `R20261027000012`。

    - prefix：单据类型前缀，R 工单 / U 账单 / T 留言会话
    - pk：数据库自增主键，保证唯一
    - width：主键补零位宽，默认 6 位（可容纳 99 万条）
    - date_part：自定义日期段（如账期 `202610`），缺省用当天
    """
    part = date_part or f"{datetime.now():%Y%m%d}"
    return f"{prefix}{part}{pk:0{width}d}"
