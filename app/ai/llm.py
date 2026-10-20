"""LLM 抽象层：本地 Ollama 为主，云端 key 兜底，并支持流式。

设计要点：
- key 只从 .env 经 app.core.config 读取，绝不硬编码、绝不提交。
- 默认走 Ollama（本地模型，无需 key）；LLM_PROVIDER=cloud 且有 key 时才用云端兜底。
- streaming=True 时返回开启流式的模型实例，供 SSE 逐 token 推送。
"""
from __future__ import annotations

from app.core.config import settings


def get_llm(streaming: bool = False):
    """按 LLM_PROVIDER 返回 chat model 实例。

    streaming=True 时开启 token 级流式（ChatOllama / ChatOpenAI 均支持）。
    """
    if settings.LLM_PROVIDER == "cloud":
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "LLM_PROVIDER=cloud 但需要 langchain-openai（未安装）"
            ) from exc
        return ChatOpenAI(
            model=settings.LLM_MODEL or "gpt-4o-mini",
            api_key=settings.LLM_API_KEY,
            base_url=settings.LLM_BASE_URL or None,
            temperature=0.3,
            streaming=streaming,
        )
    from langchain_ollama import ChatOllama

    return ChatOllama(
        model=settings.OLLAMA_MODEL,
        base_url=settings.OLLAMA_BASE_URL,
        temperature=0.3,
        streaming=streaming,
    )
