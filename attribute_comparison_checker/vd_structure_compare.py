from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from attribute_comparison_checker.csv_loader import load_csv_into_duckdb, load_duckdb_rows
from attribute_comparison_checker.duckdb_loader import create_connection
from attribute_comparison_checker.models import AttributeSummaryRecord, ErrorRecord, IdCorrMaps, JobArtifacts, JobConfig, ResultRecord
from attribute_comparison_checker.normalizer import values_equal


def run_vd_structure_compare(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config) -> JobArtifacts:
    artifacts = JobArtifacts()
    connection = create_connection()
    load_csv_into_duckdb(connection, "source_vd", source_path)
    load_csv_into_duckdb(connection, "target_vd", target_path)
    source_rows = load_duckdb_rows(connection, "select * from source_vd")
    target_rows = load_duckdb_rows(connection, "select * from target_vd")
    revision_map = idcorr.by_type.get("Revision", {})
    source_groups = _group_by_parent(source_rows)
    target_groups = _group_by_parent(target_rows)
    source_roots = [row for row in source_rows if row.get("order_no") == "0"]
    excluded = {"r_object_id", "parent_id", "parent_name", "order_no"}
    attributes = sorted((set(source_rows[0].keys()) & set(target_rows[0].keys())) - excluded) if source_rows and target_rows else []
    for source_root in source_roots:
        source_root_revision = source_root.get("component_id", "")
        target_root_revision = revision_map.get(source_root_revision)
        if not target_root_revision:
            artifacts.errors.append(ErrorRecord(job.name, "ROOT_REVISION_MAPPING_NOT_FOUND", "root component_idのRevisionマッピングが存在しない", source_id=source_root_revision))
            continue
        target_root = next((row for row in target_rows if row.get("order_no") == "0" and row.get("component_id") == target_root_revision), None)
        if target_root is None:
            artifacts.errors.append(ErrorRecord(job.name, "TARGET_ROOT_VD_NOT_FOUND", "対応するtarget rootが存在しない", source_id=source_root_revision, target_id=target_root_revision))
            continue
        source_items = sorted(source_groups[source_root["parent_id"]], key=lambda row: _order_value(row.get("order_no", "")))
        target_items = sorted(target_groups[target_root["parent_id"]], key=lambda row: _order_value(row.get("order_no", "")))
        max_len = max(len(source_items), len(target_items))
        for idx in range(max_len):
            source_item = source_items[idx] if idx < len(source_items) else None
            target_item = target_items[idx] if idx < len(target_items) else None
            if source_item and target_item:
                diff_attributes = []
                source_values = {}
                target_values = {}
                for attr in attributes:
                    left = source_item.get(attr, "")
                    right = target_item.get(attr, "")
                    source_values[attr] = left
                    target_values[attr] = right
                    compare_type = "mapped_id" if attr == "component_id" else "normal"
                    summary = artifacts.attribute_summary.setdefault(attr, AttributeSummaryRecord(attr, compare_type))
                    summary.compared_count += 1
                    if attr == "component_id":
                        mapped_component = revision_map.get(left)
                        if not mapped_component:
                            artifacts.errors.append(ErrorRecord(job.name, "COMPONENT_REVISION_MAPPING_NOT_FOUND", "component_idのRevisionマッピングが存在しない", source_id=left))
                            diff_attributes.append(attr)
                            summary.diff_count += 1
                            continue
                        if mapped_component != right:
                            diff_attributes.append(attr)
                            summary.diff_count += 1
                    elif not values_equal(left, right, False, normalize_config):
                        diff_attributes.append(attr)
                        summary.diff_count += 1
                artifacts.results.append(ResultRecord(job.name, "MATCH" if not diff_attributes else "DIFF", source_item.get("component_id", ""), target_item.get("component_id", ""), source_values, target_values, diff_attributes))
            elif source_item:
                artifacts.results.append(ResultRecord(job.name, "SOURCE_ONLY", source_item.get("component_id", ""), "", source_item, {}, []))
            elif target_item:
                artifacts.results.append(ResultRecord(job.name, "TARGET_ONLY", "", target_item.get("component_id", ""), {}, target_item, []))
    connection.close()
    return artifacts


def _group_by_parent(rows: list[dict[str, str]]) -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row.get("parent_id", "")].append(row)
    return grouped


def _order_value(raw: str) -> int:
    try:
        return int(raw)
    except ValueError:
        return 0
