from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user, oauth2
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.auth import LoginReq, RefreshReq, TokenRes
from app.services.auth import authenticate, issue_token_pair, revoke_access, rotate_refresh

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenRes)
async def login(
    req: LoginReq,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    ip = request.client.host if request.client else None
    user = await authenticate(db, req.username, req.password, ip)
    return await issue_token_pair(user)


@router.post("/refresh", response_model=TokenRes)
async def refresh(req: RefreshReq, db: AsyncSession = Depends(get_db)):
    return await rotate_refresh(req.refresh_token, db)


@router.post("/logout")
async def logout(token: str = Depends(oauth2)):
    await revoke_access(token)
    return {"msg": "已登出"}


@router.get("/me")
async def me(user: SysUser = Depends(get_current_user)):
    return {
        "id": user.id,
        "username": user.username,
        "real_name": user.real_name,
        "user_type": user.user_type,
        "status": user.status,
    }
