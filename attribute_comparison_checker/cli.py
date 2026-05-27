from __future__ import annotations

import argparse
from pathlib import Path

from attribute_comparison_checker.config_loader import load_config
from attribute_comparison_checker.content_compare import run_content_compare
from attribute_comparison_checker.idcorr_loader import load_idcorr
from attribute_comparison_checker.result_writer import write_job_outputs
from attribute_comparison_checker.standard_compare import run_standard_compare
from attribute_comparison_checker.vd_structure_compare import run_vd_structure_compare


DEFAULT_DOCUMENT_MAPPINGS = [
    {"name": "legacy_object_id", "source": "r_object_id", "target": "att_legacy_object_id_2026"},
    {"name": "legacy_modify_date", "source": "r_modify_date", "target": "att_legacy_modify_date_2026"},
    {"name": "legacy_create_date", "source": "r_creation_date", "target": "att_legacy_create_date_2026"},
    {"name": "legacy_modifier", "source": "r_modifier", "target": "att_legacy_modifier_2026"},
]

DEFAULT_DOCUMENT_EXCLUDES = [
    "r_creation_date", "r_modify_date", "r_access_date", "r_lock_owner", "r_lock_date", "r_lock_machine", "i_is_deleted", "i_vstamp",
    "i_folder_id", "i_contents_id", "i_cabinet_id", "i_antecedent_id", "i_chronicle_id", "r_policy_id", "r_alias_set_id", "i_retainer_id",
]

DEFAULT_FOLDER_LIKE_EXCLUDES = [
    "r_object_id", "r_creation_date", "r_modify_date", "r_access_date", "r_lock_owner", "r_lock_date", "r_lock_machine", "i_vstamp",
    "i_folder_id", "i_contents_id", "i_cabinet_id", "i_antecedent_id", "i_chronicle_id", "r_policy_id", "r_alias_set_id", "i_retainer_id",
]

DEFAULT_MULTI_VALUE_ATTRIBUTES = [
    "r_version_label", "authors", "keywords", "r_composite_id", "r_composite_label", "r_component_label", "r_order_no", "r_aspect_name",
    "a_effective_date", "a_effective_flag", "a_effective_label", "a_expiration_date", "a_extended_properties", "a_publish_formats",
    "att_indication", "att_study_phase", "att_dosage_form", "att_route", "att_species",
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Attribute comparison tool")
    parser.add_argument("-c", "--config", default="compare_config.yaml")
    args = parser.parse_args()
    config = load_config(args.config)
    idcorr = load_idcorr(config.idcorr)
    for job in config.comparison_jobs:
        if not job.enabled:
            continue
        artifacts = _run_job(config.root_dir, job, idcorr, config.global_config.normalize)
        write_job_outputs(config.output.base_dir, job.name, artifacts, config.output.display_mode)
    return 0


def _run_job(root_dir: Path, job, idcorr, normalize_config):
    if job.type == "document":
        return _run_document_job(root_dir, job, idcorr, normalize_config)
    if job.type in {"cabinet", "folder"}:
        job.exclude_attributes = list(dict.fromkeys([*DEFAULT_FOLDER_LIKE_EXCLUDES, *job.exclude_attributes]))
        return run_standard_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "content":
        return run_content_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    if job.type == "vd_structure":
        return run_vd_structure_compare(job, (root_dir / job.source).resolve(), (root_dir / job.target).resolve(), idcorr, normalize_config)
    raise ValueError(f"Unsupported job type: {job.type}")


def _run_document_job(root_dir: Path, job, idcorr, normalize_config):
    from attribute_comparison_checker.models import JobArtifacts

    source_dir = (root_dir / job.source_dir).resolve()
    target_dir = (root_dir / job.target_dir).resolve()
    artifacts = JobArtifacts()
    base_name = job.name
    job.attribute_mappings = job.attribute_mappings or list(DEFAULT_DOCUMENT_MAPPINGS)
    job.exclude_attributes = list(dict.fromkeys([*DEFAULT_DOCUMENT_EXCLUDES, *job.exclude_attributes]))
    job.multi_value_attributes = list(dict.fromkeys([*DEFAULT_MULTI_VALUE_ATTRIBUTES, "att_link_*", *job.multi_value_attributes]))
    for source_file in sorted(source_dir.glob("*.csv")):
        target_file = target_dir / source_file.name
        if not target_file.exists():
            continue
        file_job = job
        file_job.name = f"{base_name}_{source_file.stem}"
        partial = run_standard_compare(file_job, source_file, target_file, idcorr, normalize_config)
        artifacts.results.extend(partial.results)
        artifacts.errors.extend(partial.errors)
        for key, value in partial.attribute_summary.items():
            summary = artifacts.attribute_summary.setdefault(key, value)
            if summary is not value:
                summary.compared_count += value.compared_count
                summary.diff_count += value.diff_count
    job.name = base_name
    return artifacts
