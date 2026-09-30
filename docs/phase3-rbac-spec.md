# 智宿 Phase 3 规格：RBAC 权限体系 + 数据范围

> 本文档为**自包含规格**，可直接交给 Codex / AI 编码实现，实现后由主 agent 做验收。
> 适用范围：在 Phase 1（应用闭环）与 Phase 2（双 Token 认证）已就绪的基础上，加入
> 基于角色的访问控制（RBAC）与数据范围（行级可见性）能力。

---

## 0. 目标与非目标

**目标**
1. 复用已存在的 `sys_role` / `sys_permission` / `sys_user_role` / `sys_role_permission` 四张表，
   实现「用户→角色→权限」的查询与校验链路。
2. 提供 `require_permissions(*codes)` 依赖，在路由层声明式地拦截无权限请求（403）。
3. 实现「数据范围」解析：根据用户角色 `data_scope`（1本人/2本班/3本院/4楼栋/5全部），
   算出当前用户能看到的行范围（Phase 4 业务 CRUD 会用到这个结果）。
4. 提供角色/权限管理接口（仅管理员），以及「查看我的权限」接口。
5. 提供种子脚本，初始化默认角色、默认权限、并把 `admin` 用户挂到管理员角色。

**非目标（本阶段不做）**
- 不新增/修改任何数据库表结构（四张表已存在，无需迁移）。
- 不做前端页面，只提供 API 与 JSON 契约。
- 业务域的真实数据过滤（如「只查询本班学生」）放到 Phase 4 在对应 CRUD 里消费 `resolve_data_scope` 的结果，本阶段只产出 `ScopeContext`。

---

## 1. 现有代码约定（实现时必须遵守）

- **认证依赖**：`app/api/v1/deps.py` 的 `get_current_user(token, db) -> SysUser` 已可用，
  内部已处理 token 解析、黑名单、用户禁用/删除。Phase 3 的所有受保护接口都 `Depends(get_current_user)`。
- **用户模型**：`app/models/system.py`
  - `SysUser.roles` 是与 `SysRole` 的多对多关系（`secondary="sys_user_role"`），但默认**不自动加载**，
    实现时需用 `selectinload(SysUser.roles)` 显式加载，或单独查 `sys_user_role` 表。
  - `SysUser.user_type`：1学生 2教师 3管理员。
- **角色模型**：`SysRole.data_scope`：`SmallInteger`，1本人 2本班 3本院 4楼栋 5全部。
  `role_code` 示例取值：`admin` / `teacher` / `student` / `dorm_manager`。
- **权限模型**：`SysPermission.perm_code` 形如 `module:action`（如 `ticket:approve`）；
  `module` ∈ `auth/dorm/ticket/utility/msg/kb/ai/sys`；`perm_type`：1菜单 2按钮/接口。
- **双 Token 服务**：`app/services/auth.py` 提供 `pwd_context`、`decode_token` 等，本阶段不改动。
- **路由聚合**：`app/api/v1/__init__.py` 的 `api_router` 已聚合 `auth` 路由，新路由需同样 `include`。
- **运行环境**：`settings.MYSQL_DSN`（异步 `mysql+aiomysql`），`get_db` 提供 `AsyncSession`。

---

## 2. 新增/修改文件清单

| 文件 | 动作 | 说明 |
| --- | --- | --- |
| `app/schemas/rbac.py` | 新增 | 角色/权限相关 Pydantic 响应与请求体 |
| `app/services/rbac.py` | 新增 | 权限查询、校验、数据范围解析核心逻辑 |
| `app/api/v1/deps.py` | 修改 | 新增 `require_permissions(*codes)` 依赖工厂 |
| `app/api/v1/rbac.py` | 新增 | 角色/权限管理 + 我的权限 接口 |
| `app/api/v1/__init__.py` | 修改 | `include_router(rbac_router)` |
| `app/scripts/seed_rbac.py` | 新增 | 种子：默认角色/权限/绑定 admin |

> 全部接口挂在 `/api/v1` 前缀下（由 `api_router` 统一前缀），`rbac` 路由内部 `prefix="/rbac"`。

---

## 3. 详细实现

### 3.1 `app/schemas/rbac.py`

