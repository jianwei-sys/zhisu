"""AI 知识库域：kb_category / kb_document / kb_chunk"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Integer, JSON, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BIGUINT, DT3, SoftDeleteMixin, TimestampMixin


class KbCategory(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "kb_category"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    parent_id: Mapped[int] = mapped_column(BIGUINT, nullable=False, default=0)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    sort: Mapped[int] = mapped_column(default=0)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)

    documents: Mapped[list["KbDocument"]] = relationship(back_populates="category")


class KbDocument(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "kb_document"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    category_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("kb_category.id"), nullable=False, default=0)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1文件 2录入 3URL")
    file_type: Mapped[str | None] = mapped_column(String(32))
    file_url: Mapped[str | None] = mapped_column(String(512))
    file_size: Mapped[int | None] = mapped_column(Integer)
    content: Mapped[str | None] = mapped_column(Text)
    version: Mapped[str] = mapped_column(String(32), default="1.0")
    effective_date: Mapped[date | None] = mapped_column(Date)
    audience: Mapped[str] = mapped_column(String(64), nullable=False, default="student,teacher")
    building_scope: Mapped[list | None] = mapped_column(JSON)
    index_status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="0未 1中 2已 3失败")
    chunk_count: Mapped[int] = mapped_column(default=0)
    last_index_time: Mapped[datetime | None] = mapped_column(DT3)
    index_error: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    uploader_id: Mapped[int | None] = mapped_column(BIGUINT)

    create_by: Mapped[int | None] = mapped_column(BIGUINT)
    update_by: Mapped[int | None] = mapped_column(BIGUINT)

    category: Mapped["KbCategory"] = relationship(back_populates="documents")
    chunks: Mapped[list["KbChunk"]] = relationship(back_populates="document")


class KbChunk(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "kb_chunk"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    doc_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("kb_document.id"), nullable=False)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int | None] = mapped_column(Integer)
    char_count: Mapped[int | None] = mapped_column(Integer)
    vector_id: Mapped[str | None] = mapped_column(String(64))
    section_title: Mapped[str | None] = mapped_column(String(255))
    page_no: Mapped[int | None] = mapped_column(Integer)
    audience: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)

    document: Mapped["KbDocument"] = relationship(back_populates="chunks")
