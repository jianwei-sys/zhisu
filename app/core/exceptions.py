"""业务异常与错误码（设计文档 6.2）。

BizException 携带业务 code + http_status，由 app.main 的异常处理器统一包成 R[T]。
相比裸 HTTPException，它让前端能拿到稳定的业务错误码（如 40100）而非仅 HTTP 状态。
"""


class BizException(Exception):
    def __init__(self, code: int, message: str, *, http_status: int = 400, data=None):
        self.code = code
        self.message = message
        self.http_status = http_status
        self.data = data
        super().__init__(message)


class ErrCode:
    OK = 0
    BAD_REQUEST = 40000
    UNAUTHORIZED = 40100
    FORBIDDEN = 40300
    NOT_FOUND = 40400
    CONFLICT = 40900
    RATE_LIMITED = 42900
    SERVER_ERROR = 50000
