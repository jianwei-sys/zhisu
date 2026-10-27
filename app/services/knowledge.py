import asyncio
import json
import re
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import cast, false, func, JSON, literal, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import KbCategory, KbChunk, KbDocument
from app.services.rbac import ScopeContext

CATEGORY_NOT_NULL = {"parent_id", "name", "code", "status"}
DOCUMENT_NOT_NULL = {
    "category_id",
    "title",
    "source_type",
    "version",
    "audience",
    "index_status",
    "status",
}
CHUNK_NOT_NULL = {"doc_id", "chunk_index", "content", "status"}

MAX_CHUNK_LENGTH = 1000
CHUNK_WINDOW = 800
CHUNK_OVERLAP = 100
MAX_CHUNKS = 500
_HEADING_RE = re.compile(r"^(?:#{1,6}\s*|\d+\s*(?:章|节|、))\S+")


def _ensure_manage_scope(scope: ScopeContext) -> None:
    if scope.scope < 4:
        raise HTTPException(403, "无权管理知识库")


def _kb_doc_scope_where(stmt, scope: ScopeContext):
    if scope.scope == 5:
        return stmt
    if scope.scope == 4:
        if scope.building_ids:
            # building_scope 为 SQL NULL / JSON null（ORM 存 None 的默认形态）/ 空数组 → 全校通用，均放行
            # 注意：MySQL 的 json_length(JSON null)=1（不是 NULL），必须用 json_type='NULL' 识别
            return stmt.where(
                or_(
                    func.coalesce(func.json_type(KbDocument.building_scope), "NULL") == "NULL",
                    func.json_length(KbDocument.building_scope) == 0,
                    func.json_overlaps(
                        KbDocument.building_scope,
                        cast(literal(json.dumps(scope.building_ids)), JSON),
                    ),
                )
            )
        return stmt
    audience_token = {1: "student", 3: "teacher"}.get(scope.scope)
    if audience_token is None:
        return stmt.where(false())
    return stmt.where(
        KbDocument.audience.like(func.concat("%", audience_token, "%"))
    )


async def _get_category(db: AsyncSession, category_id: int) -> KbCategory:
    category = await db.scalar(
        select(KbCategory).where(
            KbCategory.id == category_id,
            KbCategory.is_deleted.is_(False),
        )
    )
    if category is None:
        raise HTTPException(404, "知识库分类不存在")
    return category


async def _get_document(
    db: AsyncSession,
    document_id: int,
    scope: ScopeContext,
) -> KbDocument:
    stmt = _kb_doc_scope_where(select(KbDocument), scope).where(
        KbDocument.id == document_id,
        KbDocument.is_deleted.is_(False),
    )
    document = await db.scalar(stmt)
    if document is None:
        existing = await db.scalar(
            select(KbDocument.id).where(
                KbDocument.id == document_id,
                KbDocument.is_deleted.is_(False),
            )
        )
        if existing is not None:
            raise HTTPException(403, "无权操作该知识库文档")
        raise HTTPException(404, "知识库文档不存在")
    return document


async def _get_chunk(
    db: AsyncSession,
    chunk_id: int,
    scope: ScopeContext,
) -> KbChunk:
    stmt = _kb_doc_scope_where(
        select(KbChunk).join(KbDocument, KbDocument.id == KbChunk.doc_id), scope
    ).where(
        KbChunk.id == chunk_id,
        KbChunk.is_deleted.is_(False),
        KbDocument.is_deleted.is_(False),
    )
    chunk = await db.scalar(stmt)
    if chunk is None:
        existing = await db.scalar(
            select(KbChunk.id).where(
                KbChunk.id == chunk_id,
                KbChunk.is_deleted.is_(False),
            )
        )
        if existing is not None:
            raise HTTPException(403, "无权操作该知识库切片")
        raise HTTPException(404, "知识库切片不存在")
    return chunk


async def create_category(db, req, scope):
    _ensure_manage_scope(scope)
    category = KbCategory(**req.model_dump())
    db.add(category)
    await db.commit()
    await db.refresh(category)
    return category