```python
from pydantic import BaseModel


class PermissionOut(BaseModel):
    id: int
    perm_code: str
    perm_name: str
    module: str
    perm_type: int
    parent_id: int


class RoleOut(BaseModel):
    id: int
    role_code: str
    role_name: str
    data_scope: int
    description: str | None
    status: int


class MyPermissionOut(BaseModel):
    user_id: int
    role_codes: list[str]
    data_scope: int                 # 用户生效范围（取角色中最大者）
    permissions: list[str]          # 展开后的 perm_code 集合


class AssignRoleReq(BaseModel):
    role_ids: list[int]


class AssignPermReq(BaseModel):
    perm_ids: list[int]
```

### 3.2 `app/services/rbac.py`（核心）

职责：
1. `get_user_permission_codes(user_id, db) -> set[str]`
   - 通过 `sys_user_role` → `sys_role_permission` → `sys_permission` 三表 join，
     收集该用户所有角色的 `perm_code`，去重返回 `set`。
   - **管理员短路**：若用户拥有 `role_code == "admin"` 的角色，直接返回 `{"*"}`（代表全部权限）。
2. `get_user_scope(user, db) -> int`
   - 返回用户生效的 `data_scope`，取其所含角色中的**最大值**（数值越大范围越宽：5全部 > 4楼栋 > 3本院 > 2本班 > 1本人）。
3. `resolve_data_scope(user, db) -> ScopeContext`
   - 构造一个 `ScopeContext(scope: int, class_id, college_id, building_ids: list[int])`。
   - `scope == 1`：仅填 `user_id`（调用方据此过滤「本人的记录」）。
   - `scope in (2, 3)`：查 `StudentProfile`（FK→`SysUser.id`）得到 `class_id` / `college_id`。
     （教师无 student_profile 时，`college_id` 可来自 `TeacherProfile`，若都无则退化为本人范围并打 warn 日志。）
   - `scope == 4`：经 `DormAssignment` → `DormRoom` → `DormBuilding` 得到 `building_ids` 列表。
   - `scope == 5`：所有字段为空，表示不限制。
   - 若用户同时是多角色，取最大 scope 对应实体；多 building 时返回列表。
4. `has_any(codes: set[str], required: tuple[str, ...]) -> bool`
   - 若 `codes == {"*"}` 返回 `True`；否则 `set(required).issubset(codes)`。

`ScopeContext` 用 `@dataclass` 定义，便于 Phase 4 直接解构使用。

> 注意：查询用户角色时务必加载 `SysUser.roles`（用 `selectinload`），否则 `user.roles` 为空会误判无权限。

### 3.3 `app/api/v1/deps.py`（修改）

新增依赖工厂（放在 `get_current_user` 下方）：

```python
from collections.abc import Callable
from fastapi import Depends, HTTPException, status as http_status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy import select

from app.db.session import get_db
from app.models.system import SysUser, SysRole
from app.services.rbac import get_user_permission_codes


def require_permissions(*required: str) -> Callable:
    """路由依赖工厂：声明该接口需要的权限码，缺一则 403。"""

    async def checker(
        user: SysUser = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> SysUser:
        codes = await get_user_permission_codes(user.id, db)
        if codes == {"*"}:
            return user
        if not set(required).issubset(codes):
            raise HTTPException(
                status_code=http_status.HTTP_403_FORBIDDEN,
                detail=f"缺少所需权限: {sorted(required)}",
            )
        return user

    return checker
```

### 3.4 `app/api/v1/rbac.py`（接口）

