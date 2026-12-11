"""Minimal, dependency-free YAML I/O with automatic PyYAML acceleration.

If PyYAML is installed, ``safe_load`` and ``safe_dump`` are used directly.
Otherwise a clean built-in YAML subset parser/serializer handles standard
mappings, lists, inline sequences, strings, numbers, booleans, and nulls so
Tvashter runs cleanly out of the box on any Linux Python 3.11+ install.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

try:
    import yaml as _pyyaml  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - exercised when PyYAML is absent
    _pyyaml = None


def load_yaml_file(path: Path) -> Any:
    """Load YAML data from a file path."""
    return loads_yaml(path.read_text(encoding="utf-8"))


def dump_yaml_file(path: Path, data: Any) -> None:
    """Serialize data to a YAML file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dumps_yaml(data), encoding="utf-8")


def loads_yaml(text: str) -> Any:
    """Parse YAML text into Python objects."""
    if _pyyaml is not None:
        return _pyyaml.safe_load(text)
    return _fallback_loads(text)


def dumps_yaml(data: Any) -> str:
    """Serialize Python objects into clean human-readable YAML."""
    if _pyyaml is not None:
        return _pyyaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    return _fallback_dumps(data).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Built-in fallback YAML subset parser & serializer
# ---------------------------------------------------------------------------

def _strip_comment(line: str) -> str:
    in_single = False
    in_double = False
    for idx, ch in enumerate(line):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _parse_scalar(raw: str) -> Any:
    text = raw.strip()
    if text == "" or text in ("null", "Null", "NULL", "~"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith("'") and text.endswith("'")
    ):
        if text.startswith('"'):
            return json.loads(text)
        return text[1:-1].replace("''", "'")
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(part) for part in _split_inline(inner)]
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        if not inner:
            return {}
        out: dict[str, Any] = {}
        for part in _split_inline(inner):
            key, val = _split_key_value(part)
            out[key] = _parse_scalar(val)
        return out
    try:
        if text.startswith("0") and len(text) > 1 and text[1].isdigit():
            return text
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def _split_inline(text: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    depth = 0
    in_quote: str | None = None
    for ch in text:
        if in_quote:
            cur.append(ch)
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"'):
            in_quote = ch
            cur.append(ch)
        elif ch in ("[", "{"):
            depth += 1
            cur.append(ch)
        elif ch in ("]", "}"):
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur).strip())
    return parts


def _split_key_value(text: str) -> tuple[str, str]:
    in_quote: str | None = None
    for idx, ch in enumerate(text):
        if in_quote:
            if ch == in_quote:
                in_quote = None
            continue
        if ch in ("'", '"'):
            in_quote = ch
        elif ch == ":" and (idx + 1 == len(text) or text[idx + 1].isspace()):
            key = text[:idx].strip().strip('"').strip("'")
            val = text[idx + 1 :].strip()
            return key, val
    raise ValueError(f"Expected key: value pair in YAML line: {text!r}")


def _fallback_loads(text: str) -> Any:
    raw_lines: list[tuple[int, str]] = []
    for raw in text.splitlines():
        cleaned = _strip_comment(raw)
        if not cleaned.strip():
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        raw_lines.append((indent, cleaned.lstrip(" ")))

    if not raw_lines:
        return {}

    val, _ = _parse_block(raw_lines, 0, raw_lines[0][0])
    return val


def _parse_block(lines: list[tuple[int, str]], index: int, base_indent: int) -> tuple[Any, int]:
    _, first = lines[index]
    if first.startswith("- ") or first == "-":
        return _parse_list(lines, index, base_indent)
    return _parse_mapping(lines, index, base_indent)


