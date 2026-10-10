from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

PositiveId = Annotated[int, Field(gt=0)]
NonNegativeAmount = Annotated[float, Field(ge=0)]
Period = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]
MeterType = Literal[1, 2]


class MeterCreate(BaseModel):
    room_id: PositiveId
    meter_type: MeterType
    meter_no: str = Field(min_length=1, max_length=64)
    init_reading: NonNegativeAmount = 0
    last_reading: NonNegativeAmount = 0
    status: int = Field(default=1, ge=0)
    install_time: datetime | None = None


class MeterUpdate(BaseModel):
    room_id: PositiveId | None = None
    meter_type: MeterType | None = None
    meter_no: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    init_reading: NonNegativeAmount | None = None
    last_reading: NonNegativeAmount | None = None
    status: Annotated[int, Field(ge=0)] | None = None
    install_time: datetime | None = None


class MeterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    room_id: int
    meter_type: int
    meter_no: str
    init_reading: float
    last_reading: float
    status: int
    install_time: datetime | None


class ReadingCreate(BaseModel):
    meter_id: PositiveId
    period: Period
    reading_value: NonNegativeAmount
    remark: str | None = Field(default=None, max_length=255)


class ReadingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    meter_id: int
    room_id: int
    meter_type: int
    period: str
    reading_value: float
    usage_amount: float
    reader_id: int | None
    read_time: datetime
    remark: str | None


class BillGenerate(BaseModel):
    room_id: PositiveId
    period: Period


class BillUpdate(BaseModel):
    due_date: date | None = None
    remark: str | None = Field(default=None, max_length=255)
    late_fee: NonNegativeAmount | None = None
    pay_status: Literal[3] | None = None


class BillOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    bill_no: str
    room_id: int
    building_id: int
    period: str
    water_usage: float
    electric_usage: float
    water_fee: float
    electric_fee: float
    free_water: float
    free_electric: float
    total_fee: float
    late_fee: float
    payable_fee: float
    paid_fee: float
    pay_status: int
    bill_status: int
    due_date: date | None
    pay_time: datetime | None
    resident_count: int
    generate_time: datetime
    remark: str | None
    create_by: int | None


class PaymentCreate(BaseModel):
    bill_id: PositiveId
    pay_amount: float
    pay_channel: int = Field(default=1, ge=1)
    pay_method: str | None = Field(default=None, max_length=64)
    trade_no: str | None = Field(default=None, max_length=128)
    remark: str | None = Field(default=None, max_length=255)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    bill_id: int
    pay_amount: float
    pay_channel: int
    pay_method: str | None
    trade_no: str | None
    payer_id: int | None
    operator_id: int | None
    pay_time: datetime
    remark: str | None


class PriceCreate(BaseModel):
    price_type: MeterType
    tier_no: int = Field(default=1, ge=1)
    tier_start: NonNegativeAmount = 0
    tier_end: NonNegativeAmount | None = None
    unit_price: NonNegativeAmount
    free_quota: NonNegativeAmount = 0
    effective_date: date
    expire_date: date | None = None
    status: int = Field(default=1, ge=0)
    remark: str | None = Field(default=None, max_length=255)


class PriceUpdate(BaseModel):
    price_type: MeterType | None = None
    tier_no: Annotated[int, Field(ge=1)] | None = None
    tier_start: NonNegativeAmount | None = None
    tier_end: NonNegativeAmount | None = None
    unit_price: NonNegativeAmount | None = None
    free_quota: NonNegativeAmount | None = None
    effective_date: date | None = None
    expire_date: date | None = None
    status: Annotated[int, Field(ge=0)] | None = None
    remark: str | None = Field(default=None, max_length=255)


class PriceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    price_type: int
    tier_no: int
    tier_start: float
    tier_end: float | None
    unit_price: float
    free_quota: float
    effective_date: date
    expire_date: date | None
    status: int
    remark: str | None
