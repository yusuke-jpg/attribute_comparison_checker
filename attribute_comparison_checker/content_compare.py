from __future__ import annotations

from pathlib import Path

from attribute_comparison_checker.csv_loader import load_csv_into_duckdb, load_duckdb_rows
from attribute_comparison_checker.duckdb_loader import create_connection, fetch_column_names, quote_identifier
from attribute_comparison_checker.models import AttributeSummaryRecord, ErrorRecord, IdCorrMaps, JobArtifacts, JobConfig, ResultRecord
from attribute_comparison_checker.normalizer import values_equal


def run_content_compare(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config) -> JobArtifacts:
    artifacts = JobArtifacts()
    connection = create_connection()
    try:
        load_csv_into_duckdb(connection, "source_content", source_path)
        load_csv_into_duckdb(connection, "target_content", target_path)
        _register_revision_mapping(connection, idcorr)
        _create_expanded_tables(connection)
        source_by_key = _load_content_index(connection, "source_content_expanded", "source_parent_id")
        target_by_key = _load_content_index(connection, "target_content_expanded", "source_parent_id")
        for key in _find_duplicate_keys(connection, "source_content_expanded", "source_parent_id"):
            artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_SOURCE_CONTENT_KEY", "source側Content比較キーが重複", source_id=key[0], details={"rendition": key[1]}))
        for key in _find_duplicate_keys(connection, "target_content_expanded", "target_parent_id"):
            artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_TARGET_CONTENT_KEY", "target側Content比較キーが重複", target_id=key[0], details={"rendition": key[1]}))
        for row in _find_missing_revision_content(connection):
            if row["missing_side"] == "source":
                artifacts.errors.append(ErrorRecord(job.name, "SOURCE_REVISION_CONTENT_MISSING", "idcorr Revisionのsource_idに対応するContentが存在しない", source_id=row["source_id"], target_id=row["target_id"]))
            else:
                artifacts.errors.append(ErrorRecord(job.name, "TARGET_REVISION_CONTENT_MISSING", "idcorr Revisionのtarget_idに対応するContentが存在しない", source_id=row["source_id"], target_id=row["target_id"]))
        attributes = _content_attributes(
            fetch_column_names(connection, "source_content"),
            fetch_column_names(connection, "target_content"),
        )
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
    finally:
        connection.close()
    return artifacts


def _register_revision_mapping(connection, idcorr: IdCorrMaps) -> None:
    connection.execute("create or replace temp table revision_idcorr (source_id varchar, target_id varchar)")
    rows = [(source_id, target_id) for source_id, target_id in idcorr.by_type.get("Revision", {}).items()]
    if rows:
        connection.executemany("insert into revision_idcorr values (?, ?)", rows)


def _create_expanded_tables(connection) -> None:
    connection.execute(
        """
        create or replace temp table source_content_expanded as
        with expanded as (
            select
                sc.*,
                trim(parent_item.parent_id) as source_parent_id
            from source_content sc,
            unnest(string_split(coalesce(sc.parent_id, ''), '|')) as parent_item(parent_id)
        )
        select
            e.*,
            ric.target_id as target_parent_id
        from expanded e
        inner join revision_idcorr ric on ric.source_id = e.source_parent_id
        where e.source_parent_id <> ''
        """
    )
    connection.execute(
        """
        create or replace temp table target_content_expanded as
        with expanded as (
            select
                tc.*,
                trim(parent_item.parent_id) as target_parent_id
            from target_content tc,
            unnest(string_split(coalesce(tc.parent_id, ''), '|')) as parent_item(parent_id)
        )
        select
            e.*,
            ric.source_id as source_parent_id
        from expanded e
        inner join revision_idcorr ric on ric.target_id = e.target_parent_id
        where e.target_parent_id <> ''
        """
    )


def _load_content_index(connection, table_name: str, parent_column: str) -> dict[tuple[str, str], dict[str, str]]:
    rows = load_duckdb_rows(connection, f"select * from {quote_identifier(table_name)}")
    indexed: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (row[parent_column], row.get("rendition", ""))
        if key not in indexed:
            indexed[key] = row
    return indexed


def _find_duplicate_keys(connection, table_name: str, parent_column: str) -> list[tuple[str, str]]:
    rows = load_duckdb_rows(
        connection,
        f"""
        select {quote_identifier(parent_column)} as parent_id, rendition
        from {quote_identifier(table_name)}
        group by 1, 2
        having count(*) > 1
        """,
    )
    return [(row["parent_id"], row.get("rendition", "")) for row in rows]


def _find_missing_revision_content(connection) -> list[dict[str, str]]:
    return load_duckdb_rows(
        connection,
        """
        select 'source' as missing_side, ric.source_id, ric.target_id
        from revision_idcorr ric
        left join (select distinct source_parent_id from source_content_expanded) sce
            on sce.source_parent_id = ric.source_id
        where sce.source_parent_id is null
        union all
        select 'target' as missing_side, ric.source_id, ric.target_id
        from revision_idcorr ric
        left join (select distinct target_parent_id from target_content_expanded) tce
            on tce.target_parent_id = ric.target_id
        where tce.target_parent_id is null
        """,
    )


def _content_attributes(source_columns: list[str], target_columns: list[str]) -> list[str]:
    source_cols = set(source_columns)
    target_cols = set(target_columns)
    excluded = {"r_object_id", "parent_id", "rendition"}
    return sorted((source_cols & target_cols) - excluded)
