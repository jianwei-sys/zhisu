import asyncio
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

from app.api.v1.rbac import assign_perm_to_role, assign_role_to_user
from app.core.exceptions import BizException
from app.models.base import Base
from app.models.dorm import DormBed
from app.models.system import SysUser
from app.schemas.auth import LoginReq
from app.schemas.dorm import DormBuildingCreate, DormRoomCreate, DormRoomUpdate
from app.schemas.rbac import AssignPermReq, AssignRoleReq
from app.services.auth import rotate_refresh
from app.services.dorm import create_room, update_room
from app.services.rbac import ScopeContext


class ScalarResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class AuthRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_refresh_token_is_consumed_only_once(self):
        """同一 refresh 首次可续期；复用（已不在 family 集合）触发整族作废。"""
        user = SysUser(id=1, username="admin", password_hash="hash", status=1)
        db = AsyncMock()
        db.execute.return_value = ScalarResult(user)

        fam = "fam-1"
        with (
            patch(
                "app.services.auth.decode_token",
                return_value={"type": "refresh", "jti": "jti-1", "sub": "1", "fam": fam},
            ),
            patch(
                "app.services.auth.redis.sismember",
                new=AsyncMock(side_effect=[1, 0]),
            ) as sismember,
            patch("app.services.auth.redis.srem", new=AsyncMock()) as srem,
            patch("app.services.auth.redis.sadd", new=AsyncMock()),
            patch("app.services.auth.redis.expire", new=AsyncMock()),
            patch("app.services.auth.redis.smembers", new=AsyncMock(return_value=[])),
            patch(
                "app.services.auth.issue_token_pair",
                new=AsyncMock(return_value="new-pair"),
            ) as issue,
        ):
            results = await asyncio.gather(
                rotate_refresh("token", db),
                rotate_refresh("token", db),
                return_exceptions=True,
            )

        self.assertEqual(results.count("new-pair"), 1)
        self.assertEqual(sum(isinstance(r, BizException) for r in results), 1)
        self.assertEqual(sismember.await_count, 2)
        issue.assert_awaited_once_with(user, db, family_id=fam)
        srem.assert_awaited()


class RbacRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_role_does_not_delete_existing_permissions(self):
        db = AsyncMock()
        db.scalar.return_value = None

        with self.assertRaises(HTTPException) as context:
            await assign_perm_to_role(999, AssignPermReq(perm_ids=[1]), None, db)

        self.assertEqual(context.exception.status_code, 404)
        db.execute.assert_not_awaited()
        db.commit.assert_not_awaited()

    async def test_invalid_user_does_not_delete_existing_roles(self):
        db = AsyncMock()
        db.scalar.return_value = None

        with self.assertRaises(HTTPException) as context:
            await assign_role_to_user(999, AssignRoleReq(role_ids=[1]), None, db)

        self.assertEqual(context.exception.status_code, 404)
        db.execute.assert_not_awaited()
        db.commit.assert_not_awaited()


class DormRegressionTests(unittest.IsolatedAsyncioTestCase):
    async def test_explicit_null_bed_total_is_rejected_before_flush(self):
        db = MagicMock()
        db.flush = AsyncMock()
        room = MagicMock(id=1, building_id=1)

        with patch("app.services.dorm.get_room", new=AsyncMock(return_value=room)):
            with self.assertRaises(HTTPException) as context:
                await update_room(
                    db,
                    room_id=1,
                    req=DormRoomUpdate(bed_total=None),
                    scope=ScopeContext(scope=5),
                )

        self.assertEqual(context.exception.status_code, 400)
        db.flush.assert_not_awaited()

    async def test_create_room_commits_room_and_statistics_once(self):
        db = MagicMock()
        db.flush = AsyncMock()
        db.commit = AsyncMock()
        db.refresh = AsyncMock()
        # 新建房间时 _sync_beds 会先查该房间已有床位，这里模拟「一张都没有」
        db.scalars = AsyncMock(return_value=MagicMock(all=lambda: []))
        request = DormRoomCreate(building_id=1, room_no="101", bed_total=4)

        with (
            patch("app.services.dorm.get_building", new=AsyncMock()),
            patch("app.services.dorm._recalc_building_stats", new=AsyncMock()) as recalc,
        ):
            await create_room(db, request, ScopeContext(scope=5))

        # 房间落库 + 床位补齐各 flush 一次，但对外只提交一次
        db.flush.assert_awaited()
        db.commit.assert_awaited_once()
        recalc.assert_awaited_once_with(db, 1)
        # 床位数 4 应自动物化出 4 条 dorm_bed
        created_beds = [
            call.args[0] for call in db.add.call_args_list if isinstance(call.args[0], DormBed)
        ]
        self.assertEqual(len(created_beds), 4)


class SchemaRegressionTests(unittest.TestCase):
    def test_auth_rejects_database_and_bcrypt_overflow(self):
        with self.assertRaises(ValidationError):
            LoginReq(username="u" * 65, password="password")
        with self.assertRaises(ValidationError):
            LoginReq(username="user", password="\u5bc6" * 25)

    def test_dorm_rejects_invalid_domain_values(self):
        invalid_requests = (
            lambda: DormBuildingCreate(building_code="x" * 33, building_name="A"),
            lambda: DormRoomCreate(building_id=1, room_no="101", floor=-1),
            lambda: DormRoomCreate(building_id=1, room_no="101", room_type=3),
            lambda: DormRoomCreate(building_id=1, room_no="101", bed_total=-1),
            lambda: DormRoomCreate(building_id=1, room_no="101", status=99),
        )
        for invalid_request in invalid_requests:
            with self.subTest(invalid_request=invalid_request):
                with self.assertRaises(ValidationError):
                    invalid_request()

    def test_explicit_null_bed_total_remains_visible_to_service(self):
        request = DormRoomUpdate(bed_total=None)
        self.assertEqual(request.model_dump(exclude_unset=True), {"bed_total": None})

    def test_all_models_are_registered_for_schema_comparison(self):
        import app.models  # noqa: F401

        self.assertEqual(len(Base.metadata.tables), 38)


class AiThreadScopeTests(unittest.TestCase):
    """AI 会话必须按用户命名空间隔离，否则可读写他人对话（B01）。"""

    def test_thread_id_is_namespaced_by_user(self):
        from app.api.v1.ai import _thread_config

        alice = SysUser(id=1, username="alice", password_hash="h", status=1)
        bob = SysUser(id=2, username="bob", password_hash="h", status=1)

        self.assertEqual(
            _thread_config(alice, "same-session")["configurable"]["thread_id"],
            "user:1:same-session",
        )
        # 同一个 session_id 落到不同用户命名空间，互不可见
        self.assertNotEqual(
            _thread_config(alice, "same-session")["configurable"]["thread_id"],
            _thread_config(bob, "same-session")["configurable"]["thread_id"],
        )


if __name__ == "__main__":
    unittest.main()
