from __future__ import annotations

from pathlib import Path

from attribute_comparison_checker.csv_loader import load_csv_into_duckdb, load_duckdb_rows
from attribute_comparison_checker.duckdb_loader import create_connection, fetch_column_names, quote_identifier
from attribute_comparison_checker.models import AttributeSummaryRecord, ErrorRecord, IdCorrMaps, JobArtifacts, JobConfig, ResultRecord
from attribute_comparison_checker.normalizer import values_equal


def run_standard_compare(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config) -> JobArtifacts:
    artifacts = JobArtifacts()
    connection = create_connection()
    load_csv_into_duckdb(connection, "source_csv", source_path)
    load_csv_into_duckdb(connection, "target_csv", target_path)
    source_rows = load_duckdb_rows(connection, "select * from source_csv")
    target_rows = load_duckdb_rows(connection, "select * from target_csv")
    source_index = {row.get("r_object_id", ""): row for row in source_rows if row.get("r_object_id", "")}
    target_index = {row.get("r_object_id", ""): row for row in target_rows if row.get("r_object_id", "")}
    source_duplicates = _find_duplicates(connection, "source_csv", "r_object_id")
    target_duplicates = _find_duplicates(connection, "target_csv", "r_object_id")
    for duplicate_id in source_duplicates:
        artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_SOURCE_ID", "source CSVでIDが重複", source_id=duplicate_id))
    for duplicate_id in target_duplicates:
        artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_TARGET_ID", "target CSVでIDが重複", target_id=duplicate_id))
    id_type = "Revision" if job.type == "document" else "Folder"
    mappings = idcorr.by_type.get(id_type, {})
    compare_pairs = _build_compare_pairs(job, fetch_column_names(connection, "source_csv"), fetch_column_names(connection, "target_csv"))
    attributes = _resolve_attributes(job, compare_pairs)
    for source_id, target_id in mappings.items():
        source_row = source_index.get(source_id)
        target_row = target_index.get(target_id)
        if source_row is None:
            artifacts.errors.append(ErrorRecord(job.name, "SOURCE_ID_NOT_FOUND", "idcorrの移行前IDがsource CSVに存在しない", source_id=source_id, target_id=target_id))
            continue
        if target_row is None:
            artifacts.errors.append(ErrorRecord(job.name, "TARGET_ID_NOT_FOUND", "idcorrの移行後IDがtarget CSVに存在しない", source_id=source_id, target_id=target_id))
            continue
        result = _compare_rows(job, source_id, target_id, source_row, target_row, attributes, normalize_config, artifacts)
        artifacts.results.append(result)
    mapped_targets = set(mappings.values())
    mapped_sources = set(mappings.keys())
    for source_id, row in source_index.items():
        if source_id not in mapped_sources:
            artifacts.results.append(ResultRecord(job.name, "SOURCE_ONLY", source_id, "", row, {}, []))
    for target_id, row in target_index.items():
        if target_id not in mapped_targets:
            artifacts.results.append(ResultRecord(job.name, "TARGET_ONLY", "", target_id, {}, row, []))
    connection.close()
    return artifacts


def _find_duplicates(connection, table_name: str, id_column: str) -> set[str]:
    rows = load_duckdb_rows(
        connection,
        f"""
        select {quote_identifier(id_column)} as object_id
        from {quote_identifier(table_name)}
        where coalesce({quote_identifier(id_column)}, '') <> ''
        group by 1
        having count(*) > 1
        """,
    )
    return {row["object_id"] for row in rows}


def _build_compare_pairs(job: JobConfig, source_columns: list[str], target_columns: list[str]) -> dict[str, tuple[str, str]]:
    source_cols = set(source_columns)
    target_cols = set(target_columns)
    mapping_pairs: dict[str, tuple[str, str]] = {}
    mapped_source_cols = set()
    mapped_target_cols = set()
    for mapping in job.attribute_mappings:
        name = mapping.get("name") or mapping.get("logical_name") or mapping.get("source") or mapping.get("target")
        source_attr = mapping["source"]
        target_attr = mapping["target"]
        mapping_pairs[name] = (source_attr, target_attr)
        mapped_source_cols.add(source_attr)
        mapped_target_cols.add(target_attr)
    for common in sorted(source_cols & target_cols):
        if common in mapped_source_cols or common in mapped_target_cols:
            continue
        mapping_pairs[common] = (common, common)
    return mapping_pairs


def _resolve_attributes(job: JobConfig, compare_pairs: dict[str, tuple[str, str]]):
    excluded = set(job.exclude_attributes)
    return {name: pair for name, pair in compare_pairs.items() if name not in excluded and pair[0] not in excluded and pair[1] not in excluded}


def _compare_rows(job, source_id, target_id, source_row, target_row, attributes, normalize_config, artifacts):
    diff_attributes: list[str] = []
    source_values: dict[str, str] = {}
    target_values: dict[str, str] = {}
    multi_value_set = set(job.multi_value_attributes)
    for logical_name, (source_attr, target_attr) in attributes.items():
        if source_attr not in source_row or target_attr not in target_row:
            artifacts.errors.append(ErrorRecord(job.name, "ATTRIBUTE_COLUMN_MISSING", "必要な属性列がCSVに存在しない", source_id=source_id, target_id=target_id, details={"attribute": logical_name}))
            continue
        left = source_row.get(source_attr, "")
        right = target_row.get(target_attr, "")
        source_values[logical_name] = left
        target_values[logical_name] = right
        compare_type = "multi_value" if _is_multi_value(source_attr, multi_value_set) or _is_multi_value(target_attr, multi_value_set) else "normal"
        summary = artifacts.attribute_summary.setdefault(logical_name, AttributeSummaryRecord(logical_name, compare_type))
        summary.compared_count += 1
        if not values_equal(left, right, compare_type == "multi_value", normalize_config):
            diff_attributes.append(logical_name)
            summary.diff_count += 1
    result_type = "MATCH" if not diff_attributes else "DIFF"
    return ResultRecord(job.name, result_type, source_id, target_id, source_values, target_values, diff_attributes)


def _is_multi_value(attribute: str, configured: set[str]) -> bool:
    if attribute in configured:
        return True
    return any(pattern.endswith("*") and attribute.startswith(pattern[:-1]) for pattern in configured)
