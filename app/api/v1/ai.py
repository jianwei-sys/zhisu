"""AI 问答库 API（前缀 /api/v1/ai）。

权限：问答/历史/会话 = kb:read；触发 embedding/reindex = kb:manage；/health 公开。
依赖 app.ai.graph（LangGraph 编排）/ app.ai.embedding（Qdrant 入库）。
"""
from __future__ import annotations

import json
import uuid

from app.core.envelope import EnvelopeRoute
from app.core.exceptions import BizException, ErrCode
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import require_permissions
from app.services.rbac import resolve_data_scope
from app.db.session import get_db
from app.models.knowledge import KbDocument
from app.models.system import SysUser
from app.ai.graph import build_graph
from app.services import knowledge as knowledge_svc

router = APIRouter(prefix="/ai", tags=["ai"], route_class=EnvelopeRoute)


class ChatReq(BaseModel):
    question: str
    session_id: str | None = None


class ChatResp(BaseModel):
    session_id: str
    answer: str
    chunk_ids: list[str]


def _initial_state(question: str, scope, session_id: str) -> dict:
    return {
        "question": question,
        "scope": scope,
        "session_id": session_id,
        "messages": [],
        "context": [],
        "standalone": "",
        "intent": "",
        "input_safe": True,
        "retrieval_failed": False,
        "reranked": [],
        "answer": "",
        "confidence": 1.0,
        "grounded": True,
        "needs_human": False,
        "guard_blocked": False,
    }


def _chunk_ids(context) -> list[str]:
    """从检索结果还原切片标识。

    新点：payload["metadata"]["chunk_id"]（形如 "12:3"）。
    旧点：未重新索引的历史点 metadata 里没有 chunk_id，回退到 langchain_qdrant
    自动注入的 _id（即 kb_chunk.vector_id 的 uuid5 值），避免返回字符串 "None"。
    """
    ids: list[str] = []
    for doc in context or []:
        md = getattr(doc, "metadata", None) or {}
        cid = md.get("chunk_id") or md.get("_id")
        if cid is not None:
            ids.append(str(cid))
    return ids


def _thread_config(user: SysUser, session_id: str) -> dict:
    """会话键按用户命名空间隔离，返回 checkpointer 用的 config。

    客户端传入的 session_id 只作为「当前用户空间内的子键」，拼成
    user:{uid}:{session_id} 后才交给 checkpointer。这样即便请求体里塞了别人的
    session_id，也只会落在自己的命名空间：既读不到他人对话，也写不进他人会话。
    """
    return {"configurable": {"thread_id": f"user:{user.id}:{session_id}"}}


@router.post("/chat")
async def chat(
    req: ChatReq,
    user: SysUser = Depends(require_permissions("kb:read")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    sess = req.session_id or str(uuid.uuid4())
    graph = build_graph()
    result = await graph.ainvoke(
        _initial_state(req.question, scope, sess),
        _thread_config(user, sess),
    )
    answer = result.get("answer") or result["messages"][-1].content
    context = result.get("reranked") or result.get("context", [])
    return ChatResp(session_id=sess, answer=answer, chunk_ids=_chunk_ids(context))


@router.post("/chat/stream")
async def chat_stream(
    req: ChatReq,
    user: SysUser = Depends(require_permissions("kb:read")),
    db: AsyncSession = Depends(get_db),
):
    """SSE 流式问答。事件类型：
    - delta：{type:"delta", content:"..."} 逐 token 推送
    - done ：{type:"done", session_id, answer, chunk_ids, intent, confidence, needs_human}
    - error：{type:"error", message:"..."}
    """
    scope = await resolve_data_scope(user, db)
    sess = req.session_id or str(uuid.uuid4())
    graph = build_graph()
    config = _thread_config(user, sess)

    async def event_gen():
        try:
            async for chunk, meta in graph.astream(
                _initial_state(req.question, scope, sess),
                config,
                stream_mode="messages",
            ):
                if meta.get("langgraph_node") == "generate":
                    content = chunk.content if hasattr(chunk, "content") else ""
                    if content:
                        yield (
                            "data: "
                            + json.dumps(
                                {"type": "delta", "content": content},
                                ensure_ascii=False,
                            )
                            + "\n\n"
                        )
            state = await graph.aget_state(config)
            vals = state.values if state else {}
            context = vals.get("reranked") or vals.get("context", [])
            yield (
                "data: "
                + json.dumps(
                    {
                        "type": "done",
                        "session_id": sess,
                        "answer": vals.get("answer", ""),
                        "chunk_ids": _chunk_ids(context),
                        "intent": vals.get("intent"),
                        "confidence": vals.get("confidence"),
                        "needs_human": vals.get("needs_human"),
                    },
                    ensure_ascii=False,
                )
                + "\n\n"
            )
        except Exception as exc:  # 优雅降级：编排异常转为 error 事件
            yield (
                "data: "
                + json.dumps(
                    {"type": "error", "message": str(exc)[:200]},
                    ensure_ascii=False,
                )
                + "\n\n"
            )

    return StreamingResponse(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/chat/sessions")
async def create_session(user: SysUser = Depends(require_permissions("kb:read"))):
    return {"session_id": str(uuid.uuid4())}


@router.get("/chat/sessions/{session_id}/history")
async def session_history(
    session_id: str,
    user: SysUser = Depends(require_permissions("kb:read")),
):
    """查询指定会话的历史。

    只读当前用户命名空间下的 thread（user:{uid}:{session_id}），
    因此传入他人 session_id 也不会命中对方会话，直接 404。
    """
    graph = build_graph()
    state = await graph.aget_state(_thread_config(user, session_id))
    messages = state.values.get("messages", []) if state else []
    if not messages:
        raise BizException(ErrCode.NOT_FOUND, "会话不存在", http_status=404)
    return {
        "session_id": session_id,
        "messages": [{"type": m.type, "content": m.content} for m in messages],
    }


@router.post("/kb/{doc_id}/embed")
async def embed_document(
    doc_id: int,
    user: SysUser = Depends(require_permissions("kb:manage")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    doc = await knowledge_svc.reindex_document(db, doc_id, scope, user)
    return {"id": doc.id, "index_status": doc.index_status, "chunk_count": doc.chunk_count}


@router.post("/kb/reindex-all")
async def reindex_all(
    user: SysUser = Depends(require_permissions("kb:manage")),
    db: AsyncSession = Depends(get_db),
):
    scope = await resolve_data_scope(user, db)
    stmt = select(KbDocument).where(KbDocument.is_deleted.is_(False))
    docs = (await db.scalars(stmt)).all()
    results = []
    for d in docs:
        try:
            doc = await knowledge_svc.reindex_document(db, d.id, scope, user)
            results.append({"id": d.id, "index_status": doc.index_status})
        except Exception as e:
            results.append({"id": d.id, "error": str(e)[:200]})
    return {"total": len(results), "results": results}


@router.get("/health")
async def health_ai():
    out = {"qdrant": "unknown", "ollama": "unknown"}
    try:
        from app.ai.embedding import _client

        _client().get_collections()
        out["qdrant"] = "ok"
    except Exception as e:
        out["qdrant"] = f"error: {str(e)[:120]}"
    try:
        import httpx

        from app.core.config import settings

        r = httpx.get(f"{settings.OLLAMA_BASE_URL}/api/tags", timeout=3)
        out["ollama"] = "ok" if r.status_code == 200 else f"http {r.status_code}"
    except Exception as e:
        out["ollama"] = f"error: {str(e)[:120]}"
    return out
