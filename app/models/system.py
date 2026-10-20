"""系统与安全域：sys_user / sys_role / sys_permission / sys_user_role /
sys_role_permission / sys_dict / sys_config / sys_login_log / sys_operation_log
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, BIGUINT, DT3, SoftDeleteMixin, TimestampMixin


class SysUser(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "sys_user"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, comment="登录账号（学号/工号）")
    password_hash: Mapped[str] = mapped_column(String(128), nullable=False, comment="bcrypt 密码哈希")
    real_name: Mapped[str] = mapped_column(String(64), nullable=False, default="", comment="姓名")
    user_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1学生 2教师 3管理员")
    gender: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="0未知 1男 2女")
    mobile: Mapped[str | None] = mapped_column(String(32), comment="手机号（脱敏展示）")
    email: Mapped[str | None] = mapped_column(String(128))
    avatar: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1正常 0禁用")
    last_login_ip: Mapped[str | None] = mapped_column(String(64))
    last_login_time: Mapped[datetime | None] = mapped_column(DT3)
    pwd_reset_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, comment="是否重置密码")
    fail_count: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="连续登录失败次数")
    locked_until: Mapped[datetime | None] = mapped_column(DT3)
    remark: Mapped[str | None] = mapped_column(String(500))
    perms_hash: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="权限快照哈希，用于令牌即时失效（P0-2b）"
    )

    create_by: Mapped[int | None] = mapped_column(BIGUINT)
    update_by: Mapped[int | None] = mapped_column(BIGUINT)

    # 关系（字符串目标，延迟解析；uselist=False 表示 1:1）
    roles: Mapped[list["SysRole"]] = relationship(secondary="sys_user_role")
    student_profile: Mapped["StudentProfile"] = relationship(uselist=False, back_populates="user")
    teacher_profile: Mapped["TeacherProfile"] = relationship(uselist=False, back_populates="user")


class SysRole(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "sys_role"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    role_code: Mapped[str] = mapped_column(String(64), nullable=False, comment="student/teacher/admin/dorm_manager")
    role_name: Mapped[str] = mapped_column(String(64), nullable=False)
    data_scope: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1本人 2本班 3本院 4楼栋 5全部")
    description: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)


class SysPermission(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "sys_permission"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    perm_code: Mapped[str] = mapped_column(String(128), nullable=False, comment="资源:操作，如 ticket:approve")
    perm_name: Mapped[str] = mapped_column(String(128), nullable=False)
    module: Mapped[str] = mapped_column(String(64), nullable=False, comment="auth/dorm/ticket/utility/msg/kb/ai/sys")
    perm_type: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=2, comment="1菜单 2按钮/接口")
    parent_id: Mapped[int] = mapped_column(BIGUINT, nullable=False, default=0)
    sort: Mapped[int] = mapped_column(default=0)


class SysUserRole(Base):
    __tablename__ = "sys_user_role"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_user.id"), nullable=False)
    role_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_role.id"), nullable=False)


class SysRolePermission(Base):
    __tablename__ = "sys_role_permission"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_role.id"), nullable=False)
    perm_id: Mapped[int] = mapped_column(BIGUINT, ForeignKey("sys_permission.id"), nullable=False)


class SysDict(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "sys_dict"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    dict_type: Mapped[str] = mapped_column(String(64), nullable=False)
    dict_code: Mapped[str] = mapped_column(String(64), nullable=False)
    dict_label: Mapped[str] = mapped_column(String(128), nullable=False)
    dict_value: Mapped[str | None] = mapped_column(String(64))
    sort: Mapped[int] = mapped_column(default=0)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    remark: Mapped[str | None] = mapped_column(String(255))


class SysConfig(Base, TimestampMixin, SoftDeleteMixin):
    __tablename__ = "sys_config"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    config_key: Mapped[str] = mapped_column(String(128), nullable=False, comment="如 util.water.price")
    config_value: Mapped[str | None] = mapped_column(Text, comment="值（JSON 或字符串）")
    config_name: Mapped[str | None] = mapped_column(String(128))
    group_name: Mapped[str | None] = mapped_column(String(64), comment="utility/ai/system")
    remark: Mapped[str | None] = mapped_column(String(255))


class SysLoginLog(Base):
    __tablename__ = "sys_login_log"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BIGUINT)
    username: Mapped[str | None] = mapped_column(String(64))
    login_ip: Mapped[str | None] = mapped_column(String(64))
    login_location: Mapped[str | None] = mapped_column(String(128))
    browser: Mapped[str | None] = mapped_column(String(128))
    os: Mapped[str | None] = mapped_column(String(128))
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1, comment="1成功 0失败")
    fail_reason: Mapped[str | None] = mapped_column(String(255))
    login_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )


class SysOperationLog(Base):
    __tablename__ = "sys_operation_log"

    id: Mapped[int] = mapped_column(BIGUINT, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BIGUINT)
    username: Mapped[str | None] = mapped_column(String(64))
    module: Mapped[str | None] = mapped_column(String(64))
    operation: Mapped[str | None] = mapped_column(String(128))
    req_method: Mapped[str | None] = mapped_column(String(255))
    req_params: Mapped[dict | None] = mapped_column(JSON)
    before_value: Mapped[dict | None] = mapped_column(JSON)
    after_value: Mapped[dict | None] = mapped_column(JSON)
    ip: Mapped[str | None] = mapped_column(String(64))
    cost_ms: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=1)
    error_msg: Mapped[str | None] = mapped_column(String(500))
    trace_id: Mapped[str | None] = mapped_column(String(64))
    create_time: Mapped[datetime] = mapped_column(
        DT3, nullable=False, server_default=text("CURRENT_TIMESTAMP(3)")
    )
