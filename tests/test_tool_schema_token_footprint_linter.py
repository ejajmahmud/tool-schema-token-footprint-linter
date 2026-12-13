"""Unit tests for tool_schema_token_footprint_linter."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from tool_schema_token_footprint_linter import (
    audit_tool_schemas,
    estimate_tokens,
    lint_tool_schema,
    minify_json_schema,
)
from tool_schema_token_footprint_linter.cli import main


class TestToolSchemaTokenFootprintLinter(unittest.TestCase):
    def setUp(self) -> None:
        self.verbose_tool = {
            "name": "query_logs",
            "description": "This tool allows you to query structured application logs for debugging and incident triage across services.",
            "inputSchema": {
                "$schema": "http://json-schema.org/draft-07/schema#",
                "type": "object",
                "additionalProperties": True,
                "required": ["service"],
                "properties": {
                    "service": {
                        "type": "string",
                        "title": "service",
                        "description": "The service",
                    },
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 500,
                        "examples": [10, 50],
                    },
                },
            },
        }

    def test_lint_and_lossless_minification_savings(self) -> None:
        findings = lint_tool_schema(self.verbose_tool, max_desc_tokens=10)
        codes = {f.code for f in findings}
        self.assertIn("verbose_filler", codes)
        self.assertIn("meta_bloat", codes)
        self.assertIn("redundant_title", codes)
        self.assertIn("redundant_description", codes)

        minified = minify_json_schema(self.verbose_tool["inputSchema"])
        self.assertNotIn("$schema", minified)
        self.assertNotIn("additionalProperties", minified)
        self.assertEqual(minified["required"], ["service"])
        self.assertEqual(minified["properties"]["limit"]["minimum"], 1)
        self.assertNotIn("examples", minified["properties"]["limit"])

        report = audit_tool_schemas([self.verbose_tool, self.verbose_tool], max_desc_tokens=10)
        self.assertGreater(report.total_tokens_saved, 0)
        self.assertGreater(report.savings_pct, 10.0)
        self.assertTrue(any(f.code == "duplicate_tool_description" for f in report.audits[1].findings))

    def test_estimate_tokens_empty_and_nonempty(self) -> None:
        self.assertEqual(estimate_tokens(""), 0)
        self.assertGreater(estimate_tokens({"a": 1}), 0)

    def test_cli_main(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            in_p = Path(tmp) / "tools.json"
            min_p = Path(tmp) / "min.json"
            in_p.write_text(json.dumps([self.verbose_tool]), encoding="utf-8")
            out = io.StringIO()
            with redirect_stdout(out):
                rc = main(["--schemas", str(in_p), "--minify-out", str(min_p)])
            self.assertEqual(rc, 0)
            self.assertTrue(min_p.is_file())
            self.assertGreater(json.loads(out.getvalue())["total_tokens_saved"], 0)

            err = io.StringIO()
            with redirect_stderr(err):
                rc_err = main(["--schemas", str(Path(tmp) / "missing.json")])
            self.assertEqual(rc_err, 1)


if __name__ == "__main__":
    unittest.main()
