from __future__ import annotations

from pathlib import Path

from app.csv_loader import load_csv_into_duckdb, load_duckdb_rows
from app.duckdb_loader import create_connection, fetch_column_names, quote_identifier
from app.models import AttributeSummaryRecord, ErrorRecord, IdCorrMaps, JobArtifacts, JobConfig, ResultRecord
from app.normalizer import normalize_scalar


def run_snapshot_structure_compare(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config) -> JobArtifacts:
    artifacts = JobArtifacts()
    connection = create_connection()
    try:
        load_csv_into_duckdb(connection, "source_snapshot_structure", source_path)
        load_csv_into_duckdb(connection, "target_snapshot_structure", target_path)
        _register_root_mapping(connection, idcorr)
        _register_revision_mapping(connection, idcorr)
        _create_snapshot_structure_match_tables(connection)
        for row in _find_missing_root_mappings(connection):
            artifacts.errors.append(
                ErrorRecord(
                    job.name,
                    "ROOT_SNAPSHOT_MAPPING_NOT_FOUND",
                    "root book_idのSnapshotマッピングが存在しない",
                    source_id=row["source_book_id"],
                    details={"attribute": "book_id", "idcorr_type": row.get("source_snapshot_type", "")},
                )
            )
        for row in _find_missing_target_roots(connection):
            artifacts.errors.append(
                ErrorRecord(
                    job.name,
                    "TARGET_ROOT_STRUCTURE_MISSING",
                    "対応するtarget rootが存在しない",
                    source_id=row["source_book_id"],
                    target_id=row["mapped_book_id"],
                    details={"attribute": "book_id", "missing_side": "target", "idcorr_type": row.get("source_snapshot_type", "")},
                )
            )

        source_items = _load_index(connection, "source_snapshot_structure_matched", "source_book_id")
        target_items = _load_index(connection, "target_snapshot_structure_matched", "source_book_id")
        source_columns = fetch_column_names(connection, "source_snapshot_structure")
        target_columns = fetch_column_names(connection, "target_snapshot_structure")
        excluded = set(job.exclude_attributes)
        compare_attributes = sorted((set(source_columns) & set(target_columns)) - {"snapshot_type"})
        compare_attributes = [attr for attr in compare_attributes if attr not in {"book_id"} and attr not in excluded]
        _create_diff_table(connection, [attr for attr in compare_attributes if attr not in {"parent_id", "component_id"}])
        diff_rows = {
            (row["source_book_id"], row["sort_seq"]): row
            for row in load_duckdb_rows(connection, "select * from snapshot_structure_diff")
        }

        all_keys = sorted(set(source_items) | set(target_items))
        missing_parent_ids: set[str] = set()
        missing_component_ids: set[str] = set()
        base_output_pairs = [(attr, attr) for attr in compare_sequence] if 'compare_sequence' in locals() else []
        for key in all_keys:
            source_item = source_items.get(key)
            target_item = target_items.get(key)
            if source_item and target_item:
                diff_attributes: list[str] = []
                source_values: dict[str, str] = {}
                target_values: dict[str, str] = {}
                diff_row = diff_rows.get(key, {})
                sql_diff_attributes = set(filter(None, diff_row.get("sql_diff_attributes", "").split("|")))
                snapshot_type = source_item.get("snapshot_type", "")
                compare_sequence = ["snapshot_type", *compare_attributes]
                if "snapshot_type" in excluded:
                    compare_sequence = [attr for attr in compare_sequence if attr != "snapshot_type"]
                output_pairs = [(attr, attr) for attr in compare_sequence]
                for attr in compare_sequence:
                    left = source_item.get(attr, "")
                    right = target_item.get(attr, "")
                    source_values[attr] = left
                    target_values[attr] = right
                    compare_type = "mapped_id" if attr in {"book_id", "parent_id", "component_id"} else "normal"
                    summary = artifacts.attribute_summary.setdefault(attr, AttributeSummaryRecord(attr, compare_type))
                    summary.compared_count += 1
                    has_diff = False
                    if attr == "snapshot_type":
                        has_diff = normalize_scalar(left) != normalize_scalar(right)
                    elif attr == "book_id":
                        has_diff = source_item.get("mapped_book_id", "") != right
                    elif attr == "parent_id":
                        mapped = source_item.get("mapped_parent_id", "")
                        if left and not mapped:
                            if left not in missing_parent_ids:
                                artifacts.errors.append(
                                    ErrorRecord(
                                        job.name,
                                        "PARENT_ID_MAPPING_NOT_FOUND",
                                        "parent_idのRevisionマッピングが存在しない",
                                        source_id=left,
                                        details={"attribute": "parent_id", "idcorr_type": "Revision"},
                                    )
                                )
                                missing_parent_ids.add(left)
                            has_diff = True
                        else:
                            has_diff = mapped != right
                    elif attr == "component_id":
                        mapped = source_item.get("mapped_component_id", "")
                        if left and not mapped:
                            if left not in missing_component_ids:
                                artifacts.errors.append(
                                    ErrorRecord(
                                        job.name,
                                        "COMPONENT_ID_MAPPING_NOT_FOUND",
                                        "component_idのRevisionマッピングが存在しない",
                                        source_id=left,
                                        details={"attribute": "component_id", "idcorr_type": "Revision"},
                                    )
                                )
                                missing_component_ids.add(left)
                            has_diff = True
                        else:
                            has_diff = mapped != right
                    else:
                        has_diff = attr in sql_diff_attributes or normalize_scalar(left) != normalize_scalar(right)
                    if has_diff:
                        diff_attributes.append(attr)
                        summary.diff_count += 1
                artifacts.results.append(
                    ResultRecord(
                        job.name,
                        "MATCH" if not diff_attributes else "DIFF",
                        source_item.get("r_object_id", ""),
                        target_item.get("r_object_id", ""),
                        source_values,
                        target_values,
                        diff_attributes,
                        output_pairs,
                    )
                )
            elif source_item:
                artifacts.errors.append(
                    ErrorRecord(
                        job.name,
                        "STRUCTURE_NODE_MISSING_ON_TARGET",
                        "対応するtarget構造ノードが存在しない",
                        source_id=source_item.get("r_object_id", ""),
                        target_id=source_item.get("mapped_book_id", ""),
                        details={
                            "missing_side": "target",
                            "book_id": source_item.get("source_book_id", ""),
                            "depth_no": source_item.get("depth_no", ""),
                            "order_no": source_item.get("order_no", ""),
                        },
                    )
                )
            elif target_item:
                artifacts.errors.append(
                    ErrorRecord(
                        job.name,
                        "STRUCTURE_NODE_MISSING_ON_SOURCE",
                        "対応するsource構造ノードが存在しない",
                        source_id=target_item.get("source_book_id", ""),
                        target_id=target_item.get("r_object_id", ""),
                        details={
                            "missing_side": "source",
                            "book_id": target_item.get("book_id", ""),
                            "depth_no": target_item.get("depth_no", ""),
                            "order_no": target_item.get("order_no", ""),
                        },
                    )
                )
    finally:
        connection.close()
    return artifacts


