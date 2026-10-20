from collections.abc import Callable

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BizException, ErrCode
from app.db.redis import redis
from app.db.session import get_db
from app.models.system import SysUser
from app.services.auth import decode_token
from app.services.rbac import get_user_permission_codes

oauth2 = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def get_current_user(
    token: str = Depends(oauth2),
    db: AsyncSession = Depends(get_db),
) -> SysUser:
    try:
        payload = decode_token(token)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效或过期的凭证",
        ) from exc

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的访问凭证",
        )

    jti = payload.get("jti")
    if jti and await redis.get(f"auth:bl:{jti}"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭证已登出",
        )

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭证缺少主体",
        )

    try:
        user_id = int(sub)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的凭证主体",
        ) from exc

    user = await db.get(SysUser, user_id)
    if not user or user.is_deleted or user.status != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户不存在或已禁用",
        )

    # 权限快照即时失效：token 内嵌 ph 与库当前 perms_hash 不一致 → 强制重登
    ph = payload.get("ph")
    if ph and user.perms_hash and ph != user.perms_hash:
        raise BizException(
            ErrCode.UNAUTHORIZED, "权限已变更，请重新登录", http_status=401
        )
    return user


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
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"缺少所需权限: {sorted(required)}",
            )
        return user

    return checker
