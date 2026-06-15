from __future__ import annotations

import os
import unittest
from unittest import mock

from scripts import openai_compat_proxy


class OpenAICompatProxyTest(unittest.TestCase):
    def test_target_url_supports_v1_and_plain_paths(self):
        self.assertEqual(
            openai_compat_proxy._target_url("https://example.test/api/v1", "/v1/models"),
            "https://example.test/api/v1/models",
        )
        self.assertEqual(
            openai_compat_proxy._target_url("https://example.test/api/v1", "/chat/completions"),
            "https://example.test/api/v1/chat/completions",
        )

    def test_main_requires_key_and_explicit_target(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(openai_compat_proxy.main(["--target", "https://example.test/v1"]), 2)

        with mock.patch.dict(os.environ, {"LLM_KEY": "secret"}, clear=True):
            self.assertEqual(openai_compat_proxy.main([]), 2)


if __name__ == "__main__":
    unittest.main()
