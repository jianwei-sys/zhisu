from fastapi import APIRouter

from app.api.v1.auth import router as auth_router
from app.api.v1.dorm import router as dorm_router
from app.api.v1.message import router as message_router
from app.api.v1.rbac import router as rbac_router
from app.api.v1.ticket import router as ticket_router
from app.api.v1.utility import router as utility_router
from app.api.v1.ws import router as ws_router
from app.api.v1.org import router as org_router
from app.api.v1.knowledge import router as knowledge_router
from app.api.v1.ai import router as ai_router

api_router = APIRouter()
api_router.include_router(auth_router)
api_router.include_router(rbac_router)
api_router.include_router(dorm_router)
api_router.include_router(ticket_router)
api_router.include_router(utility_router)
api_router.include_router(message_router)
api_router.include_router(ws_router)
api_router.include_router(org_router)
api_router.include_router(knowledge_router)
api_router.include_router(ai_router)
