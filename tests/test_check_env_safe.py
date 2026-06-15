from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path

from scripts.check_env_safe import check_env_file, main


class CheckEnvSafeTest(unittest.TestCase):
    def test_reports_lengths_without_values_and_detects_common_mistakes(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text(
                "\n".join(
                    [
                        "LLM_KEY=secret-key",
                        "LLM_MODEL=demo-model",
                        "LLM_URL=https://remote.example/v1",
                        "OPENAI_API_KEY=different-key",
                        "LOCAL_BASE_URL=https://remote.example/v1",
                        "OBS_BACKEND=file",
                        "OBS_TRACE_FILE=traces/traces.jsonl",
                        "REDACT_PII=1",
                        "BAD_SPACE = value",
                        'QUOTED_KEY="abc"',
                    ]
                ),
                encoding="utf-8",
            )

            report = check_env_file(env_path)

        by_name = {item["name"]: item for item in report["vars"]}
        self.assertTrue(by_name["LLM_KEY"]["set"])
        self.assertEqual(by_name["LLM_KEY"]["trimmed_length"], len("secret-key"))
        self.assertNotIn("secret-key", str(report))
        self.assertIn("OPENAI_API_KEY does not match LLM_KEY", report["warnings"])
        self.assertIn("LOCAL_BASE_URL points to LLM_URL; proxy runs should override it to localhost.", report["warnings"])
        self.assertTrue(any("spaces around =" in warning for warning in report["warnings"]))
        self.assertTrue(any("quoted value" in warning for warning in report["warnings"]))

    def test_main_prints_json_without_secret_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env"
            env_path.write_text("LLM_KEY=secret\n", encoding="utf-8")
            output = io.StringIO()

            exit_code = main([str(env_path)], output=output)

        self.assertEqual(exit_code, 1)
        text = output.getvalue()
        self.assertIn('"name": "LLM_KEY"', text)
        self.assertIn('"trimmed_length": 6', text)
        self.assertNotIn("secret", text)


if __name__ == "__main__":
    unittest.main()
