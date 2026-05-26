from __future__ import annotations

from pathlib import Path


def load_yaml(path: Path) -> dict:
    lines = path.read_text(encoding="utf-8").splitlines()
    return _parse_block(lines, 0, 0)[0]


def _parse_block(lines: list[str], index: int, indent: int):
    if index >= len(lines):
        return {}, index
    container: dict | list | None = None
    while index < len(lines):
        raw = lines[index]
        if not raw.strip() or raw.lstrip().startswith("#"):
            index += 1
            continue
        current_indent = len(raw) - len(raw.lstrip(" "))
        if current_indent < indent:
            break
        if current_indent > indent:
            raise ValueError(f"Invalid indentation at line {index + 1}")
        stripped = raw.strip()
        if stripped.startswith("- "):
            if container is None:
                container = []
            if not isinstance(container, list):
                raise ValueError(f"Mixed list/dict at line {index + 1}")
            value = stripped[2:].strip()
            if not value:
                item, index = _parse_block(lines, index + 1, indent + 2)
                container.append(item)
                continue
            if ":" in value:
                key, rest = value.split(":", 1)
                item = {key.strip(): _parse_scalar(rest.strip()) if rest.strip() else None}
                nested, index = _parse_block(lines, index + 1, indent + 2)
                if rest.strip():
                    if isinstance(nested, dict):
                        item.update(nested)
                else:
                    item[key.strip()] = nested
                container.append(item)
                continue
            container.append(_parse_scalar(value))
            index += 1
            continue
        if container is None:
            container = {}
        if not isinstance(container, dict):
            raise ValueError(f"Mixed list/dict at line {index + 1}")
        key, rest = stripped.split(":", 1)
        key = key.strip()
        rest = rest.strip()
        if rest:
            container[key] = _parse_scalar(rest)
            index += 1
            continue
        nested, index = _parse_block(lines, index + 1, indent + 2)
        container[key] = nested
    return container or {}, index


def _parse_scalar(value: str):
    if value in {"true", "True"}:
        return True
    if value in {"false", "False"}:
        return False
    if value in {"null", "None", "~"}:
        return None
    if value.startswith('"') and value.endswith('"'):
        return value[1:-1]
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1]
    if value.isdigit():
        return int(value)
    return value
