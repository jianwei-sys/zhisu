import time
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import JSON, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.numbering import make_serial_no
from app.models.dorm import DormAssignment
from app.models.message import MsgReply, MsgThread, Notice, Notification
from app.models.system import SysRole, SysUser, SysUserRole
from app.services.rbac import ScopeContext
from app.ws.manager import manager

NOTIF_NOT_NULL = {"user_id", "event_type", "title"}
NOTICE_NOT_NULL = {"title", "content", "notice_type", "publish_status"}
THREAD_NOT_NULL = {"thread_no", "title", "content", "category", "publisher_id", "status"}
REPLY_NOT_NULL = {"thread_id", "content", "replier_id"}
OFFICIAL_ROLES = {"admin", "teacher", "dorm_manager"}


def _notification_scope_where(stmt, scope: ScopeContext):
    if scope.scope < 5:
        return stmt.where(Notification.user_id == scope.user_id)
    return stmt


def _notice_scope_where(stmt, scope: ScopeContext):
    if scope.scope == 5:
        return stmt
    base = Notice.publish_status == 2
    # scope<5：除已发布外，允许看到「本人创建」的公告（含草稿与已下架），以便管理与重发
    if scope.scope < 5:
        base = or_(base, Notice.publisher_id == scope.user_id)
    stmt = stmt.where(base)
    if scope.scope == 4:
        scope4_cond = or_(
            Notice.target_building.is_(None),
            *[
                func.json_contains(Notice.target_building, cast(str(building_id), JSON))
                for building_id in scope.building_ids
            ],
        )
        stmt = stmt.where(scope4_cond)
    return stmt


def _thread_scope_where(stmt, scope: ScopeContext):
    if scope.scope < 3:
        return stmt.where(or_(MsgThread.publisher_id == scope.user_id, MsgThread.is_public.is_(True)))
    return stmt


async def _get_notification(db: AsyncSession, notification_id: int, scope: ScopeContext) -> Notification:
    notification = await db.scalar(
        _notification_scope_where(select(Notification), scope).where(Notification.id == notification_id)
    )
    if notification is None:
        if scope.scope < 5 and await db.scalar(select(Notification.id).where(Notification.id == notification_id)) is not None:
            raise HTTPException(403, "无权操作该通知")
        raise HTTPException(404, "通知不存在")
    return notification


async def _get_notice(db: AsyncSession, notice_id: int, scope: ScopeContext) -> Notice:
    notice = await db.scalar(
        _notice_scope_where(select(Notice), scope).where(Notice.id == notice_id, Notice.is_deleted.is_(False))
    )
    if notice is None:
        if scope.scope < 5 and await db.scalar(
            select(Notice.id).where(Notice.id == notice_id, Notice.is_deleted.is_(False))
        ) is not None:
            raise HTTPException(403, "无权操作该公告")
        raise HTTPException(404, "公告不存在")
    return notice


async def _get_thread(
    db: AsyncSession,
    thread_id: int,
    scope: ScopeContext,
    with_replies: bool = False,
) -> MsgThread:
    stmt = select(MsgThread)
    if with_replies:
        stmt = stmt.options(selectinload(MsgThread.replies.and_(MsgReply.is_deleted.is_(False))))
    thread = await db.scalar(
        _thread_scope_where(stmt, scope).where(MsgThread.id == thread_id, MsgThread.is_deleted.is_(False))
    )
    if thread is None:
        if scope.scope < 5 and await db.scalar(
            select(MsgThread.id).where(MsgThread.id == thread_id, MsgThread.is_deleted.is_(False))
        ) is not None:
            raise HTTPException(403, "无权操作该留言")
        raise HTTPException(404, "留言不存在")
    return thread


async def _ensure_can_notify(db, scope: ScopeContext, target_user_id: int) -> None:
    """站内信发送权限：管理员不限；宿管只能发给管辖楼栋的在住学生。

    原实现没有任何行级校验，任何持 msg:send 的账号都能给任意用户发站内信，
    包括给自己不发、给全校任何人发；路由里那句 resolve_data_scope 取到的结果
    被直接丢弃了。
    """
    if scope.scope >= 5:
        return
    if scope.scope < 4:
        raise HTTPException(403, "无权发送站内信")
    if not scope.building_ids:
        raise HTTPException(403, "未绑定管辖楼栋，无法发送站内信")
    hit = await db.scalar(
        select(DormAssignment.id).where(
            DormAssignment.student_id == target_user_id,
            DormAssignment.status == 1,
            DormAssignment.is_deleted.is_(False),
            DormAssignment.building_id.in_(scope.building_ids),
        )
    )
    if hit is None:
        raise HTTPException(403, "无权向该用户发送站内信")


