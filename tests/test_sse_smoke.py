"""AI SSE 流式端点端到端冒烟（真实 MySQL 测试库 + 真实 Ollama + 单事件循环）。

验证：
- TC-AI-SSE-01 鉴权 + 非流式分支（small_talk）：返回 SSE，含 type=done 事件与答案
- TC-AI-SSE-02 流式分支（kb_qa）：返回至少一条 type=delta 事件 + type=done

实现说明：复用与 test_integration_auth 相同的「单 asyncio 事件循环 + httpx ASGITransport」
方案，确保 seed 建表、鉴权、请求全程使用同一事件循环下的 Redis/MySQL 连接，
避免模块级单例连接跨循环失效（'NoneType' send）。
"""
import asyncio
import json
import os
import unittest
from urllib.parse import quote_plus

os.environ["MYSQL_DB"] = "zhisu_sse_test"
os.environ["APP_ENV"] = "dev"

import httpx  # noqa: E402
from httpx import ASGITransport  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.db.session import engine  # noqa: E402
from app.models.base import Base  # noqa: E402
from app.models.system import (  # noqa: E402
    SysPermission,
    SysRole,
    SysRolePermission,
    SysUser,
    SysUserRole,
)
from app.services.auth import pwd_context  # noqa: E402

import app.models  # noqa: E402  (触发全部模型注册)
from app.main import app  # noqa: E402

TEST_PASSWORD = "Passw0rd!9"
API = "/api/v1"


async def _seed():
    root_dsn = (
        f"mysql+aiomysql://{quote_plus(settings.MYSQL_USER)}:"
        f"{quote_plus(settings.MYSQL_PASSWORD)}@"
        f"{settings.MYSQL_HOST}:{settings.MYSQL_PORT}/"
    )
    root_eng = create_async_engine(root_dsn)
    async with root_eng.connect() as conn:
        await conn.execute(text(f"CREATE DATABASE IF NOT EXISTS {settings.MYSQL_DB}"))
    await root_eng.dispose()

    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.drop_all(c))
        await conn.run_sync(lambda c: Base.metadata.create_all(c))

    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as db:
        admin = SysUser(
            username="sse_admin",
            password_hash=pwd_context.hash(TEST_PASSWORD),
            real_name="SSE Admin",
            status=1,
            user_type=1,
        )
        db.add(admin)
        await db.flush()
        role = SysRole(role_name="sse_admin", role_code="sse_admin", status=1)
        db.add(role)
        await db.flush()
        perm = SysPermission(perm_code="kb:read", perm_name="知识库读取", module="kb")
        db.add(perm)
        await db.flush()
        db.add(SysRolePermission(role_id=role.id, perm_id=perm.id))
        db.add(SysUserRole(user_id=admin.id, role_id=role.id))
        await db.commit()


async def _login(client: httpx.AsyncClient) -> str:
    r = await client.post(
        f"{API}/auth/login",
        json={"username": "sse_admin", "password": TEST_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]["access_token"]


async def _stream_events(client, token, question):
    async with client.stream(
        "POST",
        f"{API}/ai/chat/stream",
        json={"question": question},
        headers={"Authorization": f"Bearer {token}"},
    ) as resp:
        assert resp.status_code == 200, await resp.aread()
        events = []
        async for line in resp.aiter_lines():
            line = line.strip()
            if line.startswith("data: "):
                events.append(json.loads(line[len("data: "):]))
        return events


async def main():
    await _seed()
    transport = ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        token = await _login(client)

        # TC-AI-SSE-01 small_talk：非流式分支，应含 done 事件与答案
        events = await _stream_events(client, token, "你好，你是谁？")
        assert any(e.get("type") == "done" for e in events), events
        done = next(e for e in events if e.get("type") == "done")
        assert done.get("answer"), "small_talk 应有答案"
        print("TC-AI-SSE-01 ok:", done["answer"][:30])

        # TC-AI-SSE-02 kb_qa：流式分支，应产生 delta 事件
        events = await _stream_events(client, token, "怎么报修水管？")
        deltas = [e for e in events if e.get("type") == "delta"]
        assert len(deltas) > 0, "kb_qa 应至少产生一条 delta 事件"
        assert any(e.get("type") == "done" for e in events)
        print(f"TC-AI-SSE-02 ok: deltas={len(deltas)}")
    print("SSE_SMOKE_OK")


class SseSmokeTests(unittest.TestCase):
    def test_sse_pipeline(self):
        asyncio.run(main())


if __name__ == "__main__":
    unittest.main()
