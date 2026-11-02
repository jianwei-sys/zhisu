import logging
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.numbering import make_serial_no
from app.models.org import StudentProfile
from app.models.dorm import DormBuilding
from app.models.system import SysUser
from app.models.ticket import Ticket, TicketFlow
from app.services.rbac import ScopeContext, get_user_permission_codes
from app.ws.manager import manager

_log = logging.getLogger(__name__)


async def _notify_ticket_room(ticket_id: int, action: str, **extra) -> None:
    """向工单房间 ticket:{id} 推送事件；推送失败不影响已成功的写库结果。"""
    try:
        await manager.publish(f"ticket:{ticket_id}", {"type": "ticket", "action": action, **extra})
    except Exception:
        _log.warning("ticket ws push failed ticket_id=%s action=%s", ticket_id, action)

TICKET_NOT_NULL = {"ticket_no", "type", "title", "content", "applicant_id", "status", "priority", "submit_time"}
TERMINAL = {3, 4, 5}


def _scope_where(stmt, scope: ScopeContext):
    if scope.scope == 5:
        return stmt
    if scope.scope == 1:
        return stmt.where(Ticket.applicant_id == scope.user_id)
    if scope.scope == 2:
        return stmt.where(exists(select(StudentProfile.id).where(
            StudentProfile.user_id == Ticket.applicant_id,
            StudentProfile.class_id == scope.class_id,
            StudentProfile.is_deleted.is_(False),
        )))
    if scope.scope == 3:
        return stmt.where(exists(select(StudentProfile.id).where(
            StudentProfile.user_id == Ticket.applicant_id,
            StudentProfile.college_id == scope.college_id,
            StudentProfile.is_deleted.is_(False),
        )))
    return stmt.where(Ticket.target_building_id.in_(scope.building_ids or [-1]))


async def _get(db: AsyncSession, ticket_id: int, scope: ScopeContext) -> Ticket:
    stmt = _scope_where(select(Ticket), scope).where(Ticket.id == ticket_id, Ticket.type == 4, Ticket.is_deleted.is_(False))
    ticket = await db.scalar(stmt)
    if ticket is None:
        if scope.scope < 5:
            exists_any = await db.scalar(select(Ticket.id).where(Ticket.id == ticket_id, Ticket.type == 4, Ticket.is_deleted.is_(False)))
            if exists_any is not None:
                raise HTTPException(403, "无权操作该工单")
        raise HTTPException(404, "工单不存在")
    return ticket


