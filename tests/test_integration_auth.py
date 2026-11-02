"""接口集成测试矩阵（TC-AUTH / TC-RBAC / TC-TICKET）。

目标：在独立测试库（zhisu_test）中端到端验证 P0/P1 落地成果：
- 统一响应信封 R[T]（code/data/trace_id）
- 认证：登录契约（access_token + user + permissions）、refresh HttpOnly Cookie
- family 整族作废（refresh 复用即判泄露）
- perms_hash 即时失效（改权限后旧 token 401）
- logout-all 踢掉全部会话
- RBAC 数据范围解析、权限门禁
- 工单域权限门禁（无权限 403 / 有权限 200）

工程说明：
- 顶部设置的环境变量必须在 import app 之前生效，使 engine 指向测试库。
- 全程使用**单一事件循环**（LOOP），HTTP 用 httpx.AsyncClient(ASGITransport)，
  避免全局异步引擎在多个 asyncio.run / TestClient 循环间复用连接导致 transport 错误。
- Redis 用内存 FakeRedis 注入，确定性验证 family 集合 / 黑名单逻辑。
"""
import asyncio
import os
import unittest

# —— 必须在 import app 之前设置，覆盖 .env ——
os.environ["MYSQL_DB"] = "zhisu_test"
os.environ["APP_ENV"] = "dev"  # 非 prod：允许 COOKIE_SECURE=False、默认 JWT_SECRET

import httpx
from httpx import ASGITransport
from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.redis as redis_mod
import app.services.auth as auth_svc
import app.api.v1.deps as deps_mod
from app.core.config import settings
from app.db.session import engine
from app.main import app
from app.models.base import Base
from app.models.system import (
    SysPermission,
    SysRole,
    SysRolePermission,
    SysUser,
    SysUserRole,
)
from app.services.auth import pwd_context

from app import models  # 触发全部模型注册（38 张表）；注意不要 `import app.models`，会遮蔽 app 实例

Session = async_sessionmaker(engine, expire_on_commit=False)

API = "/api/v1"
TEST_PASSWORD = "Passw0rd!9"

# 测试库与主库物理隔离；全程复用单一事件循环
IDS: dict = {}
LOOP = asyncio.new_event_loop()
asyncio.set_event_loop(LOOP)


def run(coro):
    return LOOP.run_until_complete(coro)


class FakeRedis:
    """内存异步 Redis 替身：仅实现认证/鉴权用到的原语。"""

    def __init__(self):
        self._data: dict = {}
        self._sets: dict = {}
        self._ttl: dict = {}

    async def sadd(self, key, *members):
        s = self._sets.setdefault(key, set())
        added = 0
        for m in members:
            if m not in s:
                s.add(m)
                added += 1
        return added

    async def srem(self, key, *members):
        s = self._sets.get(key)
        if not s:
            return 0
        removed = 0
        for m in members:
            if m in s:
                s.discard(m)
                removed += 1
        return removed

    async def smembers(self, key):
        return set(self._sets.get(key, set()))

    async def sismember(self, key, member):
        return member in self._sets.get(key, set())

    async def expire(self, key, ttl):
        self._ttl[key] = ttl
        return True

    async def set(self, key, value, ex=None):
        self._data[key] = str(value)
        if ex:
            self._ttl[key] = ex
        return True

    async def get(self, key):
        return self._data.get(key)

    async def delete(self, key, *keys):
        for k in (key, *keys):
            self._data.pop(k, None)
            self._sets.pop(k, None)
            self._ttl.pop(k, None)
        return True

    async def flushdb(self):
        self._data.clear()
        self._sets.clear()
        self._ttl.clear()
        return True


# --------------------------------------------------------------------------- #
# bootstrap / seed
# --------------------------------------------------------------------------- #
async def _bootstrap_db() -> None:
    admin_url = settings.MYSQL_DSN.replace(f"/{settings.MYSQL_DB}", "/mysql")
    admin_engine = create_async_engine(admin_url)
    async with admin_engine.connect() as conn:
        await conn.execute(text(f"DROP DATABASE IF EXISTS {settings.MYSQL_DB}"))
        await conn.execute(
            text(f"CREATE DATABASE {settings.MYSQL_DB} CHARACTER SET utf8mb4")
        )
    await admin_engine.dispose()
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c))


