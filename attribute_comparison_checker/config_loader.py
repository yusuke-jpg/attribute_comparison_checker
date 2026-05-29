from __future__ import annotations

from pathlib import Path

import yaml

from attribute_comparison_checker.models import (
    AppConfig,
    GlobalConfig,
    IdCorrConfig,
    JobConfig,
    MultiValueNormalizeConfig,
    OutputConfig,
)


def load_config(config_path: str | Path) -> AppConfig:
    path = Path(config_path).resolve()
    data = _load_merged_config_data(path)
    root_dir = path.parent
    idcorr_data = data.get("idcorr", {})
    global_data = data.get("global", {})
    normalize_data = global_data.get("normalize", {}).get("multi_value", {})
    defaults_by_job_type = _normalize_defaults(global_data.get("defaults", {}) or {})
    output_data = data.get("output", {})
    jobs = [_build_job(job) for job in data.get("comparison_jobs", [])]
    return AppConfig(
        idcorr=IdCorrConfig(
            file=(root_dir / idcorr_data.get("file", "./input/idcorr.csv")).resolve(),
            header=bool(idcorr_data.get("header", False)),
        ),
        global_config=GlobalConfig(
            normalize=MultiValueNormalizeConfig(
                delimiter=normalize_data.get("delimiter", "|"),
                sort_items=bool(normalize_data.get("sort_items", True)),
                keep_duplicate_count=bool(normalize_data.get("keep_duplicate_count", True)),
            )
        ),
        output=OutputConfig(
            base_dir=(root_dir / output_data.get("base_dir", "./output")).resolve(),
            display_mode=output_data.get("display_mode", "diff_only"),
        ),
        comparison_jobs=jobs,
        root_dir=root_dir,
        defaults_by_job_type=defaults_by_job_type,
    )


def _load_merged_config_data(path: Path) -> dict:
    if path.name == "compare_config.local.yaml":
        base_path = _resolve_base_config_path(path)
        base_data = yaml.safe_load(base_path.read_text(encoding="utf-8")) if base_path.exists() else {}
        local_data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
        return _deep_merge_dicts(base_data or {}, local_data or {})
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    local_path = path.with_name("compare_config.local.yaml")
    if path.name == "compare_config.yaml" and local_path.exists():
        local_data = yaml.safe_load(local_path.read_text(encoding="utf-8")) or {}
        return _deep_merge_dicts(data, local_data)
    return data


def _resolve_base_config_path(path: Path) -> Path:
    base_path = path.with_name("compare_config.yaml")
    if base_path.exists():
        return base_path
    legacy_base_path = path.parent.parent / "compare_config.yaml"
    return legacy_base_path


def _deep_merge_dicts(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge_dicts(merged[key], value)
        else:
            merged[key] = value
    return merged


def _build_job(data: dict) -> JobConfig:
    known = {
        "name",
        "type",
        "enabled",
        "source",
        "target",
        "source_dir",
        "target_dir",
        "exclude_attributes",
        "multi_value_attributes",
        "attribute_mappings",
    }
    options = {key: value for key, value in data.items() if key not in known}
    return JobConfig(
        name=data["name"],
        type=data["type"],
        enabled=bool(data.get("enabled", True)),
        source=data.get("source"),
        target=data.get("target"),
        source_dir=data.get("source_dir"),
        target_dir=data.get("target_dir"),
        exclude_attributes=list(data.get("exclude_attributes", []) or []),
        multi_value_attributes=_flatten_multi_value_attributes(data.get("multi_value_attributes", [])),
        attribute_mappings=list(data.get("attribute_mappings", []) or []),
        options=options,
    )


def _normalize_defaults(defaults_by_job_type: dict[str, dict]) -> dict[str, dict]:
    normalized: dict[str, dict] = {}
    for job_type, defaults in defaults_by_job_type.items():
        item = dict(defaults or {})
        item["multi_value_attributes"] = _flatten_multi_value_attributes(item.get("multi_value_attributes", []))
        normalized[job_type] = item
    return normalized


def _flatten_multi_value_attributes(data) -> list[str]:
    if isinstance(data, dict):
        return [
            *list(data.get("standard", []) or []),
            *list(data.get("custom", []) or []),
        ]
    return list(data or [])
