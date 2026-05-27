from __future__ import annotations

from pathlib import Path

from attribute_comparison_checker.csv_loader import load_csv_into_duckdb, load_duckdb_rows
from attribute_comparison_checker.duckdb_loader import create_connection
from attribute_comparison_checker.models import AttributeSummaryRecord, ErrorRecord, IdCorrMaps, JobArtifacts, JobConfig, ResultRecord
from attribute_comparison_checker.normalizer import values_equal


def run_content_compare(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config) -> JobArtifacts:
    artifacts = JobArtifacts()
    connection = create_connection()
    load_csv_into_duckdb(connection, "source_content", source_path)
    load_csv_into_duckdb(connection, "target_content", target_path)
    source_rows = load_duckdb_rows(connection, "select * from source_content")
    target_rows = load_duckdb_rows(connection, "select * from target_content")
    revision_map = idcorr.by_type.get("Revision", {})
    source_by_key, source_duplicates = _expand_rows(source_rows, True, revision_map)
    target_by_key, target_duplicates = _expand_rows(target_rows, False, idcorr.reverse_by_type.get("Revision", {}))
    for key in source_duplicates:
        artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_SOURCE_CONTENT_KEY", "source側Content比較キーが重複", source_id=key[0], details={"rendition": key[1]}))
    for key in target_duplicates:
        artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_TARGET_CONTENT_KEY", "target側Content比較キーが重複", target_id=key[0], details={"rendition": key[1]}))
    source_parent_ids = {row["source_parent_id"] for row in source_by_key.values()}
    target_parent_ids = {row["target_parent_id"] for row in target_by_key.values()}
    for source_id, target_id in revision_map.items():
        if source_id not in source_parent_ids:
            artifacts.errors.append(ErrorRecord(job.name, "SOURCE_REVISION_CONTENT_MISSING", "idcorr Revisionのsource_idに対応するContentが存在しない", source_id=source_id, target_id=target_id))
        if target_id not in target_parent_ids:
            artifacts.errors.append(ErrorRecord(job.name, "TARGET_REVISION_CONTENT_MISSING", "idcorr Revisionのtarget_idに対応するContentが存在しない", source_id=source_id, target_id=target_id))
    attributes = _content_attributes(source_rows, target_rows)
    all_keys = sorted(set(source_by_key) | set(target_by_key))
    for key in all_keys:
        source_row = source_by_key.get(key)
        target_row = target_by_key.get(key)
        if source_row and target_row:
            diff_attributes = []
            source_values = {}
            target_values = {}
            for attr in attributes:
                left = source_row.get(attr, "")
                right = target_row.get(attr, "")
                source_values[attr] = left
                target_values[attr] = right
                summary = artifacts.attribute_summary.setdefault(attr, AttributeSummaryRecord(attr, "normal"))
                summary.compared_count += 1
                if not values_equal(left, right, False, normalize_config):
                    diff_attributes.append(attr)
                    summary.diff_count += 1
            artifacts.results.append(ResultRecord(job.name, "MATCH" if not diff_attributes else "DIFF", source_row["r_object_id"], target_row["r_object_id"], source_values, target_values, diff_attributes))
        elif source_row:
            artifacts.results.append(ResultRecord(job.name, "SOURCE_ONLY", source_row["r_object_id"], "", source_row, {}, []))
        elif target_row:
            artifacts.results.append(ResultRecord(job.name, "TARGET_ONLY", "", target_row["r_object_id"], {}, target_row, []))
    connection.close()
    return artifacts


def _expand_rows(rows: list[dict[str, str]], is_source: bool, revision_map: dict[str, str]) -> tuple[dict[tuple[str, str], dict[str, str]], set[tuple[str, str]]]:
    indexed: dict[tuple[str, str], dict[str, str]] = {}
    duplicates: set[tuple[str, str]] = set()
    for row in rows:
        parent_ids = [item.strip() for item in row.get("parent_id", "").split("|") if item.strip()]
        rendition = row.get("rendition", "")
        for parent_id in parent_ids:
            if parent_id not in revision_map:
                continue
            key = (parent_id if is_source else revision_map[parent_id], rendition)
            normalized = dict(row)
            normalized["source_parent_id" if is_source else "target_parent_id"] = parent_id
            if key in indexed:
                duplicates.add(key)
                continue
            indexed[key] = normalized
    return indexed, duplicates


def _content_attributes(source_rows: list[dict[str, str]], target_rows: list[dict[str, str]]) -> list[str]:
    source_cols = set(source_rows[0].keys()) if source_rows else set()
    target_cols = set(target_rows[0].keys()) if target_rows else set()
    excluded = {"r_object_id", "parent_id", "rendition"}
    return sorted((source_cols & target_cols) - excluded)
