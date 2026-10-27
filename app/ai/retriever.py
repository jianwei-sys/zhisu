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

    受众规则（audience）：
    - scope 1（本人，学生）：可见 audience 含 student 或 all 的切片
    - scope 2/3（本班 / 本院，教师视角）：可见 audience 含 teacher 或 all 的切片
    - scope >= 4（宿管 / 管理员）：**不做受众过滤**。原实现把所有非 1、3 的范围都
      当成 teacher，等于让管理员只能检索 teacher 内容，学生专属文档（如《学生宿舍
      安全须知》）直接被过滤掉，管理员问业务问题时检索不到正解。

    楼栋规则（building_scope）：scope>=4 且能解析出楼栋时，命中该楼栋或范围内为空的
    切片可见，用 should 表达 OR 语义；管理员（scope 5）building_ids 为空，不加此条件。
    """
    must: list[models.Condition] = []
    if scope.scope < 4:
        role = "student" if scope.scope == 1 else "teacher"
        must.append(
            models.FieldCondition(
                key="audience",
                match=models.MatchAny(any=[role, "all"]),
            )
        )
    flt = models.Filter(must=must or None)
    if scope.scope >= 4 and scope.building_ids:
        # 楼栋命中 或 空 building_scope（全校通用）二者其一即可见。
        # 注意：qdrant-client 里没有 models.IsEmpty，空值条件是 IsEmptyCondition
        # 包 PayloadField，写成 IsEmpty 会在宿管检索时直接抛 AttributeError。
        flt.should = [
            models.FieldCondition(
                key="building_scope",
                match=models.MatchAny(any=list(scope.building_ids)),
            ),
            models.IsEmptyCondition(is_empty=models.PayloadField(key="building_scope")),
        ]
    return flt


def retrieve(query: str, scope, k: int = 4):
    vs = get_vectorstore()
    flt = build_payload_filter(scope)
    return vs.similarity_search(query, k=k, filter=flt)
