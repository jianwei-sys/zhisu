"""通用附件表：sys_file"""
from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BIGUINT, DT3, CreateMixin, SoftDeleteMixin


class SysFile(Base, CreateMixin, SoftDeleteMixin):
    __tablename__ = "sys_file"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    biz_type: Mapped[str] = mapped_column(String(32), nullable=False, comment="ticket/message/kb/notice/avatar")
    biz_id: Mapped[int | None] = mapped_column(BIGUINT)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_url: Mapped[str] = mapped_column(String(512), nullable=False)
    file_size: Mapped[int | None] = mapped_column(Integer)
    file_type: Mapped[str | None] = mapped_column(String(64))
    uploader_id: Mapped[int | None] = mapped_column(BIGUINT)
