"""Tool Schema Token Footprint Linter: audit and losslessly minify MCP tool schemas."""
from .core import (
    LintFinding,
    SchemaFootprintReport,
    ToolSchemaAudit,
    audit_tool_schemas,
    estimate_tokens,
    lint_tool_schema,
    minify_json_schema,
    minify_tool_definition,
)

__version__ = "0.1.0"
__all__ = [
    "LintFinding",
    "SchemaFootprintReport",
    "ToolSchemaAudit",
    "audit_tool_schemas",
    "estimate_tokens",
    "lint_tool_schema",
    "minify_json_schema",
    "minify_tool_definition",
]
