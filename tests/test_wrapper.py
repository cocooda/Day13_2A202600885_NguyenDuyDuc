from __future__ import annotations

import unittest

from solution.wrapper import mitigate


class WrapperMitigationTest(unittest.TestCase):
    def test_retries_once_after_call_next_exception_without_mutating_config(self):
        calls = []
        config = {
            "provider": "local",
            "model": "deepseek-v4-flash",
            "retry": {"enabled": True, "max_attempts": 2},
            "cache": {"enabled": False},
            "normalize_unicode": True,
        }

        def call_next(question, conf):
            calls.append((question, dict(conf)))
            if len(calls) == 1:
                raise RuntimeError("temporary provider failure")
            return {"answer": "Tong cong: 100 VND", "status": "ok", "steps": 1, "trace": [], "meta": {}}

        result = mitigate(call_next, "Mua 1 iPad giao Ha Noi", config, {"cache": {}, "cache_lock": None})

        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(calls), 2)
        self.assertNotIn("system_prompt", config)
        self.assertEqual(result["meta"]["wrapper_retry_count"], 1)


if __name__ == "__main__":
    unittest.main()
