from pydantic import BaseModel, ConfigDict, Field


class PermissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    perm_code: str
    perm_name: str
    module: str
    perm_type: int
    parent_id: int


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


class AssignRoleReq(BaseModel):
    role_ids: list[int] = Field(max_length=1000)


class AssignPermReq(BaseModel):
    perm_ids: list[int] = Field(max_length=1000)
