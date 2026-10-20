from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permissions
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.ticket import TicketCreate, TicketFlowOut, TicketOut, TicketUpdate, TransitionIn
from app.services import ticket as ticket_svc
from app.services.rbac import resolve_data_scope

router = APIRouter(prefix="/tickets", tags=["tickets"], route_class=EnvelopeRoute)


@router.post("", response_model=TicketOut)
async def create_ticket(req: TicketCreate, user: SysUser = Depends(require_permissions("ticket:manage")), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await ticket_svc.create_ticket(db, req, user, scope)


@router.get("", response_model=list[TicketOut])
async def list_tickets(user: SysUser = Depends(require_permissions("ticket:read")), db: AsyncSession = Depends(get_db), page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
    scope = await resolve_data_scope(user, db)
    return await ticket_svc.list_tickets(db, scope, page, size)


@router.get("/{ticket_id}", response_model=TicketOut)
async def get_ticket(ticket_id: int, user: SysUser = Depends(require_permissions("ticket:read")), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await ticket_svc.get_ticket(db, ticket_id, scope)


@router.put("/{ticket_id}", response_model=TicketOut)
async def update_ticket(ticket_id: int, req: TicketUpdate, user: SysUser = Depends(require_permissions("ticket:manage")), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await ticket_svc.update_ticket(db, ticket_id, req, scope)


@router.delete("/{ticket_id}")
async def delete_ticket(ticket_id: int, user: SysUser = Depends(require_permissions("ticket:manage")), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    await ticket_svc.delete_ticket(db, ticket_id, scope)
    return {"msg": "ok"}


def _transition(path: str, action: str, permission: str):
    async def endpoint(ticket_id: int, req: TransitionIn, user: SysUser = Depends(require_permissions(permission)), db: AsyncSession = Depends(get_db)):
        scope = await resolve_data_scope(user, db)
        return await getattr(ticket_svc, action)(db, ticket_id, req, scope, user)
    endpoint.__name__ = action
    return endpoint


router.add_api_route("/{ticket_id}/approve", _transition("approve", "approve", "ticket:approve"), methods=["POST"], response_model=TicketOut)
router.add_api_route("/{ticket_id}/reject", _transition("reject", "reject", "ticket:approve"), methods=["POST"], response_model=TicketOut)
router.add_api_route("/{ticket_id}/dispatch", _transition("dispatch", "dispatch", "ticket:manage"), methods=["POST"], response_model=TicketOut)
router.add_api_route("/{ticket_id}/complete", _transition("complete", "complete", "ticket:manage"), methods=["POST"], response_model=TicketOut)
router.add_api_route("/{ticket_id}/cancel", _transition("cancel", "cancel", "ticket:manage"), methods=["POST"], response_model=TicketOut)


@router.get("/{ticket_id}/flows", response_model=list[TicketFlowOut])
async def list_flows(ticket_id: int, user: SysUser = Depends(require_permissions("ticket:read")), db: AsyncSession = Depends(get_db)):
    scope = await resolve_data_scope(user, db)
    return await ticket_svc.list_flows(db, ticket_id, scope)
