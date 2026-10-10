from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class TicketCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1)
    priority: int = Field(default=2, ge=1, le=5)
    expect_date: date | None = None
    target_building_id: int | None = Field(default=None, gt=0)
    target_room_id: int | None = Field(default=None, gt=0)
    target_bed_id: int | None = Field(default=None, gt=0)
    source_room_id: int | None = Field(default=None, gt=0)
    repair_location: str | None = Field(default=None, max_length=128)
    repair_category: str | None = Field(default=None, max_length=64)
    due_time: datetime | None = None


class TicketUpdate(BaseModel):
    version: int = Field(ge=0)
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, min_length=1)
    applicant_name: str | None = Field(default=None, max_length=64)
    priority: int | None = Field(default=None, ge=1, le=5)
    expect_date: date | None = None
    target_building_id: int | None = Field(default=None, gt=0)
    target_room_id: int | None = Field(default=None, gt=0)
    target_bed_id: int | None = Field(default=None, gt=0)
    source_room_id: int | None = Field(default=None, gt=0)
    repair_location: str | None = Field(default=None, max_length=128)
    repair_category: str | None = Field(default=None, max_length=64)
    due_time: datetime | None = None


class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ticket_no: str
    type: int
    title: str
    content: str
    applicant_id: int
    applicant_name: str | None
    current_handler_id: int | None
    status: int
    priority: int
    expect_date: date | None
    target_building_id: int | None
    target_room_id: int | None
    target_bed_id: int | None
    source_room_id: int | None
    repair_location: str | None
    repair_category: str | None
    submit_time: datetime
    finish_time: datetime | None
    due_time: datetime | None
    version: int


class TransitionIn(BaseModel):
    version: int = Field(ge=0)
    opinion: str | None = Field(default=None, max_length=1000)
    current_handler_id: int | None = Field(default=None, gt=0)


class TicketFlowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ticket_id: int
    action: str
    from_status: int | None
    to_status: int | None
    operator_id: int | None
    operator_name: str | None
    opinion: str | None
    attachments: list | None
    operate_time: datetime
