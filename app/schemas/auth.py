from pydantic import BaseModel, Field, field_validator


class LoginReq(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("password")
    @classmethod
    def validate_password_bytes(cls, value: str) -> str:
        """限制 bcrypt 可处理的密码字节长度。"""
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码不能超过 72 字节")
        return value


class UserOut(BaseModel):
    id: int
    username: str
    real_name: str | None = None
    user_type: int | None = None
    status: int | None = None


class AuthRes(BaseModel):
    """登录/刷新返回给前端的载体；refresh_token 走 HttpOnly Cookie，不放 body。"""
    access_token: str
    user: UserOut
    permissions: list[str] = Field(default_factory=list)
    expires_in: int


class RefreshResult(BaseModel):
    """服务层签发结果；路由层据此种 HttpOnly Cookie，并只把 AuthRes 回 body。"""
    access_token: str
    refresh_token: str
    user: UserOut
    permissions: list[str] = Field(default_factory=list)
    expires_in: int
    family_id: str
