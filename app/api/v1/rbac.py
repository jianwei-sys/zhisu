from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, or_, select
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
from app.schemas.rbac import (
    AssignPermReq,
    AssignRoleReq,
    MyPermissionOut,
    PermissionOut,
    RoleOut,
    RolePermissionOut,
    SysUserBrief,
    UserRoleOut,
)
from app.services.rbac import (
    get_user_permission_codes,
    get_user_scope,
    recompute_user_perms_hash,
)

router = APIRouter(prefix="/rbac", tags=["rbac"], route_class=EnvelopeRoute)


@router.get("/me/permissions", response_model=MyPermissionOut)
async def my_permissions(
    user: SysUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """查看当前登录用户的角色、权限与生效数据范围。

    管理员（role_code=admin）本身就是通配权限：这里既展开权限表拿到具体码，
    也把 "*" 补回列表并用 is_superuser 标识。否则权限表没铺全时，
    前端会看到「管理员只有一两条权限」这种误导性结果。
    """
    codes = await get_user_permission_codes(user.id, db)
    is_superuser = codes == {"*"}
    if is_superuser:
        permission_stmt = select(SysPermission.perm_code).where(
            SysPermission.is_deleted.is_(False)
        )
        codes = set((await db.scalars(permission_stmt)).all())
        codes.add("*")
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
        is_superuser=is_superuser,
    )


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(
    module: str | None = Query(None, max_length=64),
    perm_type: int | None = Query(None, ge=1, le=3),
    _: SysUser = Depends(require_permissions("sys:perm:view")),
    db: AsyncSession = Depends(get_db),
):
    """权限目录：给角色配权限时用来渲染勾选树。

    写入 `/roles/{id}/permissions` 只接受数字主键，没有这个接口前端只能猜 ID。
    """
    stmt = select(SysPermission).where(SysPermission.is_deleted.is_(False))
    if module:
        stmt = stmt.where(SysPermission.module == module)
    if perm_type is not None:
        stmt = stmt.where(SysPermission.perm_type == perm_type)
    stmt = stmt.order_by(
        SysPermission.module, SysPermission.sort, SysPermission.id
    )
    rows = (await db.scalars(stmt)).all()
    return [PermissionOut.model_validate(row) for row in rows]


@router.get("/roles/{role_id}/permissions", response_model=RolePermissionOut)
async def get_role_permissions(
    role_id: int,
    _: SysUser = Depends(require_permissions("sys:role:view")),
    db: AsyncSession = Depends(get_db),
):
    """角色当前已绑的权限主键。写入是「先删后插」的覆盖语义，前端必须先读再改。"""
    role = await db.scalar(
        select(SysRole.id).where(
            SysRole.id == role_id,
            SysRole.is_deleted.is_(False),
        )
    )
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "角色不存在")
    perm_ids = (
        await db.scalars(
            select(SysRolePermission.perm_id).where(
                SysRolePermission.role_id == role_id
            )
        )
    ).all()
    return RolePermissionOut(role_id=role_id, perm_ids=sorted(perm_ids))


@router.get("/users/{user_id}/roles", response_model=UserRoleOut)
async def get_user_roles(
    user_id: int,
    _: SysUser = Depends(require_permissions("sys:user:manage")),
    db: AsyncSession = Depends(get_db),
):
    """用户当前已绑的角色主键。理由同上：给用户配角色是覆盖语义。"""
    user = await db.scalar(
        select(SysUser.id).where(
            SysUser.id == user_id,
            SysUser.is_deleted.is_(False),
        )
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "用户不存在")
    role_ids = (
        await db.scalars(
            select(SysUserRole.role_id).where(SysUserRole.user_id == user_id)
        )
    ).all()
    return UserRoleOut(user_id=user_id, role_ids=sorted(role_ids))


@router.get("/users", response_model=list[SysUserBrief])
async def list_users(
    keyword: str | None = Query(None, max_length=64),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    _: SysUser = Depends(require_permissions("sys:user:manage")),
    db: AsyncSession = Depends(get_db),
):
    """用户检索：按账号或姓名模糊匹配，供「给用户配角色」选人。

    之前没有任何用户列表接口，前端只能手填 user_id（住宿分配、派单也一样受影响）。
    """
    stmt = select(SysUser).where(SysUser.is_deleted.is_(False))
    if keyword:
        like = f"%{keyword.strip()}%"
        stmt = stmt.where(or_(SysUser.username.like(like), SysUser.real_name.like(like)))
    stmt = stmt.order_by(SysUser.id).limit(size).offset((page - 1) * size)
    rows = (await db.scalars(stmt)).all()
    return [SysUserBrief.model_validate(row) for row in rows]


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
    role = await db.scalar(
        select(SysRole).where(
            SysRole.id == role_id,
            SysRole.is_deleted.is_(False),
            SysRole.status == 1,
        )
    )
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "角色不存在或已停用")

    perm_ids = list(dict.fromkeys(req.perm_ids))
    if any(perm_id <= 0 for perm_id in perm_ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "权限 ID 必须为正整数")
    if perm_ids:
        valid_perm_ids = set(
            (
                await db.scalars(
                    select(SysPermission.id).where(
                        SysPermission.id.in_(perm_ids),
                        SysPermission.is_deleted.is_(False),
                    )
                )
            ).all()
        )
        missing_perm_ids = sorted(set(perm_ids) - valid_perm_ids)
        if missing_perm_ids:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"权限不存在或已删除: {missing_perm_ids}",
            )

    await db.execute(
        delete(SysRolePermission).where(SysRolePermission.role_id == role_id)
    )
    db.add_all(
        [SysRolePermission(role_id=role_id, perm_id=perm_id) for perm_id in perm_ids]
    )
    await db.commit()

    # 权限变更 → 重算该角色下所有用户的权限快照，旧 token 即时失效。
    # 注意 sys_user_role 是纯关联表，没有 is_deleted 列，不能按软删除过滤。
    user_ids = (
        await db.scalars(
            select(SysUserRole.user_id).where(SysUserRole.role_id == role_id)
        )
    ).all()
    for uid in user_ids:
        await recompute_user_perms_hash(uid, db)
    return {"msg": "ok"}


@router.post("/users/{user_id}/roles")
async def assign_role_to_user(
    user_id: int,
    req: AssignRoleReq,
    _: SysUser = Depends(require_permissions("sys:user:manage")),
    db: AsyncSession = Depends(get_db),
):
    """覆盖指定用户的角色绑定。"""
    user = await db.scalar(
        select(SysUser).where(
            SysUser.id == user_id,
            SysUser.is_deleted.is_(False),
            SysUser.status == 1,
        )
    )
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "用户不存在或已停用")

    role_ids = list(dict.fromkeys(req.role_ids))
    if any(role_id <= 0 for role_id in role_ids):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "角色 ID 必须为正整数")
    if role_ids:
        valid_role_ids = set(
            (
                await db.scalars(
                    select(SysRole.id).where(
                        SysRole.id.in_(role_ids),
                        SysRole.is_deleted.is_(False),
                        SysRole.status == 1,
                    )
                )
            ).all()
        )
        missing_role_ids = sorted(set(role_ids) - valid_role_ids)
        if missing_role_ids:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"角色不存在、已删除或已停用: {missing_role_ids}",
            )

    await db.execute(delete(SysUserRole).where(SysUserRole.user_id == user_id))
    db.add_all([SysUserRole(user_id=user_id, role_id=role_id) for role_id in role_ids])
    await db.commit()

    # 角色变更 → 重算该用户的权限快照，旧 token 即时失效
    await recompute_user_perms_hash(user_id, db)
    return {"msg": "ok"}
