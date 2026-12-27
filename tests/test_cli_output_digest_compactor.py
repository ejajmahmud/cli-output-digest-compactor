"""Unit tests for cli-output-digest-compactor."""
import io
import json
import unittest
from contextlib import redirect_stdout

from cli_output_digest_compactor import CompactorConfig, CompactorError, compact_tool_output
from cli_output_digest_compactor.cli import main as cli_main


class TestCliOutputDigestCompactor(unittest.TestCase):
    def test_folds_repetitive_logs_and_preserves_error_anchors(self) -> None:
        lines = [f"2026-12-27T01:00:{i:02d}Z INFO polling job {i}" for i in range(25)]
        lines.extend([
            "Traceback (most recent call last):",
            '  File "worker.py", line 19, in run',
            "RuntimeError: upstream timeout",
            "exit code 1",
        ])
        report = compact_tool_output("\n".join(lines), CompactorConfig(max_tokens=150))
        self.assertEqual(report.detected_mode, "text")
        self.assertGreaterEqual(report.folded_line_groups, 1)
        self.assertLessEqual(report.compacted_tokens, 150)
        self.assertIn("RuntimeError: upstream timeout", report.compacted_text)

    def test_compacts_large_json_preserving_error_keys(self) -> None:
        payload = {
            "status": "failed",
            "error": "quota exceeded",
            "records": [{"id": i, "blob": "x" * 200} for i in range(30)],
        }
        report = compact_tool_output(json.dumps(payload), CompactorConfig(max_tokens=140))
        self.assertEqual(report.detected_mode, "json")
        self.assertLessEqual(report.compacted_tokens, 140)
        self.assertIn("quota exceeded", report.compacted_text)
        # Ensure output remains valid JSON when not hard-trimmed
        parsed = json.loads(report.compacted_text)
        self.assertEqual(parsed["error"], "quota exceeded")

    def test_strict_budget_never_exceeded(self) -> None:
        huge = "\n".join(f"ERROR line {i}: " + ("detail " * 15) for i in range(20))
        report = compact_tool_output(huge, CompactorConfig(max_tokens=40))
        self.assertLessEqual(report.compacted_tokens, 40)

    def test_short_input_passes_through_without_loss(self) -> None:
        msg = "All 12 tests passed."
        report = compact_tool_output(msg, CompactorConfig(max_tokens=100))
        self.assertEqual(report.compacted_text, msg)
        self.assertEqual(report.compression_ratio, 0.0)

    def test_invalid_inputs_raise_errors(self) -> None:
        with self.assertRaises(CompactorError):
            compact_tool_output("   ")
        with self.assertRaises(CompactorError):
            CompactorConfig(max_tokens=8)
        with self.assertRaises(CompactorError):
            compact_tool_output("{not valid json", CompactorConfig(mode="json"))

    def test_cli_demo_json(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = cli_main(["--demo", "--json"])
        self.assertEqual(code, 0)
        data = json.loads(buf.getvalue())
        self.assertIn("ConnectionError", data["compacted_text"])
        self.assertLessEqual(data["compacted_tokens"], 160)


if __name__ == "__main__":
    unittest.main()
