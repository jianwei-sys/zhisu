from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

PositiveId = Annotated[int, Field(gt=0)]


class NotificationCreate(BaseModel):
    user_id: PositiveId
    event_type: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=200)
    content: str | None = Field(default=None, max_length=1000)
    biz_type: str | None = Field(default=None, max_length=32)
    biz_id: PositiveId | None = None
    channel: str | None = Field(default=None, max_length=64)


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    event_type: str
    title: str
    content: str | None
    biz_type: str | None
    biz_id: int | None
    channel: str | None
    is_read: bool
    read_time: datetime | None
    create_time: datetime


class NoticeCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    notice_type: Literal[1, 2, 3] = 1
    target_role: str | None = Field(default=None, max_length=128)
    target_building: list[PositiveId] | None = None
    is_top: bool = False
    expire_time: datetime | None = None


class NoticeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1)
    notice_type: Literal[1, 2, 3] | None = None
    target_role: str | None = Field(default=None, max_length=128)
    target_building: list[PositiveId] | None = None
    is_top: bool | None = None
    expire_time: datetime | None = None


class NoticeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str
    notice_type: int
    target_role: str | None
    target_building: list | None
    is_top: bool
    publish_status: int
    publisher_id: int | None
    publisher_name: str | None
    publish_time: datetime | None
    expire_time: datetime | None
    read_count: int
    create_time: datetime
    update_time: datetime


class ThreadCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    category: int = Field(default=1, ge=1)
    is_urgent: bool = False
    is_public: bool = False


class ReplyCreate(BaseModel):
    parent_id: PositiveId | None = None
    content: str = Field(min_length=1)
    attachments: list | None = None


class ReplyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    thread_id: int
    parent_id: int | None
    content: str
    replier_id: int
    replier_name: str | None
    replier_role: str | None
    is_official: bool
    attachments: list | None
    create_time: datetime


class ThreadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    thread_no: str
    title: str
    content: str
    category: int
    publisher_id: int
    publisher_name: str | None
    handler_id: int | None
    status: int
    is_urgent: bool
    is_public: bool
    last_reply_time: datetime | None
    reply_count: int
    close_time: datetime | None
    create_time: datetime
    update_time: datetime


class ThreadDetailOut(ThreadOut):
    replies: list[ReplyOut]
