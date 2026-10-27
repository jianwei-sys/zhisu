"""嵌入与向量入库：把 kb_chunk 文本转向量写入 Qdrant，并回填 vector_id。

- embedding 走本地 Ollama（nomic-embed-text，768 维），不调云端、省 key
- collection 名固定 zhisu_kb；point id = uuid5("zhisu_kb:{doc_id}:{chunk_index}")（Qdrant 要求 UUID/无符号整数，不能用 "1:0" 这类字符串），即 kb_chunk.vector_id 回填值
- payload 含 audience(列表) / building_scope(列表) 等，供检索时按数据范围过滤
"""
from __future__ import annotations

import uuid

from langchain_ollama import OllamaEmbeddings
from qdrant_client import QdrantClient, models

from app.core.config import settings

COLLECTION = "zhisu_kb"
VECTOR_SIZE = 768  # nomic-embed-text 输出维度


def _client() -> QdrantClient:
    return QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)


def _embedder() -> OllamaEmbeddings:
    return OllamaEmbeddings(model=settings.EMBED_MODEL, base_url=settings.OLLAMA_BASE_URL)


def ensure_collection() -> None:
    c = _client()
    if not c.collection_exists(COLLECTION):
        c.create_collection(
            COLLECTION,
            vectors_config=models.VectorParams(
                size=VECTOR_SIZE, distance=models.Distance.COSINE
            ),
        )


def _point_id(doc_id: int, chunk_index: int) -> str:
    """Qdrant point id：确定性 UUID（同一 doc/chunk 重索引会覆盖同一点）。"""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"zhisu_kb:{doc_id}:{chunk_index}"))


def upsert_chunk(
    doc_id: int,
    chunk_index: int,
    content: str,
    audience: str,
    building_scope: list | None,
    section_title: str | None,
    category_id: int,
) -> str:
    """嵌入单个切片并 upsert 到 Qdrant，返回 point id（= kb_chunk.vector_id）。"""
    ensure_collection()
    vec = _embedder().embed_query(content)
    pid = _point_id(doc_id, chunk_index)
    payload = {
        # 顶层字段：audience / building_scope 是 Qdrant 过滤键，必须留在顶层
        "doc_id": doc_id,
        "chunk_index": chunk_index,
        "audience": [a.strip() for a in audience.split(",") if a.strip()],
        "building_scope": building_scope or [],
        "section_title": section_title,
        "category_id": category_id,
        "content": content,
        # 嵌套字段：QdrantVectorStore 只把 payload["metadata"] 还原成 Document.metadata，
        # 不平铺进来检索结果里就拿不到 chunk_id（会返回字符串 "None"）
        "metadata": {
            "chunk_id": f"{doc_id}:{chunk_index}",
            "doc_id": doc_id,
            "chunk_index": chunk_index,
            "section_title": section_title,
            "category_id": category_id,
        },
    }
    _client().upsert(
        COLLECTION,
        points=[models.PointStruct(id=pid, vector=vec, payload=payload)],
    )
    return pid


def delete_chunk_point(doc_id: int, chunk_index: int) -> None:
    _client().delete(
        COLLECTION,
        points_selector=models.PointIdsList(points=[_point_id(doc_id, chunk_index)]),
    )


def delete_doc_points(doc_id: int) -> None:
    """删除某文档的全部切片点（重建索引前清理旧向量用）。

    按 payload 里的 doc_id 过滤，无需事先知道切片数量；集合不存在时先建空集合，
    避免重建索引第一步就因 collection not found 失败。
    """
    ensure_collection()
    _client().delete(
        COLLECTION,
        points_selector=models.FilterSelector(
            filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="doc_id",
                        match=models.MatchValue(value=doc_id),
                    )
                ]
            )
        ),
    )
