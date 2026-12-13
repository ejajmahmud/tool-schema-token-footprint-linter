"""CLI entrypoint for tool-schema-token-footprint-linter."""
import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from .core import audit_tool_schemas


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tool-schema-token-footprint-linter",
        description="Audit MCP/function tool schemas for token bloat and emit lossless minified schemas.",
    )
    parser.add_argument("--schemas", required=True, help="Path to JSON file containing a tool schema list or object.")
    parser.add_argument("--max-desc-tokens", type=int, default=24)
    parser.add_argument("--minify-out", default=None, help="Optional output path for minified JSON tool list.")
    args = parser.parse_args(argv)

    try:
        raw = json.loads(Path(args.schemas).read_text(encoding="utf-8"))
        tools = raw if isinstance(raw, list) else [raw]
        report = audit_tool_schemas(tools, max_desc_tokens=args.max_desc_tokens)
        if args.minify_out:
            Path(args.minify_out).write_text(
                json.dumps([a.minified_tool for a in report.audits], separators=(",", ":")),
                encoding="utf-8",
            )
        print(json.dumps(report.to_dict(), indent=2))
        return 0
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
