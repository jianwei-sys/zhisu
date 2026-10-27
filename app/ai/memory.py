"""对话记忆：LangGraph checkpointer 按 session_id 持久化对话状态。

生产用 AsyncRedisSaver（langgraph-checkpoint-redis，异步实现）复用现有 Redis 做持久化，
实现「重启不丢会话 + 多 worker 实例共享对话记忆」。

前提：所用 Redis 必须带 RediSearch 模块（redis-stack；docker 环境用 redis/redis-stack 镜像），
因为 RedisSaver 底层用 redisvl 的 SearchIndex 建索引。若依赖缺失、Redis 无 search 模块或不可达，
自动回退到内存版 MemorySaver（单实例、重启丢失），保证应用任何情况下都能启动与运行。

为何用 AsyncRedisSaver 而非同步 RedisSaver（坑）：
本项目环境与本机 redis-stack 联调时发现，redis-py 8.1.0 的「同步」Redis 客户端
（redis.Redis）在此服务端会出现 AUTH 握手失败（invalid username-password），而「异步」
客户端（redis.asyncio.Redis）用同一 DSN 正常。同步 RedisSaver 底层走同步客户端 → 必失败；
故改用 AsyncRedisSaver（底层走 redis.asyncio），与项目其余代码使用同一套异步客户端，认证一致。

生命周期：
- 应用启动时（app.main lifespan）调用 async init_checkpointer() 完成连接与索引建表；
- 关闭时调用 async close_checkpointer() 释放连接。
"""
from __future__ import annotations

import asyncio

import redis.asyncio as _async_redis
from app.core.config import settings

try:
    from langgraph.checkpoint.redis import AsyncRedisSaver

    _HAS_REDIS_SAVER = True
except ImportError:  # 依赖未安装时优雅降级
    AsyncRedisSaver = None
    _HAS_REDIS_SAVER = False

from langgraph.checkpoint.memory import MemorySaver

_checkpointer = None  # 延迟单例
_async_client = None  # 与 _checkpointer(AsyncRedisSaver) 配套的异步 redis 客户端
_initialized = False


def get_checkpointer():
    """返回当前 checkpointer 单例。

    未调用 init_checkpointer() 之前返回内存版 MemorySaver，保证应用可运行。
    """
    global _checkpointer
    if _checkpointer is None:
        _checkpointer = MemorySaver()
    return _checkpointer


async def _make_async_redis_saver(dsn: str):
    """构造 AsyncRedisSaver 并建索引。

    复用项目同款异步客户端（redis.asyncio.Redis.from_url）连接 Redis，规避同步客户端
    在本环境的 AUTH 握手坑；传入 redis_client= 由本模块自行管理连接生命周期。
    返回 (saver, client)。
    """
    client = _async_redis.Redis.from_url(dsn, decode_responses=True)
    saver = AsyncRedisSaver(redis_client=client)
    await saver.asetup()  # 异步：建索引（FT.CREATE 等），启动时一次性，多 worker 幂等
    return saver, client


async def init_checkpointer():
    """初始化持久化 checkpointer（Redis）。

    成功则使用 AsyncRedisSaver（跨实例共享、重启不丢）；失败（包缺失 / Redis 无 search 模块 /
    不可达 / AUTH 失败）则回退 MemorySaver 并打印告警，不阻断应用启动。
    """
    global _checkpointer, _async_client, _initialized
    _initialized = True
    if not _HAS_REDIS_SAVER:
        print(
            "⚠️  未安装 langgraph-checkpoint-redis，AI 对话记忆回退为内存版"
            "（重启丢失、仅单实例）"
        )
        _checkpointer = MemorySaver()
        return _checkpointer
    try:
        saver, client = await _make_async_redis_saver(settings.REDIS_DSN)
        _checkpointer = saver
        _async_client = client
        print("✅ AI 对话记忆已切换为 AsyncRedisSaver（持久化 + 多实例共享）")
        return _checkpointer
    except Exception as e:
        print(
            "❌ AsyncRedisSaver 初始化失败（Redis 需带 RediSearch 模块且可认证），回退内存版:",
            e,
        )
        _checkpointer = MemorySaver()
        return _checkpointer


async def close_checkpointer():
    """释放 checkpointer 持有的异步连接。"""
    global _checkpointer, _async_client, _initialized
    client = _async_client
    if client is not None:
        closer = getattr(client, "aclose", None)
        if closer:
            try:
                await closer()
            except Exception:
                pass
    _async_client = None
    _checkpointer = None
    _initialized = False
