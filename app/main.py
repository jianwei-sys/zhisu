"""FastAPI 应用入口。

Phase 1 应用闭环：
- 接入 app.core.config（从 .env 读取配置）
- 接入 app.db.redis 的模块级单例连接池
- 接入 app.db.session 的 engine（启动探活 + 关闭时释放）
- 开发期放开 CORS
- 暴露 /health 供探活

后续 Phase 2 会在文件末尾 include_router 挂上认证路由。
"""
import logging
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.config import settings
from app.core.envelope import EnvelopeRoute
from app.core.exceptions import BizException, ErrCode
from app.core.response import R, TRACE_ID
from app.ai.memory import close_checkpointer, init_checkpointer
from app.db.redis import redis
from app.db.session import engine
from app.ws.manager import manager as ws_manager

logger = logging.getLogger("zhisu")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动：探活依赖服务（失败只打印，不阻断启动）
    try:
        await redis.ping()
        print("✅ Redis 已连接")
    except Exception as e:
        print("❌ Redis 连接失败:", e)

    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        print("✅ MySQL 已连接")
    except Exception as e:
        print("❌ MySQL 连接失败:", e)

    # 启动 WebSocket 多实例广播监听
    try:
        await ws_manager.start()
        print("✅ WebSocket 广播监听已启动")
    except Exception as e:
        print("❌ WebSocket 广播监听启动失败:", e)

    # 初始化 AI 对话记忆 checkpointer（Redis 持久化；失败回退内存版）
    try:
        await init_checkpointer()
    except Exception as e:
        print("❌ AI checkpointer 初始化异常（已回退内存版）:", e)

    yield  # 应用运行期

    # 关闭：释放资源
    await close_checkpointer()
    await ws_manager.stop()
    await redis.aclose()
    await engine.dispose()


app = FastAPI(
    title="智宿 API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def trace_id_middleware(request: Request, call_next):
    tid = request.headers.get("X-Trace-Id") or uuid.uuid4().hex
    token = TRACE_ID.set(tid)
    request.state.trace_id = tid
    try:
        response = await call_next(request)
    except Exception:
        TRACE_ID.reset(token)
        raise
    response.headers["X-Trace-Id"] = tid
    TRACE_ID.reset(token)
    return response


@app.exception_handler(BizException)
async def _biz_handler(request: Request, exc: BizException):
    return JSONResponse(
        R.fail(exc.code, exc.message, exc.data).model_dump(mode="json"),
        status_code=exc.http_status,
    )


@app.exception_handler(RequestValidationError)
async def _validation_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        R.fail(ErrCode.BAD_REQUEST, "参数校验失败", data=exc.errors()).model_dump(mode="json"),
        status_code=422,
    )


@app.exception_handler(HTTPException)
async def _http_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        R.fail(exc.status_code * 100, str(exc.detail)).model_dump(mode="json"),
        status_code=exc.status_code,
    )


@app.exception_handler(Exception)
async def _unhandled_handler(request: Request, exc: Exception):
    tid = getattr(request.state, "trace_id", None)
    logger.exception("unhandled error trace_id=%s", tid)
    return JSONResponse(
        R.fail(ErrCode.SERVER_ERROR, "服务器内部错误").model_dump(mode="json"),
        status_code=500,
    )


@app.get("/")
async def root():
    return {"msg": "智宿 API", "docs": "/docs", "health": "/health"}


async def _probe_http(url: str, timeout: float = 2.0) -> bool:
    """轻量探活：2xx 视为可用，异常或超时一并视为不可用。"""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url)
        return resp.status_code < 400
    except Exception:
        return False


@app.get("/health")
async def health(deep: bool = False):
    """检查应用依赖，依赖不可用时返回 503。

    默认只探 MySQL 与 Redis（基线依赖）；
    deep=1 时追加 Qdrant 与 Ollama（AI 问答依赖），供编排/巡检使用。
    """
    checks = {"mysql": False, "redis": False}
    try:
        await redis.ping()
        checks["redis"] = True
    except Exception:
        pass
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["mysql"] = True
    except Exception:
        pass

    if deep:
        checks["qdrant"] = await _probe_http(f"{settings.QDRANT_URL}/collections")
        checks["ollama"] = await _probe_http(f"{settings.OLLAMA_BASE_URL}/api/tags")

    healthy = all(checks.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "status": "ok" if healthy else "degraded",
            "app_env": settings.APP_ENV,
            "deep": deep,
            "checks": checks,
        },
    )


from app.api.v1 import api_router
app.include_router(api_router, prefix="/api/v1")
