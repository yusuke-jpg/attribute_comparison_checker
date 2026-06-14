from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(slots=True)
class IdCorrConfig:
    file: Path
    header: bool = False


@dataclass(slots=True)
class MultiValueNormalizeConfig:
    delimiter: str = "|"
    sort_items: bool = True
    keep_duplicate_count: bool = True


@dataclass(slots=True)
class GlobalConfig:
    normalize: MultiValueNormalizeConfig = field(default_factory=MultiValueNormalizeConfig)


@dataclass(slots=True)
class StandardDefinition:
    standard_type_name: str | None = None
    sql_object_name: str | None = None
    single_attributes: list[str] = field(default_factory=list)
    repeat_attributes: list[str] = field(default_factory=list)
    exclude_attributes: list[str] = field(default_factory=list)
    exclude_attribute_details: dict[str, str] = field(default_factory=dict)
    attribute_mappings: list[dict[str, Any]] = field(default_factory=list)
    target_only_attributes: list[str] = field(default_factory=list)


@dataclass(slots=True)
class OverrideDefinition:
    custom_single_attributes: list[str] = field(default_factory=list)
    custom_repeat_attributes: list[str] = field(default_factory=list)
    exclude_attributes: list[str] = field(default_factory=list)
    exclude_attribute_details: dict[str, str] = field(default_factory=dict)
    attribute_mappings: list[dict[str, Any]] = field(default_factory=list)
    target_only_attributes: list[str] = field(default_factory=list)
    use_as_parent: bool = False


@dataclass(slots=True)
class OutputConfig:
    base_dir: Path = Path("./output")
    display_mode: str = "diff_only"


@dataclass(slots=True)
class SqlExportConfig:
    source_db: str = "oracle"
    target_db: str = "sqlserver"
    output_dir: Path = Path("./output/sql")
    file_prefixes: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class JobConfig:
    name: str
    type: str
    enabled: bool = True
    object_type: str | None = None
    source: str | None = None
    target: str | None = None
    source_dir: str | None = None
    target_dir: str | None = None
    single_attributes: list[str] = field(default_factory=list)
    repeat_attributes: list[str] = field(default_factory=list)
    exclude_attributes: list[str] = field(default_factory=list)
    multi_value_attributes: list[str] = field(default_factory=list)
    attribute_mappings: list[dict[str, str]] = field(default_factory=list)
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class AppConfig:
    idcorr: IdCorrConfig
    global_config: GlobalConfig
    output: OutputConfig
    sql_export: SqlExportConfig
    comparison_jobs: list[JobConfig]
    root_dir: Path
    standard_definitions: dict[str, StandardDefinition] = field(default_factory=dict)
    type_overrides: dict[str, dict[str, OverrideDefinition]] = field(default_factory=dict)
    job_overrides: dict[str, OverrideDefinition] = field(default_factory=dict)
    defaults_by_job_type: dict[str, dict[str, Any]] = field(default_factory=dict)


@dataclass(slots=True)
class IdCorrMaps:
    raw_rows: list[tuple[str, str, str]]
    by_type: dict[str, dict[str, str]]
    reverse_by_type: dict[str, dict[str, str]]


@dataclass(slots=True)
class ErrorRecord:
    job_name: str
    error_code: str
    message: str
    source_id: str = ""
    target_id: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class WarningRecord:
    job_name: str
    warning_code: str
    message: str
    source_id: str = ""
    target_id: str = ""
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ResultRecord:
    job_name: str
    result_type: str
    source_id: str
    target_id: str
    source_values: dict[str, str]
    target_values: dict[str, str]
    diff_attributes: list[str]
    output_pairs: list[tuple[str, str]] = field(default_factory=list)


@dataclass(slots=True)
class AttributeSummaryRecord:
    attribute_name: str
    compare_type: str
    compared_count: int = 0
    diff_count: int = 0


@dataclass(slots=True)
class JobArtifacts:
    results: list[ResultRecord] = field(default_factory=list)
    errors: list[ErrorRecord] = field(default_factory=list)
    warnings: list[WarningRecord] = field(default_factory=list)
    attribute_summary: dict[str, AttributeSummaryRecord] = field(default_factory=dict)
