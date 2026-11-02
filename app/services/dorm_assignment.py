"""住宿分配域：床位查询、入住、调宿、退宿。

与 `app/services/dorm.py`（楼栋 / 房间 / 统计）分离，但复用其中的
数据范围校验、统计重算与提交封装，避免重复实现。
"""
from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dorm import DormAssignment, DormBed, DormBuilding, DormRoom
from app.models.system import SysUser
from app.services.dorm import (
    _check_building_scope,
    _commit_or_conflict,
    _recalc_building_stats,
    get_room,
)
from app.services.rbac import ScopeContext


def _require_write_scope(scope: ScopeContext) -> None:
    """住宿分配属于资产级写操作，仅宿管（scope 4）及以上可执行。"""
    if scope.scope < 4:
        raise HTTPException(403, "无权管理住宿分配")


async def _get_bed_locked(db: AsyncSession, bed_id: int) -> DormBed:
    """取床位并加行锁，避免并发入住抢到同一张床。"""
    bed = (
        await db.scalars(
            select(DormBed)
            .where(DormBed.id == bed_id, DormBed.is_deleted.is_(False))
            .with_for_update()
        )
    ).first()
    if not bed:
        raise HTTPException(404, "床位不存在")
    return bed


async def _get_assignment(
    db: AsyncSession, assignment_id: int, scope: ScopeContext
) -> DormAssignment:
    """取住宿记录（加行锁）并校验楼栋数据范围。"""
    assignment = (
        await db.scalars(
            select(DormAssignment)
            .where(
                DormAssignment.id == assignment_id,
                DormAssignment.is_deleted.is_(False),
            )
            .with_for_update()
        )
    ).first()
    if not assignment:
        raise HTTPException(404, "住宿记录不存在")
    await _check_building_scope(assignment.building_id, scope)
    return assignment


def _ensure_bed_free(bed: DormBed) -> None:
    if bed.status != 1 or bed.student_id is not None:
        raise HTTPException(409, "该床位已被占用或不可分配")


async def _validate_student(db: AsyncSession, student_id: int) -> SysUser:
    student = await db.scalar(
        select(SysUser).where(
            SysUser.id == student_id,
            SysUser.is_deleted.is_(False),
            SysUser.status == 1,
        )
    )
    if student is None:
        raise HTTPException(400, "学生不存在或已停用")
    return student


