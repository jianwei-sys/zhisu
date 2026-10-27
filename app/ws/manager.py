"""基于 Redis 的 WebSocket 连接管理器（支持多实例横向扩展）。

设计要点（对照原内存版 ConnectionManager 的缺陷）：
- **多实例互通**：每个实例只持有「连到本实例」的 socket；跨实例投递走 Redis Pub/Sub
  通道 `ws:topic:{topic}`，订阅方实例再把消息转给本地 socket。
- **离线补推**：用户无任何连接（所有实例都未订阅该 topic）时，消息进入离线队列
  `ws:offline:{topic}`（capped 50），用户（任一实例）重连时一次性补推并清空。
- **在线判定**：`ws:online:{topic}` 存各实例 id 集合；>0 表示有人在线 → 走实时通道，
  否则走离线队列——避免「在线用户收到重复消息」。
- **心跳**：连接建立后由端点侧发 ping，客户端回 pong；见 ws.py。

topic 语义：
- `user:{uid}`      —— 个人通知通道（默认，无需额外鉴权，仅本人可连）
- `ticket:{id}`     —— 工单房间（需校验用户对工单有可见权限）
"""
from __future__ import annotations

import asyncio
import json
import uuid

from fastapi import WebSocket
from redis.asyncio import Redis

from app.db.redis import redis as _global_redis

OFFLINE_CAP = 50
INSTANCE_ID = uuid.uuid4().hex
# 在线集合的存活时间：实例崩溃时不会走 stop()，sadd 留下的 INSTANCE_ID 会永久残留，
# 导致 publish 误判「有人在线」→ 消息既不走实时也进不了离线队列，用户永远收不到。
# 因此给 ws:online:{topic} 设 TTL，并由保活任务周期续期。
ONLINE_TTL = 90
HEARTBEAT_INTERVAL = 30


class TopicConnectionManager:
    """进程内持有本地 socket，跨进程用 Redis 广播。单例使用。"""

    def __init__(self, redis_client: Redis) -> None:
        self._redis = redis_client
        self._local: dict[str, set[WebSocket]] = {}  # topic -> 本实例的 sockets
        self._pubsub = None
        self._listener_task: asyncio.Task | None = None
        self._heartbeat_task: asyncio.Task | None = None
        self._subscribed: set[str] = set()
        self._lock = asyncio.Lock()

    # —— 生命周期 ——
    async def start(self) -> None:
        """应用启动时调用：建立 pubsub 监听协程与在线集合保活协程。"""
        if self._listener_task is not None:
            return
        self._pubsub = self._redis.pubsub()
        self._listener_task = asyncio.create_task(self._listen())
        self._heartbeat_task = asyncio.create_task(self._refresh_online())

    async def stop(self) -> None:
        if self._heartbeat_task is not None:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except (asyncio.CancelledError, Exception):
                pass
            self._heartbeat_task = None
        if self._listener_task is not None:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except (asyncio.CancelledError, Exception):
                pass
            self._listener_task = None
        if self._pubsub is not None:
            try:
                await self._pubsub.aclose()
            except Exception:
                pass
            self._pubsub = None
        self._subscribed.clear()
        self._local.clear()

    # —— 订阅管理（串行化，避免 pubsub 并发命令交错）——
    async def _subscribe(self, topic: str) -> None:
        async with self._lock:
            if topic in self._subscribed:
                return
            await self._pubsub.subscribe(f"ws:topic:{topic}")
            self._subscribed.add(topic)

    async def _unsubscribe(self, topic: str) -> None:
        async with self._lock:
            if topic not in self._subscribed:
                return
            await self._pubsub.unsubscribe(f"ws:topic:{topic}")
            self._subscribed.discard(topic)

    # —— 连接管理 ——
    async def connect(self, topic: str, websocket: WebSocket) -> list[str]:
        """接受连接、登记本地 socket、确保订阅、补推离线消息。

        返回离线补推的原文列表（便于端点记录/统计）。
        """
        await websocket.accept()
        self._local.setdefault(topic, set()).add(websocket)
        await self._redis.sadd(f"ws:online:{topic}", INSTANCE_ID)
        await self._redis.expire(f"ws:online:{topic}", ONLINE_TTL)
        await self._subscribe(topic)

        # 原子地取出并清空离线队列
        async with self._redis.pipeline() as pipe:
            pipe.lrange(f"ws:offline:{topic}", 0, -1)
            pipe.delete(f"ws:offline:{topic}")
            items, _ = await pipe.execute()

        offline: list[str] = []
        for raw in items:
            offline.append(raw)
            try:
                await websocket.send_text(raw)
            except Exception:
                self.disconnect(topic, websocket)
                break
        return offline

    def disconnect(self, topic: str, websocket: WebSocket) -> None:
        sockets = self._local.get(topic)
        if sockets is not None:
            sockets.discard(websocket)
            if not sockets:
                del self._local[topic]
        # 在线集合/订阅的清理放到事件循环里异步做（这里不能 await）
        asyncio.create_task(self._after_disconnect(topic))

    async def _after_disconnect(self, topic: str) -> None:
        await self._redis.srem(f"ws:online:{topic}", INSTANCE_ID)
        if not self._local.get(topic):
            await self._unsubscribe(topic)

    # —— 投递 ——
    async def publish(self, topic: str, payload: dict) -> str:
        """发布到 topic。返回 'live'（实时）或 'offline'（入离线队列）。"""
        raw = json.dumps(payload, ensure_ascii=False)
        online = await self._redis.scard(f"ws:online:{topic}")
        if online > 0:
            await self._redis.publish(f"ws:topic:{topic}", raw)
            return "live"
        await self._redis.rpush(f"ws:offline:{topic}", raw)
        await self._redis.ltrim(f"ws:offline:{topic}", -OFFLINE_CAP, -1)
        return "offline"

    # —— 监听循环（将跨实例消息转发到本地 socket）——
    async def _listen(self) -> None:
        while True:
            try:
                msg = await self._pubsub.get_message(
                    ignore_subscribe_messages=True, timeout=1.0
                )
                if msg and msg.get("type") == "message":
                    channel = msg["channel"]  # ws:topic:{topic}
                    topic = channel.split(":", 2)[2]
                    data = msg["data"]
                    for ws in tuple(self._local.get(topic, ())):
                        try:
                            await ws.send_text(data)
                        except Exception:
                            self.disconnect(topic, ws)
            except asyncio.CancelledError:
                break
            except Exception:
                await asyncio.sleep(0.5)

    # —— 在线集合保活（配合 ONLINE_TTL，清理崩溃实例的残留登记）——
    async def _refresh_online(self) -> None:
        while True:
            try:
                await asyncio.sleep(HEARTBEAT_INTERVAL)
            except asyncio.CancelledError:
                break
            for topic in list(self._local):
                try:
                    await self._redis.expire(f"ws:online:{topic}", ONLINE_TTL)
                except Exception:
                    pass


manager = TopicConnectionManager(_global_redis)