```python
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy import select

from app.api.v1.deps import get_current_user, require_permissions
from app.db.session import get_db
from app.models.system import SysUser, SysRole, SysPermission, SysUserRole, SysRolePermission
from app.schemas.rbac import (
    RoleOut, PermissionOut, MyPermissionOut, AssignRoleReq, AssignPermReq,
)
from app.services.rbac import get_user_permission_codes, get_user_scope, resolve_data_scope

router = APIRouter(prefix="/rbac", tags=["rbac"])

# 1) 查看当前用户权限与数据范围（任何已登录用户可看）
@router.get("/me/permissions", response_model=MyPermissionOut)
async def my_permissions(user: SysUser = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    codes = await get_user_permission_codes(user.id, db)
    scope = await get_user_scope(user, db)
    role_codes = [r.role_code for r in user.roles] if user.roles else \
        (await db.scalars(select(SysRole).join(SysUserRole).where(SysUserRole.user_id == user.id))).all()
    return MyPermissionOut(
        user_id=user.id,
        role_codes=[r.role_code for r in (user.roles or [])],
        data_scope=scope,
        permissions=sorted(codes),
    )

# 2) 角色列表（仅管理员）
@router.get("/roles", response_model=list[RoleOut])
async def list_roles(_: SysUser = Depends(require_permissions("sys:role:view")),
                     db: AsyncSession = Depends(get_db)):
    rows = (await db.scalars(select(SysRole).where(SysRole.is_deleted.is_(False)))).all()
    return [RoleOut.model_validate(r) for r in rows]

# 3) 给角色分配权限（仅管理员）
@router.post("/roles/{role_id}/permissions")
async def assign_perm_to_role(
    role_id: int, req: AssignPermReq,
    _: SysUser = Depends(require_permissions("sys:role:manage")),
    db: AsyncSession = Depends(get_db),
):
    # 先删后插该角色在 sys_role_permission 的现有绑定，再批量插入 req.perm_ids
    ...
    await db.commit()
    return {"msg": "ok"}

# 4) 给用户分配角色（仅管理员）
@router.post("/users/{user_id}/roles")
async def assign_role_to_user(
    user_id: int, req: AssignRoleReq,
    _: SysUser = Depends(require_permissions("sys:user:manage")),
    db: AsyncSession = Depends(get_db),
):
    ...
    await db.commit()
    return {"msg": "ok"}
```

> 3)、4) 的「先删后插」需用参数化删除 `delete(SysRolePermission).where(role_id==...)`，再 `add` 新行。
> 所有写接口必须 `await db.commit()`。`_:` 前缀表示「仅用于权限校验、结果不使用」的依赖返回值。

### 3.5 `app/api/v1/__init__.py`（修改）

在现有 `include_router(auth_router, ...)` 旁追加：

```python
from app.api.v1.rbac import router as rbac_router
api_router.include_router(rbac_router, prefix="/api/v1")
```

### 3.6 `app/scripts/seed_rbac.py`

幂等种子（重跑不报错）：
1. 建 4 个默认角色（若不存在）：`admin`(scope=5)、`teacher`(scope=3)、`student`(scope=1)、`dorm_manager`(scope=4)。
2. 建默认权限（若 `perm_code` 不存在则插入），覆盖各模块代表项，至少包含：
   - `sys:role:view`、`sys:role:manage`、`sys:user:manage`、`sys:perm:view`
   - `dorm:building:read`、`dorm:room:read`、`dorm:room:write`、`dorm:assignment:manage`
   - `ticket:read`、`ticket:approve`、`ticket:manage`
   - `utility:read`、`utility:manage`
   - `msg:read`、`msg:send`
   - `kb:read`、`kb:manage`
   - `ai:chat`
3. 把上述**全部**权限绑定到 `admin` 角色（先删后插，幂等）。
4. 把 `admin` 角色绑定到 `username == "admin"` 的用户（若存在；不存在则跳过并告警）。
5. 打印结果摘要。

运行方式（用户在 venv 中执行，非本 agent 代跑）：
`python -m app.scripts.seed_rbac`

---

## 4. 验收标准（实现后由主 agent 跑）

1. `python -m app.scripts.seed_rbac` 成功，无报错；重跑幂等。
2. 用 Phase 2 的 `admin/admin123` 登录拿 access token。
3. `GET /api/v1/rbac/me/permissions` 返回 `permissions` 含全部种子权限、`data_scope == 5`。
4. `GET /api/v1/rbac/roles` 返回 4 个角色（admin/teacher/student/dorm_manager）。
5. 未带 token 访问受保护接口 → 401；带 student 角色 token 访问 `sys:role:manage` 接口 → 403。
6. `resolve_data_scope` 对 admin 返回 `scope=5` 且各 id 为空；对 student 返回 `scope=1` 且 `user_id` 填充。
7. `/docs` 中 `Authorize` 后，`rbac` 分组接口可见。

---

## 5. 边界与坑位提醒

- **不要**在 `require_permissions` 里重复解析 token（直接复用 `get_current_user`）。
- 用户角色**不会自动加载**到 `user.roles`，必须用 `selectinload(SysUser.roles)` 或在 service 里单独查 `sys_user_role`，否则权限永远为空。
- `data_scope` 取「角色中的最大值」而非最小值，确保高权限角色不被低权限角色拉低。
- 写接口务必 `commit`；批量插入用 `db.add_all([...])`。
- 权限码建议保持 `module:action` 小写格式，便于前端做按钮级控制。
- 本阶段**不引入新依赖**，所有 import 已在现有 `requirements.txt` 内。
