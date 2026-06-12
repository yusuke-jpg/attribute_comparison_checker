from __future__ import annotations

import argparse
import re
import sys
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Callable

from app.config_loader import load_config
from app.content_compare import run_content_compare
from app.duckdb_loader import create_connection
from app.idcorr_loader import load_idcorr
from app.models import AppConfig, JobConfig, OverrideDefinition, StandardDefinition
from app.result_writer import write_job_outputs, write_overall_outputs
from app.snapshot_structure_compare import run_snapshot_structure_compare
from app.sql_export import export_sql_files
from app.standard_compare import run_standard_compare
from app.vd_structure_compare import run_vd_structure_compare
from app.version import __version__


DEFAULT_DOCUMENT_MAPPINGS = [
    {"name": "legacy_object_id", "source": "r_object_id", "target_candidates": ["att_legacy_object_id", "att_legacy_object_id_2026"]},
    {"name": "legacy_modify_date", "source": "r_modify_date", "target_candidates": ["att_legacy_modify_date", "att_legacy_modify_date_2026"]},
    {"name": "legacy_create_date", "source": "r_creation_date", "target_candidates": ["att_legacy_creation_date", "att_legacy_create_date_2026"]},
    {"name": "legacy_modifier", "source": "r_modifier", "target_candidates": ["att_legacy_modifier", "att_legacy_modifier_2026"]},
]

DEFAULT_DOCUMENT_EXCLUDES = [
    "r_creation_date", "r_modify_date", "r_access_date", "r_lock_owner", "r_lock_date", "r_lock_machine", "i_is_deleted", "i_vstamp",
    "i_folder_id", "i_contents_id", "i_cabinet_id", "i_antecedent_id", "i_chronicle_id", "r_policy_id", "r_alias_set_id", "i_retainer_id", "i_ancestor_id", "r_aspect_name",
]

DEFAULT_FOLDER_LIKE_EXCLUDES = [
    "r_object_id", "r_creation_date", "r_modify_date", "r_access_date", "r_lock_owner", "r_lock_date", "r_lock_machine", "i_vstamp",
    "i_folder_id", "i_contents_id", "i_cabinet_id", "i_antecedent_id", "i_chronicle_id", "r_policy_id", "r_alias_set_id", "i_retainer_id", "i_ancestor_id", "r_aspect_name",
]

DEFAULT_MULTI_VALUE_ATTRIBUTES = [
    "r_version_label", "authors", "keywords", "r_composite_id", "r_composite_label", "r_component_label", "r_order_no", "r_aspect_name",
    "a_effective_date", "a_effective_flag", "a_effective_label", "a_expiration_date", "a_extended_properties", "a_publish_formats",
    "att_indication", "att_study_phase", "att_dosage_form", "att_route", "att_species",
]

DEFAULT_DOCUMENT_OPTIONS = {
    "exclude_attributes": DEFAULT_DOCUMENT_EXCLUDES,
    "multi_value_attributes": [*DEFAULT_MULTI_VALUE_ATTRIBUTES, "att_link_*"],
}

DEFAULT_FOLDER_LIKE_OPTIONS = {
    "exclude_attributes": DEFAULT_FOLDER_LIKE_EXCLUDES,
    "multi_value_attributes": DEFAULT_MULTI_VALUE_ATTRIBUTES,
}

CONFIG_DIR = Path("config")
BASE_CONFIG_NAME = "compare_config.yaml"
LOCAL_CONFIG_NAME = "compare_config.local.yaml"


