from datetime import date

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.models.dorm import DormAssignment, DormBed, DormBuilding, DormRoom
from app.models.system import SysUser
from app.models.utility import UtilMeter
from app.services.rbac import ScopeContext

# 模型层 NOT NULL 列名：更新时显式传 null 应被拒绝（返回 400），
# 而非下写到库触发 MySQL 完整性错误（500）。可空列则允许清空。
BUILDING_NOT_NULL = {"building_code", "building_name", "gender_type", "floor_count", "status"}
ROOM_NOT_NULL = {
    "building_id", "room_no", "floor", "room_type",
    "bed_total", "gender_type", "status", "has_aircon", "has_bathroom",
}


async def _commit_or_conflict(db: AsyncSession, detail: str) -> None:
    """提交事务，并把唯一键冲突转换为可识别的 409。"""
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, detail) from exc


async def _validate_manager(db: AsyncSession, manager_id: int | None) -> None:
    """楼栋管理员必须是有效用户。"""
    if manager_id is None:
        return
    manager = await db.scalar(
        select(SysUser.id).where(
            SysUser.id == manager_id,
            SysUser.is_deleted.is_(False),
            SysUser.status == 1,
        )
    )
    if manager is None:
        raise HTTPException(400, "楼栋管理员不存在或已停用")


async def list_buildings(db: AsyncSession) -> list[DormBuilding]:
    """查询未删除的楼栋列表。"""
    stmt = select(DormBuilding).where(DormBuilding.is_deleted.is_(False))
    return list((await db.scalars(stmt)).all())


async def get_building(db: AsyncSession, building_id: int) -> DormBuilding:
    """查询单个未删除楼栋，不存在时返回 404。"""
    stmt = select(DormBuilding).where(
        DormBuilding.id == building_id,
        DormBuilding.is_deleted.is_(False),
    )
    building = (await db.scalars(stmt)).first()
    if not building:
        raise HTTPException(404, "楼栋不存在")
    return building


async def _check_building_scope(building_id: int, scope: ScopeContext) -> None:
    """scope<5 时校验目标楼栋在用户数据范围内。"""
    if scope.scope < 5:
        if not scope.building_ids or building_id not in scope.building_ids:
            raise HTTPException(403, "无权操作该楼栋")


async def create_building(
    db: AsyncSession, req, operator_id: int | None, scope: ScopeContext
) -> DormBuilding:
    """新增楼栋（仅管理员可创建）。"""
    if scope.scope < 5:
        raise HTTPException(403, "仅管理员可创建楼栋")
    await _validate_manager(db, req.manager_id)
    building = DormBuilding(**req.model_dump(), create_by=operator_id)
    db.add(building)
    await _commit_or_conflict(db, "楼栋编码已存在")
    await db.refresh(building)
    return building


async def update_building(
    db: AsyncSession, building_id: int, req, scope: ScopeContext
) -> DormBuilding:
    """按请求体实际传入字段修改楼栋，并校验数据范围。"""
    building = await get_building(db, building_id)
    await _check_building_scope(building_id, scope)
    data = req.model_dump(exclude_unset=True)
    if not data:
        return building
    if "manager_id" in data:
        await _validate_manager(db, data["manager_id"])
    for key, value in data.items():
        if value is None and key in BUILDING_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(building, key, value)
    await _commit_or_conflict(db, "楼栋编码已存在")
    await db.refresh(building)
    return building


async def _sync_beds(db: AsyncSession, room: DormRoom) -> None:
    """按房间 bed_total 补齐或回收 dorm_bed 记录。

    房间只声明床位数、不自动生成床位行时，入住流程无床可选，故在房间
    新增/修改后调用本函数对齐。缩减床位数时若仍有在住记录则拒绝。
    """
    beds = list((await db.scalars(
        select(DormBed)
        .where(DormBed.room_id == room.id, DormBed.is_deleted.is_(False))
        .order_by(DormBed.id)
    )).all())
    target = max(0, int(room.bed_total or 0))
    if len(beds) < target:
        existing_nos = {bed.bed_no for bed in beds}
        for index in range(1, target + 1):
            bed_no = str(index)
            if bed_no in existing_nos:
                continue
            db.add(DormBed(room_id=room.id, bed_no=bed_no, status=1))
        await db.flush()
        return
    if len(beds) > target:
        active = await db.scalar(
            select(func.count()).select_from(DormAssignment).where(
                DormAssignment.room_id == room.id,
                DormAssignment.status == 1,
                DormAssignment.is_deleted.is_(False),
            )
        )
        if target < (active or 0):
            raise HTTPException(400, "床位总数不能小于当前在住人数")
        for bed in beds[target:]:
            if bed.status == 2 or bed.student_id is not None:
                raise HTTPException(400, "待缩减的床位仍被占用")
            bed.is_deleted = True
        await db.flush()


async def _recalc_building_stats(db: AsyncSession, building_id: int | None) -> None:
    """基于当前未删除数据重算楼栋的房间数/床位数/空闲床位数。"""
    if building_id is None:
        return
    rooms = list((await db.scalars(
        select(DormRoom).where(
            DormRoom.building_id == building_id,
            DormRoom.is_deleted.is_(False),
        )
    )).all())
    room_ids = [room.id for room in rooms]
    bed_total = sum(room.bed_total for room in rooms)
    occupied_by_room: dict[int, int] = {}
    if room_ids:
        occupied_rows = await db.execute(
            select(DormBed.room_id, func.count(func.distinct(DormBed.id)))
            .outerjoin(
                DormAssignment,
                (DormAssignment.bed_id == DormBed.id)
                & (DormAssignment.status == 1)
                & DormAssignment.is_deleted.is_(False),
            )
            .where(
                DormBed.room_id.in_(room_ids),
                DormBed.is_deleted.is_(False),
                or_(DormBed.status == 2, DormAssignment.id.is_not(None)),
            )
            .group_by(DormBed.room_id)
        )
        occupied_by_room = {room_id: int(count) for room_id, count in occupied_rows}
    occupied = 0
    for room in rooms:
        room_occupied = min(room.bed_total, occupied_by_room.get(room.id, 0))
        room.bed_used = room_occupied
        occupied += room_occupied
    building = await get_building(db, building_id)
    building.room_count = len(rooms)
    building.bed_count = int(bed_total)
    building.free_bed_count = max(0, int(bed_total) - occupied)


