"""AI 会话域：ai_conversation / ai_message / ai_message_ref / ai_badcase / ai_hot_question"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Integer, Numeric, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BIGUINT, DT3, TimestampMixin


class AiConversation(Base, TimestampMixin):
    __tablename__ = "ai_conversation"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    title: Mapped[str | None] = mapped_column(String(200))
    role_snapshot: Mapped[str | None] = mapped_column(String(32))
    message_count: Mapped[int] = mapped_column(default=0)
    last_message_time: Mapped[datetime | None] = mapped_column(DT3)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)

    messages: Mapped[list["AiMessage"]] = relationship(back_populates="conversation")


class AiMessage(Base):
    __tablename__ = "ai_message"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("ai_conversation.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str | None] = mapped_column(String(32))
    model: Mapped[str | None] = mapped_column(String(64))
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    first_token_ms: Mapped[int | None] = mapped_column(Integer)
    total_cost_ms: Mapped[int | None] = mapped_column(Integer)
    is_cached: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    feedback: Mapped[int | None] = mapped_column(SmallInteger)
    feedback_text: Mapped[str | None] = mapped_column(String(500))
    error_msg: Mapped[str | None] = mapped_column(String(500))
    create_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )

    conversation: Mapped["AiConversation"] = relationship(back_populates="messages")
    refs: Mapped[list["AiMessageRef"]] = relationship()


class AiMessageRef(Base):
    __tablename__ = "ai_message_ref"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("ai_message.id"), nullable=False)
    doc_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("kb_document.id"), nullable=False)
    chunk_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("kb_chunk.id"), nullable=False)
    doc_title: Mapped[str | None] = mapped_column(String(255))
    section_title: Mapped[str | None] = mapped_column(String(255))
    score: Mapped[float | None] = mapped_column(Numeric(8, 4))
    snippet: Mapped[str | None] = mapped_column(String(1000))


class AiBadcase(Base, TimestampMixin):
    __tablename__ = "ai_badcase"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    message_id: Mapped[int | None] = mapped_column(BIGUINT, ForeignKey("ai_message.id"))
    question: Mapped[str] = mapped_column(String(1000), nullable=False)
    wrong_answer: Mapped[str | None] = mapped_column(Text)
    expected_answer: Mapped[str | None] = mapped_column(Text)
    reason_type: Mapped[str | None] = mapped_column(String(32))
    handler: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="0待处理 1处理中 2已修复 3忽略")
    solution: Mapped[str | None] = mapped_column(String(1000))


class AiHotQuestion(Base):
    __tablename__ = "ai_hot_question"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    question: Mapped[str] = mapped_column(String(500), nullable=False)
    hit_count: Mapped[int] = mapped_column(default=0)
    category: Mapped[str | None] = mapped_column(String(64))
    sort: Mapped[int] = mapped_column(default=0)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    update_time: Mapped[datetime] = mapped_column(
        DT3,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP(3)"),
        server_onupdate=text("CURRENT_TIMESTAMP(3)"),
    )
