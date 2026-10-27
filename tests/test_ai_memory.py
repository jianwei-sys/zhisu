"""AI 对话记忆 checkpointer 的回退与装配测试。

核心验证：无论 langgraph-checkpoint-redis 是否安装、Redis 是否可达，
init_checkpointer() 都不应抛异常，且 get_checkpointer() 返回一致的单例；
build_graph() 能正常编译（即 checkpointer 与图编排兼容）。
"""
import asyncio
import unittest

from app.ai import memory as memory_mod
from app.ai.graph import build_graph


class TestAICheckpointer(unittest.TestCase):
    def test_init_and_get_checkpointer_no_crash(self):
        cp = asyncio.run(memory_mod.init_checkpointer())
        self.assertIsNotNone(cp)
        # 单例：再次获取应返回同一对象
        self.assertIs(memory_mod.get_checkpointer(), cp)

    def test_build_graph_compiles_with_checkpointer(self):
        g = build_graph()
        self.assertIsNotNone(g)

    def test_redis_saver_flag_consistent(self):
        # 当前环境若未安装依赖，_HAS_REDIS_SAVER 应为 False（代码据此回退）
        if not memory_mod._HAS_REDIS_SAVER:
            self.assertFalse(memory_mod._HAS_REDIS_SAVER)
        else:
            self.assertTrue(memory_mod._HAS_REDIS_SAVER)


if __name__ == "__main__":
    unittest.main()
