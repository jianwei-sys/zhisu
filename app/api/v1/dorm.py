from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user, require_permissions
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.dorm import (
    DormAssignmentCreate,
    DormAssignmentOut,
    DormAssignmentTransfer,
    DormBedOut,
    DormBuildingCreate,
    DormBuildingOut,
    DormBuildingUpdate,
    DormCheckoutReq,
    DormRoomCreate,
    DormRoomOut,
    DormRoomUpdate,
)
from app.services import dorm as dorm_svc
from app.services import dorm_assignment as assign_svc
from app.services.rbac import resolve_data_scope

router = APIRouter(prefix="/dorm", tags=["dorm"], route_class=EnvelopeRoute)


@router.get("/buildings", response_model=list[DormBuildingOut])
async def list_buildings(
    _: SysUser = Depends(require_permissions("dorm:building:read")),
    db: AsyncSession = Depends(get_db),
):
    return await dorm_svc.list_buildings(db)


@router.post("/buildings", response_model=DormBuildingOut)
async def create_building(
    req: DormBuildingCreate,
    user: SysUser = Depends(require_permissions("dorm:building:write")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await dorm_svc.create_building(db, req, operator_id=user.id, scope=scope)


@router.get("/buildings/{building_id}", response_model=DormBuildingOut)
async def get_building(
    building_id: int,
    _: SysUser = Depends(require_permissions("dorm:building:read")),
    db: AsyncSession = Depends(get_db),
):
    return await dorm_svc.get_building(db, building_id)


@router.put("/buildings/{building_id}", response_model=DormBuildingOut)
async def update_building(
    building_id: int,
    req: DormBuildingUpdate,
    user: SysUser = Depends(require_permissions("dorm:building:write")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await dorm_svc.update_building(db, building_id, req, scope=scope)


@router.get("/rooms", response_model=list[DormRoomOut])
async def list_rooms(
    user: SysUser = Depends(require_permissions("dorm:room:read")),
    db: AsyncSession = Depends(get_db),
    building_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    scope = await resolve_data_scope(user, db)
    return await dorm_svc.list_rooms(db, scope, building_id=building_id, page=page, size=size)


@router.post("/rooms", response_model=DormRoomOut)
async def create_room(
    req: DormRoomCreate,
    user: SysUser = Depends(require_permissions("dorm:room:write")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await dorm_svc.create_room(db, req, scope=scope)


@router.get("/rooms/{room_id}", response_model=DormRoomOut)
async def get_room(
    room_id: int,
    user: SysUser = Depends(require_permissions("dorm:room:read")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await dorm_svc.get_room(db, room_id, scope)


@router.put("/rooms/{room_id}", response_model=DormRoomOut)
async def update_room(
    room_id: int,
    req: DormRoomUpdate,
    user: SysUser = Depends(require_permissions("dorm:room:write")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await dorm_svc.update_room(db, room_id, req, scope=scope)


@router.delete("/rooms/{room_id}")
async def delete_room(
    room_id: int,
    user: SysUser = Depends(require_permissions("dorm:room:write")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    await dorm_svc.delete_room(db, room_id, scope=scope)
    return {"msg": "ok"}


# —— 床位 ——

@router.get("/beds", response_model=list[DormBedOut])
async def list_beds(
    user: SysUser = Depends(require_permissions("dorm:room:read")),
    db: AsyncSession = Depends(get_db),
    room_id: int | None = Query(None),
    building_id: int | None = Query(None),
    status: int | None = Query(None, ge=1, le=4),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
):
    scope = await resolve_data_scope(user, db)
    return await assign_svc.list_beds(
        db,
        scope,
        room_id=room_id,
        building_id=building_id,
        status=status,
        page=page,
        size=size,
    )


# —— 住宿分配 ——

@router.get("/assignments/me", response_model=DormAssignmentOut)
async def my_assignment(
    user: SysUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """当前用户的在住记录，学生端“我的宿舍”用。"""
    return await assign_svc.get_my_assignment(db, user.id)


@router.get("/assignments", response_model=list[DormAssignmentOut])
async def list_assignments(
    user: SysUser = Depends(require_permissions("dorm:assignment:manage")),
    db: AsyncSession = Depends(get_db),
    student_id: int | None = Query(None, gt=0),
    room_id: int | None = Query(None, gt=0),
    building_id: int | None = Query(None, gt=0),
    status: int | None = Query(None, ge=1, le=3),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    scope = await resolve_data_scope(user, db)
    return await assign_svc.list_assignments(
        db,
        scope,
        student_id=student_id,
        room_id=room_id,
        building_id=building_id,
        status=status,
        page=page,
        size=size,
    )


@router.post("/assignments", response_model=DormAssignmentOut)
async def assign_student(
    req: DormAssignmentCreate,
    user: SysUser = Depends(require_permissions("dorm:assignment:manage")),
    db: AsyncSession = Depends(get_db),
):
    """办理入住：指定床位，占用并写入分配记录。"""
    scope = await resolve_data_scope(user, db)
    return await assign_svc.assign_student(db, req, scope=scope, operator_id=user.id)


@router.post("/assignments/{assignment_id}/transfer", response_model=DormAssignmentOut)
async def transfer_assignment(
    assignment_id: int,
    req: DormAssignmentTransfer,
    user: SysUser = Depends(require_permissions("dorm:assignment:manage")),
    db: AsyncSession = Depends(get_db),
):
    """办理调宿：原记录归档为退宿，新记录 assign_type=2。"""
    scope = await resolve_data_scope(user, db)
    return await assign_svc.transfer_assignment(
        db, assignment_id, req, scope=scope, operator_id=user.id
    )


@router.post("/assignments/{assignment_id}/checkout", response_model=DormAssignmentOut)
async def checkout_assignment(
    assignment_id: int,
    req: DormCheckoutReq,
    user: SysUser = Depends(require_permissions("dorm:assignment:manage")),
    db: AsyncSession = Depends(get_db),
):
    """办理退宿：记录置为已退宿并释放床位。"""
    scope = await resolve_data_scope(user, db)
    return await assign_svc.checkout_assignment(
        db, assignment_id, req, scope=scope, operator_id=user.id
    )
