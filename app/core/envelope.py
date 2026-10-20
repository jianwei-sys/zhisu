"""EnvelopeRoute：在响应层把成功 JSON 自动包成 R[T] 信封。

- 业务端点无需逐个改返回值；只要返回 pydantic model / list / dict 即可被包装。
- 已经返回 R 实例的端点（如认证路由显式 R.ok）会被识别并跳过，避免双重包装。
- 错误响应由 app.main 的全局异常处理器统一包装，不经过此处（异常会穿透到异常处理器）。
- /health、WebSocket、文件下载等非 JSON 响应不受影响。
- 注意：FastAPI 对带 response_model 的端点返回的是 starlette 基础 Response
  （media_type=application/json），并非 JSONResponse 子类，故按 media_type 判断。
"""
import json
from typing import Callable

from fastapi import Response
from fastapi.routing import APIRoute
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.response import R


class EnvelopeRoute(APIRoute):
    def get_route_handler(self) -> Callable:
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            response = await original(request)
            # 仅对 JSON 响应做信封包装；其余（文件/重定向/HTML）原样返回
            if (response.media_type or "").lower() != "application/json":
                return response
            try:
                body = json.loads(response.body)
            except (ValueError, TypeError):
                return response
            # 已是信封（端点直接返回了 R.ok）则跳过，避免双重包装
            if isinstance(body, dict) and "code" in body and "data" in body:
                return response
            wrapped = R.ok(data=body).model_dump(mode="json")
            headers = {
                k: v
                for k, v in response.headers.items()
                if k.lower() != "content-length"
            }
            return JSONResponse(
                content=wrapped,
                status_code=response.status_code,
                headers=headers,
                media_type=response.media_type or "application/json",
            )

        return handler
