from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permissions
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.dorm import (
    DormBuildingCreate,
    DormBuildingOut,
    DormBuildingUpdate,
    DormRoomCreate,
    DormRoomOut,
    DormRoomUpdate,
)
from app.services import dorm as dorm_svc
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
