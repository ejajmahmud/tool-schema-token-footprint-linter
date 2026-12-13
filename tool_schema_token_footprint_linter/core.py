"""Token estimation, prose/redundancy linting, and lossless minification for MCP/tool schemas."""
from dataclasses import asdict, dataclass
import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple


_TOKEN_CHUNK_RE = re.compile(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]")
_FILLER_RE = re.compile(
    r"^(?:this\s+tool\s+(?:allows\s+you\s+to|is\s+used\s+to|can\s+be\s+used\s+to)|"
    r"use\s+this\s+(?:tool|parameter|field)\s+to|"
    r"the\s+(?:value\s+of\s+the\s+)?)\s*",
    re.IGNORECASE,
)
_OPTIONAL_META_KEYS = frozenset({"$schema", "$id", "$comment", "examples"})


@dataclass(frozen=True)
class LintFinding:
    """Single schema footprint or hygiene lint finding."""

    tool_name: str
    path: str
    code: str
    severity: str
    message: str


@dataclass(frozen=True)
class ToolSchemaAudit:
    """Per-tool token audit and minified representation."""

    tool_name: str
    raw_tokens: int
    minified_tokens: int
    tokens_saved: int
    savings_pct: float
    findings: Tuple[LintFinding, ...]
    minified_tool: Dict[str, Any]


@dataclass(frozen=True)
class SchemaFootprintReport:
    """Aggregated footprint report across a catalog of tool definitions."""

    tool_count: int
    total_raw_tokens: int
    total_minified_tokens: int
    total_tokens_saved: int
    savings_pct: float
    finding_count: int
    audits: Tuple[ToolSchemaAudit, ...]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def estimate_tokens(obj_or_text: Any) -> int:
    """Deterministic lightweight BPE-like token count for JSON schemas and text."""
    if isinstance(obj_or_text, str):
        text = obj_or_text
    else:
        text = json.dumps(obj_or_text, separators=(",", ":"), sort_keys=True)
    if not text:
        return 0
    chunks = _TOKEN_CHUNK_RE.findall(text)
    total = 0
    for ch in chunks:
        if len(ch) <= 4:
            total += 1
        else:
            total += (len(ch) + 3) // 4
    return total


def _clean_description(desc: str) -> str:
    collapsed = " ".join(desc.split())
    stripped = _FILLER_RE.sub("", collapsed).strip()
    if not stripped:
        return collapsed
    return stripped[0].upper() + stripped[1:] if len(stripped) > 1 else stripped.upper()


def _is_redundant_description(key_name: str, desc: str) -> bool:
    norm_key = re.sub(r"[_\-\s]+", " ", key_name.lower()).strip()
    norm_desc = re.sub(r"[^a-z0-9\s]", "", desc.lower()).strip()
    norm_desc = re.sub(r"^(?:the|a|an)\s+", "", norm_desc)
    return norm_desc in {norm_key, f"{norm_key} value", f"{norm_key} string", f"{norm_key} id"}


def lint_tool_schema(
    tool_def: Mapping[str, Any],
    max_desc_tokens: int = 24,
) -> List[LintFinding]:
    """Audit an MCP or function-calling tool schema for bloat and redundant metadata."""
    tool_name = str(tool_def.get("name", "<unnamed>"))
    findings: List[LintFinding] = []
    schema = tool_def.get("inputSchema") or tool_def.get("parameters") or {}

    top_desc = str(tool_def.get("description", ""))
    if top_desc:
        if _FILLER_RE.search(top_desc.strip()):
            findings.append(LintFinding(tool_name, "description", "verbose_filler", "warning", "Starts with filler phrase"))
        if estimate_tokens(top_desc) > max_desc_tokens:
            findings.append(
                LintFinding(
                    tool_name,
                    "description",
                    "verbose_description",
                    "warning",
                    f"Tool description exceeds {max_desc_tokens} tokens",
                )
            )

    def walk_schema(node: Any, path: str, prop_key: str = "") -> None:
        if not isinstance(node, Mapping):
            return
        for meta_key in _OPTIONAL_META_KEYS:
            if meta_key in node:
                findings.append(LintFinding(tool_name, f"{path}.{meta_key}", "meta_bloat", "info", f"Optional {meta_key} adds tokens"))

        title = node.get("title")
        if isinstance(title, str) and prop_key and title.lower().replace(" ", "_") == prop_key.lower().replace("-", "_"):
            findings.append(LintFinding(tool_name, f"{path}.title", "redundant_title", "info", "title duplicates property key"))

        desc = node.get("description")
        if isinstance(desc, str):
            if not desc.strip():
                findings.append(LintFinding(tool_name, f"{path}.description", "empty_description", "info", "Empty description field"))
            elif prop_key and _is_redundant_description(prop_key, desc):
                findings.append(LintFinding(tool_name, f"{path}.description", "redundant_description", "warning", "Description merely restates key name"))
            elif estimate_tokens(desc) > max_desc_tokens:
                findings.append(
                    LintFinding(
                        tool_name,
                        f"{path}.description",
                        "verbose_description",
                        "warning",
                        f"Property description exceeds {max_desc_tokens} tokens",
                    )
                )

        props = node.get("properties")
        if isinstance(props, Mapping):
            if not props:
                findings.append(LintFinding(tool_name, f"{path}.properties", "empty_properties", "info", "Empty properties map"))
            required_set = set(node.get("required", []) or ())
            for child_key, child_val in props.items():
                if not required_set and isinstance(child_val, Mapping) and not child_val:
                    findings.append(
                        LintFinding(tool_name, f"{path}.properties.{child_key}", "unconstrained_property", "warning", "Empty property schema")
                    )
                walk_schema(child_val, f"{path}.properties.{child_key}", prop_key=str(child_key))

        if "items" in node:
            walk_schema(node["items"], f"{path}.items", prop_key=prop_key)

    walk_schema(schema, "inputSchema")
    return findings