def _register_root_mapping(connection, idcorr: IdCorrMaps) -> None:
    connection.execute("create or replace temp table snapshot_root_idcorr (source_id varchar, target_id varchar, idcorr_type varchar)")
    rows = []
    for idcorr_type in ("D2Snapshot", "Revision"):
        rows.extend((source_id, target_id, idcorr_type) for source_id, target_id in idcorr.by_type.get(idcorr_type, {}).items())
    if rows:
        connection.executemany("insert into snapshot_root_idcorr values (?, ?, ?)", rows)


def _register_revision_mapping(connection, idcorr: IdCorrMaps) -> None:
    connection.execute("create or replace temp table revision_idcorr (source_id varchar, target_id varchar)")
    rows = [(source_id, target_id) for source_id, target_id in idcorr.by_type.get("Revision", {}).items()]
    if rows:
        connection.executemany("insert into revision_idcorr values (?, ?)", rows)


def _create_snapshot_structure_match_tables(connection) -> None:
    connection.execute(
        """
        create or replace temp table source_snapshot_roots as
        select distinct
            ss.snapshot_type as source_snapshot_type,
            ss.book_id as source_book_id,
            sri.target_id as mapped_book_id
        from source_snapshot_structure ss
        left join snapshot_root_idcorr sri on sri.source_id = ss.book_id
        """
    )
    connection.execute(
        """
        create or replace temp table target_snapshot_roots as
        select distinct
            ts.snapshot_type as target_snapshot_type,
            ts.book_id as target_book_id
        from target_snapshot_structure ts
        """
    )
    connection.execute(
        """
        create or replace temp table matched_snapshot_roots as
        select
            ssr.source_snapshot_type,
            ssr.source_book_id,
            ssr.mapped_book_id,
            tsr.target_book_id,
            tsr.target_snapshot_type
        from source_snapshot_roots ssr
        inner join target_snapshot_roots tsr
            on tsr.target_book_id = ssr.mapped_book_id
        where coalesce(ssr.mapped_book_id, '') <> ''
        """
    )
    connection.execute(
        """
        create or replace temp table source_snapshot_structure_matched as
        with ranked as (
            select
                msr.source_snapshot_type,
                msr.source_book_id,
                msr.mapped_book_id,
                ss.*,
                row_number() over (
                    partition by msr.source_book_id
                    order by try_cast(nullif(ss.depth_no, '') as integer), try_cast(nullif(ss.order_no, '') as integer), ss.r_object_id
                ) as sort_seq,
                ric_parent.target_id as mapped_parent_id,
                ric_component.target_id as mapped_component_id
            from matched_snapshot_roots msr
            inner join source_snapshot_structure ss on ss.book_id = msr.source_book_id
            left join revision_idcorr ric_parent on ric_parent.source_id = ss.parent_id
            left join revision_idcorr ric_component on ric_component.source_id = ss.component_id
        )
        select * from ranked
        """
    )
    connection.execute(
        """
        create or replace temp table target_snapshot_structure_matched as
        with ranked as (
            select
                msr.source_book_id,
                msr.target_snapshot_type,
                ts.*,
                row_number() over (
                    partition by msr.source_book_id
                    order by try_cast(nullif(ts.depth_no, '') as integer), try_cast(nullif(ts.order_no, '') as integer), ts.r_object_id
                ) as sort_seq
            from matched_snapshot_roots msr
            inner join target_snapshot_structure ts on ts.book_id = msr.target_book_id
        )
        select * from ranked
        """
    )


