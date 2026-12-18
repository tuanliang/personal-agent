"""Zero-dependency Markdown YAML frontmatter parser, serializer, and [[wikilink]] helpers."""

from __future__ import annotations

import re
from typing import Any

WIKILINK_RE = re.compile(r"\[\[([^\[\]|#]+)(?:#[^\[\]|]*)?(?:\|[^\[\]]*)?\]\]")


def parse_markdown_document(text: str) -> tuple[dict[str, Any], str]:
    """Split a Markdown document into (frontmatter_dict, body_text)."""
    if not text.startswith("---\n"):
        return {}, text

    end_idx = text.find("\n---\n", 4)
    if end_idx == -1:
        return {}, text

    raw_header = text[4:end_idx]
    body = text[end_idx + 5 :]
    meta: dict[str, Any] = {}

    for line in raw_header.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, raw_val = stripped.split(":", 1)
        key = key.strip()
        val = raw_val.strip()
        meta[key] = _parse_scalar_or_list(val)

    return meta, body


def _parse_scalar_or_list(val: str) -> Any:
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [item.strip().strip("'\"") for item in inner.split(",") if item.strip()]
    if val.lower() in ("true", "false"):
        return val.lower() == "true"
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    if re.fullmatch(r"-?\d+\.\d+", val):
        return float(val)
    return val.strip("'\"")


def dump_markdown_document(meta: dict[str, Any], body: str) -> str:
    """Serialize frontmatter dict and Markdown body back into a single string."""
    if not meta:
        return body if body.endswith("\n") else f"{body}\n"

    lines = ["---"]
    for key, value in meta.items():
        if isinstance(value, list):
            rendered = "[" + ", ".join(str(item) for item in value) + "]"
        elif isinstance(value, bool):
            rendered = "true" if value else "false"
        else:
            rendered = str(value)
        lines.append(f"{key}: {rendered}")
    lines.append("---")
    clean_body = body.lstrip("\n")
    if not clean_body.endswith("\n"):
        clean_body += "\n"
    return "\n".join(lines) + "\n\n" + clean_body


def extract_wikilinks(text: str) -> list[str]:
    """Return deduplicated [[wikilink]] targets in order of appearance."""
    seen: set[str] = set()
    ordered: list[str] = []
    for match in WIKILINK_RE.finditer(text):
        target = match.group(1).strip()
        if target and target not in seen:
            seen.add(target)
            ordered.append(target)
    return ordered


def slugify(text: str, max_len: int = 48) -> str:
    """Create a filesystem-safe slug preserving CJK characters and ASCII words."""
    cleaned = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", text.strip().lower())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return (cleaned[:max_len].rstrip("-")) or "untitled"
