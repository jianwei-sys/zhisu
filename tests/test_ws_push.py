"""P0 修复回归测试：验证通知/工单的 WebSocket 推送调用的是 manager.publish 且 topic 正确。

纯 mock，不依赖 MySQL/Redis，可在 CI 复现。
修复前：message.create_notification 调用不存在的 manager.send_to_user → 运行时 500；
        ticket 全流程无任何 publish → ticket:{id} 房间永不推送。
修复后：两者均调用 manager.publish，topic 分别为 user:{uid} / ticket:{id}。
"""
import asyncio
from unittest import TestCase
from unittest.mock import patch

from app.services import message as message_svc
from app.services import ticket as ticket_svc


class FakeDB:
    # 注意：AsyncSession.add 是同步方法（create_notification 调用时未 await）
    def add(self, o):
        if not getattr(o, "id", None):
            o.id = 1

    async def commit(self):
        pass

    async def refresh(self, o):
        pass


class DummyReq:
    user_id = 7

    def model_dump(self):
        return {"user_id": 7, "event_type": "sys", "title": "t", "content": "c"}


def _make_mgr(captured: dict):
    async def fake_publish(topic, payload):
        captured["topic"] = topic
        captured["payload"] = payload
        return "live"

    return type("M", (), {"publish": staticmethod(fake_publish)})()


class WSPushTest(TestCase):
    def test_ticket_notify_publishes_to_room(self):
        captured = {}
        mgr = _make_mgr(captured)
        with patch.object(ticket_svc, "manager", mgr):
            asyncio.run(ticket_svc._notify_ticket_room(42, "created", status=1))
        self.assertEqual(captured["topic"], "ticket:42")
        self.assertEqual(captured["payload"]["type"], "ticket")
        self.assertEqual(captured["payload"]["action"], "created")

    def test_message_create_notification_pushes_to_user(self):
        captured = {}
        mgr = _make_mgr(captured)
        # 仅 patch manager（create_notification 内部引用模块级 manager）。
        # 发送方用管理员范围（scope=5）通过 B12 的行级校验，专注验证推送 topic。
        from app.services.rbac import ScopeContext

        with patch.object(message_svc, "manager", mgr):
            note = asyncio.run(
                message_svc.create_notification(FakeDB(), DummyReq(), ScopeContext(scope=5))
            )
        self.assertEqual(note.user_id, 7)
        # 关键：topic 必须是 user:{uid}（与 ws.py 鉴权一致），而非旧的不存在的 send_to_user
        self.assertEqual(captured["topic"], "user:7")
        self.assertEqual(captured["payload"]["type"], "notification")
        self.assertEqual(captured["payload"]["id"], 1)
