from __future__ import annotations

from collections import Counter

from attribute_comparison_checker.models import MultiValueNormalizeConfig


def normalize_scalar(value: str) -> str:
    return (value or "").strip()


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
