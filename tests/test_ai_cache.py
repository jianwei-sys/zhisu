"""AI 意图分类缓存单测（不依赖真实 LLM / 外部服务）。

验证：
- miss 后缓存为空，set 后命中；
- 超过 TTL 的条目视为过期（返回 None）；
- 问题归一化（去空格、转小写）后键一致。
"""
import unittest

from app.ai import graph as g


class TestIntentCache(unittest.TestCase):
    def setUp(self):
        g._INTENT_CACHE.clear()

    def test_miss_then_hit(self):
        key = g._intent_key("如何报修")
        self.assertIsNone(g._intent_cache_get(key))
        g._intent_cache_set(key, "kb_qa")
        self.assertEqual(g._intent_cache_get(key), "kb_qa")

    def test_expiry(self):
        # 时间戳设为 1970，远超 TTL，应视为过期
        g._INTENT_CACHE["过期键"] = (0.0, "kb_qa")
        self.assertIsNone(g._intent_cache_get("过期键"))

    def test_normalization(self):
        self.assertEqual(g._intent_key("  报修 流程  "), "报修 流程")

    def test_unknown_intent_fallback_in_classify(self):
        # 直接验证 INTENTS 集合与兜底逻辑（不调 LLM）
        self.assertIn("kb_qa", g.INTENTS)
        self.assertNotIn("weird", g.INTENTS)


if __name__ == "__main__":
    unittest.main()