async def list_categories(db, name=None, code=None, page=1, page_size=20):
    stmt = select(KbCategory).where(KbCategory.is_deleted.is_(False))
    if name is not None:
        stmt = stmt.where(KbCategory.name.ilike(f"%{name}%"))
    if code is not None:
        stmt = stmt.where(KbCategory.code == code)
    stmt = stmt.order_by(KbCategory.sort, KbCategory.id.desc())
    stmt = stmt.limit(page_size).offset((page - 1) * page_size)
    return list((await db.scalars(stmt)).all())


async def get_category(db, category_id):
    return await _get_category(db, category_id)


async def update_category(db, category_id, req, scope):
    _ensure_manage_scope(scope)
    category = await _get_category(db, category_id)
    data = req.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is None and key in CATEGORY_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(category, key, value)
    await db.commit()
    await db.refresh(category)
    return category


async def delete_category(db, category_id, scope):
    _ensure_manage_scope(scope)
    category = await _get_category(db, category_id)
    category.is_deleted = True
    await db.commit()


async def create_document(db, req, scope, user):
    _ensure_manage_scope(scope)
    document = KbDocument(
        **req.model_dump(),
        uploader_id=user.id,
        create_by=user.id,
        update_by=user.id,
    )
    db.add(document)
    await db.commit()
    await db.refresh(document)
    return document


async def list_documents(
    db,
    scope,
    category_id=None,
    keyword=None,
    audience=None,
    index_status=None,
    page=1,
    page_size=20,
):
    stmt = _kb_doc_scope_where(select(KbDocument), scope).where(
        KbDocument.is_deleted.is_(False)
    )
    if category_id is not None:
        stmt = stmt.where(KbDocument.category_id == category_id)
    if keyword is not None:
        pattern = f"%{keyword}%"
        stmt = stmt.where(
            or_(KbDocument.title.ilike(pattern), KbDocument.content.ilike(pattern))
        )
    if audience is not None:
        stmt = stmt.where(
            KbDocument.audience.like(func.concat("%", audience, "%"))
        )
    if index_status is not None:
        stmt = stmt.where(KbDocument.index_status == index_status)
    stmt = stmt.order_by(KbDocument.id.desc())
    stmt = stmt.limit(page_size).offset((page - 1) * page_size)
    return list((await db.scalars(stmt)).all())


async def get_document(db, document_id, scope):
    return await _get_document(db, document_id, scope)


async def update_document(db, document_id, req, scope, user):
    _ensure_manage_scope(scope)
    document = await _get_document(db, document_id, scope)
    data = req.model_dump(exclude_unset=True)
    for key, value in data.items():
        if value is None and key in DOCUMENT_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(document, key, value)
    document.update_by = user.id
    await db.commit()
    await db.refresh(document)
    return document


async def delete_document(db, document_id, scope):
    _ensure_manage_scope(scope)
    document = await _get_document(db, document_id, scope)
    document.is_deleted = True
    await db.commit()


async def create_chunk(db, document_id, req, scope):
    _ensure_manage_scope(scope)
    await _get_document(db, document_id, scope)
    chunk = KbChunk(doc_id=document_id, **req.model_dump())
    db.add(chunk)
    await db.commit()
    await db.refresh(chunk)
    return chunk