def minify_json_schema(node: Any, prop_key: str = "") -> Any:
    """Losslessly minify a JSON Schema dict while preserving all validation constraints."""
    if isinstance(node, list):
        return [minify_json_schema(item) for item in node]
    if not isinstance(node, Mapping):
        return node

    out: Dict[str, Any] = {}
    for key, val in node.items():
        if key in _OPTIONAL_META_KEYS:
            continue
        if key == "title" and isinstance(val, str) and prop_key and val.lower().replace(" ", "_") == prop_key.lower().replace("-", "_"):
            continue
        if key == "description" and isinstance(val, str):
            cleaned = _clean_description(val)
            if not cleaned or (prop_key and _is_redundant_description(prop_key, cleaned)):
                continue
            out[key] = cleaned
            continue
        if key == "properties" and isinstance(val, Mapping):
            if not val:
                continue
            out[key] = {str(pk): minify_json_schema(pv, prop_key=str(pk)) for pk, pv in val.items()}
            continue
        if key == "additionalProperties" and val is True:
            # JSON Schema defaults additionalProperties to True; omit default
            continue
        out[key] = minify_json_schema(val, prop_key=prop_key if key == "items" else "")
    return out


def minify_tool_definition(tool_def: Mapping[str, Any]) -> Dict[str, Any]:
    """Losslessly minify a full MCP/function tool definition."""
    out: Dict[str, Any] = {}
    for key, val in tool_def.items():
        if key == "description" and isinstance(val, str):
            cleaned = _clean_description(val)
            if cleaned:
                out[key] = cleaned
        elif key in ("inputSchema", "parameters") and isinstance(val, Mapping):
            out[key] = minify_json_schema(val)
        else:
            out[key] = val
    return out


def audit_tool_schemas(
    tool_defs: Sequence[Mapping[str, Any]],
    max_desc_tokens: int = 24,
) -> SchemaFootprintReport:
    """Audit a sequence of tool definitions and compute token savings."""
    audits: List[ToolSchemaAudit] = []
    seen_descriptions: Dict[str, str] = {}

    for tool in tool_defs:
        name = str(tool.get("name", "<unnamed>"))
        findings = lint_tool_schema(tool, max_desc_tokens=max_desc_tokens)
        desc = str(tool.get("description", "")).strip()
        if desc:
            norm = desc.lower()
            if norm in seen_descriptions:
                findings.append(
                    LintFinding(
                        name,
                        "description",
                        "duplicate_tool_description",
                        "warning",
                        f"Duplicates description of {seen_descriptions[norm]!r}",
                    )
                )
            else:
                seen_descriptions[norm] = name

        raw_json = json.dumps(tool, indent=2, sort_keys=True)
        minified = minify_tool_definition(tool)
        min_json = json.dumps(minified, separators=(",", ":"), sort_keys=True)
        raw_tok = estimate_tokens(raw_json)
        min_tok = estimate_tokens(min_json)
        saved = max(0, raw_tok - min_tok)
        pct = round((saved / float(raw_tok)) * 100.0, 2) if raw_tok > 0 else 0.0
        audits.append(
            ToolSchemaAudit(
                tool_name=name,
                raw_tokens=raw_tok,
                minified_tokens=min_tok,
                tokens_saved=saved,
                savings_pct=pct,
                findings=tuple(findings),
                minified_tool=minified,
            )
        )

    total_raw = sum(a.raw_tokens for a in audits)
    total_min = sum(a.minified_tokens for a in audits)
    total_saved = max(0, total_raw - total_min)
    total_pct = round((total_saved / float(total_raw)) * 100.0, 2) if total_raw > 0 else 0.0
    finding_count = sum(len(a.findings) for a in audits)

    return SchemaFootprintReport(
        tool_count=len(audits),
        total_raw_tokens=total_raw,
        total_minified_tokens=total_min,
        total_tokens_saved=total_saved,
        savings_pct=total_pct,
        finding_count=finding_count,
        audits=tuple(audits),
    )
