from __future__ import annotations

from collections import Counter

from attribute_comparison_checker.models import MultiValueNormalizeConfig


NULLISH_DATE_VALUES = {
    "01/01/0001 00:00:00",
    "0001-01-01 00:00:00",
    "01/01/1753 00:00:00",
    "1753-01-01 00:00:00",
}


def normalize_scalar(value: str) -> str:
    normalized = (value or "").strip()
    if normalized.lower() == "null":
        return ""
    if normalized in NULLISH_DATE_VALUES:
        return ""
    return normalized


def normalize_multi_value(value: str, config: MultiValueNormalizeConfig) -> tuple[str, ...]:
    if not value:
        return tuple()
    items = [item.strip() for item in value.split(config.delimiter)]
    items = [item for item in items if item]
    if config.sort_items:
        items = sorted(items)
    return tuple(items)


def values_equal(left: str, right: str, multi_value: bool, config: MultiValueNormalizeConfig) -> bool:
    if multi_value:
        return Counter(normalize_multi_value(left, config)) == Counter(normalize_multi_value(right, config))
    return normalize_scalar(left) == normalize_scalar(right)


def normalize_output_value(value: str) -> str:
    normalized = normalize_scalar(value)
    normalized = normalized.replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")
    return normalized
