"""ORM 模型统一导出。

导入本模块即可让全部 38 张表注册到 Base.metadata
（Alembic 自动迁移、Base.metadata.create_all 都依赖它）。

用法：
    from app.models import Base, SysUser
    # 或直接拿到所有表：Base.metadata.tables
"""
from app.models.base import Base
from app.models.system import (
    SysUser,
    SysRole,
    SysPermission,
    SysUserRole,
    SysRolePermission,
    SysDict,
    SysConfig,
    SysLoginLog,
    SysOperationLog,
)
from app.models.org import College, ClassInfo, StudentProfile, TeacherProfile
from app.models.dorm import DormBuilding, DormRoom, DormBed, DormAssignment
from app.models.ticket import Ticket, TicketFlow, TicketAttachment
from app.models.utility import UtilMeter, UtilReading, UtilBill, UtilPayment, UtilPrice
from app.models.message import MsgThread, MsgReply, Notice, Notification
from app.models.knowledge import KbCategory, KbDocument, KbChunk
from app.models.ai import AiConversation, AiMessage, AiMessageRef, AiBadcase, AiHotQuestion
from app.models.common import SysFile

__all__ = [
    "Base",
    "SysUser",
    "SysRole",
    "SysPermission",
    "SysUserRole",
    "SysRolePermission",
    "SysDict",
    "SysConfig",
    "SysLoginLog",
    "SysOperationLog",
    "College",
    "ClassInfo",
    "StudentProfile",
    "TeacherProfile",
    "DormBuilding",
    "DormRoom",
    "DormBed",
    "DormAssignment",
    "Ticket",
    "TicketFlow",
    "TicketAttachment",
    "UtilMeter",
    "UtilReading",
    "UtilBill",
    "UtilPayment",
    "UtilPrice",
    "MsgThread",
    "MsgReply",
    "Notice",
    "Notification",
    "KbCategory",
    "KbDocument",
    "KbChunk",
    "AiConversation",
    "AiMessage",
    "AiMessageRef",
    "AiBadcase",
    "AiHotQuestion",
    "SysFile",
]