def _ensure_can_notice(scope: ScopeContext, target_building: list | None) -> None:
    """公告发布权限：管理员可发全校；宿管只能指定自己管辖的楼栋，且不能发全校。"""
    if scope.scope >= 5:
        return
    if scope.scope < 4:
        raise HTTPException(403, "无权发布公告")
    if not target_building:
        raise HTTPException(403, "仅管理员可发布全校公告")
    extra = [b for b in target_building if b not in (scope.building_ids or [])]
    if extra:
        raise HTTPException(403, f"无权在楼栋 {extra} 发布公告")


async def create_notification(db, req, scope: ScopeContext):
    await _ensure_can_notify(db, scope, req.user_id)
    notification = Notification(**req.model_dump())
    db.add(notification)
    await db.commit()
    await db.refresh(notification)
    # 经 Redis Pub/Sub 推送到个人通道 user:{uid}（与 ws.py 鉴权 topic 一致）。
    # 推送为尽力而为：写库已成功，推送失败不应让接口 500。
    try:
        await manager.publish(f"user:{notification.user_id}", {
            "type": "notification",
            "id": notification.id,
            "title": notification.title,
            "content": notification.content,
        })
    except Exception:
        pass
    return notification


async def list_notifications(db, scope, is_read=None, event_type=None, page=1, size=20):
    stmt = _notification_scope_where(select(Notification), scope)
    if is_read is not None:
        stmt = stmt.where(Notification.is_read.is_(is_read))
    if event_type is not None:
        stmt = stmt.where(Notification.event_type == event_type)
    stmt = stmt.order_by(Notification.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_notification(db, notification_id, scope):
    return await _get_notification(db, notification_id, scope)


async def mark_notification_read(db, notification_id, scope):
    notification = await _get_notification(db, notification_id, scope)
    notification.is_read = True
    notification.read_time = datetime.now()
    await db.commit()
    await db.refresh(notification)
    return notification


async def mark_all_notifications_read(db, scope):
    stmt = _notification_scope_where(select(Notification), scope).where(Notification.is_read.is_(False))
    notifications = list((await db.scalars(stmt)).all())
    now = datetime.now()
    for notification in notifications:
        notification.is_read = True
        notification.read_time = now
    await db.commit()
    return len(notifications)


async def delete_notification(db, notification_id, scope):
    notification = await _get_notification(db, notification_id, scope)
    await db.delete(notification)
    await db.commit()


async def create_notice(db, req, user, scope: ScopeContext):
    _ensure_can_notice(scope, req.target_building)
    notice = Notice(
        **req.model_dump(),
        publish_status=1,
        publisher_id=user.id,
        publisher_name=user.real_name,
    )
    db.add(notice)
    await db.commit()
    await db.refresh(notice)
    return notice


async def list_notices(db, scope, notice_type=None, publish_status=None, page=1, size=20):
    stmt = _notice_scope_where(select(Notice), scope).where(Notice.is_deleted.is_(False))
    if notice_type is not None:
        stmt = stmt.where(Notice.notice_type == notice_type)
    if publish_status is not None and scope.scope == 5:
        stmt = stmt.where(Notice.publish_status == publish_status)
    stmt = stmt.order_by(Notice.is_top.desc(), Notice.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_notice(db, notice_id, scope):
    notice = await _get_notice(db, notice_id, scope)
    if notice.publish_status == 2:
        notice.read_count += 1
        await db.commit()
        await db.refresh(notice)
    return notice


async def update_notice(db, notice_id, req, scope):
    notice = await _get_notice(db, notice_id, scope)
    data = req.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is None and key in NOTICE_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(notice, key, value)
    await db.commit()
    await db.refresh(notice)
    return notice


async def transition_notice(db, notice_id, scope, action):
    notice = await _get_notice(db, notice_id, scope)
    if action == "publish":
        if notice.publish_status == 2:
            raise HTTPException(400, "公告已处于发布状态")
        # 草稿(1)与已下架(3)均允许重新发布
        notice.publish_status = 2
        notice.publish_time = datetime.now()
    else:
        if notice.publish_status != 2:
            raise HTTPException(400, "公告当前状态不允许下架")
        notice.publish_status = 3
    await db.commit()
    await db.refresh(notice)
    return notice


async def publish_notice(db, notice_id, scope):
    return await transition_notice(db, notice_id, scope, "publish")


async def unpublish_notice(db, notice_id, scope):
    return await transition_notice(db, notice_id, scope, "unpublish")


async def delete_notice(db, notice_id, scope):
    notice = await _get_notice(db, notice_id, scope)
    notice.is_deleted = True
    await db.commit()


async def create_thread(db, req, user):
    # 编号改为「日期 + 自增主键」，先落库拿 id 再回填，避免时间戳+随机数的撞号
    thread = MsgThread(
        thread_no="",
        publisher_id=user.id,
        publisher_name=user.real_name,
        status=1,
        **req.model_dump(),
    )
    db.add(thread)
    await db.flush()
    thread.thread_no = make_serial_no("T", thread.id)
    await db.commit()
    await db.refresh(thread)
    return thread


async def list_threads(db, scope, category=None, status=None, page=1, size=20):
    stmt = _thread_scope_where(select(MsgThread), scope).where(MsgThread.is_deleted.is_(False))
    if category is not None:
        stmt = stmt.where(MsgThread.category == category)
    if status is not None:
        stmt = stmt.where(MsgThread.status == status)
    stmt = stmt.order_by(MsgThread.id.desc()).limit(size).offset((page - 1) * size)
    return list((await db.scalars(stmt)).all())


async def get_thread(db, thread_id, scope):
    return await _get_thread(db, thread_id, scope, with_replies=True)


async def _role_context(db: AsyncSession, user_id: int) -> tuple[str | None, bool]:
    role_codes = set((await db.scalars(
        select(SysRole.role_code)
        .join(SysUserRole, SysUserRole.role_id == SysRole.id)
        .where(
            SysUserRole.user_id == user_id,
            SysRole.status == 1,
            SysRole.is_deleted.is_(False),
        )
    )).all())
    for role_code in ("admin", "teacher", "dorm_manager", "student"):
        if role_code in role_codes:
            return role_code, bool(role_codes & OFFICIAL_ROLES)
    return (sorted(role_codes)[0] if role_codes else None), bool(role_codes & OFFICIAL_ROLES)


async def create_reply(db, thread_id, req, scope, user: SysUser):
    thread = await _get_thread(db, thread_id, scope)
    role_code, is_official = await _role_context(db, user.id)
    reply = MsgReply(
        thread_id=thread.id,
        replier_id=user.id,
        replier_name=user.real_name,
        replier_role=role_code,
        is_official=is_official,
        **req.model_dump(),
    )
    now = datetime.now()
    thread.reply_count += 1
    thread.last_reply_time = now
    db.add(reply)
    await db.commit()
    await db.refresh(reply)
    return reply


async def transition_thread(db, thread_id, scope, user, action):
    thread = await _get_thread(db, thread_id, scope)
    if action == "process":
        if thread.status != 1:
            raise HTTPException(400, "留言当前状态不允许处理")
        thread.status = 2
        thread.handler_id = user.id
    elif action == "resolve":
        if thread.status != 2:
            raise HTTPException(400, "留言当前状态不允许办结")
        thread.status = 3
    else:
        if thread.status in (3, 4):
            raise HTTPException(400, "终态留言不能再次流转")
        thread.status = 4
        thread.close_time = datetime.now()
    await db.commit()
    await db.refresh(thread)
    return thread


async def process_thread(db, thread_id, scope, user):
    return await transition_thread(db, thread_id, scope, user, "process")


async def resolve_thread(db, thread_id, scope, user):
    return await transition_thread(db, thread_id, scope, user, "resolve")


async def close_thread(db, thread_id, scope, user):
    return await transition_thread(db, thread_id, scope, user, "close")


async def delete_thread(db, thread_id, scope):
    thread = await _get_thread(db, thread_id, scope)
    if scope.scope == 1 and thread.publisher_id != scope.user_id:
        raise HTTPException(403, "只能删除本人发布的留言")
    thread.is_deleted = True
    await db.commit()


async def list_replies(db, thread_id, scope, page=1, size=20):
    thread = await _get_thread(db, thread_id, scope)
    stmt = (
        select(MsgReply)
        .where(MsgReply.thread_id == thread.id, MsgReply.is_deleted.is_(False))
        .order_by(MsgReply.id)
        .limit(size)
        .offset((page - 1) * size)
    )
    return list((await db.scalars(stmt)).all())
