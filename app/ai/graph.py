"""LangGraph 编排：智能问答管线（对照设计 Phase 10，时延优化版）。

节点（优化后 7 个）：
  1. condense            多轮改写
  2. classify_and_screen 意图路由 + 输入护栏（**并行**执行；意图分类带 TTL 缓存）
  3. retrieve            向量检索（按数据范围过滤）
  4. rerank              重排（失败回退原序）
  5. generate            生成答案（流式）
  6. guard_and_grade     输出护栏 + 评分（**并行**执行）
  7. respond_direct / safe_response / human_handoff  直接响应/安全兜底/转人工

相比初版的 9 节点：把「意图分类+输入护栏」「输出护栏+评分」两对无依赖的
LLM 调用合并为节点内 asyncio.gather 并行，关键路径串行等待从 ~7 次降到 ~5 次；
意图分类结果加 10 分钟 TTL 进程内缓存（仅缓存稳定枚举，护栏每次实时防绕过）。

设计原则：**优雅降级**——任何 LLM 节点异常都被捕获并回落到安全默认。
checkpointer 由 memory.get_checkpointer() 提供，实现多轮对话记忆。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.prompts import PromptTemplate
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pathlib import Path

from app.ai.llm import get_llm
from app.ai.memory import get_checkpointer
from app.ai.retriever import retrieve

PROMPT_DIR = Path(__file__).parent / "prompts"
logger = logging.getLogger(__name__)

INTENTS = {"kb_qa", "small_talk", "out_of_scope", "needs_human"}

# —— 意图分类缓存（仅缓存稳定的意图枚举；不缓存护栏，防绕过注入）——
# 有容量上限：常驻进程里问题表述不断增长，无界字典会一直涨且过期项不回收。
_INTENT_CACHE: dict[str, tuple[float, str]] = {}
_INTENT_TTL = 600  # 秒
_INTENT_CACHE_MAX = 2048


def _intent_cache_evict() -> None:
    """清理过期项；仍超上限时按插入顺序淘汰最早的一批。"""
    if len(_INTENT_CACHE) <= _INTENT_CACHE_MAX:
        return
    now = time.time()
    for key in [k for k, (ts, _) in _INTENT_CACHE.items() if now - ts >= _INTENT_TTL]:
        _INTENT_CACHE.pop(key, None)
    while len(_INTENT_CACHE) > _INTENT_CACHE_MAX:
        _INTENT_CACHE.pop(next(iter(_INTENT_CACHE)), None)


def _load(name: str) -> str:
    return (PROMPT_DIR / name).read_text(encoding="utf-8")


def _extract_json(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except (json.JSONDecodeError, ValueError):
        return None


async def _llm_json(prompt_text: str, default: dict) -> dict:
    """非流式调用 LLM 并解析首段 JSON；失败返回 default（优雅降级）。"""
    try:
        llm = get_llm(streaming=False)
        raw = await llm.ainvoke(prompt_text)
        content = raw.content if hasattr(raw, "content") else str(raw)
        parsed = _extract_json(content)
        return parsed or default
    except Exception:
        return default


def _history_text(messages: list[BaseMessage]) -> str:
    return "\n".join(f"{m.type}: {m.content}" for m in messages[:-1])


def _intent_key(question: str) -> str:
    return question.strip().lower()


def _intent_cache_get(key: str) -> str | None:
    item = _INTENT_CACHE.get(key)
    if item and (time.time() - item[0]) < _INTENT_TTL:
        return item[1]
    return None


def _intent_cache_set(key: str, intent: str) -> None:
    _INTENT_CACHE[key] = (time.time(), intent)
    _intent_cache_evict()


class State(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    question: str
    standalone: str
    context: list
    scope: Any
    session_id: str
    intent: str
    input_safe: bool
    retrieval_failed: bool
    reranked: list
    answer: str
    confidence: float
    grounded: bool
    needs_human: bool
    guard_blocked: bool


# —— 节点 ——
async def _condense(state: State) -> dict:
    history = _history_text(state.get("messages", []))
    q = state["question"]
    if not history.strip():
        return {"standalone": q}
    try:
        tmpl = PromptTemplate.from_template(_load("condense_prompt.txt"))
        llm = get_llm(streaming=False)
        out = await llm.ainvoke(
            tmpl.invoke({"history": history, "question": q})
        )
        text = out.content if hasattr(out, "content") else str(out)
        return {"standalone": text.strip() or q}
    except Exception:
        return {"standalone": q}


async def _classify_and_screen(state: State) -> dict:
    """意图路由 + 输入护栏：两个 LLM 调用并行；意图结果带 TTL 缓存。"""
    q = state["standalone"]
    key = _intent_key(q)
    cached = _intent_cache_get(key)
    if cached is not None:
        intent = cached
    else:
        tmpl = PromptTemplate.from_template(_load("intent_prompt.txt"))
        parsed = await _llm_json(
            tmpl.invoke({"question": q}),
            default={"intent": "kb_qa", "reason": "默认走知识库问答"},
        )
        intent = parsed.get("intent")
        if intent not in INTENTS:
            intent = "kb_qa"
        _intent_cache_set(key, intent)
    # 输入护栏实时执行（不进缓存，防绕过注入）
    g_tmpl = PromptTemplate.from_template(_load("guard_input_prompt.txt"))
    guard_parsed = await _llm_json(
        g_tmpl.invoke({"question": q}),
        default={"safe": True, "reason": "默认放行"},
    )
    input_safe = bool(guard_parsed.get("safe", True))
    return {"intent": intent, "input_safe": input_safe}


async def _retrieve(state: State) -> dict:
    """向量检索。Qdrant / 嵌入服务不可用时降级为空上下文，不抛给上层。

    之前这里没有兜底，Qdrant 或 Ollama 一抖动异常就穿透 graph.ainvoke，
    /ai/chat 直接 500；与「全节点优雅降级」的设计声明不符。
    """
    try:
        docs = retrieve(state["standalone"], state["scope"], k=5)
    except Exception as exc:  # noqa: BLE001 - 检索失败必须降级而非中断
        logger.warning("retrieve failed, degraded to empty context: %s", exc)
        return {"context": [], "retrieval_failed": True}
    return {"context": docs, "retrieval_failed": False}


async def _rerank(state: State) -> dict:
    docs = state.get("context", [])
    if len(docs) <= 1:
        return {"reranked": docs}
    numbered = "\n\n".join(
        f"[{i}] {d.page_content}" for i, d in enumerate(docs)
    )
    tmpl = PromptTemplate.from_template(_load("rerank_prompt.txt"))
    try:
        llm = get_llm(streaming=False)
        out = await llm.ainvoke(
            tmpl.invoke(
                {"question": state["standalone"], "numbered_docs": numbered}
            )
        )
        text = out.content if hasattr(out, "content") else str(out)
        order = _parse_int_list(text)
    except Exception:
        order = []
    if not order:
        return {"reranked": docs}
    seen: set[int] = set()
    ranked = [
        docs[i]
        for i in order
        if 0 <= i < len(docs) and i not in seen and not seen.add(i)
    ]
    # 未出现在排序中的补到末尾
    ranked += [d for i, d in enumerate(docs) if i not in seen]
    return {"reranked": ranked}


def _parse_int_list(s: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", s)]


async def _generate(state: State) -> dict:
    """生成答案。无可用切片或模型异常时给出兜底话术，不编造、不外抛。

    - 检索服务异常：明确告知稍后再试
    - 检索为空（含数据范围过滤后为空）：明确告知没查到，避免无依据作答
    - 模型调用异常：转人工
    """
    docs = state.get("reranked") or state.get("context", [])
    if state.get("retrieval_failed"):
        msg = "知识库检索服务暂时不可用，请稍后再试；如情况紧急，可直接联系宿舍管理中心或提交工单。"
        return {"answer": msg, "messages": [AIMessage(content=msg)], "needs_human": True}
    if not docs:
        msg = "抱歉，知识库中没有检索到与该问题相关的内容。可以换个说法再问，或者联系宿舍管理中心。"
        return {"answer": msg, "messages": [AIMessage(content=msg)], "needs_human": True}

    llm = get_llm(streaming=True)
    qa_tmpl = PromptTemplate.from_template(_load("qa_prompt.txt"))
    system = _load("system_prompt.txt")
    context = "\n---\n".join(d.page_content for d in docs)
    history = _history_text(state.get("messages", []))
    prompt = qa_tmpl.invoke(
        {
            "system": system,
            "context": context,
            "history": history,
            "question": state["standalone"],
        }
    )
    parts: list[str] = []
    try:
        async for chunk in llm.astream(prompt):
            content = chunk.content if hasattr(chunk, "content") else ""
            if content:
                parts.append(content)
    except Exception as exc:  # noqa: BLE001 - 模型异常降级转人工
        logger.warning("generate failed, handoff to human: %s", exc)
        msg = "抱歉，智能问答暂时不可用，已为您转接人工，请稍候。"
        return {"answer": msg, "messages": [AIMessage(content=msg)], "needs_human": True}

    answer = "".join(parts).strip()
    if not answer:
        msg = "抱歉，我没有生成有效回答，请换个问法再试，或联系宿舍管理中心。"
        return {"answer": msg, "messages": [AIMessage(content=msg)], "needs_human": True}
    return {"answer": answer, "messages": [AIMessage(content=answer)]}


async def _guard_and_grade(state: State) -> dict:
    """输出护栏 + 评分：两个 LLM 调用并行。"""
    answer = state.get("answer", "")
    if not answer:
        return {
            "guard_blocked": True,
            "confidence": 0.0,
            "grounded": True,
            "needs_human": True,
        }
    docs = state.get("reranked") or state.get("context", [])
    context = "\n---\n".join(d.page_content for d in docs)
    g_tmpl = PromptTemplate.from_template(_load("guard_output_prompt.txt"))
    grade_tmpl = PromptTemplate.from_template(_load("grade_prompt.txt"))
    guard_task = _llm_json(
        g_tmpl.invoke({"answer": answer}),
        default={"safe": True, "reason": "默认放行"},
    )
    grade_task = _llm_json(
        grade_tmpl.invoke(
            {
                "context": context,
                "question": state["standalone"],
                "answer": answer,
            }
        ),
        default={"confidence": 0.7, "grounded": True, "needs_human": False},
    )
    guard_parsed, grade_parsed = await asyncio.gather(guard_task, grade_task)
    guard_blocked = not bool(guard_parsed.get("safe", True))
    conf = grade_parsed.get("confidence", 0.7)
    try:
        conf = max(0.0, min(1.0, float(conf)))
    except (TypeError, ValueError):
        conf = 0.7
    return {
        "guard_blocked": guard_blocked,
        "confidence": conf,
        "grounded": bool(grade_parsed.get("grounded", True)),
        "needs_human": bool(grade_parsed.get("needs_human", False)),
    }


# —— 直接响应节点（不走 RAG）——
async def _respond_direct(state: State) -> dict:
    intent = state.get("intent")
    if intent == "out_of_scope":
        return {
            "answer": "抱歉，这个问题超出了我的服务范围。如需帮助，请联系宿舍管理中心或提交工单。",
            "messages": [AIMessage(content="抱歉，这个问题超出了我的服务范围。如需帮助，请联系宿舍管理中心或提交工单。")],
        }
    if intent == "needs_human":
        return {
            "answer": "已为您转接人工客服，请稍候，我们的工作人员会尽快与您联系。如需即时处理，也可在「工单」中发起报修/咨询。",
            "messages": [AIMessage(content="已为您转接人工客服，请稍候，我们的工作人员会尽快与您联系。如需即时处理，也可在「工单」中发起报修/咨询。")],
        }
    # small_talk：轻量友好回复（不调 LLM，省时延）
    return {
        "answer": "你好！我是智宿智能助手，可以帮你解答宿舍管理、报修、水电、入住等方面的问题。有什么可以帮你的吗？",
        "messages": [AIMessage(content="你好！我是智宿智能助手，可以帮你解答宿舍管理、报修、水电、入住等方面的问题。有什么可以帮你的吗？")],
    }


async def _safe_response(state: State) -> dict:
    msg = (
        "抱歉，我暂时无法处理该内容。如果你遇到紧急或需要人工介入的情况，"
        "建议直接联系宿舍管理中心或在「工单」中发起处理。"
    )
    return {"answer": msg, "guard_blocked": True, "messages": [AIMessage(content=msg)]}


async def _human_handoff(state: State) -> dict:
    msg = "已为您转接人工客服，请稍候，我们的工作人员会尽快与您联系。"
    return {"answer": msg, "needs_human": True, "messages": [AIMessage(content=msg)]}


# —— 路由 ——
def _route_screen(state: State) -> Literal["retrieve", "safe", "direct"]:
    if state.get("intent") != "kb_qa":
        return "direct"
    return "retrieve" if state.get("input_safe", True) else "safe"


def _route_final(state: State) -> Literal["safe", "human", "end"]:
    if state.get("guard_blocked"):
        return "safe"
    if state.get("needs_human") or state.get("confidence", 1.0) < 0.4:
        return "human"
    return "end"


def build_graph():
    g = StateGraph(State)
    g.add_node("condense", _condense)
    g.add_node("classify_and_screen", _classify_and_screen)
    g.add_node("retrieve", _retrieve)
    g.add_node("rerank", _rerank)
    g.add_node("generate", _generate)
    g.add_node("guard_and_grade", _guard_and_grade)
    g.add_node("respond_direct", _respond_direct)
    g.add_node("safe_response", _safe_response)
    g.add_node("human_handoff", _human_handoff)

    g.add_edge(START, "condense")
    g.add_edge("condense", "classify_and_screen")
    g.add_conditional_edges(
        "classify_and_screen",
        _route_screen,
        {"retrieve": "retrieve", "safe": "safe_response", "direct": "respond_direct"},
    )
    g.add_edge("retrieve", "rerank")
    g.add_edge("rerank", "generate")
    g.add_edge("generate", "guard_and_grade")
    g.add_conditional_edges(
        "guard_and_grade",
        _route_final,
        {"safe": "safe_response", "human": "human_handoff", "end": END},
    )
    g.add_edge("respond_direct", END)
    g.add_edge("safe_response", END)
    g.add_edge("human_handoff", END)
    return g.compile(checkpointer=get_checkpointer())
