from __future__ import annotations

import argparse
import re
import sys
from dataclasses import replace
from pathlib import Path
from time import perf_counter
from typing import Callable

from attribute_comparison_checker.config_loader import load_config
from attribute_comparison_checker.content_compare import run_content_compare
from attribute_comparison_checker.idcorr_loader import load_idcorr
from attribute_comparison_checker.result_writer import write_job_outputs, write_overall_outputs
from attribute_comparison_checker.snapshot_structure_compare import run_snapshot_structure_compare
from attribute_comparison_checker.standard_compare import run_standard_compare
from attribute_comparison_checker.vd_structure_compare import run_vd_structure_compare
from attribute_comparison_checker.version import __version__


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
    "attribute_mappings": DEFAULT_DOCUMENT_MAPPINGS,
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
        artifacts = _run_job(config.root_dir, job, idcorr, config.global_config.normalize, config.defaults_by_job_type)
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


def _run_job(root_dir: Path, job, idcorr, normalize_config, defaults_by_job_type):
    _merge_job_defaults(job, defaults_by_job_type.get(job.type, {}))
    if job.type == "document":
        return _run_multi_file_standard_job(root_dir, job, idcorr, normalize_config, DEFAULT_DOCUMENT_OPTIONS, "same_name")
    if job.type in {"cabinet", "folder"}:
        _merge_job_defaults(job, DEFAULT_FOLDER_LIKE_OPTIONS)
        if job.source_dir and job.target_dir:
            return _run_multi_file_standard_job(root_dir, job, idcorr, normalize_config, None, "source_target_name")
        return run_standard_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "content":
        return run_content_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "vd_structure":
        return run_vd_structure_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type in {"d2snapshot", "snapshot"}:
        return run_standard_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "snapshot_structure":
        return run_snapshot_structure_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    raise ValueError(f"Unsupported job type: {job.type}")


def _run_multi_file_standard_job(root_dir: Path, job, idcorr, normalize_config, defaults: dict | None, match_mode: str):
    from attribute_comparison_checker.models import JobArtifacts

    source_dir = (root_dir / job.source_dir).resolve()
    target_dir = (root_dir / job.target_dir).resolve()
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
    for source_file in source_candidates:
        target_file = target_files.get(_multi_file_match_key(source_file.stem, match_mode))
        if target_file is None or not target_file.exists():
            continue
        file_job = replace(job, name=f"{base_name}_{source_file.stem}", options=dict(job.options))
        file_job.options["scope_idcorr_to_current_file"] = True
        partial = run_standard_compare(file_job, source_file, target_file, idcorr, normalize_config)
        artifacts.results.extend(partial.results)
        artifacts.errors.extend(partial.errors)
        for key, value in partial.attribute_summary.items():
            summary = artifacts.attribute_summary.setdefault(key, value)
            if summary is not value:
                summary.compared_count += value.compared_count
                summary.diff_count += value.diff_count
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
