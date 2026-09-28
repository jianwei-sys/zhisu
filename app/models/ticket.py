"""工单流程域：ticket / ticket_flow / ticket_attachment"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Integer, JSON, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BIGUINT, DT3, CreateMixin, SoftDeleteMixin, TimestampMixin


class Ticket(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "ticket"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    ticket_no: Mapped[str] = mapped_column(String(32), nullable=False)
    type: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="1住宿 2调宿 3退宿 4报修 5其他")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    applicant_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    applicant_name: Mapped[str | None] = mapped_column(String(64))
    current_handler_id: Mapped[int | None] = mapped_column(BIGUINT)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1待审 2通过 3驳回 4完成 5取消")
    priority: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2)
    expect_date: Mapped[date | None] = mapped_column(Date)
    target_building_id: Mapped[int | None] = mapped_column(BIGUINT)
    target_room_id: Mapped[int | None] = mapped_column(BIGUINT)
    target_bed_id: Mapped[int | None] = mapped_column(BIGUINT)
    source_room_id: Mapped[int | None] = mapped_column(BIGUINT)
    repair_location: Mapped[str | None] = mapped_column(String(128))
    repair_category: Mapped[str | None] = mapped_column(String(64))
    submit_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )
    finish_time: Mapped[datetime | None] = mapped_column(DT3)
    due_time: Mapped[datetime | None] = mapped_column(DT3)
    version: Mapped[int] = mapped_column(default=0, comment="乐观锁版本号")

    applicant: Mapped["SysUser"] = relationship()


class TicketFlow(Base):
    __tablename__ = "ticket_flow"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("ticket.id"), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    from_status: Mapped[int | None] = mapped_column(SmallInteger)
    to_status: Mapped[int | None] = mapped_column(SmallInteger)
    operator_id: Mapped[int | None] = mapped_column(BIGUINT)
    operator_name: Mapped[str | None] = mapped_column(String(64))
    opinion: Mapped[str | None] = mapped_column(String(1000))
    attachments: Mapped[list | None] = mapped_column(JSON)
    operate_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class TicketAttachment(Base, CreateMixin, SoftDeleteMixin):
    __tablename__ = "ticket_attachment"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("ticket.id"), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_url: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size: Mapped[int | None] = mapped_column(Integer)
    file_type: Mapped[str | None] = mapped_column(String(64))
    uploader_id: Mapped[int | None] = mapped_column(BIGUINT)
