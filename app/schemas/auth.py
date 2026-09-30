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


class TokenRes(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class RefreshReq(BaseModel):
    refresh_token: str = Field(min_length=1, max_length=4096)
