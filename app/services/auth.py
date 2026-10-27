"""认证服务（双 Token + 重放消费 + family 整族作废 + perms_hash 即时失效）。

设计文档 7.1：
- access/refresh 双 Token，refresh 一次性消费（redis.getdel）。
- family_id：同一登录会话的令牌族，存于 redis 集合；refresh 复用时若 jti 不在族内
  判定泄露 → 整族作废 + 终止所有会话。
- perms_hash：签发时把权限快照哈希嵌进 access token，deps 比对，管理员改权限即可即时失效。
"""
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
from app.core.exceptions import BizException, ErrCode
from app.db.redis import redis
from app.models.system import SysLoginLog, SysUser
from app.schemas.auth import RefreshResult, UserOut
from app.services.rbac import get_user_permission_codes, hash_permission_codes

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
DUMMY_PASSWORD_HASH = "$2b$12$C6UzMDM.H6dfI/f/IKcEe.6mK9nZ0H1YQJ5K5xR4P4n7E2M7yJ6Xi"


def create_access_token(user: SysUser, *, ph: str, fam: str) -> str:
    payload = {
        "sub": str(user.id),
        "user_type": user.user_type,
        "jti": uuid4().hex,
        "type": "access",
        "ph": ph,
        "fam": fam,
        "exp": time.time() + settings.JWT_ACCESS_TTL,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALG)


def create_refresh_token(user: SysUser, *, fam: str) -> str:
    payload = {
        "sub": str(user.id),
        "jti": uuid4().hex,
        "type": "refresh",
        "fam": fam,
        "exp": time.time() + settings.JWT_REFRESH_TTL,
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALG)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALG])
    except JWTError as exc:
        raise BizException(ErrCode.UNAUTHORIZED, "无效或过期的凭证", http_status=401) from exc


def _user_out(user: SysUser) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        real_name=user.real_name,
        user_type=user.user_type,
        status=user.status,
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


async def issue_token_pair(
    user: SysUser, db: AsyncSession, family_id: str | None = None
) -> RefreshResult:
    family_id = family_id or uuid4().hex
    ph = hash_permission_codes(await get_user_permission_codes(user.id, db))
    access_token = create_access_token(user, ph=ph, fam=family_id)
    refresh_token = create_refresh_token(user, fam=family_id)
    access_jti = decode_token(access_token)["jti"]
    refresh_jti = decode_token(refresh_token)["jti"]

    family_key = f"auth:family:{family_id}"
    await redis.sadd(family_key, access_jti, refresh_jti)
    await redis.expire(family_key, settings.JWT_REFRESH_TTL)
    await redis.sadd(f"auth:online:{user.id}", family_id)

    # 登录即把权限快照落库：使 deps 的 ph 比对从首次登录即可生效（设计 7.1），
    # 否则库里 perms_hash 为 NULL，权限变更前的旧 token 永远不会因为 ph 不匹配而失效。
    user.perms_hash = ph
    db.add(user)
    await db.commit()

    return RefreshResult(
        access_token=access_token,
        refresh_token=refresh_token,
        user=_user_out(user),
        permissions=sorted(await get_user_permission_codes(user.id, db)),
        expires_in=settings.JWT_ACCESS_TTL,
        family_id=family_id,
    )


async def rotate_refresh(refresh_token: str, db: AsyncSession) -> RefreshResult:
    payload = decode_token(refresh_token)
    if payload.get("type") != "refresh":
        raise BizException(ErrCode.UNAUTHORIZED, "无效的刷新凭证", http_status=401)

    jti = payload.get("jti")
    sub = payload.get("sub")
    fam = payload.get("fam")
    if not jti or not sub or not fam:
        raise BizException(ErrCode.UNAUTHORIZED, "无效的刷新凭证", http_status=401)

    try:
        user_id = int(sub)
    except (TypeError, ValueError) as exc:
        raise BizException(ErrCode.UNAUTHORIZED, "无效的刷新凭证", http_status=401) from exc

    user = (
        await db.execute(
            select(SysUser).where(SysUser.id == user_id, SysUser.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if not user or user.status != 1:
        raise BizException(ErrCode.UNAUTHORIZED, "用户不存在或已禁用", http_status=401)

    family_key = f"auth:family:{fam}"
    # 泄露判定：直接尝试移除该 refresh jti，srem 的返回值即「是否由本次请求消费掉」。
    # 原实现先 sismember 再 srem，两步之间并发请求可能同时通过检查 → 双令牌；
    # 改为以 srem 返回值判定后，检查与消费合并为一次原子操作，竞态窗口消失。
    consumed = await redis.srem(family_key, jti)
    if not consumed:
        members = await redis.smembers(family_key) or []
        for m in members:
            await redis.set(f"auth:bl:{m}", "1", ex=settings.JWT_REFRESH_TTL)
        await redis.delete(family_key)
        await redis.srem(f"auth:online:{user_id}", fam)
        raise BizException(
            ErrCode.UNAUTHORIZED, "检测到凭证复用，已终止所有会话", http_status=401
        )

    # 正常续期：旧 refresh 已在上面被消费，保留同族（access 仍可被登出黑名单）
    return await issue_token_pair(user, db, family_id=fam)


async def revoke_access(token: str) -> None:
    payload = decode_token(token)
    if payload.get("type") != "access" or not payload.get("jti"):
        raise BizException(ErrCode.UNAUTHORIZED, "无效的访问凭证", http_status=401)

    jti = payload["jti"]
    ttl = max(1, math.ceil(float(payload["exp"]) - time.time()))
    await redis.set(f"auth:bl:{jti}", "1", ex=ttl)

    fam = payload.get("fam")
    if fam:
        family_key = f"auth:family:{fam}"
        await redis.srem(family_key, jti)
        if not (await redis.smembers(family_key)):
            await redis.delete(family_key)
            await redis.srem(f"auth:online:{payload.get('sub')}", fam)


async def revoke_all_sessions(user_id: int) -> None:
    """踢掉某用户所有会话：黑名单化其下全部 jti 并清理家族/在线集合。"""
    online_key = f"auth:online:{user_id}"
    families = await redis.smembers(online_key) or []
    for fam in families:
        family_key = f"auth:family:{fam}"
        members = await redis.smembers(family_key) or []
        for m in members:
            await redis.set(f"auth:bl:{m}", "1", ex=settings.JWT_REFRESH_TTL)
        await redis.delete(family_key)
    await redis.delete(online_key)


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
