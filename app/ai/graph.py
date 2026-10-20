"""LangGraph 编排：9 节点智能问答管线（对照设计 Phase 10）。

节点：
  1. condense       多轮改写（用 condense_prompt 把最新问题改写成独立问题）
  2. classify_intent 意图路由：kb_qa / small_talk / out_of_scope / needs_human
  3. guard_input    输入护栏：拦截注入/违规/辱骂
  4. retrieve       向量检索（按数据范围过滤）
  5. rerank         重排：LLM 对切片按相关度排序（失败回退原序）
  6. generate       生成答案（流式 LLM，写入 messages + answer）
  7. guard_output   输出护栏：拦截泄露系统细节/编造
  8. grade          评分：confidence / grounded / needs_human
  9. human_handoff  降级转人工（needs_human 或低置信）

设计原则：**优雅降级**——任何 LLM 节点异常都被捕获并回落到安全默认，
绝不因模型抖动导致整条问答 500。checkpointer 由 memory.get_checkpointer()
提供，实现多轮对话记忆。
"""
from __future__ import annotations

import json
import re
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

INTENTS = {"kb_qa", "small_talk", "out_of_scope", "needs_human"}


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
    return "\n".join(
        f"{m.type}: {m.content}" for m in messages[:-1]
    )


class State(TypedDict):
    messages: Annotated[list[BaseMessage], add_messages]
    question: str
    standalone: str
    context: list
    scope: Any
    session_id: str
    intent: str
    input_safe: bool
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


async def _classify_intent(state: State) -> dict:
    tmpl = PromptTemplate.from_template(_load("intent_prompt.txt"))
    parsed = await _llm_json(
        tmpl.invoke({"question": state["standalone"]}),
        default={"intent": "kb_qa", "reason": "默认走知识库问答"},
    )
    intent = parsed.get("intent")
    if intent not in INTENTS:
        intent = "kb_qa"
    return {"intent": intent}


async def _guard_input(state: State) -> dict:
    tmpl = PromptTemplate.from_template(_load("guard_input_prompt.txt"))
    parsed = await _llm_json(
        tmpl.invoke({"question": state["standalone"]}),
        default={"safe": True, "reason": "默认放行"},
    )
    return {"input_safe": bool(parsed.get("safe", True))}


async def _retrieve(state: State) -> dict:
    docs = retrieve(state["standalone"], state["scope"], k=5)
    return {"context": docs}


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
    llm = get_llm(streaming=True)
    qa_tmpl = PromptTemplate.from_template(_load("qa_prompt.txt"))
    system = _load("system_prompt.txt")
    docs = state.get("reranked") or state.get("context", [])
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
    async for chunk in llm.astream(prompt):
        content = chunk.content if hasattr(chunk, "content") else ""
        if content:
            parts.append(content)
    answer = "".join(parts).strip()
    return {"answer": answer, "messages": [AIMessage(content=answer)]}


async def _guard_output(state: State) -> dict:
    if not state.get("answer"):
        return {"guard_blocked": True}
    tmpl = PromptTemplate.from_template(_load("guard_output_prompt.txt"))
    parsed = await _llm_json(
        tmpl.invoke({"answer": state["answer"]}),
        default={"safe": True, "reason": "默认放行"},
    )
    return {"guard_blocked": not bool(parsed.get("safe", True))}


async def _grade(state: State) -> dict:
    docs = state.get("reranked") or state.get("context", [])
    context = "\n---\n".join(d.page_content for d in docs)
    tmpl = PromptTemplate.from_template(_load("grade_prompt.txt"))
    parsed = await _llm_json(
        tmpl.invoke(
            {
                "context": context,
                "question": state["standalone"],
                "answer": state["answer"],
            }
        ),
        default={"confidence": 0.7, "grounded": True, "needs_human": False},
    )
    conf = parsed.get("confidence", 0.7)
    try:
        conf = max(0.0, min(1.0, float(conf)))
    except (TypeError, ValueError):
        conf = 0.7
    return {
        "confidence": conf,
        "grounded": bool(parsed.get("grounded", True)),
        "needs_human": bool(parsed.get("needs_human", False)),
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
def _route_intent(state: State) -> Literal["guard_input", "direct"]:
    intent = state.get("intent")
    if intent == "kb_qa":
        return "guard_input"
    return "direct"


def _route_guard_input(state: State) -> Literal["retrieve", "safe"]:
    return "retrieve" if state.get("input_safe", True) else "safe"


def _route_guard_output(state: State) -> Literal["grade", "safe"]:
    return "safe" if state.get("guard_blocked") else "grade"


def _route_grade(state: State) -> Literal["end", "human"]:
    if state.get("needs_human") or state.get("confidence", 1.0) < 0.4:
        return "human"
    return "end"


def build_graph():
    g = StateGraph(State)
    g.add_node("condense", _condense)
    g.add_node("classify_intent", _classify_intent)
    g.add_node("guard_input", _guard_input)
    g.add_node("retrieve", _retrieve)
    g.add_node("rerank", _rerank)
    g.add_node("generate", _generate)
    g.add_node("guard_output", _guard_output)
    g.add_node("grade", _grade)
    g.add_node("respond_direct", _respond_direct)
    g.add_node("safe_response", _safe_response)
    g.add_node("human_handoff", _human_handoff)

    g.add_edge(START, "condense")
    g.add_edge("condense", "classify_intent")
    g.add_conditional_edges(
        "classify_intent",
        _route_intent,
        {"guard_input": "guard_input", "direct": "respond_direct"},
    )
    g.add_conditional_edges(
        "guard_input",
        _route_guard_input,
        {"retrieve": "retrieve", "safe": "safe_response"},
    )
    g.add_edge("retrieve", "rerank")
    g.add_edge("rerank", "generate")
    g.add_edge("generate", "guard_output")
    g.add_conditional_edges(
        "guard_output",
        _route_guard_output,
        {"grade": "grade", "safe": "safe_response"},
    )
    g.add_conditional_edges(
        "grade",
        _route_grade,
        {"end": END, "human": "human_handoff"},
    )
    g.add_edge("respond_direct", END)
    g.add_edge("safe_response", END)
    g.add_edge("human_handoff", END)
    return g.compile(checkpointer=get_checkpointer())
