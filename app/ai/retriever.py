"""Qdrant 向量检索，按 audience / building_scope 过滤（复用 Phase 9 数据范围语义）。"""
from __future__ import annotations

from qdrant_client import QdrantClient, models
from langchain_qdrant import QdrantVectorStore
from langchain_ollama import OllamaEmbeddings

from app.core.config import settings


def get_embeddings():
    return OllamaEmbeddings(model=settings.EMBED_MODEL, base_url=settings.OLLAMA_BASE_URL)


def get_client() -> QdrantClient:
    return QdrantClient(url=settings.QDRANT_URL, api_key=settings.QDRANT_API_KEY or None)


def get_vectorstore() -> QdrantVectorStore:
    # 切片正文存在 payload 的 "content" 字段，故 content_payload_key 指向它
    return QdrantVectorStore(
        client=get_client(),
        collection_name="zhisu_kb",
        embedding=get_embeddings(),
        content_payload_key="content",
        metadata_payload_key="metadata",
    )


def build_payload_filter(scope) -> models.Filter:
    """由 ScopeContext 推导 Qdrant Filter。

    - 角色：student/teacher 由 scope 推导；audience 含该角色或 "all" 的切片可见
    - scope>=4（宿管）且 building_ids 非空：叠加 building_scope 命中 或 空（全校通用）
      二者其一即可见，用 should 表达 OR 语义
    """
    role = "student" if scope.scope in (1, 3) else "teacher"
    must = [
        models.FieldCondition(
            key="audience",
            match=models.MatchAny(any=[role, "all"]),
        )
    ]
    flt = models.Filter(must=must)
    if scope.scope >= 4 and scope.building_ids:
        # 楼栋命中 或 空 building_scope（全校通用）二者其一即可见
        flt.should = [
            models.FieldCondition(
                key="building_scope",
                match=models.MatchAny(any=list(scope.building_ids)),
            ),
            models.IsEmpty(key="building_scope"),
        ]
    return flt


def retrieve(query: str, scope, k: int = 4):
    vs = get_vectorstore()
    flt = build_payload_filter(scope)
    return vs.similarity_search(query, k=k, filter=flt)
