"""统一响应信封 R[T]（设计文档 6.1/6.2）。

所有成功响应都会被 app.core.envelope.EnvelopeRoute 在响应层自动包进 R[T]；
业务代码也可以直接 `return R.ok(data=...)`。错误统一由 app.main 的异常处理器包装。
trace_id 由中间件写入 contextvar，R.ok/fail 读取并带回响应。
"""
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

# 跨请求传递的链路 ID；中间件在每次请求设置，异常处理器/信封读取。
TRACE_ID: ContextVar[str | None] = ContextVar("trace_id", default=None)


class R(BaseModel, Generic[T]):
    code: int = 0  # 0 成功；非 0 业务/系统错误码
    message: str = "ok"
    data: T | None = None
    trace_id: str | None = Field(default=None)
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @classmethod
    def ok(cls, data=None, message: str = "ok") -> "R":
        return cls(code=0, message=message, data=data, trace_id=TRACE_ID.get())

    @classmethod
    def fail(cls, code: int, message: str, data=None) -> "R":
        return cls(code=code, message=message, data=data, trace_id=TRACE_ID.get())
