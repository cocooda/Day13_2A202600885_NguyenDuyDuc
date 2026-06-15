from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.analyze_observathon_logs import analyze


class AnalyzeObservathonLogsTest(unittest.TestCase):
    def test_summarizes_run_output_when_trace_is_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root / "traces.jsonl"
            trace.write_text("", encoding="utf-8")
            run_output = root / "run_output.json"
            run_output.write_text(
                json.dumps(
                    {
                        "results": [
                            {"status": "wrapper_error", "answer": None},
                            {"status": "ok", "answer": "Tong cong: 100 VND"},
                            {"status": "no_action", "answer": ""},
                        ],
                        "sealed": {
                            "data": "W3siZXJyb3IiOiAiTm8gbW9kdWxlIG5hbWVkICdnb29nbGUnIn1d"
                        },
                    }
                ),
                encoding="utf-8",
            )

            summary = analyze([str(trace), str(run_output)])

        self.assertEqual(summary["rows"], 3)
        self.assertEqual(summary["status_counts"], {"wrapper_error": 1, "ok": 1, "no_action": 1})
        self.assertEqual(summary["wrapper_error_count"], 1)
        self.assertEqual(summary["ok_count"], 1)
        self.assertEqual(summary["no_action_count"], 1)
        self.assertIn("No module named 'google'", summary["representative_errors"])

    def test_falls_back_to_run_output_when_only_trace_path_has_no_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            trace = root / "traces.jsonl"
            trace.write_text("", encoding="utf-8")
            run_output = root / "run_output.json"
            run_output.write_text(
                json.dumps({"results": [{"status": "wrapper_error", "answer": None}]}),
                encoding="utf-8",
            )
            old_cwd = Path.cwd()
            try:
                import os

                os.chdir(root)
                summary = analyze([str(trace)])
            finally:
                os.chdir(old_cwd)

        self.assertEqual(summary["rows"], 1)
        self.assertEqual(summary["wrapper_error_count"], 1)


if __name__ == "__main__":
    unittest.main()
