"""组织与人员档案域：college / class_info / student_profile / teacher_profile"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, JSON, ForeignKey, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BIGUINT, DT3, SoftDeleteMixin, TimestampMixin


class College(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "college"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    college_code: Mapped[str] = mapped_column(String(32), nullable=False)
    college_name: Mapped[str] = mapped_column(String(128), nullable=False)
    leader_id: Mapped[int | None] = mapped_column(BIGUINT, comment="负责人教师 user_id")
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)

    classes: Mapped[list["ClassInfo"]] = relationship(back_populates="college")
    students: Mapped[list["StudentProfile"]] = relationship(back_populates="college")


class ClassInfo(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "class_info"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    college_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("college.id"), nullable=False)
    class_code: Mapped[str] = mapped_column(String(32), nullable=False)
    class_name: Mapped[str] = mapped_column(String(128), nullable=False)
    grade: Mapped[str | None] = mapped_column(String(16))
    advisor_id: Mapped[int | None] = mapped_column(BIGUINT, comment="辅导员 user_id")
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)

    college: Mapped["College"] = relationship(back_populates="classes")
    students: Mapped[list["StudentProfile"]] = relationship(back_populates="class_info")


class StudentProfile(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "student_profile"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    student_no: Mapped[str] = mapped_column(String(32), nullable=False)
    id_card_no: Mapped[str | None] = mapped_column(String(64))
    college_id: Mapped[int | None] = mapped_column(BIGUINT, ForeignKey("college.id"))
    class_id: Mapped[int | None] = mapped_column(BIGUINT, ForeignKey("class_info.id"))
    grade: Mapped[str | None] = mapped_column(String(16))
    major: Mapped[str | None] = mapped_column(String(128))
    enroll_date: Mapped[date | None] = mapped_column(Date)
    birthday: Mapped[date | None] = mapped_column(Date)
    political_status: Mapped[str | None] = mapped_column(String(32))
    native_place: Mapped[str | None] = mapped_column(String(128))
    address: Mapped[str | None] = mapped_column(String(255))
    emergency_contact: Mapped[str | None] = mapped_column(String(64))
    emergency_mobile: Mapped[str | None] = mapped_column(String(32))
    dorm_status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="0未住 1在住 2退宿 3校外")
    remark: Mapped[str | None] = mapped_column(String(500))

    create_by: Mapped[int | None] = mapped_column(BIGUINT)
    update_by: Mapped[int | None] = mapped_column(BIGUINT)

    user: Mapped["SysUser"] = relationship(back_populates="student_profile")
    college: Mapped["College"] = relationship(back_populates="students")
    class_info: Mapped["ClassInfo"] = relationship(back_populates="students")


class TeacherProfile(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "teacher_profile"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    teacher_no: Mapped[str] = mapped_column(String(32), nullable=False)
    college_id: Mapped[int | None] = mapped_column(BIGUINT, ForeignKey("college.id"))
    title: Mapped[str | None] = mapped_column(String(64))
    department: Mapped[str | None] = mapped_column(String(128))
    office_phone: Mapped[str | None] = mapped_column(String(32))
    manage_buildings: Mapped[list | None] = mapped_column(JSON, comment="管辖楼栋ID列表")
    manage_classes: Mapped[list | None] = mapped_column(JSON)

    user: Mapped["SysUser"] = relationship(back_populates="teacher_profile")
    college: Mapped["College"] = relationship()
