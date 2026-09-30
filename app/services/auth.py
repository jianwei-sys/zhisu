import math
import time
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException, status
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.redis import redis
from app.models.system import SysLoginLog, SysUser
from app.schemas.auth import TokenRes

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
DUMMY_PASSWORD_HASH = "$2b$12$C6UzMDM.H6dfI/f/IKcEe.6mK9nZ0H1YQJ5K5xR4P4n7E2M7yJ6Xi"


def create_access_token(user: SysUser) -> str:
    payload = {
        "sub": str(user.id),
        "user_type": user.user_type,
        "jti": uuid4().hex,
        "type": "access",
        "exp": time.time() + settings.JWT_ACCESS_TTL,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALG)


def create_refresh_token(user: SysUser) -> str:
    payload = {
        "sub": str(user.id),
        "jti": uuid4().hex,
        "type": "refresh",
        "exp": time.time() + settings.JWT_REFRESH_TTL,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALG)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALG])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或过期的凭证",
        ) from exc


def _login_log(
    user: SysUser | None,
    username: str,
    ip: str | None,
    log_status: int,
    fail_reason: str | None = None,
) -> SysLoginLog:
    return SysLoginLog(
        user_id=user.id if user else None,
        username=username,
        login_ip=ip,
        status=log_status,
        fail_reason=fail_reason,
    )


async def authenticate(
    db: AsyncSession,
    username: str,
    password: str,
    ip: str | None,
) -> SysUser:
    now = datetime.now()
    stmt = (
        select(SysUser)
        .where(
            SysUser.username == username,
            SysUser.is_deleted.is_(False),
        )
        .with_for_update()
    )
    user = (await db.execute(stmt)).scalar_one_or_none()

    if not user:
        pwd_context.verify(password, DUMMY_PASSWORD_HASH)
        db.add(_login_log(None, username, ip, 0, "用户名或密码错误"))
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    if user.locked_until and user.locked_until > now:
        db.add(_login_log(user, username, ip, 0, "账号已锁定"))
        await db.commit()
        raise HTTPException(status_code=status.HTTP_423_LOCKED, detail="账号已锁定")

    if user.status != 1:
        db.add(_login_log(user, username, ip, 0, "账号已禁用"))
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="账号已禁用",
        )

    if not pwd_context.verify(password, user.password_hash):
        user.fail_count += 1
        if user.fail_count >= settings.LOGIN_MAX_FAIL:
            user.locked_until = now + timedelta(seconds=settings.LOGIN_LOCK_TTL)
        db.add(_login_log(user, username, ip, 0, "用户名或密码错误"))
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
        )

    user.fail_count = 0
    user.locked_until = None
    user.last_login_time = now
    user.last_login_ip = ip
    db.add(_login_log(user, username, ip, 1))
    await db.commit()
    return user


async def issue_token_pair(user: SysUser) -> TokenRes:
    access_token = create_access_token(user)
    refresh_token = create_refresh_token(user)
    refresh_payload = decode_token(refresh_token)
    await redis.set(
        f"auth:refresh:{refresh_payload['jti']}",
        str(user.id),
        ex=settings.JWT_REFRESH_TTL,
    )
    return TokenRes(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.JWT_ACCESS_TTL,
    )


async def rotate_refresh(refresh_token: str, db: AsyncSession) -> TokenRes:
    payload = decode_token(refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的刷新凭证",
        )

    jti = payload.get("jti")
    sub = payload.get("sub")
    if not jti or not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的刷新凭证",
        )

    try:
        user_id = int(sub)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的刷新凭证",
        ) from exc

    stmt = select(SysUser).where(
        SysUser.id == user_id,
        SysUser.is_deleted.is_(False),
    )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if not user or user.status != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在或已禁用",
        )

    refresh_key = f"auth:refresh:{jti}"
    stored_user_id = await redis.getdel(refresh_key)
    if stored_user_id is None or stored_user_id != str(user_id):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="刷新凭证已失效",
        )

    return await issue_token_pair(user)


async def revoke_access(token: str) -> None:
    payload = decode_token(token)
    if payload.get("type") != "access" or not payload.get("jti"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的访问凭证",
        )

    ttl = max(1, math.ceil(float(payload["exp"]) - time.time()))
    await redis.set(f"auth:bl:{payload['jti']}", "1", ex=ttl)
