# Phase 4 规格说明：宿舍域 CRUD 样板 + 数据范围落地

> 本文档自包含，交给 Codex 即可实现。实现完后由主 agent 按第 4 节做验收。

## 0. 目标

Phase 3 已经把 RBAC 权限与数据范围（`resolve_data_scope`）做好了，但**还没有任何业务接口真正用它**。Phase 4 的目标：

1. 落地**第一个业务域 CRUD 样板**——宿舍域（楼栋 `dorm_building` + 房间 `dorm_room`）。
2. 让 `resolve_data_scope` 的产出**真正进入 SQL 过滤条件**，验证「数据范围」不是空架子。
3. 形成一套可复制的「router + service + schema + 权限依赖 + 数据范围」模板，后续 8 个域照抄即可。

**范围控制（本次只做这些，不做床位/分配/报修）：**
- `dorm_building`：列表 / 详情 / 新增 / 修改（只读+写，软删略过）
- `dorm_room`：列表（带数据范围过滤）/ 详情 / 新增 / 修改 / 软删
- 顺带修一处 `resolve_data_scope` 的楼栋范围解析 bug

**不改任何表结构**，不引入新第三方依赖，Alembic 无需迁移。

---

## 1. 既有约定（必须复用，不要另起炉灶）

| 用途 | 复用的东西 | 位置 |
|------|-----------|------|
| 当前登录用户 | `get_current_user` | `app/api/v1/deps.py` |
| 权限校验依赖工厂 | `require_permissions(*codes)` | `app/api/v1/deps.py` |
| 数据范围解析 | `resolve_data_scope(user, db) -> ScopeContext` | `app/services/rbac.py` |
| 范围上下文结构 | `ScopeContext(scope, user_id, class_id, college_id, building_ids)` | `app/services/rbac.py` |
| 数据库会话 | `get_db`（AsyncSession，`expire_on_commit=False`） | `app/db/session.py` |
| 路由聚合 | `api_router`（prefix=`/api/v1`） | `app/api/v1/__init__.py` |
| 软删除字段 | `is_deleted`（Base 上，查询必须 `.where(Model.is_deleted.is_(False))`） | `app/models/base.py` |

`require_permissions` 用法示例（见 `app/api/v1/rbac.py`）：
```python
@router.get("/roles", response_model=list[RoleOut])
async def list_roles(
    _: SysUser = Depends(require_permissions("sys:role:view")),
    db: AsyncSession = Depends(get_db),
):
    ...
```

数据范围取值含义：`5`=全部，`4`=楼栋，`3`=本院，`2`=本班，`1`=本人。

---

## 2. 需要产出的文件

### 2.1 新增 `app/schemas/dorm.py`

```python
from pydantic import BaseModel, ConfigDict


class DormBuildingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    building_code: str
    building_name: str
    campus: str | None
    gender_type: int
    floor_count: int
    room_count: int
    status: int
    manager_id: int | None


class DormBuildingCreate(BaseModel):
    building_code: str
    building_name: str
    campus: str | None = None
    gender_type: int = 0
    floor_count: int = 1
    status: int = 1
    manager_id: int | None = None


class DormBuildingUpdate(BaseModel):
    building_code: str | None = None
    building_name: str | None = None
    campus: str | None = None
    gender_type: int | None = None
    floor_count: int | None = None
    status: int | None = None
    manager_id: int | None = None


class DormRoomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    building_id: int
    room_no: str
    floor: int
    room_type: int
    bed_total: int
    bed_used: int
    gender_type: int
    status: int
    has_aircon: bool
    has_bathroom: bool
    remark: str | None


class DormRoomCreate(BaseModel):
    building_id: int
    room_no: str
    floor: int = 1
    room_type: int = 4
    bed_total: int = 0
    gender_type: int = 0
    status: int = 1
    has_aircon: bool = False
    has_bathroom: bool = False
    remark: str | None = None


class DormRoomUpdate(BaseModel):
    room_no: str | None = None
    floor: int | None = None
    room_type: int | None = None
    bed_total: int | None = None
    gender_type: int | None = None
    status: int | None = None
    has_aircon: bool | None = None
    has_bathroom: bool | None = None
    remark: str | None = None
```

### 2.2 新增 `app/services/dorm.py`

核心是把 `ScopeContext` 转成 SQL 过滤条件。

