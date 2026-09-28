"""水电域：util_meter / util_reading / util_bill / util_payment / util_price"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, ForeignKey, Numeric, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, BIGUINT, DT3, CreateMixin, SoftDeleteMixin, TimestampMixin


class UtilMeter(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "util_meter"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    room_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_room.id"), nullable=False)
    meter_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="1水 2电")
    meter_no: Mapped[str] = mapped_column(String(64), nullable=False)
    init_reading: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    last_reading: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    install_time: Mapped[datetime | None] = mapped_column(DT3)


class UtilReading(Base, CreateMixin, SoftDeleteMixin):
    __tablename__ = "util_reading"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    meter_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("util_meter.id"), nullable=False)
    room_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_room.id"), nullable=False)
    meter_type: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period: Mapped[str] = mapped_column(String(7), nullable=False, comment="账期 YYYY-MM")
    reading_value: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    usage_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    reader_id: Mapped[int | None] = mapped_column(BIGUINT)
    read_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )
    remark: Mapped[str | None] = mapped_column(String(255))


class UtilBill(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "util_bill"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    bill_no: Mapped[str] = mapped_column(String(32), nullable=False)
    room_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_room.id"), nullable=False)
    building_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_building.id"), nullable=False)
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    water_usage: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    electric_usage: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    water_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    electric_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    free_water: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    free_electric: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    late_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    payable_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    paid_fee: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    pay_status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="0未缴 1部分 2清 3免")
    bill_status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    due_date: Mapped[date | None] = mapped_column(Date)
    pay_time: Mapped[datetime | None] = mapped_column(DT3)
    resident_count: Mapped[int] = mapped_column(default=0)
    generate_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )
    remark: Mapped[str | None] = mapped_column(String(255))

    create_by: Mapped[int | None] = mapped_column(BIGUINT)
    update_by: Mapped[int | None] = mapped_column(BIGUINT)


class UtilPayment(Base, CreateMixin, SoftDeleteMixin):
    __tablename__ = "util_payment"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    bill_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("util_bill.id"), nullable=False)
    pay_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    pay_channel: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    pay_method: Mapped[str | None] = mapped_column(String(64))
    trade_no: Mapped[str | None] = mapped_column(String(128))
    payer_id: Mapped[int | None] = mapped_column(BIGUINT)
    operator_id: Mapped[int | None] = mapped_column(BIGUINT)
    pay_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )
    remark: Mapped[str | None] = mapped_column(String(255))


class UtilPrice(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "util_price"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    price_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, comment="1水 2电")
    tier_no: Mapped[int] = mapped_column(default=1)
    tier_start: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    tier_end: Mapped[float | None] = mapped_column(Numeric(12, 2))
    unit_price: Mapped[float] = mapped_column(Numeric(10, 4), nullable=False)
    free_quota: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    expire_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    remark: Mapped[str | None] = mapped_column(String(255))
