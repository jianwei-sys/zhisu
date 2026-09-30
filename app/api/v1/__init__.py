from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.dorm import router as dorm_router
from app.api.v1.rbac import router as rbac_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(rbac_router)
api_router.include_router(dorm_router)