async def list_tickets(db, scope, page=1, size=20):
    stmt = _scope_where(select(Ticket), scope).where(Ticket.type == 4, Ticket.is_deleted.is_(False)).order_by(Ticket.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def create_ticket(db, req, user, scope):
    await _validate_building(db, req.target_building_id)
    _check_target_scope(scope, req.target_building_id)
    data = req.model_dump()
    # 编号改为「日期 + 自增主键」：先落库拿 id 再回填，避免时间戳+随机数的撞号
    ticket = Ticket(ticket_no="", type=4, status=1, applicant_id=user.id, applicant_name=user.real_name, **data)
    db.add(ticket)
    await db.flush()
    ticket.ticket_no = make_serial_no("R", ticket.id)
    db.add(TicketFlow(ticket_id=ticket.id, action="submit", from_status=None, to_status=1, operator_id=user.id, operator_name=user.real_name))
    await db.commit()
    await db.refresh(ticket)
    await _notify_ticket_room(ticket.id, "created", status=ticket.status)
    return ticket


async def _validate_building(db: AsyncSession, building_id: int | None) -> None:
    if building_id is not None:
        building = await db.scalar(select(DormBuilding.id).where(DormBuilding.id == building_id, DormBuilding.is_deleted.is_(False)))
        if building is None:
            raise HTTPException(404, "楼栋不存在")


def _check_target_scope(scope: ScopeContext, building_id: int | None) -> None:
    if scope.scope == 4 and building_id is not None and building_id not in scope.building_ids:
        raise HTTPException(403, "无权操作该楼栋范围内的工单")


async def update_ticket(db, ticket_id, req, scope):
    ticket = await _get(db, ticket_id, scope)
    if req.version != ticket.version:
        raise HTTPException(409, "工单已被他人修改，请刷新后重试")
    data = req.model_dump(exclude_unset=True)
    data.pop("version", None)
    await _validate_building(db, data.get("target_building_id", ticket.target_building_id))
    _check_target_scope(scope, data.get("target_building_id", ticket.target_building_id))
    for key, value in data.items():
        if value is None and key in TICKET_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(ticket, key, value)
    ticket.version += 1
    await db.commit(); await db.refresh(ticket)
    await _notify_ticket_room(ticket.id, "updated", status=ticket.status)
    return ticket


async def delete_ticket(db, ticket_id, scope):
    ticket = await _get(db, ticket_id, scope)
    if scope.scope < 5 and ticket.status not in TERMINAL:
        raise HTTPException(400, "仅终态工单可删除")
    ticket.is_deleted = True
    await db.commit()


async def transition(db, ticket_id, req, scope, user, action):
    ticket = await _get(db, ticket_id, scope)
    if req.version != ticket.version:
        raise HTTPException(409, "工单已被他人修改，请刷新后重试")
    if action == "cancel":
        # 撤销改用 ticket:create（学生也能用），因此服务层补一道归属校验：
        # 没有 ticket:manage 的人只能撤销本人提交的工单。
        codes = await get_user_permission_codes(user.id, db)
        if codes != {"*"} and "ticket:manage" not in codes and ticket.applicant_id != user.id:
            raise HTTPException(403, "只能撤销本人提交的报修")
    transitions = {"approve": (1, 2), "reject": (1, 3), "dispatch": (2, 2), "complete": (2, 4), "cancel": (None, 5)}
    expected, target = transitions[action]
    if ticket.status in TERMINAL or (expected is not None and ticket.status != expected):
        raise HTTPException(400, "工单当前状态不允许该操作")
    if action == "reject" and not req.opinion:
        raise HTTPException(400, "驳回必须填写意见")
    if action == "dispatch":
        if req.current_handler_id is None:
            raise HTTPException(400, "派单必须指定处理人")
        ticket.current_handler_id = req.current_handler_id
    if action == "complete":
        ticket.finish_time = datetime.now()
    old = ticket.status
    ticket.status = target
    ticket.version += 1
    db.add(TicketFlow(ticket_id=ticket.id, action=action, from_status=old, to_status=target, operator_id=user.id, operator_name=user.real_name, opinion=req.opinion))
    await db.commit(); await db.refresh(ticket)
    await _notify_ticket_room(ticket.id, action, from_status=old, to_status=target, handler_id=ticket.current_handler_id)
    return ticket


async def list_flows(db, ticket_id, scope):
    ticket = await _get(db, ticket_id, scope)
    return list((await db.scalars(select(TicketFlow).where(TicketFlow.ticket_id == ticket.id).order_by(TicketFlow.id))).all())


async def get_ticket(db, ticket_id, scope):
    return await _get(db, ticket_id, scope)


async def user_can_view_ticket(db, user, scope, ticket_id: int) -> bool:
    """布尔判定：用户对某工单是否有可见权限（供 WebSocket 工单房间鉴权）。"""
    try:
        await _get(db, ticket_id, scope)
        return True
    except HTTPException:
        return False

async def approve(db, ticket_id, req, scope, user):
    return await transition(db, ticket_id, req, scope, user, "approve")


async def reject(db, ticket_id, req, scope, user):
    return await transition(db, ticket_id, req, scope, user, "reject")


async def dispatch(db, ticket_id, req, scope, user):
    return await transition(db, ticket_id, req, scope, user, "dispatch")


async def complete(db, ticket_id, req, scope, user):
    return await transition(db, ticket_id, req, scope, user, "complete")


async def cancel(db, ticket_id, req, scope, user):
    return await transition(db, ticket_id, req, scope, user, "cancel")
