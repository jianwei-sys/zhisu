from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user, require_permissions
from app.db.session import get_db
from app.models.system import (
    SysPermission,
    SysRole,
    SysRolePermission,
    SysUser,
    SysUserRole,
)
from app.schemas.rbac import AssignPermReq, AssignRoleReq, MyPermissionOut, RoleOut
from app.services.rbac import get_user_permission_codes, get_user_scope

router = APIRouter(prefix="/rbac", tags=["rbac"])


@router.get("/me/permissions", response_model=MyPermissionOut)
async def my_permissions(
    user: SysUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查看当前登录用户的角色、权限与生效数据范围。"""
    codes = await get_user_permission_codes(user.id, db)
    if codes == {"*"}:
        permission_stmt = select(SysPermission.perm_code).where(
            SysPermission.is_deleted.is_(False)
        )
        codes = set((await db.scalars(permission_stmt)).all())
    scope = await get_user_scope(user, db)
    role_stmt = (
        select(SysRole.role_code)
        .join(SysUserRole, SysUserRole.role_id == SysRole.id)
        .where(
            SysUserRole.user_id == user.id,
            SysRole.is_deleted.is_(False),
            SysRole.status == 1,
        )
        .distinct()
    )
    role_codes = list((await db.scalars(role_stmt)).all())
    return MyPermissionOut(
        user_id=user.id,
        role_codes=sorted(role_codes),
        data_scope=scope,
        permissions=sorted(codes),
    )


@router.get("/roles", response_model=list[RoleOut])
async def list_roles(
    _: SysUser = Depends(require_permissions("sys:role:view")),
    db: AsyncSession = Depends(get_db),
):
    """列出未删除的系统角色。"""
    stmt = select(SysRole).where(SysRole.is_deleted.is_(False)).order_by(SysRole.id)
    rows = (await db.scalars(stmt)).all()
    return [RoleOut.model_validate(role) for role in rows]


@router.post("/roles/{role_id}/permissions")
async def assign_perm_to_role(
    role_id: int,
    req: AssignPermReq,
    _: SysUser = Depends(require_permissions("sys:role:manage")),
    db: AsyncSession = Depends(get_db),
):
    """覆盖指定角色的权限绑定。"""
    await db.execute(
        delete(SysRolePermission).where(SysRolePermission.role_id == role_id)
    )
    perm_ids = list(dict.fromkeys(req.perm_ids))
    db.add_all(
        [SysRolePermission(role_id=role_id, perm_id=perm_id) for perm_id in perm_ids]
    )
    await db.commit()
    return {"msg": "ok"}


@router.post("/users/{user_id}/roles")
async def assign_role_to_user(
    user_id: int,
    req: AssignRoleReq,
    _: SysUser = Depends(require_permissions("sys:user:manage")),
    db: AsyncSession = Depends(get_db),
):
    """覆盖指定用户的角色绑定。"""
    await db.execute(delete(SysUserRole).where(SysUserRole.user_id == user_id))
    role_ids = list(dict.fromkeys(req.role_ids))
    db.add_all([SysUserRole(user_id=user_id, role_id=role_id) for role_id in role_ids])
    await db.commit()
    return {"msg": "ok"}