def _find_missing_root_mappings(connection) -> list[dict[str, str]]:
    return load_duckdb_rows(
        connection,
        """
        select source_snapshot_type, source_book_id
        from source_snapshot_roots
        where coalesce(mapped_book_id, '') = ''
        """,
    )


def _find_missing_target_roots(connection) -> list[dict[str, str]]:
    return load_duckdb_rows(
        connection,
        """
        select ssr.source_snapshot_type, ssr.source_book_id, ssr.mapped_book_id
        from source_snapshot_roots ssr
        left join target_snapshot_roots tsr on tsr.target_book_id = ssr.mapped_book_id
        where coalesce(ssr.mapped_book_id, '') <> ''
          and tsr.target_book_id is null
        """,
    )


def _load_index(connection, table_name: str, root_column: str) -> dict[tuple[str, str], dict[str, str]]:
    rows = load_duckdb_rows(connection, f"select * from {quote_identifier(table_name)}")
    return {(row[root_column], row.get("sort_seq", "")): row for row in rows}


def _create_diff_table(connection, attributes: list[str]) -> None:
    if not attributes:
        connection.execute(
            """
            create or replace temp table snapshot_structure_diff as
            select s.source_book_id, s.sort_seq, 0 as sql_diff_attribute_count, '' as sql_diff_attributes
            from source_snapshot_structure_matched s
            inner join target_snapshot_structure_matched t
                on t.source_book_id = s.source_book_id
               and t.sort_seq = s.sort_seq
            """
        )
        return
    diff_expressions = []
    diff_names = []
    for attr in attributes:
        alias = _diff_alias(attr)
        diff_expressions.append(
            f"""
            case
                when trim(coalesce(s.{quote_identifier(attr)}, '')) = trim(coalesce(t.{quote_identifier(attr)}, '')) then 0
                else 1
            end as {quote_identifier(alias)}
            """
        )
        diff_names.append(f"case when {quote_identifier(alias)} = 1 then '{attr}' else null end")
    diff_sql = ",\n".join(diff_expressions)
    count_sql = " + ".join(quote_identifier(_diff_alias(attr)) for attr in attributes)
    names_sql = ", ".join(diff_names)
    connection.execute(
        f"""
        create or replace temp table snapshot_structure_diff as
        with diff_base as (
            select
                s.source_book_id,
                s.sort_seq,
                {diff_sql}
            from source_snapshot_structure_matched s
            inner join target_snapshot_structure_matched t
                on t.source_book_id = s.source_book_id
               and t.sort_seq = s.sort_seq
        )
        select
            *,
            ({count_sql}) as sql_diff_attribute_count,
            coalesce(array_to_string(list_filter([{names_sql}], item -> item is not null), '|'), '') as sql_diff_attributes
        from diff_base
        """
    )


def _diff_alias(attribute_name: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in attribute_name)
    return f"snapshot_structure_diff_flag_{sanitized}"

