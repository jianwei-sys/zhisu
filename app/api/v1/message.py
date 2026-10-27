from app.core.envelope import EnvelopeRoute
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permissions
from app.db.session import get_db
from app.models.system import SysUser
from app.schemas.message import (
    NoticeCreate,
    NoticeOut,
    NoticeUpdate,
    NotificationCreate,
    NotificationOut,
    ReplyCreate,
    ReplyOut,
    ThreadCreate,
    ThreadDetailOut,
    ThreadOut,
)
from app.services import message as message_svc
from app.services.rbac import resolve_data_scope

router = APIRouter(tags=["messages"], route_class=EnvelopeRoute)


def _user(permission: str):
    return Depends(require_permissions(permission))


@router.post("/notifications", response_model=NotificationOut)
async def create_notification(
    req: NotificationCreate,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.create_notification(db, req, scope)


@router.get("/notifications", response_model=list[NotificationOut])
async def list_notifications(
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
    is_read: bool | None = None,
    event_type: str | None = Query(None, max_length=64),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.list_notifications(db, scope, is_read, event_type, page, size)


@router.post("/notifications/read-all")
async def mark_all_notifications_read(
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    count = await message_svc.mark_all_notifications_read(db, scope)
    return {"msg": "ok", "count": count}


@router.get("/notifications/{notification_id}", response_model=NotificationOut)
async def get_notification(
    notification_id: int,
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.get_notification(db, notification_id, scope)


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
async def mark_notification_read(
    notification_id: int,
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.mark_notification_read(db, notification_id, scope)


@router.delete("/notifications/{notification_id}")
async def delete_notification(
    notification_id: int,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    await message_svc.delete_notification(db, notification_id, scope)
    return {"msg": "ok"}


@router.post("/notices", response_model=NoticeOut)
async def create_notice(
    req: NoticeCreate,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.create_notice(db, req, user, scope)


@router.get("/notices", response_model=list[NoticeOut])
async def list_notices(
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
    notice_type: int | None = Query(None, ge=1, le=3),
    publish_status: int | None = Query(None, ge=1, le=3),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.list_notices(db, scope, notice_type, publish_status, page, size)


@router.get("/notices/{notice_id}", response_model=NoticeOut)
async def get_notice(
    notice_id: int,
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.get_notice(db, notice_id, scope)


@router.put("/notices/{notice_id}", response_model=NoticeOut)
async def update_notice(
    notice_id: int,
    req: NoticeUpdate,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.update_notice(db, notice_id, req, scope)


def _notice_transition(action: str):
    async def endpoint(
        notice_id: int,
        user: SysUser = _user("msg:send"),
        db: AsyncSession = Depends(get_db),
    ):
        scope = await resolve_data_scope(user, db)
        return await getattr(message_svc, f"{action}_notice")(db, notice_id, scope)

    endpoint.__name__ = f"{action}_notice"
    return endpoint


router.add_api_route(
    "/notices/{notice_id}/publish",
    _notice_transition("publish"),
    methods=["POST"],
    response_model=NoticeOut,
)
router.add_api_route(
    "/notices/{notice_id}/unpublish",
    _notice_transition("unpublish"),
    methods=["POST"],
    response_model=NoticeOut,
)


@router.delete("/notices/{notice_id}")
async def delete_notice(
    notice_id: int,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    await message_svc.delete_notice(db, notice_id, scope)
    return {"msg": "ok"}


@router.post("/threads", response_model=ThreadOut)
async def create_thread(
    req: ThreadCreate,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    # 留言会话的归属由 publisher_id 决定，无需数据范围过滤
    return await message_svc.create_thread(db, req, user)


@router.get("/threads", response_model=list[ThreadOut])
async def list_threads(
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
    category: int | None = Query(None, ge=1),
    status: int | None = Query(None, ge=1, le=4),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.list_threads(db, scope, category, status, page, size)


@router.get("/threads/{thread_id}", response_model=ThreadDetailOut)
async def get_thread(
    thread_id: int,
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.get_thread(db, thread_id, scope)


@router.post("/threads/{thread_id}/replies", response_model=ReplyOut)
async def create_reply(
    thread_id: int,
    req: ReplyCreate,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.create_reply(db, thread_id, req, scope, user)


def _thread_transition(action: str):
    async def endpoint(
        thread_id: int,
        user: SysUser = _user("msg:send"),
        db: AsyncSession = Depends(get_db),
    ):
        scope = await resolve_data_scope(user, db)
        return await getattr(message_svc, f"{action}_thread")(db, thread_id, scope, user)

    endpoint.__name__ = f"{action}_thread"
    return endpoint


for transition_action in ("process", "resolve", "close"):
    router.add_api_route(
        f"/threads/{{thread_id}}/{transition_action}",
        _thread_transition(transition_action),
        methods=["POST"],
        response_model=ThreadOut,
    )


@router.delete("/threads/{thread_id}")
async def delete_thread(
    thread_id: int,
    user: SysUser = _user("msg:send"),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    await message_svc.delete_thread(db, thread_id, scope)
    return {"msg": "ok"}


@router.get("/threads/{thread_id}/replies", response_model=list[ReplyOut])
async def list_replies(
    thread_id: int,
    user: SysUser = _user("msg:read"),
    db: AsyncSession = Depends(get_db),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
):
    scope = await resolve_data_scope(user, db)
    return await message_svc.list_replies(db, thread_id, scope, page, size)
