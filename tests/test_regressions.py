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
        """同一 refresh 首次可续期；复用（srem 已删不到该 jti）触发整族作废。

        实现已改为「以 srem 返回值判定消费」的原子写法，故这里模拟 srem 的返回值，
        并且必须把 redis 的 set/delete 一并 patch：重放分支会用到它们，漏 patch 就会
        打真实 Redis，用例既依赖外部服务、又会被执行顺序影响（FakeRedis 泄漏时才绿）。
        """
        user = SysUser(id=1, username="admin", password_hash="hash", status=1)
        db = AsyncMock()
        db.execute.return_value = ScalarResult(user)

        fam = "fam-1"
        with (
            patch(
                "app.services.auth.decode_token",
                return_value={"type": "refresh", "jti": "jti-1", "sub": "1", "fam": fam},
            ),
            # 第一次 srem=1（本请求消费成功）；之后为 0（重放：家族集合已删/在线集合清理）
            patch(
                "app.services.auth.redis.srem",
                new=AsyncMock(side_effect=[1, 0, 0]),
            ) as srem,
            patch("app.services.auth.redis.sadd", new=AsyncMock()),
            patch("app.services.auth.redis.expire", new=AsyncMock()),
            patch("app.services.auth.redis.smembers", new=AsyncMock(return_value=[])),
            patch("app.services.auth.redis.set", new=AsyncMock()),
            patch("app.services.auth.redis.delete", new=AsyncMock()) as fam_delete,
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
        self.assertGreaterEqual(srem.await_count, 2)
        issue.assert_awaited_once_with(user, db, family_id=fam)
        # 重放分支必须整族作废（删家族集合）
        fam_delete.assert_awaited()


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


class RetrieverFilterTests(unittest.TestCase):
    """知识库受众过滤（B18）：管理员/宿管不能被当成 teacher 而漏掉学生专属文档。"""

    def test_admin_has_no_audience_filter(self):
        from app.ai.retriever import build_payload_filter
        from app.services.rbac import ScopeContext

        flt = build_payload_filter(ScopeContext(scope=5))
        self.assertEqual(list(flt.must or []), [])

    def test_student_sees_student_audience(self):
        from app.ai.retriever import build_payload_filter
        from app.services.rbac import ScopeContext

        flt = build_payload_filter(ScopeContext(scope=1, user_id=1))
        cond = flt.must[0]
        self.assertEqual(cond.key, "audience")
        self.assertEqual(sorted(cond.match.any), ["all", "student"])

    def test_teacher_sees_teacher_audience(self):
        from app.ai.retriever import build_payload_filter
        from app.services.rbac import ScopeContext

        flt = build_payload_filter(ScopeContext(scope=3, college_id=1))
        cond = flt.must[0]
        self.assertEqual(sorted(cond.match.any), ["all", "teacher"])

    def test_dorm_manager_scoped_by_building_without_audience(self):
        from app.ai.retriever import build_payload_filter
        from app.services.rbac import ScopeContext

        flt = build_payload_filter(ScopeContext(scope=4, building_ids=[7]))
        self.assertEqual(list(flt.must or []), [])  # 宿管不限受众
        self.assertEqual(len(flt.should or []), 2)  # 楼栋命中 或 全校通用


class MessageScopeTests(unittest.IsolatedAsyncioTestCase):
    """消息写操作的数据范围校验（B12）：不能给任意用户发信、不能跨楼栋发公告。"""

    def test_student_cannot_publish_notice(self):
        from app.services.message import _ensure_can_notice
        from app.services.rbac import ScopeContext

        with self.assertRaises(HTTPException):
            _ensure_can_notice(ScopeContext(scope=1, user_id=1), [1])

    def test_dorm_manager_cannot_publish_school_wide_notice(self):
        from app.services.message import _ensure_can_notice
        from app.services.rbac import ScopeContext

        with self.assertRaises(HTTPException):
            _ensure_can_notice(ScopeContext(scope=4, building_ids=[1]), None)

    def test_dorm_manager_cannot_target_other_building(self):
        from app.services.message import _ensure_can_notice
        from app.services.rbac import ScopeContext

        with self.assertRaises(HTTPException):
            _ensure_can_notice(ScopeContext(scope=4, building_ids=[1]), [2])

    def test_dorm_manager_can_target_own_building(self):
        from app.services.message import _ensure_can_notice
        from app.services.rbac import ScopeContext

        _ensure_can_notice(ScopeContext(scope=4, building_ids=[1]), [1])  # 不抛异常

    def test_admin_can_publish_school_wide_notice(self):
        from app.services.message import _ensure_can_notice
        from app.services.rbac import ScopeContext

        _ensure_can_notice(ScopeContext(scope=5), None)

    async def test_student_cannot_send_notification(self):
        from app.services.message import _ensure_can_notify
        from app.services.rbac import ScopeContext

        with self.assertRaises(HTTPException):
            await _ensure_can_notify(AsyncMock(), ScopeContext(scope=1, user_id=1), 2)

    async def test_dorm_manager_cannot_notify_outside_buildings(self):
        from app.services.message import _ensure_can_notify
        from app.services.rbac import ScopeContext

        db = AsyncMock()
        db.scalar.return_value = None  # 目标用户不在管辖楼栋有在住记录
        with self.assertRaises(HTTPException):
            await _ensure_can_notify(db, ScopeContext(scope=4, building_ids=[1]), 2)

    async def test_admin_can_notify_anyone(self):
        from app.services.message import _ensure_can_notify
        from app.services.rbac import ScopeContext

        await _ensure_can_notify(AsyncMock(), ScopeContext(scope=5), 2)  # 不抛异常


class UtilityPricingTests(unittest.TestCase):
    """阶梯计费口径（B06）：累进分段 + 免费额度取第一档。"""

    @staticmethod
    def _price(tier_start, tier_end, unit_price, free_quota=0):
        from types import SimpleNamespace

        return SimpleNamespace(
            tier_start=tier_start,
            tier_end=tier_end,
            unit_price=unit_price,
            free_quota=free_quota,
        )

    def test_no_price_configured_charges_nothing(self):
        from decimal import Decimal

        from app.services.utility import _calc_tiered

        free, fee = _calc_tiered(Decimal("300"), [])
        self.assertEqual((free, fee), (Decimal("0.00"), Decimal("0.00")))

    def test_single_tier_keeps_legacy_behaviour(self):
        """只配一档时，结果必须与旧实现（免费额度 + 单一单价）一致。"""
        from decimal import Decimal

        from app.services.utility import _calc_tiered

        free, fee = _calc_tiered(Decimal("300"), [self._price(0, None, "0.5000", "20.00")])
        self.assertEqual(free, Decimal("20.00"))
        self.assertEqual(fee, Decimal("140.00"))  # (300 - 20) * 0.5

    def test_usage_below_quota_is_free(self):
        from decimal import Decimal

        from app.services.utility import _calc_tiered

        free, fee = _calc_tiered(Decimal("10"), [self._price(0, None, "0.5000", "20.00")])
        self.assertEqual((free, fee), (Decimal("10.00"), Decimal("0.00")))

    def test_multi_tier_is_progressive(self):
        """300 度、免费 20 度：0-200 段 0.5 元、200-400 段 0.6 元 → 100 + 48。"""
        from decimal import Decimal

        from app.services.utility import _calc_tiered

        prices = [
            self._price(0, 200, "0.5000", "20.00"),
            self._price(200, 400, "0.6000"),
            self._price(400, None, "0.8000"),
        ]
        free, fee = _calc_tiered(Decimal("300"), prices)
        self.assertEqual(free, Decimal("20.00"))
        self.assertEqual(fee, Decimal("148.00"))

    def test_top_tier_takes_the_rest(self):
        """500 度：100 + 120 + (500-20-400)*0.8 = 284。"""
        from decimal import Decimal

        from app.services.utility import _calc_tiered

        prices = [
            self._price(0, 200, "0.5000", "20.00"),
            self._price(200, 400, "0.6000"),
            self._price(400, None, "0.8000"),
        ]
        _, fee = _calc_tiered(Decimal("500"), prices)
        self.assertEqual(fee, Decimal("284.00"))


class StudentScopeTests(unittest.TestCase):
    """学生（scope=1）数据范围：水电与房间查询必须按在住房间放行，而不是恒空。"""

    @staticmethod
    def _sql(stmt) -> str:
        return str(stmt.compile(compile_kwargs={"literal_binds": True})).lower()

    def test_bills_use_own_rooms_when_student(self):
        from sqlalchemy import select

        from app.models.utility import UtilBill
        from app.services.rbac import ScopeContext
        from app.services.utility import _util_scope_where

        stmt = _util_scope_where(
            select(UtilBill), UtilBill.building_id, ScopeContext(scope=1, user_id=7, room_ids=[5])
        )
        sql = self._sql(stmt)
        self.assertIn("util_bill.room_id in (5)", sql)
        self.assertNotIn("false", sql)

    def test_payments_go_through_bill_room(self):
        from sqlalchemy import select

        from app.models.utility import UtilPayment
        from app.services.rbac import ScopeContext
        from app.services.utility import _util_scope_where

        stmt = _util_scope_where(
            select(UtilPayment), UtilPayment.bill_id, ScopeContext(scope=1, user_id=7, room_ids=[5])
        )
        sql = self._sql(stmt)
        # 必须走 EXISTS 关联账单，而不是把 bill_id 直接跟房间集合比
        self.assertIn("exists", sql)
        self.assertIn("util_bill.room_id in (5)", sql)

    def test_student_without_assignment_sees_nothing(self):
        from sqlalchemy import select

        from app.models.utility import UtilBill
        from app.services.rbac import ScopeContext
        from app.services.utility import _util_scope_where

        sql = self._sql(
            _util_scope_where(
                select(UtilBill), UtilBill.building_id, ScopeContext(scope=1, user_id=7)
            )
        )
        self.assertIn("false", sql)

    def test_class_and_college_scope_still_empty(self):
        from sqlalchemy import select

        from app.models.utility import UtilBill
        from app.services.rbac import ScopeContext
        from app.services.utility import _util_scope_where

        for scope in (2, 3):
            sql = self._sql(
                _util_scope_where(
                    select(UtilBill), UtilBill.building_id, ScopeContext(scope=scope, user_id=7)
                )
            )
            self.assertIn("false", sql, f"scope={scope} 应保持恒假")

    def test_room_scope4_uses_building_ids(self):
        from sqlalchemy import select

        from app.models.dorm import DormRoom
        from app.services.rbac import ScopeContext
        from app.services.utility import _util_scope_where

        sql = self._sql(
            _util_scope_where(
                select(DormRoom), DormRoom.id, ScopeContext(scope=4, building_ids=[3])
            )
        )
        self.assertIn("dorm_room.building_id in (3)", sql)

    def test_assignment_out_exposes_room_names(self):
        from app.schemas.dorm import DormAssignmentOut

        fields = DormAssignmentOut.model_fields
        for name in ("building_name", "room_no", "bed_no"):
            self.assertIn(name, fields)
            self.assertIsNone(fields[name].default)


if __name__ == "__main__":
    unittest.main()
