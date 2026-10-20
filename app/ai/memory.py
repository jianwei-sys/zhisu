"""对话记忆：LangGraph checkpointer 按 session_id 持久化对话状态。

最小闭环用内存版 MemorySaver 打通；生产可换 RedisSaver（langgraph-checkpoint-redis）
复用现有 Redis 做持久化 —— 替换点就在 get_checkpointer()。
"""
from langgraph.checkpoint.memory import MemorySaver

_checkpointer = MemorySaver()


def get_checkpointer():
    """返回 LangGraph checkpointer（当前为内存版）。"""
    return _checkpointer
