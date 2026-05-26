from __future__ import annotations

from pathlib import Path

from attribute_comparison_checker.models import (
    AppConfig,
    GlobalConfig,
    IdCorrConfig,
    JobConfig,
    MultiValueNormalizeConfig,
    OutputConfig,
)
from attribute_comparison_checker.simple_yaml import load_yaml


def load_config(config_path: str | Path) -> AppConfig:
    path = Path(config_path).resolve()
    data = load_yaml(path)
    root_dir = path.parent
    idcorr_data = data.get("idcorr", {})
    global_data = data.get("global", {})
    normalize_data = global_data.get("normalize", {}).get("multi_value", {})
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
    )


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
        multi_value_attributes=list(data.get("multi_value_attributes", []) or []),
        attribute_mappings=list(data.get("attribute_mappings", []) or []),
        options=options,
    )