async def list_beds(
    db: AsyncSession,
    scope: ScopeContext,
    room_id: int | None = None,
    building_id: int | None = None,
    status: int | None = None,
    page: int = 1,
    size: int = 20,
) -> list[DormBed]:
    """按数据范围分页查询床位；学生与教师只看到本人床位。"""
    stmt = (
        select(DormBed)
        .join(DormRoom, DormRoom.id == DormBed.room_id)
        .where(DormBed.is_deleted.is_(False), DormRoom.is_deleted.is_(False))
    )
    if scope.scope == 4 and scope.building_ids:
        stmt = stmt.where(DormRoom.building_id.in_(scope.building_ids))
    elif scope.scope < 5:
        stmt = stmt.where(DormBed.student_id == scope.user_id)
    if room_id is not None:
        stmt = stmt.where(DormBed.room_id == room_id)
    if building_id is not None:
        stmt = stmt.where(DormRoom.building_id == building_id)
    if status is not None:
        stmt = stmt.where(DormBed.status == status)
    stmt = stmt.order_by(DormBed.room_id, DormBed.id).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def list_assignments(
    db: AsyncSession,
    scope: ScopeContext,
    student_id: int | None = None,
    room_id: int | None = None,
    building_id: int | None = None,
    status: int | None = None,
    page: int = 1,
    size: int = 20,
) -> list[DormAssignment]:
    """按数据范围分页查询住宿分配记录。"""
    stmt = select(DormAssignment).where(DormAssignment.is_deleted.is_(False))
    if scope.scope == 4 and scope.building_ids:
        stmt = stmt.where(DormAssignment.building_id.in_(scope.building_ids))
    elif scope.scope < 5:
        stmt = stmt.where(DormAssignment.student_id == scope.user_id)
    if student_id is not None:
        stmt = stmt.where(DormAssignment.student_id == student_id)
    if room_id is not None:
        stmt = stmt.where(DormAssignment.room_id == room_id)
    if building_id is not None:
        stmt = stmt.where(DormAssignment.building_id == building_id)
    if status is not None:
        stmt = stmt.where(DormAssignment.status == status)
    stmt = stmt.order_by(DormAssignment.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_my_assignment(db: AsyncSession, user_id: int) -> DormAssignment:
    """查询当前用户的在住记录（学生端“我的宿舍”）。

    顺带把楼栋名 / 房间号 / 床位号查出来挂到实例上。学生端拿不到房间详情
    （scope=1 只放行自己在住那间），如果只回 id，前端只能显示「#1 房间」。
    """
    assignment = (
        await db.scalars(
            select(DormAssignment)
            .where(
                DormAssignment.student_id == user_id,
                DormAssignment.status == 1,
                DormAssignment.is_deleted.is_(False),
            )
            .order_by(DormAssignment.id.desc())
            .limit(1)
        )
    ).first()
    if not assignment:
        raise HTTPException(404, "暂无在住记录")

    assignment.building_name = await db.scalar(
        select(DormBuilding.building_name).where(DormBuilding.id == assignment.building_id)
    )
    assignment.room_no = await db.scalar(
        select(DormRoom.room_no).where(DormRoom.id == assignment.room_id)
    )
    assignment.bed_no = await db.scalar(
        select(DormBed.bed_no).where(DormBed.id == assignment.bed_id)
    )
    return assignment


async def assign_student(
    db: AsyncSession, req, scope: ScopeContext, operator_id: int
) -> DormAssignment:
    """办理入住：占用床位、写入分配记录，并重算楼栋统计。"""
    _require_write_scope(scope)
    bed = await _get_bed_locked(db, req.bed_id)
    room = await get_room(db, bed.room_id, scope)
    await _check_building_scope(room.building_id, scope)
    _ensure_bed_free(bed)
    await _validate_student(db, req.student_id)
    active = await db.scalar(
        select(DormAssignment.id).where(
            DormAssignment.student_id == req.student_id,
            DormAssignment.status == 1,
            DormAssignment.is_deleted.is_(False),
        )
    )
    if active is not None:
        raise HTTPException(409, "该学生已有在住记录，请先办理调宿或退宿")

    assignment = DormAssignment(
        student_id=req.student_id,
        building_id=room.building_id,
        room_id=room.id,
        bed_id=bed.id,
        assign_type=req.assign_type,
        check_in_date=req.check_in_date or date.today(),
        status=1,
        source_ticket_id=req.source_ticket_id,
        operator_id=operator_id,
        remark=req.remark,
    )
    db.add(assignment)
    bed.status = 2
    bed.student_id = req.student_id
    await db.flush()
    await _recalc_building_stats(db, room.building_id)
    await _commit_or_conflict(db, "该学生在该房间已有在住记录")
    await db.refresh(assignment)
    return assignment


async def transfer_assignment(
    db: AsyncSession, assignment_id: int, req, scope: ScopeContext, operator_id: int
) -> DormAssignment:
    """办理调宿：原记录按退宿归档，另起 assign_type=2 的新记录，保留完整历史。"""
    _require_write_scope(scope)
    old = await _get_assignment(db, assignment_id, scope)
    if old.status != 1:
        raise HTTPException(400, "仅在住记录可办理调宿")
    if old.bed_id == req.bed_id:
        raise HTTPException(400, "新床位与当前床位相同")

    new_bed = await _get_bed_locked(db, req.bed_id)
    room = await get_room(db, new_bed.room_id, scope)
    await _check_building_scope(room.building_id, scope)
    _ensure_bed_free(new_bed)
    old_bed = await _get_bed_locked(db, old.bed_id)

    today = date.today()
    old.status = 2
    old.check_out_date = today
    new = DormAssignment(
        student_id=old.student_id,
        building_id=room.building_id,
        room_id=room.id,
        bed_id=new_bed.id,
        assign_type=2,
        check_in_date=req.check_in_date or today,
        status=1,
        operator_id=operator_id,
        remark=req.remark,
    )
    db.add(new)
    old_bed.status = 1
    old_bed.student_id = None
    new_bed.status = 2
    new_bed.student_id = old.student_id
    await db.flush()
    await _recalc_building_stats(db, old.building_id)
    if room.building_id != old.building_id:
        await _recalc_building_stats(db, room.building_id)
    await _commit_or_conflict(db, "该学生在目标房间已有在住记录")
    await db.refresh(new)
    return new


async def checkout_assignment(
    db: AsyncSession, assignment_id: int, req, scope: ScopeContext, operator_id: int
) -> DormAssignment:
    """办理退宿：记录置为已退宿，床位释放，并重算楼栋统计。"""
    _require_write_scope(scope)
    assignment = await _get_assignment(db, assignment_id, scope)
    if assignment.status != 1:
        raise HTTPException(400, "该记录已退宿或已作废")

    bed = await _get_bed_locked(db, assignment.bed_id)
    assignment.status = 2
    assignment.check_out_date = req.check_out_date or date.today()
    if req.remark:
        assignment.remark = req.remark
    bed.status = 1
    bed.student_id = None
    await db.flush()
    await _recalc_building_stats(db, assignment.building_id)
    await db.commit()
    await db.refresh(assignment)
    return assignment


async def active_count_by_room(db: AsyncSession, room_id: int) -> int:
    """房间在住人数，供房间删除与床位缩减前的校验复用。"""
    count = await db.scalar(
        select(func.count())
        .select_from(DormAssignment)
        .where(
            DormAssignment.room_id == room_id,
            DormAssignment.status == 1,
            DormAssignment.is_deleted.is_(False),
        )
    )
    return int(count or 0)