def _parse_list(lines: list[tuple[int, str]], index: int, base_indent: int) -> tuple[list[Any], int]:
    result: list[Any] = []
    n = len(lines)
    while index < n:
        indent, content = lines[index]
        if indent < base_indent or not (content.startswith("- ") or content == "-"):
            break
        if indent > base_indent:
            break
        rest = content[1:].strip()
        index += 1
        if not rest:
            if index < n and lines[index][0] > base_indent:
                child, index = _parse_block(lines, index, lines[index][0])
                result.append(child)
            else:
                result.append(None)
        elif _looks_like_mapping(rest):
            key, val_raw = _split_key_value(rest)
            item: dict[str, Any] = {}
            if val_raw:
                item[key] = _parse_scalar(val_raw)
            elif index < n and lines[index][0] > base_indent + 2:
                item[key], index = _parse_block(lines, index, lines[index][0])
            else:
                item[key] = None
            if index < n and lines[index][0] > base_indent:
                extra, index = _parse_mapping(lines, index, lines[index][0])
                item.update(extra)
            result.append(item)
        else:
            result.append(_parse_scalar(rest))
    return result, index


def _looks_like_mapping(text: str) -> bool:
    if text.startswith(('"', "'", "[", "{")):
        return False
    return ": " in text or text.endswith(":")


def _parse_mapping(lines: list[tuple[int, str]], index: int, base_indent: int) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    n = len(lines)
    while index < n:
        indent, content = lines[index]
        if indent < base_indent:
            break
        if indent > base_indent:
            break
        if content.startswith("- ") or content == "-":
            break
        key, val_raw = _split_key_value(content)
        index += 1
        if val_raw:
            result[key] = _parse_scalar(val_raw)
        elif index < n and lines[index][0] > base_indent:
            child, index = _parse_block(lines, index, lines[index][0])
            result[key] = child
        else:
            result[key] = None
    return result, index


def _format_scalar(val: Any) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    text = str(val)
    needs_quote = (
        text == ""
        or text.strip() != text
        or text in ("true", "false", "null", "True", "False", "Null", "~")
        or any(ch in text for ch in (":", "#", "[", "]", "{", "}", "\n", '"', "'"))
        or _looks_numeric(text)
    )
    if needs_quote:
        return json.dumps(text, ensure_ascii=False)
    return text


def _looks_numeric(text: str) -> bool:
    try:
        float(text)
        return True
    except ValueError:
        return False


def _fallback_dumps(data: Any, indent: int = 0) -> str:
    prefix = " " * indent
    if isinstance(data, dict):
        if not data:
            return "{}"
        lines: list[str] = []
        for key, val in data.items():
            if isinstance(val, dict) and val:
                lines.append(f"{prefix}{key}:")
                lines.append(_fallback_dumps(val, indent + 2))
            elif isinstance(val, list) and val and all(not isinstance(x, (dict, list)) for x in val) and len(val) <= 6:
                inline = ", ".join(_format_scalar(x) for x in val)
                lines.append(f"{prefix}{key}: [{inline}]")
            elif isinstance(val, list) and val:
                lines.append(f"{prefix}{key}:")
                lines.append(_fallback_dumps(val, indent + 2))
            else:
                lines.append(f"{prefix}{key}: {_format_scalar(val)}")
        return "\n".join(lines)
    if isinstance(data, list):
        if not data:
            return "[]"
        lines = []
        for item in data:
            if isinstance(item, dict) and item:
                first_key, first_val = next(iter(item.items()))
                rest = {k: v for k, v in item.items() if k != first_key}
                if isinstance(first_val, (dict, list)) and first_val:
                    lines.append(f"{prefix}- {first_key}:")
                    lines.append(_fallback_dumps(first_val, indent + 4))
                else:
                    lines.append(f"{prefix}- {first_key}: {_format_scalar(first_val)}")
                if rest:
                    lines.append(_fallback_dumps(rest, indent + 2))
            elif isinstance(item, list) and item:
                lines.append(f"{prefix}-")
                lines.append(_fallback_dumps(item, indent + 2))
            else:
                lines.append(f"{prefix}- {_format_scalar(item)}")
        return "\n".join(lines)
    return f"{prefix}{_format_scalar(data)}"