async def list_rooms(
    db: AsyncSession,
    scope: ScopeContext,
    building_id: int | None = None,
    page: int = 1,
    size: int = 20,
) -> list[DormRoom]:
    """按数据范围分页查询未删除房间。"""
    stmt = select(DormRoom).where(DormRoom.is_deleted.is_(False))
    if scope.scope == 4 and scope.building_ids:
        stmt = stmt.where(DormRoom.building_id.in_(scope.building_ids))
    elif scope.scope == 1:
        # 本人范围只返回自己当前在住的那间，不放开整栋楼
        stmt = stmt.where(DormRoom.id.in_(scope.room_ids or [-1]))
    elif scope.scope < 5:
        return []
    if building_id is not None:
        stmt = stmt.where(DormRoom.building_id == building_id)
    stmt = stmt.order_by(DormRoom.id).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_room(db: AsyncSession, room_id: int, scope: ScopeContext) -> DormRoom:
    """查询房间并校验数据范围（scope<5 时限定在本人房间或本楼栋范围内）。"""
    stmt = select(DormRoom).where(
        DormRoom.id == room_id,
        DormRoom.is_deleted.is_(False),
    )
    room = (await db.scalars(stmt)).first()
    if not room:
        raise HTTPException(404, "房间不存在")
    if scope.scope < 5:
        if scope.scope == 1:
            # 学生只能看自己在住的房间
            if room.id not in (scope.room_ids or []):
                raise HTTPException(403, "无权访问该房间")
        elif not scope.building_ids or room.building_id not in scope.building_ids:
            raise HTTPException(403, "无权访问该房间")
    return room


async def create_room(db: AsyncSession, req, scope: ScopeContext) -> DormRoom:
    """新增房间，校验楼栋存在且当前用户在数据范围内，并维护楼栋统计。"""
    await get_building(db, req.building_id)
    if scope.scope < 5:
        if not scope.building_ids or req.building_id not in scope.building_ids:
            raise HTTPException(403, "无权在该楼栋新增房间")
    room = DormRoom(**req.model_dump())
    db.add(room)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "该楼栋的房间号已存在") from exc
    await _sync_beds(db, room)
    await _recalc_building_stats(db, req.building_id)
    await _commit_or_conflict(db, "该楼栋的房间号已存在")
    await db.refresh(room)
    return room


async def update_room(db: AsyncSession, room_id: int, req, scope: ScopeContext) -> DormRoom:
    """按请求体实际传入字段修改房间，校验数据范围，并维护楼栋统计。"""
    room = await get_room(db, room_id, scope)
    old_building_id = room.building_id
    data = req.model_dump(exclude_unset=True)
    if not data:
        return room
    if "bed_total" in data and data["bed_total"] is not None:
        active_beds = await db.scalar(
            select(func.count(func.distinct(DormBed.id)))
            .outerjoin(
                DormAssignment,
                (DormAssignment.bed_id == DormBed.id)
                & (DormAssignment.status == 1)
                & DormAssignment.is_deleted.is_(False),
            )
            .where(
                DormBed.room_id == room.id,
                DormBed.is_deleted.is_(False),
                or_(DormBed.status == 2, DormAssignment.id.is_not(None)),
            )
        )
        if data["bed_total"] < (active_beds or 0):
            raise HTTPException(400, "床位总数不能小于当前占用床位数")
    for key, value in data.items():
        if value is None and key in ROOM_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(room, key, value)
    try:
        await db.flush()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409, "该楼栋的房间号已存在") from exc
    if "bed_total" in data:
        await _sync_beds(db, room)
    await _recalc_building_stats(db, room.building_id)
    if room.building_id != old_building_id:
        await _recalc_building_stats(db, old_building_id)
    await _commit_or_conflict(db, "该楼栋的房间号已存在")
    await db.refresh(room)
    return room


async def delete_room(db: AsyncSession, room_id: int, scope: ScopeContext) -> None:
    """软删除房间：拦截在住记录、级联软删床位，并维护楼栋统计。"""
    room = await get_room(db, room_id, scope)
    building_id = room.building_id
    active = (await db.scalars(
        select(func.count()).select_from(DormAssignment).where(
            DormAssignment.room_id == room.id,
            DormAssignment.status == 1,
            DormAssignment.is_deleted.is_(False),
        )
    )).first() or 0
    if active > 0:
        raise HTTPException(400, "该房间仍有在住学生，无法删除")
    active_meter = await db.scalar(
        select(UtilMeter.id).where(
            UtilMeter.room_id == room.id,
            UtilMeter.status == 1,
            UtilMeter.is_deleted.is_(False),
        ).limit(1)
    )
    if active_meter is not None:
        raise HTTPException(400, "该房间仍有启用中的水电表，无法删除")
    beds = list((await db.scalars(
        select(DormBed).where(
            DormBed.room_id == room.id,
            DormBed.is_deleted.is_(False),
        )
    )).all())
    for bed in beds:
        bed.is_deleted = True
    room.is_deleted = True
    await db.flush()
    await _recalc_building_stats(db, building_id)
    await db.commit()
