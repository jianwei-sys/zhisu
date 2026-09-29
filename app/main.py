"""FastAPI 应用入口。

Phase 1 应用闭环：
- 接入 app.core.config（从 .env 读取配置）
- 接入 app.db.redis 的模块级单例连接池
- 接入 app.db.session 的 engine（启动探活 + 关闭时释放）
- 开发期放开 CORS
- 暴露 /health 供探活

后续 Phase 2 会在文件末尾 include_router 挂上认证路由。
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.core.config import settings
from app.db.redis import redis
from app.db.session import engine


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

    yield  # 应用运行期

    # 关闭：释放资源
    await redis.aclose()
    await engine.dispose()


app = FastAPI(
    title="智宿 API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 开发期放开；上线收紧为前端域名
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root():
    return {"msg": "智宿 API", "docs": "/docs", "health": "/health"}


@app.get("/health")
async def health():
    return {"status": "ok", "app_env": settings.APP_ENV}


# 后续 Phase 2 挂载认证路由：
# from app.api.v1 import api_router
# app.include_router(api_router, prefix="/api/v1")
