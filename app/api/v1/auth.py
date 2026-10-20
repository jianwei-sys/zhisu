from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user, oauth2
from app.core.config import settings
from app.core.envelope import EnvelopeRoute
from app.core.exceptions import BizException, ErrCode
from app.core.response import R
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.auth import AuthRes, LoginReq
from app.services.auth import (
    authenticate,
    issue_token_pair,
    revoke_access,
    revoke_all_sessions,
    rotate_refresh,
)

router = APIRouter(prefix="/auth", tags=["auth"], route_class=EnvelopeRoute)


def _set_refresh_cookie(response: Response, refresh_token: str) -> None:
    response.set_cookie(
        key=settings.REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.COOKIE_SECURE,
        samesite="strict",
        path=settings.REFRESH_COOKIE_PATH,
        max_age=settings.JWT_REFRESH_TTL,
    )


@router.post("/login")
async def login(
    req: LoginReq,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    ip = request.client.host if request.client else None
    user = await authenticate(db, req.username, req.password, ip)
    res = await issue_token_pair(user, db)
    _set_refresh_cookie(response, res.refresh_token)
    return R.ok(
        data=AuthRes(
            access_token=res.access_token,
            user=res.user,
            permissions=res.permissions,
            expires_in=res.expires_in,
        )
    )


@router.post("/refresh")
async def refresh(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    token = request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not token:
        raise BizException(ErrCode.UNAUTHORIZED, "缺少刷新凭证", http_status=401)
    res = await rotate_refresh(token, db)
    _set_refresh_cookie(response, res.refresh_token)
    return R.ok(
        data=AuthRes(
            access_token=res.access_token,
            user=res.user,
            permissions=res.permissions,
            expires_in=res.expires_in,
        )
    )


@router.post("/logout")
async def logout(
    token: str = Depends(oauth2),
    response: Response = None,
    db: AsyncSession = Depends(get_db),
):
    await revoke_access(token)
    if response is not None:
        response.delete_cookie(
            settings.REFRESH_COOKIE_NAME, path=settings.REFRESH_COOKIE_PATH
        )
    return R.ok(message="已登出")


@router.post("/logout-all")
async def logout_all(
    user: SysUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await revoke_all_sessions(user.id)
    return R.ok(message="已终止所有会话")


@router.get("/me")
async def me(user: SysUser = Depends(get_current_user)):
    return R.ok(
        data={
            "id": user.id,
            "username": user.username,
            "real_name": user.real_name,
            "user_type": user.user_type,
            "status": user.status,
        }
    )