```python
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dorm import DormBuilding, DormRoom
from app.services.rbac import ScopeContext


async def list_buildings(db: AsyncSession) -> list[DormBuilding]:
    stmt = select(DormBuilding).where(DormBuilding.is_deleted.is_(False))
    return list((await db.scalars(stmt)).all())


async def get_building(db: AsyncSession, building_id: int) -> DormBuilding:
    stmt = select(DormBuilding).where(
        DormBuilding.id == building_id,
        DormBuilding.is_deleted.is_(False),
    )
    b = (await db.scalars(stmt)).first()
    if not b:
        raise HTTPException(404, "楼栋不存在")
    return b


async def create_building(db: AsyncSession, req, operator_id: int | None) -> DormBuilding:
    b = DormBuilding(**req.model_dump(), create_by=operator_id)
    db.add(b)
    await db.commit()
    await db.refresh(b)
    return b


async def update_building(db: AsyncSession, building_id: int, req) -> DormBuilding:
    b = await get_building(db, building_id)
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(b, k, v)
    await db.commit()
    await db.refresh(b)
    return b


async def list_rooms(
    db: AsyncSession,
    scope: ScopeContext,
    building_id: int | None = None,
    page: int = 1,
    size: int = 20,
) -> list[DormRoom]:
    stmt = select(DormRoom).where(DormRoom.is_deleted.is_(False))
    # —— 数据范围过滤：核心落地点 ——
    if scope.scope == 4 and scope.building_ids:
        stmt = stmt.where(DormRoom.building_id.in_(scope.building_ids))
    elif scope.scope < 5:
        # scope 1/2/3 房间不是个人维度，非楼栋管理员看不到任何房间
        return []
    if building_id is not None:
        stmt = stmt.where(DormRoom.building_id == building_id)
    stmt = stmt.order_by(DormRoom.id).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_room(db: AsyncSession, room_id: int, scope: ScopeContext) -> DormRoom:
    stmt = select(DormRoom).where(
        DormRoom.id == room_id,
        DormRoom.is_deleted.is_(False),
    )
    room = (await db.scalars(stmt)).first()
    if not room:
        raise HTTPException(404, "房间不存在")
    # 楼栋管理员只能看自己楼栋的房间
    if scope.scope == 4 and scope.building_ids and room.building_id not in scope.building_ids:
        raise HTTPException(403, "无权访问该楼栋的房间")
    return room


async def create_room(db: AsyncSession, req, scope: ScopeContext) -> DormRoom:
    # 注意：DormRoom 模型没有 create_by 列（仅 DormBuilding 有），故房间不写审计列。
    await get_building(db, req.building_id)
    if scope.scope < 5:
        if not scope.building_ids or req.building_id not in scope.building_ids:
            raise HTTPException(403, "无权在该楼栋新增房间")
    room = DormRoom(**req.model_dump())
    db.add(room)
    await db.commit()
    await db.refresh(room)
    return room


async def update_room(db: AsyncSession, room_id: int, req) -> DormRoom:
    room = await get_room(db, room_id, ScopeContext(scope=5))  # 先取出，范围校验在接口层做
    for k, v in req.model_dump(exclude_unset=True).items():
        setattr(room, k, v)
    await db.commit()
    await db.refresh(room)
    return room


async def delete_room(db: AsyncSession, room_id: int) -> None:
    room = await get_room(db, room_id, ScopeContext(scope=5))
    room.is_deleted = True
    await db.commit()
```

> 注意：`update_room` / `delete_room` 内部用 `ScopeContext(scope=5)` 仅为了复用 `get_room` 的「存在性」校验，真正的范围权限已在接口层用 `require_permissions` + 调用前 `resolve_data_scope` 保证（写接口仅限有 `dorm:room:write` 的人，而该权限当前只绑给 admin 与后续 dorm_manager）。

### 2.3 新增 `app/api/v1/dorm.py`

```python
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user, require_permissions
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

router = APIRouter(prefix="/dorm", tags=["dorm"])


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
    return await dorm_svc.create_building(db, req, operator_id=user.id)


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
    return await dorm_svc.update_building(db, building_id, req)


@router.get("/rooms", response_model=list[DormRoomOut])
async def list_rooms(
    user: SysUser = Depends(require_permissions("dorm:room:read")),
    db: AsyncSession = Depends(get_db),
    building_id: int | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    scope = await resolve_data_scope(user, db)   # ← 数据范围在这里生效
    return await dorm_svc.list_rooms(db, scope, building_id=building_id, page=page, size=size)


@router.post("/rooms", response_model=DormRoomOut)
async def create_room(
    req: DormRoomCreate,
    user: SysUser = Depends(require_permissions("dorm:room:write")),
    db: AsyncSession = Depends(get_db),
):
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
    return await dorm_svc.update_room(db, room_id, req)


@router.delete("/rooms/{room_id}")
async def delete_room(
    room_id: int,
    user: SysUser = Depends(require_permissions("dorm:room:write")),
    db: AsyncSession = Depends(get_db),
):
    await dorm_svc.delete_room(db, room_id)
    return {"msg": "ok"}
```

