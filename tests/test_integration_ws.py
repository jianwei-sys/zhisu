"""WebSocket 管理器集成测试（真实 Redis，topic 隔离 + 清理）。

验证：
- TC-WS-01 离线补推：无人订阅时 publish → offline；连接后补推到本地 socket
- TC-WS-02 实时投递：在线时 publish → 经 Redis Pub/Sub 转发到本地 socket
- TC-WS-03 多实例互通：实例 A publish，实例 B（持有连接）经 Redis 收到并转发
- TC-WS-04 在线集合清理：断开后 ws:online:{topic} 清零

注意：每个测试创建独立的 Redis 客户端并绑定当前事件循环，
避免 redis.asyncio 跨 asyncio 事件循环复用连接导致 'NoneType.send' 错误。
"""
import asyncio
import unittest

from app.core.config import settings
from redis.asyncio import Redis

from app.ws.manager import TopicConnectionManager


class FakeWebSocket:
    def __init__(self):
        self.sent: list[str] = []
        self.accepted = False

    async def accept(self):
        self.accepted = True

    async def send_text(self, text: str):
        self.sent.append(text)


def _mk_payload(msg: str) -> dict:
    return {"type": "notification", "msg": msg}


class WebSocketManagerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # 每测试独立 Redis 客户端，绑定当前 loop
        self.redis = Redis.from_url(settings.REDIS_DSN, decode_responses=True)
        self.manager = TopicConnectionManager(self.redis)
        await self.manager.start()
        self.topic = f"unit-ws-{id(self)}"

    async def asyncTearDown(self):
        await self.manager.stop()
        await self.redis.delete(f"ws:offline:{self.topic}", f"ws:online:{self.topic}")
        await self.redis.aclose()

    async def test_offline_replay(self):
        res = await self.manager.publish(self.topic, _mk_payload("离线消息"))
        self.assertEqual(res, "offline")

        ws = FakeWebSocket()
        offline = await self.manager.connect(self.topic, ws)
        self.assertTrue(ws.accepted)
        self.assertEqual(len(offline), 1)
        self.assertIn("离线消息", offline[0])

    async def test_live_delivery_and_online_cleanup(self):
        ws = FakeWebSocket()
        await self.manager.connect(self.topic, ws)
        await asyncio.sleep(0.1)

        res = await self.manager.publish(self.topic, _mk_payload("实时消息"))
        self.assertEqual(res, "live")

        await asyncio.sleep(1.5)
        self.assertTrue(any("实时消息" in s for s in ws.sent))

        self.manager.disconnect(self.topic, ws)
        await asyncio.sleep(0.3)
        online = await self.redis.scard(f"ws:online:{self.topic}")
        self.assertEqual(online, 0)

    async def test_multi_instance_fanout(self):
        # 模拟第二个实例（共享同一 Redis），其持有该 topic 的连接
        m2 = TopicConnectionManager(self.redis)
        await m2.start()
        try:
            ws2 = FakeWebSocket()
            await m2.connect(self.topic, ws2)
            await asyncio.sleep(0.2)

            res = await self.manager.publish(self.topic, _mk_payload("跨实例"))
            self.assertEqual(res, "live")
            await asyncio.sleep(1.5)
            self.assertTrue(any("跨实例" in s for s in ws2.sent))
        finally:
            await m2.stop()


if __name__ == "__main__":
    unittest.main()
