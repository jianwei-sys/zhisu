"""知识库种子脚本（一次性灌库 + 修复孤儿向量）。

背景：项目当前 MySQL 的 kb_document / kb_chunk 为 0 行，但 Qdrant `zhisu_kb`
集合里有 9 条"孤儿"向量（无对应 MySQL 记录，后台看不到、reindex 也管不到）。
本脚本：
  1. 重建 Qdrant 集合（清掉全部孤儿向量，含那 9 条）；
  2. 按项目既有入库逻辑（split_document_content + upsert_chunk）把内置
     Markdown 知识写入 MySQL(kb_document / kb_chunk) 并向量化回填 vector_id；
  3. 保证 MySQL 与 Qdrant 一致，AI 知识库问答"可检索也可管理"。

复用项目函数，确保与检索端（app/ai/retriever.build_payload_filter）的
payload 字段（audience / building_scope / content / category_id）完全一致。

用法：
  # 首跑（MySQL 当前 0 文档，会重建 Qdrant 并灌库）
  python scripts/seed_knowledge.py
  # 重跑清旧数据再灌
  python scripts/seed_knowledge.py --reset

注意：操作的是本地 MySQL / Qdrant，非 git 远程；脚本可重复执行。
"""
from __future__ import annotations

import argparse
import os
import sys

# 让脚本在 `python scripts/seed_knowledge.py` 时也能找到项目根的 app 包
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime

from sqlalchemy import select, update

from app.ai.embedding import COLLECTION, _client, ensure_collection, upsert_chunk
from app.db.session import SessionLocal
from app.models.knowledge import KbCategory, KbChunk, KbDocument
from app.models.system import SysUser
from app.services.knowledge import split_document_content

# ---------------------------------------------------------------------------
# 内置知识源（Markdown）。每篇文档会被 split_document_content 按空行/标题切分。
# audience：student / teacher 逗号分隔；building_scope：楼栋白名单，[] = 全校通用。
# ---------------------------------------------------------------------------
SEED_DOCS: list[dict] = [
    {
        "title": "学生宿舍安全须知",
        "audience": "student",
        "building_scope": [],
        "content": (
            "# 学生宿舍安全须知\n"
            "离开房间时请关闭电源并锁好门窗。\n\n"
            "## 用电安全\n"
            "禁止在宿舍内使用违规大功率电器。\n"
            "发现电器冒烟、焦糊异味等异常情况后，立即切断电源并联系宿舍管理员。\n\n"
            "## 消防与防盗\n"
            "楼道与消防通道严禁堆放杂物。\n"
            "贵重物品请妥善保管，外出与就寝前确认门窗关闭锁好。"
        ),
    },
    {
        "title": "宿舍报修与设施故障处理",
        "audience": "student,teacher",
        "building_scope": [],
        "content": (
            "# 宿舍报修指引\n"
            "## 如何报修\n"
            "遇到设施故障时，请在工单模块提交报修，注明故障位置与现象。\n\n"
            "## 处理时效\n"
            "一般报修会在 24 小时内由维修人员响应；紧急故障（如漏水、断电）请同步电话联系宿管。\n\n"
            "## 进度查询\n"
            "可在工单列表中查看处理状态，处理完成后请确认验收。"
        ),
    },
    {
        "title": "校园生活常见问题",
        "audience": "student,teacher",
        "building_scope": [],
        "content": (
            "# 校园生活常见问题\n"
            "## 如何查看通知\n"
            "请在消息中心查看最新通知，重要通知会通过站内消息推送。\n\n"
            "## 门禁与访客\n"
            "访客须在宿管处登记后方可进入楼栋，离校请及时销假。\n\n"
            "## 作息与安静时段\n"
            "夜间为安静时段，请保持楼栋安静，避免影响他人休息。"
        ),
    },
    {
        "title": "教师值班与楼栋巡查指引",
        "audience": "teacher",
        "building_scope": [],
        "content": (
            "# 教师值班与楼栋巡查指引\n"
            "## 值班职责\n"
            "值班教师应按时完成楼栋巡查，重点关注用电、消防与门窗安全。\n\n"
            "## 异常处理\n"
            "发现安全隐患须立即上报，并协助疏散与应急处置。\n\n"
            "## 巡查记录\n"
            "巡查情况需如实记录，异常情况单独报备至管理部门。"
        ),
    },
]