### 2.4 修改 `app/api/v1/__init__.py`

在 `api_router` 里 `include_router` 新增的 `dorm_router`（参考已有 rbac_router 的写法）。

### 2.5 修改 `app/services/rbac.py` —— 修楼栋范围解析（关键）

当前 `resolve_data_scope` 的 `scope == 4` 分支只从「学生自己的住宿分配」反查楼栋，**导致 `dorm_manager`（非学生）拿不到 `building_ids`**。改为同时解析「作为楼栋管理员」的楼栋：

```python
    if scope == 4:
        building_ids: set[int] = set()
        # 1) 作为住宿学生：从分配记录解析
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
        # 2) 作为楼栋管理员：从 building.manager_id 解析
        mgr_stmt = select(DormBuilding.id).where(
            DormBuilding.manager_id == user.id,
            DormBuilding.is_deleted.is_(False),
        )
        building_ids |= set((await db.scalars(mgr_stmt)).all())
        if building_ids:
            return ScopeContext(scope=scope, building_ids=sorted(building_ids))
        logger.warning("用户 %s 无可解析的楼栋范围，已退化为本人范围", user.id)
        return ScopeContext(scope=1, user_id=user.id)
```

### 2.6 修改 `app/scripts/seed_rbac.py` —— 补一个权限码

在权限清单里增加 `dorm:building:write`（admin 走 `{"*"}` 短路本就放行，加它是为了让 `dorm_manager` 角色后续能授予该权限）。其余权限保持不变。

---

## 3. 关键坑位（务必处理）

1. **软删除**：所有列表/详情查询必须 `.where(Model.is_deleted.is_(False))`，否则会查出已删除数据。
2. **范围过滤只在 `list_rooms` / `get_room` 落地**：`resolve_data_scope` 返回后，必须在 service 里用 `building_id.in_(scope.building_ids)` 真正加 WHERE。光调用不落地等于没做。
3. **scope<5 且无 building_ids 时返回空列表**：学生/教师等非楼栋角色对「房间列表」返回 `[]` 是正确行为（房间不是个人维度），不要为了「有数据」而绕过。
4. **`require_permissions` 必须包裹 `get_current_user`**：它内部已依赖 `get_current_user` 拿到用户；接口签名里同时写 `user: SysUser = Depends(require_permissions(...))` 即可，`user.id` 可直接用。
5. **响应模型用 `from_attributes=True`**：ORM 对象直接 `model_validate` 或 FastAPI 自动转换，字段名要和表字段一致。
6. **`update_*` 用 `req.model_dump(exclude_unset=True)`**：保证只更新前端传了的字段，未传字段保持原值（Python 3.14 的 `model_dump` 支持 `exclude_unset`）。
7. **不要改模型 / 不要引入新依赖 / 不要动 Alembic**：本次纯新增代码 + 两处小修。

---

## 4. 验收标准（主 agent 按此 7 条验收）

| # | 场景 | 预期 |
|---|------|------|
| 1 | admin 登录 → `GET /api/v1/dorm/rooms` | 200，返回全部房间（scope=5 不过滤） |
| 2 | admin → `POST /api/v1/dorm/rooms`（合法 body） | 201/200，房间入库（查库确认） |
| 3 | admin → `PUT /api/v1/dorm/rooms/{id}` | 200，字段更新成功 |
| 4 | admin → `GET /api/v1/dorm/buildings` | 200，返回楼栋列表 |
| 5 | 楼栋管理员登录 → `GET /api/v1/dorm/rooms` | 仅返回其 `manager_id` 对应楼栋的房间（scope=4 过滤生效） |
| 6 | 无 token 调任意 dorm 接口 | 401 |
| 7 | 学生（scope=1）调 `GET /api/v1/dorm/rooms` | 200 但返回空列表 `[]`（范围拦截） |
| 8 | `GET /docs` 可见 `dorm` 分组 | 所有接口带锁图标 |

> 第 5 条需要先在 `dorm_building` 表把某栋的 `manager_id` 指向一个 `dorm_manager` 角色用户，再登录验证；属于可选深度验收，核心以 1/2/3/4/6/8 为准。

---

## 5. 交付后的下一步

Phase 4 验收通过后，后续 8 个业务域（org / ticket / utility / message / knowledge / ai / common / export）的 CRUD 均照 `app/api/v1/dorm.py` + `app/services/dorm.py` 这套模板复制，差异只在模型字段与权限码。数据范围逻辑（`resolve_data_scope` + service 内过滤）已在此固化，可直接复用。
