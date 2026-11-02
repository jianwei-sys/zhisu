import hashlib
import logging
import time
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.redis import redis
from app.models.dorm import DormAssignment, DormBuilding, DormRoom
from app.models.org import StudentProfile, TeacherProfile
from app.models.system import (
    SysPermission,
    SysRole,
    SysRolePermission,
    SysUser,
    SysUserRole,
)

logger = logging.getLogger(__name__)

# 权限码缓存：每次鉴权都要三表 join，QPS 上来后是最稳的热点。
# 用短 TTL + 变更时主动失效，避免脏权限；Redis 不可用时自动退化为直查数据库。
PERM_CACHE_TTL = 60
PERM_CACHE_KEY = "auth:perms:{uid}"

# 熔断：Redis 不可达时，单次连接失败的代价是秒级（实测约 2s）。若不短路，
# 每个鉴权请求都要付这个代价，Redis 挂掉反而把接口拖到不可用。
# 失败后 30 秒内直接跳过缓存层直查数据库，到期再试一次。
_CACHE_DOWN_UNTIL = 0.0
_CACHE_COOLDOWN = 30.0


def _cache_ready() -> bool:
    return time.time() >= _CACHE_DOWN_UNTIL


def _cache_mark_down() -> None:
    global _CACHE_DOWN_UNTIL
    _CACHE_DOWN_UNTIL = time.time() + _CACHE_COOLDOWN


def _perm_cache_key(user_id: int) -> str:
    return PERM_CACHE_KEY.format(uid=user_id)


async def invalidate_permission_cache(user_id: int) -> None:
    """删除某用户的权限码缓存；失败只记日志，不影响主流程。"""
    if not _cache_ready():
        return
    try:
        await redis.delete(_perm_cache_key(user_id))
    except Exception as exc:  # noqa: BLE001 - 缓存失效失败不能影响鉴权
        _cache_mark_down()
        logger.debug("permission cache invalidate failed user=%s: %s", user_id, exc)


def hash_permission_codes(codes: set[str]) -> str:
    """权限快照哈希，用于令牌即时失效（设计 7.1 perms_hash）。"""
    return hashlib.sha256("|".join(sorted(codes)).encode()).hexdigest()


async def recompute_user_perms_hash(user_id: int, db: AsyncSession) -> None:
    """角色/权限变更后重算该用户的权限快照，使旧 token 即时失效。"""
    # 先失效缓存，保证下面读到的是变更后的最新权限
    await invalidate_permission_cache(user_id)
    codes = await get_user_permission_codes(user_id, db)
    user = await db.get(SysUser, user_id)
    if user is None:
        return
    user.perms_hash = hash_permission_codes(codes)
    await db.commit()


@dataclass
class ScopeContext:
    """当前用户的数据可见范围，供业务查询构造过滤条件。

    room_ids 只在 scope=1（本人范围）时填充，取「当前在住」的房间主键。
    学生端的账单、房间详情这类按房间归属的查询需要它，否则 scope=1 只能恒假。
    """

    scope: int
    user_id: int | None = None
    class_id: int | None = None
    college_id: int | None = None
    building_ids: list[int] = field(default_factory=list)
    room_ids: list[int] = field(default_factory=list)


async def _get_user_with_roles(user_id: int, db: AsyncSession) -> SysUser | None:
    stmt = (
        select(SysUser)
        .options(selectinload(SysUser.roles))
        .where(SysUser.id == user_id)
    )
    return (await db.execute(stmt)).scalar_one_or_none()


async def get_user_permission_codes(user_id: int, db: AsyncSession) -> set[str]:
    """查询用户的全部权限码；优先读 Redis 缓存，未命中再走数据库。

    缓存为 SET 结构，空权限不写缓存（否则「无权限」与「未缓存」无法区分）。
    Redis 异常一律退化为直查数据库，鉴权不因缓存层故障而失败。
    """
    key = _perm_cache_key(user_id)
    cached = None
    if _cache_ready():
        try:
            cached = await redis.smembers(key)
        except Exception:  # noqa: BLE001
            _cache_mark_down()
            cached = None
    if cached:
        return set(cached)

    codes = await _load_user_permission_codes(user_id, db)
    if codes and _cache_ready():
        try:
            await redis.sadd(key, *codes)
            await redis.expire(key, PERM_CACHE_TTL)
        except Exception:  # noqa: BLE001
            _cache_mark_down()
    return codes