CATEGORY_CODE = "dorm-common"
CATEGORY_NAME = "宿舍管理常识"


async def _ensure_category(db) -> KbCategory:
    cat = await db.scalar(
        select(KbCategory).where(
            KbCategory.code == CATEGORY_CODE, KbCategory.is_deleted.is_(False)
        )
    )
    if cat is None:
        cat = KbCategory(
            parent_id=0, name=CATEGORY_NAME, code=CATEGORY_CODE, sort=0, status=1
        )
        db.add(cat)
        await db.commit()
        await db.refresh(cat)
    return cat


def _wipe_qdrant() -> None:
    """重建集合：彻底清掉孤儿向量（含既有的 9 条）。"""
    c = _client()
    if c.collection_exists(COLLECTION):
        c.delete_collection(COLLECTION)
    ensure_collection()


async def _soft_reset_mysql(db) -> int:
    """软删全部现有文档与切片（仅 --reset 时调用）。返回被清理的文档数。"""
    existing = list(
        (await db.scalars(select(KbDocument).where(KbDocument.is_deleted.is_(False)))).all()
    )
    if not existing:
        return 0
    await db.execute(
        update(KbChunk)
        .where(KbChunk.is_deleted.is_(False))
        .values(is_deleted=True)
    )
    await db.execute(
        update(KbDocument)
        .where(KbDocument.is_deleted.is_(False))
        .values(is_deleted=True)
    )
    await db.commit()
    return len(existing)


async def main() -> None:
    parser = argparse.ArgumentParser(description="智宿知识库种子脚本")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="软删 MySQL 中现有文档/切片后再灌库（默认仅在无文档时灌库）",
    )
    args = parser.parse_args()

    async with SessionLocal() as db:
        existing = list(
            (await db.scalars(
                select(KbDocument).where(KbDocument.is_deleted.is_(False))
            )).all()
        )
        if existing and not args.reset:
            print(
                f"[中止] 已存在 {len(existing)} 篇文档，避免重复入库。\n"
                f"        若确需重灌，请加 --reset（会软删现有文档与切片并重建 Qdrant）。"
            )
            return

        cleared = 0
        if args.reset:
            cleared = await _soft_reset_mysql(db)
        _wipe_qdrant()  # 无论首跑/reset，都重建集合清孤儿

        cat = await _ensure_category(db)
        admin = await db.scalar(select(SysUser).order_by(SysUser.id).limit(1))
        admin_id = admin.id if admin else None

        total_chunks = 0
        for spec in SEED_DOCS:
            doc = KbDocument(
                category_id=cat.id,
                title=spec["title"],
                source_type=2,  # 录入
                content=spec["content"],
                version="1.0",
                audience=spec["audience"],
                building_scope=spec.get("building_scope"),
                index_status=2,  # 已索引
                chunk_count=0,
                status=1,
                uploader_id=admin_id,
                create_by=admin_id,
                update_by=admin_id,
            )
            db.add(doc)
            await db.commit()
            await db.refresh(doc)

            chunk_data = split_document_content(spec["content"], spec["audience"])
            objs = [
                KbChunk(
                    doc_id=doc.id,
                    chunk_index=c["chunk_index"],
                    content=c["content"],
                    token_count=c["token_count"],
                    char_count=c["char_count"],
                    section_title=c["section_title"],
                    audience=c["audience"],
                    status=1,
                )
                for c in chunk_data
            ]
            db.add_all(objs)
            await db.commit()

            for ch in objs:
                pid = upsert_chunk(
                    doc_id=doc.id,
                    chunk_index=ch.chunk_index,
                    content=ch.content,
                    audience=doc.audience,
                    building_scope=doc.building_scope,
                    section_title=ch.section_title,
                    category_id=cat.id,
                )
                ch.vector_id = pid

            doc.chunk_count = len(objs)
            doc.last_index_time = datetime.now()
            await db.commit()
            total_chunks += len(objs)
            print(f"  [ok] {doc.title}: {len(objs)} 切片")

        print(
            f"\n完成：{len(SEED_DOCS)} 篇文档 / {total_chunks} 切片。"
            f"{'（已软删 '+str(cleared)+' 篇旧文档）' if cleared else ''}"
            f"\nQdrant 集合 {COLLECTION} 已重建并填充；MySQL kb_document/kb_chunk 已写入且与之对应。"
        )


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