def _runtime_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def default_config_path() -> str:
    base_dir = _runtime_base_dir()
    candidates = [
        base_dir / CONFIG_DIR / LOCAL_CONFIG_NAME,
        base_dir / LOCAL_CONFIG_NAME,
        base_dir / CONFIG_DIR / BASE_CONFIG_NAME,
        base_dir / BASE_CONFIG_NAME,
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return str(base_dir / CONFIG_DIR / BASE_CONFIG_NAME)


def main() -> int:
    parser = argparse.ArgumentParser(description="Attribute comparison tool")
    parser.add_argument("-c", "--config", default=default_config_path())
    args = parser.parse_args()
    return run_with_config(args.config)


def run_with_config(config_path: str | Path, logger: Callable[[str], None] | None = None) -> int:
    config = load_config(config_path)
    log = logger or (lambda message: None)
    started_at = perf_counter()
    log(f"属性比較ツール バージョン: {__version__}")
    log(f"設定読込: {Path(config_path).resolve()}")
    idcorr = load_idcorr(config.idcorr)
    artifacts_by_job = {}
    for job in config.comparison_jobs:
        if not job.enabled:
            log(f"スキップ: {job.name}")
            continue
        log(f"開始: {job.name}")
        job_started_at = perf_counter()
        artifacts = _run_job(config, job, idcorr, config.global_config.normalize)
        elapsed = perf_counter() - job_started_at
        artifacts_by_job[job.name] = artifacts
        write_job_outputs(config.output.base_dir, job.name, artifacts, config.output.display_mode)
        log(
            f"完了: {job.name} "
            f"results={len(artifacts.results)} "
            f"errors={len(artifacts.errors)} "
            f"warnings={len(artifacts.warnings)} "
            f"elapsed={elapsed:.2f}s"
        )
    write_overall_outputs(config.output.base_dir, artifacts_by_job, config.output.display_mode)
    total_elapsed = perf_counter() - started_at
    log(f"出力先: {config.output.base_dir}")
    log(f"全体処理時間: {total_elapsed:.2f}s")
    return 0


def export_sql_with_config(config_path: str | Path, logger: Callable[[str], None] | None = None) -> int:
    config = load_config(config_path)
    log = logger or (lambda message: None)
    result = export_sql_files(config)
    log(f"SQL出力先: {result.output_dir}")
    log(f"生成ファイル数: {len(result.generated_files)}")
    for file_path in result.generated_files:
        log(f"  {file_path}")
    return 0


def _run_job(config: AppConfig, job, idcorr, normalize_config):
    _merge_job_defaults(job, config.defaults_by_job_type.get(job.type, {}))
    if job.type == "document":
        return _run_multi_file_standard_job(config, job, idcorr, normalize_config, DEFAULT_DOCUMENT_OPTIONS, "source_target_name")
    if job.type in {"cabinet", "folder"}:
        _merge_job_defaults(job, DEFAULT_FOLDER_LIKE_OPTIONS)
        if job.source_dir and job.target_dir:
            return _run_multi_file_standard_job(config, job, idcorr, normalize_config, None, "source_target_name")
        resolved_job = _resolve_job_definition(config, job, job.object_type)
        return run_standard_compare(resolved_job, (config.root_dir / job.source).resolve(), (config.root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "content":
        return run_content_compare(job, (config.root_dir / job.source).resolve(), (config.root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "vd_structure":
        return run_vd_structure_compare(job, (config.root_dir / job.source).resolve(), (config.root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type in {"d2snapshot", "snapshot"}:
        resolved_job = _resolve_job_definition(config, job, job.object_type)
        return run_standard_compare(resolved_job, (config.root_dir / job.source).resolve(), (config.root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "snapshot_structure":
        return run_snapshot_structure_compare(job, (config.root_dir / job.source).resolve(), (config.root_dir / job.target).resolve(), idcorr, normalize_config)
    raise ValueError(f"Unsupported job type: {job.type}")


def _run_multi_file_standard_job(config: AppConfig, job, idcorr, normalize_config, defaults: dict | None, match_mode: str):
    from app.models import JobArtifacts

    source_dir = (config.root_dir / job.source_dir).resolve()
    target_dir = (config.root_dir / job.target_dir).resolve()
    pattern = job.options.get("csv_file_condition", "*.csv") or "*.csv"
    artifacts = JobArtifacts()
    base_name = job.name
    if defaults:
        _merge_job_defaults(job, defaults)
    target_candidates = sorted(target_dir.glob(pattern))
    source_candidates = sorted(source_dir.glob(pattern))
    if match_mode == "source_target_name":
        source_candidates = [path for path in source_candidates if "_source_" in path.stem.lower()]
        target_candidates = [path for path in target_candidates if "_target_" in path.stem.lower()]
    target_files = {_multi_file_match_key(path.stem, match_mode): path for path in target_candidates}
    connection = create_connection()
    try:
        for source_file in source_candidates:
            target_file = target_files.get(_multi_file_match_key(source_file.stem, match_mode))
            if target_file is None or not target_file.exists():
                continue
            object_type = _resolve_object_type_from_filename(source_file.stem)
            file_job = replace(job, name=f"{base_name}_{source_file.stem}", object_type=object_type, options=dict(job.options))
            file_job.options["scope_idcorr_to_current_file"] = True
            file_job = _resolve_job_definition(config, file_job, object_type)
            partial = run_standard_compare(file_job, source_file, target_file, idcorr, normalize_config, connection=connection)
            artifacts.results.extend(partial.results)
            artifacts.errors.extend(partial.errors)
            artifacts.warnings.extend(partial.warnings)
            for key, value in partial.attribute_summary.items():
                summary = artifacts.attribute_summary.setdefault(key, value)
                if summary is not value:
                    summary.compared_count += value.compared_count
                    summary.diff_count += value.diff_count
    finally:
        connection.close()
    return artifacts


def _multi_file_match_key(stem: str, match_mode: str) -> str:
    if match_mode == "same_name":
        return stem
    if match_mode == "source_target_name":
        return re.sub(r"(^|_)target(_|$)|(^|_)source(_|$)", "_", stem).strip("_")
    raise ValueError(f"Unsupported match mode: {match_mode}")


def _merge_job_defaults(job, defaults: dict) -> None:
    if "exclude_attributes" in defaults:
        job.exclude_attributes = list(dict.fromkeys([*defaults["exclude_attributes"], *job.exclude_attributes]))
    if "multi_value_attributes" in defaults:
        job.multi_value_attributes = list(dict.fromkeys([*defaults["multi_value_attributes"], *job.multi_value_attributes]))
    if "attribute_mappings" in defaults:
        if job.attribute_mappings:
            merged = list(defaults["attribute_mappings"])
            for item in job.attribute_mappings:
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
            job.attribute_mappings = merged
        else:
            job.attribute_mappings = list(defaults["attribute_mappings"])


def _resolve_job_definition(config: AppConfig, job: JobConfig, object_type: str | None) -> JobConfig:
    standard, parent_override_name = _resolve_standard_definition(config, job.type)
    override, has_specific_override = _resolve_override(config, job, object_type, parent_override_name)
    override = _effective_override(config, job.type, object_type, standard.standard_type_name, parent_override_name, override)
    single_attributes = list(dict.fromkeys([*standard.single_attributes, *override.custom_single_attributes, *job.single_attributes]))
    repeat_attributes = list(dict.fromkeys([*standard.repeat_attributes, *override.custom_repeat_attributes, *job.repeat_attributes]))
    if has_specific_override:
        base_excludes = override.exclude_attributes or standard.exclude_attributes
        base_mappings = override.attribute_mappings or standard.attribute_mappings
        exclude_attributes = list(dict.fromkeys([*base_excludes, *job.exclude_attributes]))
        attribute_mappings = _merge_mapping_overrides(base_mappings, job.attribute_mappings)
    else:
        exclude_attributes = list(dict.fromkeys([*standard.exclude_attributes, *job.exclude_attributes]))
        attribute_mappings = _merge_mapping_overrides(standard.attribute_mappings, job.attribute_mappings)
    multi_value_attributes = list(dict.fromkeys([*repeat_attributes, *job.multi_value_attributes]))
    return replace(
        job,
        object_type=object_type or job.object_type,
        single_attributes=single_attributes,
        repeat_attributes=repeat_attributes,
        exclude_attributes=exclude_attributes,
        multi_value_attributes=multi_value_attributes,
        attribute_mappings=attribute_mappings,
    )


def _resolve_standard_definition(config: AppConfig, job_type: str) -> tuple[StandardDefinition, str | None]:
    standard = config.standard_definitions.get(job_type, StandardDefinition())
    parent_override_name = None
    for object_type, override in config.type_overrides.get(job_type, {}).items():
        if override.use_as_parent:
            parent_override_name = object_type
            break
    return standard, parent_override_name


def _effective_override(
    config: AppConfig,
    job_type: str,
    object_type: str | None,
    standard_type_name: str | None,
    parent_override_name: str | None,
    override: OverrideDefinition,
) -> OverrideDefinition:
    if not object_type or not parent_override_name or object_type in {parent_override_name, standard_type_name}:
        return override
    parent_override = config.type_overrides.get(job_type, {}).get(parent_override_name)
    if parent_override is None:
        return override
    parent_mappings = parent_override.attribute_mappings
    child_mappings = _align_mapping_names_to_parent(parent_mappings, override.attribute_mappings)
    return OverrideDefinition(
        custom_single_attributes=list(dict.fromkeys([*parent_override.custom_single_attributes, *override.custom_single_attributes])),
        custom_repeat_attributes=list(dict.fromkeys([*parent_override.custom_repeat_attributes, *override.custom_repeat_attributes])),
        exclude_attributes=list(override.exclude_attributes or parent_override.exclude_attributes),
        attribute_mappings=list(child_mappings or parent_mappings),
        target_only_attributes=list(override.target_only_attributes or parent_override.target_only_attributes),
        use_as_parent=override.use_as_parent,
    )


def _resolve_override(config: AppConfig, job: JobConfig, object_type: str | None, parent_override_name: str | None) -> tuple[OverrideDefinition, bool]:
    if object_type:
        type_override = config.type_overrides.get(job.type, {}).get(object_type)
        if type_override is not None:
            return type_override, True
    job_override = config.job_overrides.get(job.name)
    if job_override is not None:
        return job_override, True
    return OverrideDefinition(), False


def _merge_mapping_overrides(base: list[dict], override: list[dict]) -> list[dict]:
    merged = list(base)
    for item in override:
        source = item.get("source")
        if source:
            merged = [existing for existing in merged if existing.get("source") != source]
        merged.append(item)
    return merged


def _align_mapping_names_to_parent(parent_mappings: list[dict], child_mappings: list[dict]) -> list[dict]:
    if not parent_mappings or not child_mappings:
        return list(child_mappings)
    parent_names_by_source = {
        item.get("source"): item.get("name")
        for item in parent_mappings
        if item.get("source") and item.get("name")
    }
    normalized: list[dict] = []
    for item in child_mappings:
        updated = dict(item)
        parent_name = parent_names_by_source.get(item.get("source"))
        if parent_name:
            updated["name"] = parent_name
        normalized.append(updated)
    return normalized


def _resolve_object_type_from_filename(stem: str) -> str | None:
    lowered = stem.lower()
    for marker in ("_source_", "_target_"):
        if marker not in lowered:
            continue
        resolved = stem[lowered.index(marker) + len(marker):]
        return resolved or None
    return None