async def _load_user_permission_codes(user_id: int, db: AsyncSession) -> set[str]:
    """从数据库加载权限码（缓存未命中时的唯一数据来源）。"""
    role_stmt = (
        select(SysRole.role_code)
        .join(SysUserRole, SysUserRole.role_id == SysRole.id)
        .where(
            SysUserRole.user_id == user_id,
            SysRole.is_deleted.is_(False),
            SysRole.status == 1,
        )
    )
    role_codes = set((await db.scalars(role_stmt)).all())
    if "admin" in role_codes:
        return {"*"}

    permission_stmt = (
        select(SysPermission.perm_code)
        .join(SysRolePermission, SysRolePermission.perm_id == SysPermission.id)
        .join(SysUserRole, SysUserRole.role_id == SysRolePermission.role_id)
        .join(SysRole, SysRole.id == SysUserRole.role_id)
        .where(
            SysUserRole.user_id == user_id,
            SysRole.is_deleted.is_(False),
            SysRole.status == 1,
            SysPermission.is_deleted.is_(False),
        )
        .distinct()
    )
    return set((await db.scalars(permission_stmt)).all())


async def get_user_scope(user: SysUser, db: AsyncSession) -> int:
    """返回用户所有有效角色中数值最大的 data_scope。"""
    user_with_roles = await _get_user_with_roles(user.id, db)
    if not user_with_roles:
        return 1

    scopes = [
        role.data_scope
        for role in user_with_roles.roles
        if not role.is_deleted and role.status == 1
    ]
    return max(scopes, default=1)


async def _active_room_ids(db: AsyncSession, user_id: int) -> list[int]:
    """当前用户在住（status=1）的房间主键，供 scope=1 的房间级查询使用。"""
    stmt = (
        select(DormAssignment.room_id)
        .where(
            DormAssignment.student_id == user_id,
            DormAssignment.status == 1,
            DormAssignment.is_deleted.is_(False),
        )
        .distinct()
    )
    return sorted(set((await db.scalars(stmt)).all()))


async def resolve_data_scope(user: SysUser, db: AsyncSession) -> ScopeContext:
    """把角色数据范围解析为业务层可直接消费的范围上下文。"""
    scope = await get_user_scope(user, db)
    if scope == 5:
        return ScopeContext(scope=scope)

    if scope == 4:
        building_ids: set[int] = set()
        assign_stmt = (
            select(DormBuilding.id)
            .join(DormRoom, DormRoom.building_id == DormBuilding.id)
            .join(DormAssignment, DormAssignment.room_id == DormRoom.id)
            .where(
                DormAssignment.student_id == user.id,
                DormAssignment.status == 1,
                DormAssignment.is_deleted.is_(False),
                DormRoom.is_deleted.is_(False),
                DormBuilding.is_deleted.is_(False),
            )
            .distinct()
        )
        building_ids |= set((await db.scalars(assign_stmt)).all())
        manager_stmt = select(DormBuilding.id).where(
            DormBuilding.manager_id == user.id,
            DormBuilding.is_deleted.is_(False),
        )
        building_ids |= set((await db.scalars(manager_stmt)).all())
        if building_ids:
            return ScopeContext(scope=scope, building_ids=sorted(building_ids))
        logger.warning("用户 %s 无可解析的楼栋范围，已退化为本人范围", user.id)
        return ScopeContext(scope=1, user_id=user.id, room_ids=await _active_room_ids(db, user.id))

    if scope in (2, 3):
        student_stmt = select(StudentProfile).where(
            StudentProfile.user_id == user.id,
            StudentProfile.is_deleted.is_(False),
        )
        student = (await db.execute(student_stmt)).scalar_one_or_none()
        if student and (student.class_id is not None or student.college_id is not None):
            return ScopeContext(
                scope=scope,
                class_id=student.class_id,
                college_id=student.college_id,
            )

        teacher_stmt = select(TeacherProfile).where(
            TeacherProfile.user_id == user.id,
            TeacherProfile.is_deleted.is_(False),
        )
        teacher = (await db.execute(teacher_stmt)).scalar_one_or_none()
        if teacher and teacher.college_id is not None:
            return ScopeContext(scope=scope, college_id=teacher.college_id)

        logger.warning("用户 %s 无可解析的班级或学院范围，已退化为本人范围", user.id)
        return ScopeContext(scope=1, user_id=user.id, room_ids=await _active_room_ids(db, user.id))

    return ScopeContext(scope=1, user_id=user.id, room_ids=await _active_room_ids(db, user.id))


def has_any(codes: set[str], required: tuple[str, ...]) -> bool:
    """判断权限集合是否包含所有声明的权限码。"""
    return codes == {"*"} or set(required).issubset(codes)
