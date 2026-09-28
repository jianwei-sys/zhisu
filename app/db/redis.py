"""Redis 客户端。

用 redis.asyncio（包名 redis），不要用已停止维护的独立包 aioredis。
decode_responses=True 让返回值直接是 str，省掉到处 .decode()。
"""

from redis.asyncio import Redis

from app.core.config import settings

redis: Redis = Redis.from_url(
    settings.REDIS_DSN,
    decode_responses=True,
)
