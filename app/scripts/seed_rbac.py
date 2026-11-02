import asyncio

from sqlalchemy import select

from app.db.session import SessionLocal, engine
from app.models.system import (
    SysPermission,
    SysRole,
    SysRolePermission,
    SysUser,
    SysUserRole,
)

DEFAULT_ROLES = (
    ("admin", "超级管理员", 5, "拥有系统全部权限"),
    ("teacher", "教师", 3, "查看本院数据"),
    ("student", "学生", 1, "仅查看本人数据"),
    ("dorm_manager", "宿舍管理员", 4, "查看管辖楼栋数据"),
)

DEFAULT_PERMISSIONS = (
    ("sys:role:view", "查看角色", "sys"),
    ("sys:role:manage", "管理角色", "sys"),
    ("sys:user:manage", "管理用户", "sys"),
    ("sys:perm:view", "查看权限", "sys"),
    ("dorm:building:read", "查看楼栋", "dorm"),
    ("dorm:building:write", "维护楼栋", "dorm"),
    ("dorm:room:read", "查看房间", "dorm"),
    ("dorm:room:write", "维护房间", "dorm"),
    ("dorm:assignment:manage", "管理住宿分配", "dorm"),
    ("ticket:read", "查看工单", "ticket"),
    ("ticket:approve", "审批工单", "ticket"),
    ("ticket:manage", "管理工单（派单/完工/删除）", "ticket"),
    ("ticket:create", "提交报修", "ticket"),
    ("utility:read", "查看水电数据", "utility"),
    ("utility:manage", "管理水电表/抄表/账单/缴费/单价", "utility"),
    ("msg:read", "查看消息", "msg"),
    ("msg:send", "发送消息", "msg"),
    ("kb:read", "查看知识库", "kb"),
    ("kb:manage", "管理知识库", "kb"),
    ("ai:chat", "使用 AI 对话", "ai"),
    ("college:read", "查看院系", "org"),
    ("college:write", "维护院系", "org"),
    ("class:read", "查看班级", "org"),
    ("class:write", "维护班级", "org"),
    ("student:read", "查看学生", "org"),
    ("student:write", "维护学生", "org"),
    ("teacher:read", "查看教师", "org"),
    ("teacher:write", "维护教师", "org"),
)

DORM_MANAGER_PERMISSIONS = {
    "dorm:building:read",
    "dorm:building:write",
    "dorm:room:read",
    "dorm:room:write",
    "dorm:assignment:manage",
    "ticket:read",
    "ticket:approve",
    "ticket:manage",
    "ticket:create",
    "utility:read",
    "utility:manage",
    "msg:read",
    "msg:send",
    "kb:read",
    "kb:manage",
    "student:read", "student:write", "teacher:read", "class:read", "college:read",
}

# 普通角色的最小权限集合（规格 §9 动态验收依赖：student01/teacher01 需能访问对应接口）
# 学生端实际用到的接口：我要报修（ticket:create/read）、消息中心（msg:read/send）、
# 我的账单（utility:read）、我的宿舍（dorm:building:read + dorm:room:read）、知识库问答（kb:read）。
# 缺任何一条都会让学生端整块功能 403，且重跑本脚本会把手工补的权限覆盖回去。
STUDENT_PERMISSIONS = {
    "student:read",
    "student:write",
    "kb:read",
    "ticket:create",
    "ticket:read",
    "msg:read",
    "msg:send",
    "utility:read",
    "dorm:building:read",
    "dorm:room:read",
}
TEACHER_PERMISSIONS = {
    "student:read",
    "teacher:read",
    "teacher:write",
    "class:read",
    "college:read",
    "kb:read",
    "ticket:create",
    "ticket:read",
    "msg:read",
    "msg:send",
}
ROLE_PERMISSIONS = {
    "student": STUDENT_PERMISSIONS,
    "teacher": TEACHER_PERMISSIONS,
    "dorm_manager": DORM_MANAGER_PERMISSIONS,
}


async def seed_rbac() -> None:
    """幂等初始化默认角色、权限及管理员绑定。"""
    async with SessionLocal() as db:
        created_roles = 0
        roles: dict[str, SysRole] = {}
        for role_code, role_name, data_scope, description in DEFAULT_ROLES:
            role = await db.scalar(select(SysRole).where(SysRole.role_code == role_code))
            if role is None:
                role = SysRole(
                    role_code=role_code,
                    role_name=role_name,
                    data_scope=data_scope,
                    description=description,
                    status=1,
                )
                db.add(role)
                await db.flush()
                created_roles += 1
            else:
                role.role_name = role_name
                role.data_scope = data_scope
                role.description = description
                role.status = 1
                role.is_deleted = False
            roles[role_code] = role

        created_permissions = 0
        permissions: list[SysPermission] = []
        for perm_code, perm_name, module in DEFAULT_PERMISSIONS:
            permission = await db.scalar(
                select(SysPermission).where(SysPermission.perm_code == perm_code)
            )
            if permission is None:
                permission = SysPermission(
                    perm_code=perm_code,
                    perm_name=perm_name,
                    module=module,
                    perm_type=2,
                    parent_id=0,
                    sort=len(permissions),
                )
                db.add(permission)
                await db.flush()
                created_permissions += 1
            else:
                permission.perm_name = perm_name
                permission.module = module
                permission.perm_type = 2
                permission.is_deleted = False
            permissions.append(permission)

        admin_role = roles["admin"]
        existing_admin_perm_ids = set(
            (
                await db.scalars(
                    select(SysRolePermission.perm_id).where(
                        SysRolePermission.role_id == admin_role.id
                    )
                )
            ).all()
        )
        db.add_all([
            SysRolePermission(role_id=admin_role.id, perm_id=permission.id)
            for permission in permissions
            if permission.id not in existing_admin_perm_ids
        ])

        for role_code, perm_set in ROLE_PERMISSIONS.items():
            role = roles[role_code]
            perm_ids = {
                permission.id
                for permission in permissions
                if permission.perm_code in perm_set
            }
            existing_ids = set(
                (
                    await db.scalars(
                        select(SysRolePermission.perm_id).where(
                            SysRolePermission.role_id == role.id
                        )
                    )
                ).all()
            )
            db.add_all([
                SysRolePermission(role_id=role.id, perm_id=perm_id)
                for perm_id in perm_ids - existing_ids
            ])

        admin = await db.scalar(
            select(SysUser).where(
                SysUser.username == "admin",
                SysUser.is_deleted.is_(False),
            )
        )
        admin_bound = False
        if admin is None:
            print("警告：admin 用户不存在，已跳过管理员角色绑定")
        else:
            binding = await db.scalar(
                select(SysUserRole).where(
                    SysUserRole.user_id == admin.id,
                    SysUserRole.role_id == admin_role.id,
                )
            )
            if binding is None:
                db.add(SysUserRole(user_id=admin.id, role_id=admin_role.id))
            admin_bound = True

        await db.commit()
        print(
            "RBAC 初始化完成："
            f"新增角色 {created_roles} 个，新增权限 {created_permissions} 个，"
            f"管理员权限 {len(permissions)} 个，"
            f"admin 角色绑定{'完成' if admin_bound else '跳过'}"
        )


async def main() -> None:
    try:
        await seed_rbac()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
