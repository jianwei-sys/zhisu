from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

PositiveSmallInt = Annotated[int, Field(ge=1, le=32767)]
NonNegativeInt = Annotated[int, Field(ge=0)]
PositiveId = Annotated[int, Field(gt=0)]
GenderType = Literal[0, 1, 2]
BuildingStatus = Literal[0, 1]
RoomType = Literal[2, 4, 6, 8]
RoomStatus = Literal[1, 2, 3, 4]
BedStatus = Literal[1, 2, 3, 4]
AssignType = Literal[1, 2, 3]
AssignStatus = Literal[1, 2, 3]


class DormBuildingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    building_code: str
    building_name: str
    campus: str | None
    gender_type: int
    floor_count: int
    room_count: int
    status: int
    manager_id: int | None


class DormBuildingCreate(BaseModel):
    building_code: str = Field(min_length=1, max_length=32)
    building_name: str = Field(min_length=1, max_length=128)
    campus: str | None = Field(default=None, max_length=64)
    gender_type: GenderType = 0
    floor_count: PositiveSmallInt = 1
    status: BuildingStatus = 1
    manager_id: PositiveId | None = None


class DormBuildingUpdate(BaseModel):
    building_code: Annotated[str, Field(min_length=1, max_length=32)] | None = None
    building_name: Annotated[str, Field(min_length=1, max_length=128)] | None = None
    campus: Annotated[str, Field(max_length=64)] | None = None
    gender_type: GenderType | None = None
    floor_count: PositiveSmallInt | None = None
    status: BuildingStatus | None = None
    manager_id: PositiveId | None = None


class DormRoomOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    building_id: int
    room_no: str
    floor: int
    room_type: int
    bed_total: int
    bed_used: int
    gender_type: int
    status: int
    has_aircon: bool
    has_bathroom: bool
    remark: str | None


class DormRoomCreate(BaseModel):
    building_id: PositiveId
    room_no: str = Field(min_length=1, max_length=32)
    floor: PositiveSmallInt = 1
    room_type: RoomType = 4
    bed_total: NonNegativeInt = 0
    gender_type: GenderType = 0
    status: RoomStatus = 1
    has_aircon: bool = False
    has_bathroom: bool = False
    remark: str | None = Field(default=None, max_length=255)


class DormRoomUpdate(BaseModel):
    room_no: Annotated[str, Field(min_length=1, max_length=32)] | None = None
    floor: PositiveSmallInt | None = None
    room_type: RoomType | None = None
    bed_total: NonNegativeInt | None = None
    gender_type: GenderType | None = None
    status: RoomStatus | None = None
    has_aircon: bool | None = None
    has_bathroom: bool | None = None
    remark: Annotated[str, Field(max_length=255)] | None = None


class DormBedOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    room_id: int
    bed_no: str
    status: int
    student_id: int | None
    remark: str | None


class DormAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_id: int
    building_id: int
    room_id: int
    bed_id: int
    assign_type: int
    check_in_date: date
    check_out_date: date | None
    status: int
    operator_id: int | None
    remark: str | None
    # 以下三项仅 /dorm/assignments/me 回填，便于学生端一次请求显示「1号楼 101 1号床」
    building_name: str | None = None
    room_no: str | None = None
    bed_no: str | None = None


class DormAssignmentCreate(BaseModel):
    student_id: PositiveId
    bed_id: PositiveId
    assign_type: AssignType = 1
    check_in_date: date | None = None
    source_ticket_id: PositiveId | None = None
    remark: Annotated[str, Field(max_length=500)] | None = None


class DormAssignmentTransfer(BaseModel):
    """调宿：换到另一张床位，原记录按退宿归档，新记录 assign_type 固定为 2。"""

    bed_id: PositiveId
    check_in_date: date | None = None
    remark: Annotated[str, Field(max_length=500)] | None = None


class DormCheckoutReq(BaseModel):
    check_out_date: date | None = None
    remark: Annotated[str, Field(max_length=500)] | None = None