async def _seed_base() -> None:
    pw = pwd_context.hash(TEST_PASSWORD)
    async with Session() as db:
        ticket_perm = SysPermission(
            perm_code="ticket:manage", perm_name="工单管理", module="ticket"
        )
        db.add(ticket_perm)
        await db.flush()

        admin_role = SysRole(role_code="admin", role_name="管理员", data_scope=5, status=1)
        tester_role = SysRole(role_code="tester", role_name="测试员", data_scope=5, status=1)
        db.add_all([admin_role, tester_role])
        await db.flush()

        db.add(SysRolePermission(role_id=tester_role.id, perm_id=ticket_perm.id))
        await db.flush()

        admin_u = SysUser(
            username="it_admin", password_hash=pw, real_name="管理员", user_type=1,
            status=1, perms_hash=None,
        )
        tester_u = SysUser(
            username="it_tester", password_hash=pw, real_name="测试员", user_type=2,
            status=1, perms_hash=None,
        )
        db.add_all([admin_u, tester_u])
        await db.flush()

        db.add(SysUserRole(user_id=admin_u.id, role_id=admin_role.id))
        db.add(SysUserRole(user_id=tester_u.id, role_id=tester_role.id))
        await db.commit()

        IDS.update(
            admin_role_id=admin_role.id,
            tester_role_id=tester_role.id,
            admin_user_id=admin_u.id,
            tester_user_id=tester_u.id,
        )


async def _reset_tester_role() -> None:
    async with Session() as db:
        await db.execute(
            delete(SysUserRole).where(SysUserRole.user_id == IDS["tester_user_id"])
        )
        db.add(
            SysUserRole(
                user_id=IDS["tester_user_id"], role_id=IDS["tester_role_id"]
            )
        )
        await db.execute(
            text(f"UPDATE sys_user SET perms_hash = NULL WHERE id = {IDS['tester_user_id']}")
        )
        await db.commit()


# 模块加载即建库 + 播种（单一循环内完成）
run(_bootstrap_db())
run(_seed_base())


