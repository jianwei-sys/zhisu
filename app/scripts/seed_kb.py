import asyncio

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal, engine
from app.models.knowledge import KbCategory, KbDocument
from app.models.system import SysUser
from app.services.auth import pwd_context
from app.services.knowledge import reindex_document
from app.services.rbac import ScopeContext


async def _ensure_admin(db) -> SysUser:
    admin = await db.scalar(select(SysUser).where(SysUser.username == "admin"))
    if admin is not None:
        admin.is_deleted = False
        admin.status = 1
        return admin
    password = settings.SEED_ADMIN_PASSWORD
    if not password or len(password) < 12 or len(password.encode("utf-8")) > 72:
        raise RuntimeError("首次创建 admin 需设置 12 至 72 字节的 SEED_ADMIN_PASSWORD")
    admin = SysUser(
        username="admin",
        password_hash=pwd_context.hash(password),
        user_type=3,
        status=1,
        real_name="超级管理员",
    )
    db.add(admin)
    await db.flush()
    return admin


async def _get_or_create_category(db, code: str, name: str, sort: int) -> KbCategory:
    category = await db.scalar(select(KbCategory).where(KbCategory.code == code))
    if category is None:
        category = KbCategory(parent_id=0, name=name, code=code, sort=sort, status=1)
        db.add(category)
        await db.flush()
    else:
        category.name = name
        category.sort = sort
        category.status = 1
        category.is_deleted = False
    return category


async def _get_or_create_document(db, admin, category, sample):
    document = await db.scalar(
        select(KbDocument).where(KbDocument.title == sample["title"])
    )
    if document is None:
        document = KbDocument(
            category_id=category.id,
            title=sample["title"],
            source_type=2,
            content=sample["content"],
            version="1.0",
            audience=sample["audience"],
            building_scope=sample["building_scope"],
            index_status=0,
            chunk_count=0,
            status=1,
            uploader_id=admin.id,
            create_by=admin.id,
            update_by=admin.id,
        )
        db.add(document)
        await db.flush()
    else:
        document.category_id = category.id
        document.content = sample["content"]
        document.audience = sample["audience"]
        document.building_scope = sample["building_scope"]
        document.status = 1
        document.is_deleted = False
        document.update_by = admin.id
    return document


async def seed_kb() -> None:
    async with SessionLocal() as db:
        admin = await _ensure_admin(db)
        faq = await _get_or_create_category(db, "faq", "常见问题", 10)
        dorm_guide = await _get_or_create_category(db, "dorm_guide", "宿舍须知", 20)
        samples = (
            (
                faq,
                {
                    "title": "校园生活常见问题",
                    "audience": "student,teacher",
                    "building_scope": None,
                    "content": "# 校园生活常见问题\n\n1、如何报修\n遇到设施故障时，请在工单模块提交报修。\n\n2、如何查看通知\n请在消息中心查看最新通知。",
                },
            ),
            (
                dorm_guide,
                {
                    "title": "学生宿舍安全须知",
                    "audience": "student",
                    "building_scope": None,
                    "content": "# 学生宿舍安全须知\n\n禁止在宿舍内使用违规大功率电器。\n\n离开房间时请关闭电源并锁好门窗。",
                },
            ),
            (
                dorm_guide,
                {
                    "title": "一号楼教师值班指引",
                    "audience": "teacher",
                    "building_scope": [1],
                    "content": "# 一号楼教师值班指引\n\n值班教师应按时完成楼栋巡查。\n\n发现异常情况后及时联系宿舍管理员。",
                },
            ),
        )
        documents = [
            await _get_or_create_document(db, admin, category, sample)
            for category, sample in samples
        ]
        await db.commit()
        scope = ScopeContext(scope=5)
        for document in documents:
            await reindex_document(db, document.id, scope, admin)
        print(f"知识库示例数据初始化完成：分类 2 个，文档 {len(documents)} 篇")


async def main() -> None:
    try:
        await seed_kb()
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
