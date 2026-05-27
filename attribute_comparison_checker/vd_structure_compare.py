from __future__ import annotations

from pathlib import Path

from attribute_comparison_checker.csv_loader import load_csv_into_duckdb, load_duckdb_rows
from attribute_comparison_checker.duckdb_loader import create_connection, fetch_column_names, quote_identifier
from attribute_comparison_checker.models import AttributeSummaryRecord, ErrorRecord, IdCorrMaps, JobArtifacts, JobConfig, ResultRecord
from attribute_comparison_checker.normalizer import values_equal


def run_vd_structure_compare(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config) -> JobArtifacts:
    artifacts = JobArtifacts()
    connection = create_connection()
    try:
        load_csv_into_duckdb(connection, "source_vd", source_path)
        load_csv_into_duckdb(connection, "target_vd", target_path)
        _register_revision_mapping(connection, idcorr)
        _create_vd_match_tables(connection)
        for row in _find_missing_root_mappings(connection):
            artifacts.errors.append(ErrorRecord(job.name, "ROOT_REVISION_MAPPING_NOT_FOUND", "root component_idのRevisionマッピングが存在しない", source_id=row["source_root_revision"]))
        for row in _find_missing_target_roots(connection):
            artifacts.errors.append(ErrorRecord(job.name, "TARGET_ROOT_VD_NOT_FOUND", "対応するtarget rootが存在しない", source_id=row["source_root_revision"], target_id=row["target_root_revision"]))
        component_mapping_errors: set[str] = set()
        source_items = _load_vd_index(connection, "source_vd_matched", "source_root_revision")
        target_items = _load_vd_index(connection, "target_vd_matched", "source_root_revision")
        source_columns = fetch_column_names(connection, "source_vd")
        target_columns = fetch_column_names(connection, "target_vd")
        excluded = {"r_object_id", "parent_id", "parent_name", "order_no"}
        attributes = sorted((set(source_columns) & set(target_columns)) - excluded)
        all_keys = sorted(set(source_items) | set(target_items))
        for key in all_keys:
            source_item = source_items.get(key)
            target_item = target_items.get(key)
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
                        if not source_item.get("mapped_component_id"):
                            if left not in component_mapping_errors:
                                artifacts.errors.append(ErrorRecord(job.name, "COMPONENT_REVISION_MAPPING_NOT_FOUND", "component_idのRevisionマッピングが存在しない", source_id=left))
                                component_mapping_errors.add(left)
                            diff_attributes.append(attr)
                            summary.diff_count += 1
                            continue
                        if source_item["mapped_component_id"] != right:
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
    finally:
        connection.close()
    return artifacts


def _register_revision_mapping(connection, idcorr: IdCorrMaps) -> None:
    connection.execute("create or replace temp table revision_idcorr (source_id varchar, target_id varchar)")
    rows = [(source_id, target_id) for source_id, target_id in idcorr.by_type.get("Revision", {}).items()]
    if rows:
        connection.executemany("insert into revision_idcorr values (?, ?)", rows)


def _create_vd_match_tables(connection) -> None:
    connection.execute(
        """
        create or replace temp table source_vd_roots as
        select
            parent_id as source_parent_id,
            component_id as source_root_revision,
            ric.target_id as target_root_revision
        from source_vd sv
        left join revision_idcorr ric on ric.source_id = sv.component_id
        where coalesce(order_no, '') = '0'
        """
    )
    connection.execute(
        """
        create or replace temp table target_vd_roots as
        select
            parent_id as target_parent_id,
            component_id as target_root_revision
        from target_vd
        where coalesce(order_no, '') = '0'
        """
    )
    connection.execute(
        """
        create or replace temp table matched_vd_roots as
        select
            svr.source_parent_id,
            svr.source_root_revision,
            svr.target_root_revision,
            tvr.target_parent_id
        from source_vd_roots svr
        inner join target_vd_roots tvr
            on tvr.target_root_revision = svr.target_root_revision
        where coalesce(svr.target_root_revision, '') <> ''
        """
    )
    connection.execute(
        """
        create or replace temp table source_vd_matched as
        with source_ranked as (
            select
                mvr.source_root_revision,
                sv.*,
                row_number() over (
                    partition by mvr.source_root_revision
                    order by try_cast(nullif(sv.order_no, '') as integer), sv.component_id, sv.r_object_id
                ) as sort_seq,
                ric.target_id as mapped_component_id
            from matched_vd_roots mvr
            inner join source_vd sv on sv.parent_id = mvr.source_parent_id
            left join revision_idcorr ric on ric.source_id = sv.component_id
        )
        select * from source_ranked
        """
    )
    connection.execute(
        """
        create or replace temp table target_vd_matched as
        with target_ranked as (
            select
                mvr.source_root_revision,
                tv.*,
                row_number() over (
                    partition by mvr.source_root_revision
                    order by try_cast(nullif(tv.order_no, '') as integer), tv.component_id, tv.r_object_id
                ) as sort_seq
            from matched_vd_roots mvr
            inner join target_vd tv on tv.parent_id = mvr.target_parent_id
        )
        select * from target_ranked
        """
    )


def _find_missing_root_mappings(connection) -> list[dict[str, str]]:
    return load_duckdb_rows(
        connection,
        """
        select source_root_revision
        from source_vd_roots
        where coalesce(target_root_revision, '') = ''
        """,
    )


def _find_missing_target_roots(connection) -> list[dict[str, str]]:
    return load_duckdb_rows(
        connection,
        """
        select svr.source_root_revision, svr.target_root_revision
        from source_vd_roots svr
        left join target_vd_roots tvr
            on tvr.target_root_revision = svr.target_root_revision
        where coalesce(svr.target_root_revision, '') <> ''
          and tvr.target_parent_id is null
        """,
    )


def _load_vd_index(connection, table_name: str, root_column: str) -> dict[tuple[str, str], dict[str, str]]:
    rows = load_duckdb_rows(connection, f"select * from {quote_identifier(table_name)}")
    indexed: dict[tuple[str, str], dict[str, str]] = {}
    for row in rows:
        key = (row[root_column], row.get("sort_seq", ""))
        indexed[key] = row
    return indexed
