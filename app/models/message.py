"""沟通域：msg_thread / msg_reply / notice / notification"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, JSON, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BIGUINT, DT3, CreateMixin, SoftDeleteMixin, TimestampMixin


class MsgThread(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "msg_thread"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    thread_no: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    publisher_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    publisher_name: Mapped[str | None] = mapped_column(String(64))
    handler_id: Mapped[int | None] = mapped_column(BIGUINT)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1待处理 2处理中 3办结 4关闭")
    is_urgent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_public: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_reply_time: Mapped[datetime | None] = mapped_column(DT3)
    reply_count: Mapped[int] = mapped_column(default=0)
    close_time: Mapped[datetime | None] = mapped_column(DT3)

    replies: Mapped[list["MsgReply"]] = relationship(back_populates="thread")


class MsgReply(Base, CreateMixin, SoftDeleteMixin):
    __tablename__ = "msg_reply"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    thread_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("msg_thread.id"), nullable=False)
    parent_id: Mapped[int | None] = mapped_column(BIGUINT)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    replier_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    replier_name: Mapped[str | None] = mapped_column(String(64))
    replier_role: Mapped[str | None] = mapped_column(String(32))
    is_official: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    attachments: Mapped[list | None] = mapped_column(JSON)

    thread: Mapped["MsgThread"] = relationship(back_populates="replies")


class Notice(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "notice"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    notice_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1通知 2公告 3警示")
    target_role: Mapped[str | None] = mapped_column(String(128))
    target_building: Mapped[list | None] = mapped_column(JSON)
    is_top: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    publish_status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1草稿 2发布 3下架")
    publisher_id: Mapped[int | None] = mapped_column(BIGUINT)
    publisher_name: Mapped[str | None] = mapped_column(String(64))
    publish_time: Mapped[datetime | None] = mapped_column(DT3)
    expire_time: Mapped[datetime | None] = mapped_column(DT3)
    read_count: Mapped[int] = mapped_column(default=0)


class Notification(Base, CreateMixin):
    __tablename__ = "notification"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str | None] = mapped_column(String(1000))
    biz_type: Mapped[str | None] = mapped_column(String(32))
    biz_id: Mapped[int | None] = mapped_column(BIGUINT)
    channel: Mapped[str | None] = mapped_column(String(64))
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    read_time: Mapped[datetime | None] = mapped_column(DT3)
