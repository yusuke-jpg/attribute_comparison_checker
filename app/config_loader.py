from __future__ import annotations

from pathlib import Path

import yaml

from app.models import (
    AppConfig,
    GlobalConfig,
    IdCorrConfig,
    JobConfig,
    MultiValueNormalizeConfig,
    OverrideDefinition,
    OutputConfig,
    SqlExportConfig,
    StandardDefinition,
)

DEFAULT_SQL_FILE_PREFIXES = {
    "cabinet": "SQL02",
    "folder": "SQL05",
    "document": "SQL10",
    "content": "SQL01",
    "vd_structure": "SQL06",
    "snapshot_structure": "SQL08",
    "d2snapshot": "SQL09",
    "snapshot": "SQL09",
}


def load_config(config_path: str | Path) -> AppConfig:
    path = Path(config_path).resolve()
    data = _load_merged_config_data(path)
    root_dir = path.parent
    idcorr_data = data.get("idcorr", {})
    global_data = data.get("global", {})
    normalize_data = global_data.get("normalize", {}).get("multi_value", {})
    standard_definitions = _load_standard_definitions(global_data)
    type_overrides = _load_type_overrides(data.get("type_overrides", {}) or {})
    job_overrides = _load_job_overrides(data.get("job_overrides", {}) or {})
    defaults_by_job_type = _normalize_defaults(
        global_data.get("defaults", {}) or {},
        standard_definitions=standard_definitions,
        job_overrides=job_overrides,
    )
    output_data = data.get("output", {})
    sql_export_data = data.get("sql_export", {})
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
        sql_export=SqlExportConfig(
            source_db=str(sql_export_data.get("source_db", "oracle") or "oracle").lower(),
            target_db=str(sql_export_data.get("target_db", "sqlserver") or "sqlserver").lower(),
            output_dir=(root_dir / sql_export_data.get("output_dir", "./output/sql")).resolve(),
            file_prefixes=_load_sql_file_prefixes(sql_export_data.get("file_prefixes", {}) or {}),
        ),
        comparison_jobs=jobs,
        root_dir=root_dir,
        standard_definitions=standard_definitions,
        type_overrides=type_overrides,
        job_overrides=job_overrides,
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
        if key == "comparison_jobs" and isinstance(value, list) and isinstance(merged.get(key), list):
            merged[key] = _merge_job_lists(merged[key], value)
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge_dicts(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_sql_file_prefixes(data: dict[str, str]) -> dict[str, str]:
    prefixes = dict(DEFAULT_SQL_FILE_PREFIXES)
    for job_name, value in data.items():
        text = str(value or "").strip()
        if text:
            prefixes[job_name] = text
    return prefixes


def _build_job(data: dict) -> JobConfig:
    known = {
        "name",
        "type",
        "object_type",
        "enabled",
        "source",
        "target",
        "source_dir",
        "target_dir",
        "single_attributes",
        "repeat_attributes",
        "exclude_attributes",
        "multi_value_attributes",
        "attribute_mappings",
    }
    options = {key: value for key, value in data.items() if key not in known}
    return JobConfig(
        name=data["name"],
        type=data["type"],
        enabled=bool(data.get("enabled", True)),
        object_type=data.get("object_type"),
        source=data.get("source"),
        target=data.get("target"),
        source_dir=data.get("source_dir"),
        target_dir=data.get("target_dir"),
        single_attributes=list(data.get("single_attributes", []) or []),
        repeat_attributes=list(data.get("repeat_attributes", []) or []),
        exclude_attributes=_exclude_attribute_names(data),
        multi_value_attributes=_flatten_multi_value_attributes(data.get("multi_value_attributes", [])),
        attribute_mappings=list(data.get("attribute_mappings", []) or []),
        options=options,
    )


def _normalize_defaults(
    defaults_by_job_type: dict[str, dict],
    *,
    standard_definitions: dict[str, StandardDefinition],
    job_overrides: dict[str, OverrideDefinition],
) -> dict[str, dict]:
    normalized: dict[str, dict] = {}
    for job_type, defaults in defaults_by_job_type.items():
        item = dict(defaults or {})
        item["multi_value_attributes"] = _flatten_multi_value_attributes(item.get("multi_value_attributes", []))
        normalized[job_type] = item
    for job_type, definition in standard_definitions.items():
        item = normalized.setdefault(job_type, {})
        item.setdefault("exclude_attributes", list(definition.exclude_attributes))
        item.setdefault("multi_value_attributes", list(definition.repeat_attributes))
        item.setdefault("attribute_mappings", [])
    for job_name, override in job_overrides.items():
        item = normalized.setdefault(job_name, {})
        item["exclude_attributes"] = list(dict.fromkeys([*item.get("exclude_attributes", []), *override.exclude_attributes]))
        item["multi_value_attributes"] = list(dict.fromkeys([*item.get("multi_value_attributes", []), *override.custom_repeat_attributes]))
        item["attribute_mappings"] = _merge_mapping_lists(item.get("attribute_mappings", []), override.attribute_mappings)
    return normalized


def _flatten_multi_value_attributes(data) -> list[str]:
    if isinstance(data, dict):
        return [
            *list(data.get("standard", []) or []),
            *list(data.get("custom", []) or []),
        ]
    return list(data or [])


def _load_standard_definitions(global_data: dict) -> dict[str, StandardDefinition]:
    data = global_data.get("standard_definitions", {})
    if not data:
        data = _legacy_standard_definitions(global_data)
    return {
        job_type: StandardDefinition(
            standard_type_name=(item or {}).get("standard_type_name"),
            sql_object_name=(item or {}).get("sql_object_name"),
            single_attributes=list((item or {}).get("single_attributes", []) or []),
            repeat_attributes=list((item or {}).get("repeat_attributes", []) or []),
            exclude_attributes=_exclude_attribute_names(item or {}),
            exclude_attribute_details=_exclude_attribute_details(item or {}),
            attribute_mappings=list((item or {}).get("attribute_mappings", []) or []),
            target_only_attributes=list((item or {}).get("target_only_attributes", []) or []),
        )
        for job_type, item in data.items()
    }


def _legacy_standard_definitions(global_data: dict) -> dict[str, dict]:
    standard_attributes = global_data.get("standard_attributes", {}) or {}
    defaults = global_data.get("defaults", {}) or {}
    definitions: dict[str, dict] = {}
    for job_type, attributes in standard_attributes.items():
        default_item = defaults.get(job_type, {}) or {}
        definitions[job_type] = {
            "single_attributes": [item for item in list(attributes or []) if item not in _flatten_multi_value_attributes(default_item.get("multi_value_attributes", []))],
            "repeat_attributes": _flatten_multi_value_attributes(default_item.get("multi_value_attributes", [])),
            "exclude_attributes": _exclude_attribute_names(default_item),
            "exclude_attribute_details": _exclude_attribute_details(default_item),
            "attribute_mappings": list(default_item.get("attribute_mappings", []) or []),
        }
    return definitions


def _load_type_overrides(data: dict[str, dict]) -> dict[str, dict[str, OverrideDefinition]]:
    return {
        job_type: {
            object_type: _build_override_definition(item or {})
            for object_type, item in (definitions or {}).items()
        }
        for job_type, definitions in data.items()
    }


def _load_job_overrides(data: dict[str, dict]) -> dict[str, OverrideDefinition]:
    return {job_name: _build_override_definition(item or {}) for job_name, item in data.items()}


def _build_override_definition(data: dict) -> OverrideDefinition:
    return OverrideDefinition(
        custom_single_attributes=list(data.get("custom_single_attributes", []) or []),
        custom_repeat_attributes=list(data.get("custom_repeat_attributes", []) or []),
        exclude_attributes=_exclude_attribute_names(data),
        exclude_attribute_details=_exclude_attribute_details(data),
        attribute_mappings=list(data.get("attribute_mappings", []) or []),
        target_only_attributes=list(data.get("target_only_attributes", []) or []),
        use_as_parent=bool(data.get("use_as_parent", False)),
    )


def _exclude_attribute_names(data: dict) -> list[str]:
    raw_values = list(data.get("exclude_attributes", []) or [])
    names: list[str] = []
    for item in raw_values:
        if isinstance(item, dict):
            name = str(item.get("name", "") or "").strip()
            if name:
                names.append(name)
            continue
        text = str(item or "").strip()
        if text:
            names.append(text)
    return names


def _exclude_attribute_details(data: dict) -> dict[str, str]:
    details = {str(key): str(value or "") for key, value in dict(data.get("exclude_attribute_details", {}) or {}).items() if str(key).strip()}
    raw_values = list(data.get("exclude_attributes", []) or [])
    for item in raw_values:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name", "") or "").strip()
        if not name:
            continue
        details[name] = str(item.get("description", "") or "")
    return details


def _merge_job_lists(base_jobs: list[dict], override_jobs: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    order: list[str] = []
    for item in base_jobs:
        name = item.get("name")
        if not name:
            continue
        merged[name] = dict(item)
        order.append(name)
    for item in override_jobs:
        name = item.get("name")
        if not name:
            continue
        if name in merged:
            merged[name] = _deep_merge_dicts(merged[name], item)
        else:
            merged[name] = dict(item)
            order.append(name)
    return [merged[name] for name in order]


def _merge_mapping_lists(base: list[dict], override: list[dict]) -> list[dict]:
    merged = list(base or [])
    for item in override or []:
        source = item.get("source")
        if source:
            merged = [existing for existing in merged if existing.get("source") != source]
        else:
            name = item.get("name") or item.get("logical_name") or item.get("target")
            if name:
                merged = [
                    existing
                    for existing in merged
                    if (existing.get("name") or existing.get("logical_name") or existing.get("target")) != name
                ]
        merged.append(item)
    return merged

