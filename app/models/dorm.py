"""宿舍资产域：dorm_building / dorm_room / dorm_bed / dorm_assignment"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, ForeignKey, JSON, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BIGUINT, DT3, SoftDeleteMixin, TimestampMixin


class DormBuilding(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "dorm_building"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    building_code: Mapped[str] = mapped_column(String(32), nullable=False)
    building_name: Mapped[str] = mapped_column(String(128), nullable=False)
    campus: Mapped[str | None] = mapped_column(String(64))
    gender_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="0不限 1男 2女")
    floor_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    room_count: Mapped[int] = mapped_column(default=0)
    bed_count: Mapped[int] = mapped_column(default=0)
    free_bed_count: Mapped[int] = mapped_column(default=0)
    lng: Mapped[float | None] = mapped_column(Numeric(10, 7), comment="经度（地图点位）")
    lat: Mapped[float | None] = mapped_column(Numeric(10, 7), comment="纬度")
    address: Mapped[str | None] = mapped_column(String(255))
    facilities: Mapped[list | None] = mapped_column(JSON, comment='["电梯","热水器","独卫"]')
    cover_image: Mapped[str | None] = mapped_column(String(255))
    intro: Mapped[str | None] = mapped_column(Text)
    manager_id: Mapped[int | None] = mapped_column(BIGUINT, comment="宿管负责人 user_id")
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1开放 0关闭")

    create_by: Mapped[int | None] = mapped_column(BIGUINT)
    update_by: Mapped[int | None] = mapped_column(BIGUINT)

    rooms: Mapped[list["DormRoom"]] = relationship(back_populates="building")


class DormRoom(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "dorm_room"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    building_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_building.id"), nullable=False)
    room_no: Mapped[str] = mapped_column(String(32), nullable=False)
    floor: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    room_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=4, comment="2两人间 4四人间 6六人 8八人")
    bed_total: Mapped[int] = mapped_column(default=0)
    bed_used: Mapped[int] = mapped_column(default=0)
    gender_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1可分配 2已满 3维修 4锁定")
    has_aircon: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    has_bathroom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    remark: Mapped[str | None] = mapped_column(String(255))

    building: Mapped["DormBuilding"] = relationship(back_populates="rooms")
    beds: Mapped[list["DormBed"]] = relationship(back_populates="room")


class DormBed(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "dorm_bed"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    room_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_room.id"), nullable=False)
    bed_no: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1空闲 2占用 3维修 4锁定")
    student_id: Mapped[int | None] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), comment="占用学生 user_id")
    remark: Mapped[str | None] = mapped_column(String(255))

    room: Mapped["DormRoom"] = relationship(back_populates="beds")
    student: Mapped["SysUser"] = relationship()


class DormAssignment(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "dorm_assignment"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    student_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    building_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_building.id"), nullable=False)
    room_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_room.id"), nullable=False)
    bed_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("dorm_bed.id"), nullable=False)
    assign_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1新生入住 2调宿 3临时")
    check_in_date: Mapped[date] = mapped_column(Date, nullable=False)
    check_out_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1在住 2退宿 3作废")
    source_ticket_id: Mapped[int | None] = mapped_column(BIGUINT)
    operator_id: Mapped[int | None] = mapped_column(BIGUINT)
    remark: Mapped[str | None] = mapped_column(String(500))
