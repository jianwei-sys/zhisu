"""WebSocket 网关（前缀通过 include_router 挂到 /api/v1）。

端点：
- GET /ws?token=...&topic=user:{uid}|ticket:{id}

鉴权：token 为 access token（query 参数传入，因浏览器 WS 不支持自定义头）。
topic 解析：
- 缺省或 `user:{uid}`：仅本人可订阅自己的通知通道；
- `ticket:{id}`：校验当前用户对工单有可见权限（rbac 数据范围 + 工单归属）。
离线补推与多实例投递由 app.ws.manager 负责。
心跳：建立连接后每 25s 发一次 ping，客户端回任意文本即视为存活；30s 无消息则探测。
"""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models.system import SysUser
from app.services.auth import decode_token
from app.services.rbac import resolve_data_scope
from app.services.ticket import user_can_view_ticket
from app.ws.manager import manager

router = APIRouter(tags=["websocket"])

PING_INTERVAL = 25.0
IDLE_TIMEOUT = 30.0


async def _auth_user(token: str | None, db: AsyncSession) -> SysUser | None:
    if not token:
        return None
    try:
        payload = decode_token(token)
        if payload.get("type") != "access":
            return None
        user = await db.get(SysUser, int(payload["sub"]))
        if user is None or user.is_deleted or user.status != 1:
            return None
        return user
    except Exception:
        return None


async def _resolve_topic(topic: str | None, user: SysUser, db: AsyncSession) -> str | None:
    """校验并返回可订阅的 topic；不合法返回 None。"""
    if not topic or topic == "notifications":
        return f"user:{user.id}"
    if topic.startswith("user:"):
        # 只允许订阅自己的通知通道
        try:
            uid = int(topic.split(":", 1)[1])
        except (ValueError, IndexError):
            return None
        return f"user:{user.id}" if uid == user.id else None
    if topic.startswith("ticket:"):
        try:
            tid = int(topic.split(":", 1)[1])
        except (ValueError, IndexError):
            return None
        scope = await resolve_data_scope(user, db)
        if not await user_can_view_ticket(db, user, scope, tid):
            return None
        return topic
    return None


@router.websocket("/ws")
async def gateway_websocket(websocket: WebSocket, db: AsyncSession = Depends(get_db)):
    token = websocket.query_params.get("token")
    raw_topic = websocket.query_params.get("topic")
    user = await _auth_user(token, db)
    if user is None:
        await websocket.close(code=4401)
        return
    topic = await _resolve_topic(raw_topic, user, db)
    if topic is None:
        await websocket.close(code=4403)
        return

    offline = await manager.connect(topic, websocket)
    if offline:
        # 离线补推已完成，可在此记录埋点；此处仅正常继续
        pass

    ping_task = asyncio.create_task(_ping_loop(websocket))
    try:
        while True:
            try:
                data = await asyncio.wait_for(
                    websocket.receive_text(), timeout=IDLE_TIMEOUT
                )
            except asyncio.TimeoutError:
                # 空闲超时：发 ping 探测（客户端若仍在线会回 pong）
                try:
                    await websocket.send_text(json.dumps({"type": "ping"}))
                except Exception:
                    break
                continue
            except WebSocketDisconnect:
                break
            # 客户端心跳/任意消息：忽略内容，保持连接
            try:
                parsed = json.loads(data)
                if parsed.get("type") == "pong":
                    continue
            except Exception:
                continue
    finally:
        ping_task.cancel()
        manager.disconnect(topic, websocket)


async def _ping_loop(websocket: WebSocket) -> None:
    """周期性服务端 ping（兜底探测，客户端断网时 send 会抛错由外层捕获）。"""
    try:
        while True:
            await asyncio.sleep(PING_INTERVAL)
            try:
                await websocket.send_text(json.dumps({"type": "ping"}))
            except Exception:
                break
    except asyncio.CancelledError:
        pass