async def list_chunks(db, document_id, scope, page=1, page_size=20):
    await _get_document(db, document_id, scope)
    stmt = (
        select(KbChunk)
        .where(
            KbChunk.doc_id == document_id,
            KbChunk.is_deleted.is_(False),
        )
        .order_by(KbChunk.chunk_index, KbChunk.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    return list((await db.scalars(stmt)).all())


async def get_chunk(db, chunk_id, scope):
    return await _get_chunk(db, chunk_id, scope)


async def update_chunk(db, chunk_id, req, scope):
    _ensure_manage_scope(scope)
    chunk = await _get_chunk(db, chunk_id, scope)
    data = req.model_dump(exclude_unset=True)
    if data.get("doc_id") is not None:
        await _get_document(db, data["doc_id"], scope)
    for key, value in data.items():
        if value is None and key in CHUNK_NOT_NULL:
            raise HTTPException(400, f"字段 {key} 不能为空")
        setattr(chunk, key, value)
    await db.commit()
    await db.refresh(chunk)
    return chunk


async def delete_chunk(db, chunk_id, scope):
    _ensure_manage_scope(scope)
    chunk = await _get_chunk(db, chunk_id, scope)
    chunk.is_deleted = True
    await db.commit()


def _is_heading(line: str) -> bool:
    text = line.strip()
    if not text:
        return False
    if _HEADING_RE.match(text):
        return True
    has_ascii_letter = any(char.isascii() and char.isalpha() for char in text)
    return len(text) <= 80 and has_ascii_letter and text == text.upper()


def split_document_content(content: str, audience: str) -> list[dict]:
    paragraphs = [paragraph for paragraph in content.split("\n\n") if paragraph.strip()]
    chunks: list[dict] = []
    section_title = None

    def append_chunk(text: str) -> None:
        if len(chunks) >= MAX_CHUNKS:
            return
        cleaned = text.strip()
        if not cleaned:
            return
        chunks.append(
            {
                "chunk_index": len(chunks),
                "content": cleaned,
                "token_count": max(1, len(cleaned) // 2),
                "char_count": len(cleaned),
                "vector_id": None,
                "section_title": section_title,
                "audience": audience,
                "status": 1,
            }
        )

    for paragraph in paragraphs:
        if len(chunks) >= MAX_CHUNKS:
            break
        cleaned = paragraph.strip()
        first_line = next((line.strip() for line in cleaned.splitlines() if line.strip()), "")
        if _is_heading(first_line):
            section_title = first_line[:255]
        if len(cleaned) <= MAX_CHUNK_LENGTH:
            append_chunk(cleaned)
            continue
        for line in cleaned.splitlines():
            if len(chunks) >= MAX_CHUNKS:
                break
            line = line.strip()
            if not line:
                continue
            if _is_heading(line):
                section_title = line[:255]
            if len(line) <= MAX_CHUNK_LENGTH:
                append_chunk(line)
                continue
            start = 0
            while start < len(line) and len(chunks) < MAX_CHUNKS:
                append_chunk(line[start : start + CHUNK_WINDOW])
                start += CHUNK_WINDOW - CHUNK_OVERLAP
    return chunks


async def reindex_document(db, document_id, scope, user):
    _ensure_manage_scope(scope)
    document = await _get_document(db, document_id, scope)
    if not document.content or not document.content.strip():
        raise HTTPException(400, "文档无正文内容，无法索引")

    chunk_data = split_document_content(document.content, document.audience)
    await db.execute(
        update(KbChunk)
        .where(KbChunk.doc_id == document.id, KbChunk.is_deleted.is_(False))
        .values(is_deleted=True)
    )
    new_chunks = [KbChunk(doc_id=document.id, **data) for data in chunk_data]
    db.add_all(new_chunks)
    document.index_status = 2
    document.chunk_count = len(new_chunks)
    document.last_index_time = datetime.now()
    document.index_error = None
    document.update_by = user.id
    await db.commit()
    await db.refresh(document)
    # Phase 10：重建索引前先清掉该文档在 Qdrant 的旧向量。
    # 不做这一步，切片数量变少后旧 point 会留在库里，检索仍会命中已删除内容。
    from app.ai.embedding import delete_doc_points, upsert_chunk

    try:
        await asyncio.to_thread(delete_doc_points, document.id)
    except Exception as e:  # 清不干净就别继续堆新的，直接标记失败
        document.index_status = 3
        document.index_error = f"清理旧向量失败：{str(e)[:400]}"
        await db.commit()
        await db.refresh(document)
        return document

    # 切片 embedding 入库 Qdrant，并回填 vector_id。
    # 嵌入与 Qdrant 都是同步客户端，放进线程池执行，避免切片多时阻塞事件循环。
    try:
        for ch in new_chunks:
            pid = await asyncio.to_thread(
                upsert_chunk,
                doc_id=document.id,
                chunk_index=ch.chunk_index,
                content=ch.content,
                audience=document.audience,
                building_scope=document.building_scope,
                section_title=ch.section_title,
                category_id=document.category_id,
            )
            ch.vector_id = pid
        document.index_status = 2
        document.index_error = None
    except Exception as e:  # 嵌入失败不回滚切片，仅标记索引异常
        document.index_status = 3
        document.index_error = str(e)[:500]
    await db.commit()
    await db.refresh(document)
    return document
