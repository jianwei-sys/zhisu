from pydantic import BaseModel, ConfigDict, Field


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    perm_code: str
    perm_name: str
    module: str
    perm_type: int
    parent_id: int
    # 前端做权限树与稳定排序需要，之前漏了
    sort: int = 0


class RoleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role_code: str
    role_name: str
    data_scope: int
    description: str | None
    status: int


class MyPermissionOut(BaseModel):
    user_id: int
    role_codes: list[str]
    data_scope: int
    permissions: list[str]
    # 超级管理员的 permissions 是「通配符展开 + 补回 *」，需要显式标识，
    # 否则权限表没铺全时会让人误以为管理员权限很少
    is_superuser: bool = False


class RolePermissionOut(BaseModel):
    """角色当前绑定的权限主键集合，用于前端回填勾选状态（写入是覆盖式）。"""

    role_id: int
    perm_ids: list[int]


class UserRoleOut(BaseModel):
    """用户当前绑定的角色主键集合，用于前端回填（写入是覆盖式）。"""

    user_id: int
    role_ids: list[int]


class SysUserBrief(BaseModel):
    """角色配置时选人用，避免手填 user_id。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    real_name: str | None = None
    status: int | None = None


class AssignRoleReq(BaseModel):
    role_ids: list[int] = Field(max_length=1000)


class AssignPermReq(BaseModel):
    perm_ids: list[int] = Field(max_length=1000)