# --------------------------------------------------------------------------- #
# 用例
# --------------------------------------------------------------------------- #
class IntegrationAuthTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        run(engine.dispose())

    def setUp(self):
        self.redis = FakeRedis()
        redis_mod.redis = self.redis
        auth_svc.redis = self.redis
        deps_mod.redis = self.redis

    def tearDown(self):
        run(_reset_tester_role())

    def _client(self):
        return httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    # —— TC-AUTH-01：登录契约 + 信封 + refresh Cookie —— #
    def test_tc_auth_01_login_contract_and_cookie(self):
        async def go():
            async with self._client() as c:
                r = await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )
                self.assertEqual(r.status_code, 200)
                body = r.json()
                self.assertEqual(body["code"], 0)
                self.assertIn("trace_id", body)
                self.assertIn("data", body)
                self.assertTrue(body["data"]["access_token"])
                self.assertEqual(body["data"]["user"]["username"], "it_admin")
                self.assertIn("permissions", body["data"])
                ck = r.cookies.get("refresh_token")
                self.assertIsNotNone(ck)
                self.assertIn("HttpOnly", r.headers.get("set-cookie", ""))
                self.assertIn("Path=/api/v1/auth/refresh", r.headers.get("set-cookie", ""))
        run(go())

    # —— TC-AUTH-02：/me 鉴权 —— #
    def test_tc_auth_02_me_requires_valid_token(self):
        async def go():
            async with self._client() as c:
                login = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()
                tok = login["data"]["access_token"]
                ok = await c.get(
                    f"{API}/auth/me", headers={"Authorization": f"Bearer {tok}"}
                )
                self.assertEqual(ok.status_code, 200)
                self.assertEqual(ok.json()["data"]["username"], "it_admin")
                no = await c.get(f"{API}/auth/me")
                self.assertEqual(no.status_code, 401)
        run(go())

    # —— TC-AUTH-03：refresh 复用触发 family 整族作废 —— #
    def test_tc_auth_03_refresh_replay_revokes_family(self):
        async def go():
            async with self._client() as c:
                login = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                ))
                refresh_tok = login.cookies.get("refresh_token")
                old_access = login.json()["data"]["access_token"]
                self.assertIsNotNone(refresh_tok)

                r1 = await c.post(
                    f"{API}/auth/refresh", cookies={"refresh_token": refresh_tok}
                )
                self.assertEqual(r1.status_code, 200)
                self.assertTrue(r1.json()["data"]["access_token"])

                r2 = await c.post(
                    f"{API}/auth/refresh", cookies={"refresh_token": refresh_tok}
                )
                self.assertEqual(r2.status_code, 401)

                r3 = await c.get(
                    f"{API}/auth/me", headers={"Authorization": f"Bearer {old_access}"}
                )
                self.assertEqual(r3.status_code, 401)
        run(go())

    # —— TC-AUTH-04：perms_hash 即时失效 —— #
    def test_tc_auth_04_perms_hash_invalidation(self):
        async def go():
            async with self._client() as c:
                tester_login = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_tester", "password": TEST_PASSWORD},
                )).json()
                tester_tok = tester_login["data"]["access_token"]
                self.assertIn("ticket:manage", tester_login["data"]["permissions"])

                admin_login = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()
                admin_tok = admin_login["data"]["access_token"]

                revoke = await c.post(
                    f"{API}/rbac/users/{IDS['tester_user_id']}/roles",
                    json={"role_ids": []},
                    headers={"Authorization": f"Bearer {admin_tok}"},
                )
                self.assertEqual(revoke.status_code, 200)

                stale = await c.get(
                    f"{API}/auth/me", headers={"Authorization": f"Bearer {tester_tok}"}
                )
                self.assertEqual(stale.status_code, 401)
                self.assertIn("权限已变更", stale.json()["message"])
        run(go())

    # —— TC-AUTH-05：logout-all 踢掉全部会话 —— #
    def test_tc_auth_05_logout_all(self):
        async def go():
            async with self._client() as c:
                login = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()
                tok = login["data"]["access_token"]
                out = await c.post(
                    f"{API}/auth/logout-all", headers={"Authorization": f"Bearer {tok}"}
                )
                self.assertEqual(out.status_code, 200)
                me = await c.get(
                    f"{API}/auth/me", headers={"Authorization": f"Bearer {tok}"}
                )
                self.assertEqual(me.status_code, 401)
        run(go())

    # —— TC-RBAC-01：数据范围解析 + 权限枚举（admin 全范围） —— #
    def test_tc_rbac_01_scope_and_permissions(self):
        async def go():
            async with self._client() as c:
                login = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()
                tok = login["data"]["access_token"]
                r = await c.get(
                    f"{API}/rbac/me/permissions",
                    headers={"Authorization": f"Bearer {tok}"},
                )
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["data"]["data_scope"], 5)
                self.assertIn("ticket:manage", r.json()["data"]["permissions"])
        run(go())

    # —— TC-RBAC-02：权限目录可读（前端渲染勾选树的前提） —— #
    def test_tc_rbac_02_permission_catalog(self):
        async def go():
            async with self._client() as c:
                tok = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()["data"]["access_token"]
                h = {"Authorization": f"Bearer {tok}"}
                r = await c.get(f"{API}/rbac/permissions", headers=h)
                self.assertEqual(r.status_code, 200)
                rows = r.json()["data"]
                self.assertIsInstance(rows, list)
                if rows:
                    first = rows[0]
                    for field in ("id", "perm_code", "perm_name", "module", "perm_type", "sort"):
                        self.assertIn(field, first)
                    # 按 module 过滤必须真的生效
                    module = first["module"]
                    filtered = await c.get(
                        f"{API}/rbac/permissions", params={"module": module}, headers=h
                    )
                    self.assertEqual(filtered.status_code, 200)
                    self.assertTrue(all(x["module"] == module for x in filtered.json()["data"]))
        run(go())

    # —— TC-RBAC-03：角色权限可回填，覆盖写入后读回一致 —— #
    def test_tc_rbac_03_role_permission_roundtrip(self):
        async def go():
            async with self._client() as c:
                tok = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()["data"]["access_token"]
                h = {"Authorization": f"Bearer {tok}"}
                role_id = IDS["tester_role_id"]
                before = await c.get(f"{API}/rbac/roles/{role_id}/permissions", headers=h)
                self.assertEqual(before.status_code, 200)
                original = before.json()["data"]["perm_ids"]
                # 原样写回：验证覆盖接口与回读接口口径一致，且不改变实际绑定
                wrote = await c.post(
                    f"{API}/rbac/roles/{role_id}/permissions",
                    json={"perm_ids": original},
                    headers=h,
                )
                self.assertEqual(wrote.status_code, 200)
                after = await c.get(f"{API}/rbac/roles/{role_id}/permissions", headers=h)
                self.assertEqual(after.json()["data"]["perm_ids"], original)
        run(go())

    # —— TC-RBAC-04：用户检索（配角色选人，避免手填 user_id） —— #
    def test_tc_rbac_04_list_users(self):
        async def go():
            async with self._client() as c:
                tok = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()["data"]["access_token"]
                h = {"Authorization": f"Bearer {tok}"}
                all_users = await c.get(f"{API}/rbac/users", headers=h)
                self.assertEqual(all_users.status_code, 200)
                self.assertTrue(all_users.json()["data"])
                hit = await c.get(
                    f"{API}/rbac/users", params={"keyword": "it_"}, headers=h
                )
                self.assertEqual(hit.status_code, 200)
                self.assertTrue(all("it_" in x["username"] for x in hit.json()["data"]))
                self.assertIn("real_name", hit.json()["data"][0])
        run(go())

    # —— TC-RBAC-05：用户角色可回填（覆盖语义，必须能读现状） —— #
    def test_tc_rbac_05_user_role_roundtrip(self):
        async def go():
            async with self._client() as c:
                tok = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()["data"]["access_token"]
                h = {"Authorization": f"Bearer {tok}"}
                uid = IDS["tester_user_id"]
                before = await c.get(f"{API}/rbac/users/{uid}/roles", headers=h)
                self.assertEqual(before.status_code, 200)
                original = before.json()["data"]["role_ids"]
                try:
                    # 换成 admin 角色，读回应能看到；再恢复原状
                    wrote = await c.post(
                        f"{API}/rbac/users/{uid}/roles",
                        json={"role_ids": [IDS["admin_role_id"]]},
                        headers=h,
                    )
                    self.assertEqual(wrote.status_code, 200)
                    mid = await c.get(f"{API}/rbac/users/{uid}/roles", headers=h)
                    self.assertEqual(mid.json()["data"]["role_ids"], [IDS["admin_role_id"]])
                finally:
                    await c.post(
                        f"{API}/rbac/users/{uid}/roles",
                        json={"role_ids": original},
                        headers=h,
                    )
                restored = await c.get(f"{API}/rbac/users/{uid}/roles", headers=h)
                self.assertEqual(restored.json()["data"]["role_ids"], original)
        run(go())

    # —— TC-TICKET-01：有权限可创建工单 —— #
    def test_tc_ticket_01_create_with_permission(self):
        async def go():
            async with self._client() as c:
                admin_tok = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_admin", "password": TEST_PASSWORD},
                )).json()["data"]["access_token"]
                r = await c.post(
                    f"{API}/tickets",
                    json={"title": "灯坏了", "content": "301 灯不亮", "category": 1, "priority": 2},
                    headers={"Authorization": f"Bearer {admin_tok}"},
                )
                self.assertEqual(r.status_code, 200)
                self.assertEqual(r.json()["code"], 0)
                self.assertTrue(r.json()["data"]["id"])
        run(go())

    # —— TC-TICKET-02：无权限列表工单被 403 —— #
    def test_tc_ticket_02_list_without_permission_forbidden(self):
        async def go():
            async with self._client() as c:
                tester_tok = (await c.post(
                    f"{API}/auth/login",
                    json={"username": "it_tester", "password": TEST_PASSWORD},
                )).json()["data"]["access_token"]
                r = await c.get(
                    f"{API}/tickets", headers={"Authorization": f"Bearer {tester_tok}"}
                )
                self.assertEqual(r.status_code, 403)
        run(go())


if __name__ == "__main__":
    unittest.main()
