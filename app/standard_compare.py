from __future__ import annotations

from pathlib import Path

from app.csv_loader import load_csv_into_duckdb, load_duckdb_rows
from app.duckdb_loader import create_connection, fetch_column_names, quote_identifier
from app.models import AttributeSummaryRecord, ErrorRecord, IdCorrMaps, JobArtifacts, JobConfig, ResultRecord, WarningRecord
from app.normalizer import normalize_scalar, values_equal


def run_standard_compare(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config, connection=None) -> JobArtifacts:
    owned_connection = connection is None
    connection = connection or create_connection()
    try:
        return _run_standard_compare_with_connection(job, source_path, target_path, idcorr, normalize_config, connection)
    finally:
        if owned_connection:
            connection.close()


def _run_standard_compare_with_connection(job: JobConfig, source_path: Path, target_path: Path, idcorr: IdCorrMaps, normalize_config, connection) -> JobArtifacts:
    artifacts = JobArtifacts()
    load_csv_into_duckdb(connection, "source_csv", source_path)
    load_csv_into_duckdb(connection, "target_csv", target_path)
    id_type = _resolve_idcorr_type(job.type)
    _register_idcorr_mapping(connection, idcorr, id_type, job.type)
    if job.type in {"document", "snapshot"} or job.options.get("scope_idcorr_to_current_file"):
        _scope_active_idcorr_to_current_file(connection)
    _create_standard_match_tables(connection, job.type)
    for duplicate_id in _find_duplicates(connection, "source_csv", "r_object_id"):
        artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_SOURCE_ID", "source CSVでIDが重複", source_id=duplicate_id, details={"table": "source_csv", "key_column": "r_object_id"}))
    for duplicate_id in _find_duplicates(connection, "target_csv", "r_object_id"):
        artifacts.errors.append(ErrorRecord(job.name, "DUPLICATE_TARGET_ID", "target CSVでIDが重複", target_id=duplicate_id, details={"table": "target_csv", "key_column": "r_object_id"}))
    for row in _find_missing_mapping_rows(connection, "source"):
        artifacts.errors.append(ErrorRecord(job.name, "SOURCE_ID_NOT_FOUND", "idcorrの移行前IDがsource CSVに存在しない", source_id=row["source_id"], target_id=row["target_id"], details={"missing_side": "source", "idcorr_type": id_type}))
    for row in _find_missing_mapping_rows(connection, "target"):
        artifacts.errors.append(ErrorRecord(job.name, "TARGET_ID_NOT_FOUND", "idcorrの移行後IDがtarget CSVに存在しない", source_id=row["source_id"], target_id=row["target_id"], details={"missing_side": "target", "idcorr_type": id_type}))
    compare_pairs = _build_compare_pairs(job, fetch_column_names(connection, "source_csv"), fetch_column_names(connection, "target_csv"), artifacts)
    attributes = _resolve_attributes(job, compare_pairs)
    reference_attributes = _resolve_reference_attributes(job, compare_pairs)
    output_keys = _resolve_output_keys(attributes)
    reference_output_keys = _resolve_reference_output_keys(reference_attributes)
    output_pairs = _resolve_output_pairs(output_keys)
    reference_output_pairs = _resolve_output_pairs(reference_output_keys)
    _create_standard_diff_table(connection, job, attributes)
    matched_rows = load_duckdb_rows(connection, "select * from matched_pairs_with_diff")
    source_only_rows = load_duckdb_rows(connection, "select * from source_only_rows")
    target_only_rows = load_duckdb_rows(connection, "select * from target_only_rows")
    for row in matched_rows:
        source_id = row["source_id"]
        target_id = row["target_id"]
        source_row = _project_prefixed_row(row, "source_")
        target_row = _project_prefixed_row(row, "target_")
        result = _compare_rows(job, source_id, target_id, source_row, target_row, attributes, reference_attributes, normalize_config, artifacts, row)
        artifacts.results.append(result)
    for row in source_only_rows:
        source_id = row["source_id"]
        source_row = _project_prefixed_row(row, "source_")
        source_values = _select_output_values(source_row, attributes, output_keys, 0)
        source_values.update(_select_reference_output_values(source_row, reference_attributes, reference_output_keys, 0))
        artifacts.results.append(ResultRecord(job.name, "SOURCE_ONLY", source_id, "", source_values, {}, [], output_pairs + reference_output_pairs))
    for row in target_only_rows:
        target_id = row["target_id"]
        target_row = _project_prefixed_row(row, "target_")
        target_values = _select_output_values(target_row, attributes, output_keys, 1)
        target_values.update(_select_reference_output_values(target_row, reference_attributes, reference_output_keys, 1))
        artifacts.results.append(ResultRecord(job.name, "TARGET_ONLY", "", target_id, {}, target_values, [], output_pairs + reference_output_pairs))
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


def _register_idcorr_mapping(connection, idcorr: IdCorrMaps, id_type: str, job_type: str) -> None:
    connection.execute("create or replace temp table active_idcorr (source_id varchar, target_id varchar)")
    rows = [(source_id, target_id) for source_id, target_id in idcorr.by_type.get(id_type, {}).items()]
    if id_type == "Folder":
        if job_type == "cabinet":
            rows = [(source_id, target_id) for source_id, target_id in rows if source_id.lower().startswith("0c") and target_id.lower().startswith("0c")]
        elif job_type == "folder":
            rows = [(source_id, target_id) for source_id, target_id in rows if source_id.lower().startswith("0b") and target_id.lower().startswith("0b")]
    if rows:
        connection.executemany("insert into active_idcorr values (?, ?)", rows)


def _resolve_idcorr_type(job_type: str) -> str:
    if job_type == "document":
        return "Revision"
    if job_type in {"cabinet", "folder"}:
        return "Folder"
    if job_type == "d2snapshot":
        return "D2Snapshot"
    if job_type == "snapshot":
        return "Revision"
    raise ValueError(f"Unsupported standard compare job type: {job_type}")


def _scope_active_idcorr_to_current_file(connection) -> None:
    connection.execute(
        """
        create or replace temp table scoped_idcorr as
        select distinct a.source_id, a.target_id
        from active_idcorr a
        where exists (
            select 1
            from source_csv s
            where s.r_object_id = a.source_id
        ) or exists (
            select 1
            from target_csv t
            where t.r_object_id = a.target_id
        )
        """
    )
    connection.execute("create or replace temp table active_idcorr as select * from scoped_idcorr")


def _create_standard_match_tables(connection, job_type: str) -> None:
    source_columns = fetch_column_names(connection, "source_csv")
    target_columns = fetch_column_names(connection, "target_csv")
    source_select = ", ".join(f's.{quote_identifier(column)} as source_{column}' for column in source_columns)
    target_select = ", ".join(f't.{quote_identifier(column)} as target_{column}' for column in target_columns)
    idcorr_table = "active_idcorr"
    if job_type in {"document", "snapshot"}:
        connection.execute(
            """
            create or replace temp table scoped_idcorr as
            select a.source_id, a.target_id
            from active_idcorr a
            where exists (select 1 from source_csv s where s.r_object_id = a.source_id)
               or exists (select 1 from target_csv t where t.r_object_id = a.target_id)
            """
        )
        idcorr_table = "scoped_idcorr"
    connection.execute(
        f"""
        create or replace temp table matched_pairs as
        select
            a.source_id,
            a.target_id,
            {source_select},
            {target_select}
        from {idcorr_table} a
        inner join source_csv s on s.r_object_id = a.source_id
        inner join target_csv t on t.r_object_id = a.target_id
        """
    )
    connection.execute(
        f"""
        create or replace temp table source_only_rows as
        select
            s.r_object_id as source_id,
            {source_select}
        from source_csv s
        left join {idcorr_table} a on a.source_id = s.r_object_id
        where a.source_id is null
        """
    )
    connection.execute(
        f"""
        create or replace temp table target_only_rows as
        select
            t.r_object_id as target_id,
            {target_select}
        from target_csv t
        left join {idcorr_table} a on a.target_id = t.r_object_id
        where a.target_id is null
        """
    )


def _find_missing_mapping_rows(connection, side: str) -> list[dict[str, str]]:
    idcorr_table = "active_idcorr"
    scoped_exists = connection.execute(
        "select count(*) from information_schema.tables where table_name = 'scoped_idcorr'"
    ).fetchone()[0]
    if scoped_exists:
        idcorr_table = "scoped_idcorr"
    if side == "source":
        query = f"""
        select a.source_id, a.target_id
        from {idcorr_table} a
        left join source_csv s on s.r_object_id = a.source_id
        where s.r_object_id is null
        """
    else:
        query = f"""
        select a.source_id, a.target_id
        from {idcorr_table} a
        left join target_csv t on t.r_object_id = a.target_id
        where t.r_object_id is null
        """
    return load_duckdb_rows(connection, query)


def _project_prefixed_row(row: dict[str, str], prefix: str) -> dict[str, str]:
    return {key[len(prefix):]: value for key, value in row.items() if key.startswith(prefix)}


def _create_standard_diff_table(connection, job: JobConfig, attributes: dict[str, tuple[str, str]]) -> None:
    multi_value_set = set(job.multi_value_attributes)
    diff_expressions: list[str] = []
    diff_name_expressions: list[str] = []
    for logical_name, (source_attr, target_attr) in attributes.items():
        alias = _diff_alias(logical_name)
        if _is_multi_value(source_attr, multi_value_set) or _is_multi_value(target_attr, multi_value_set):
            left_expr = _multi_value_compare_expression(f"source_{source_attr}")
            right_expr = _multi_value_compare_expression(f"target_{target_attr}")
        else:
            left_expr = _sql_normalize_scalar_expression(f"source_{source_attr}")
            right_expr = _sql_normalize_scalar_expression(f"target_{target_attr}")
        diff_expressions.append(
            f"""
            case
                when {left_expr} = {right_expr} then 0
                else 1
            end as {quote_identifier(alias)}
            """
        )
        diff_name_expressions.append(f"case when {quote_identifier(alias)} = 1 then '{logical_name}' else null end")
    if not diff_expressions:
        connection.execute(
            """
            create or replace temp table matched_pairs_with_diff as
            select *, 0 as sql_diff_attribute_count, '' as sql_diff_attributes
            from matched_pairs
            """
        )
        return
    diff_sql = ",\n".join(diff_expressions)
    count_sql = " + ".join(quote_identifier(_diff_alias(name)) for name in attributes)
    names_sql = ", ".join(diff_name_expressions)
    connection.execute(
        f"""
        create or replace temp table matched_pairs_with_diff as
        with diff_base as (
            select
                *,
                {diff_sql}
            from matched_pairs
        )
        select
            *,
            ({count_sql}) as sql_diff_attribute_count,
            coalesce(array_to_string(list_filter([{names_sql}], item -> item is not null), '|'), '') as sql_diff_attributes
        from diff_base
        """
    )


def _diff_alias(logical_name: str) -> str:
    sanitized = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in logical_name)
    return f"diff_flag_{sanitized}"


def _multi_value_compare_expression(column_name: str) -> str:
    quoted = quote_identifier(column_name)
    return (
        "coalesce("
        "array_to_string("
        "list_sort("
        "list_filter("
        f"list_transform(string_split(coalesce({quoted}, ''), '|'), item -> trim(item)), "
        "item -> item <> ''"
        ")"
        "), "
        "'|'"
        "), "
        "''"
        ")"
    )


def _sql_normalize_scalar_expression(column_name: str) -> str:
    quoted = quote_identifier(column_name)
    return (
        "case "
        f"when lower(trim(coalesce({quoted}, ''))) = 'null' then '' "
        f"when trim(coalesce({quoted}, '')) in ('01/01/0001 00:00:00', '0001-01-01 00:00:00', '01/01/1753 00:00:00', '1753-01-01 00:00:00') then '' "
        f"else trim(coalesce({quoted}, '')) "
        "end"
    )
    

def _select_output_values(
    row: dict[str, str],
    attributes: dict[str, tuple[str, str]],
    output_keys: dict[str, tuple[str, str]],
    pair_index: int,
) -> dict[str, str]:
    output_values: dict[str, str] = {}
    for logical_name, pair in attributes.items():
        attr_name = pair[pair_index]
        if attr_name in row:
            output_values[output_keys[logical_name][pair_index]] = row[attr_name]
    return output_values


def _select_reference_output_values(
    row: dict[str, str],
    attributes: dict[str, tuple[str, str]],
    output_keys: dict[str, tuple[str, str]],
    pair_index: int,
) -> dict[str, str]:
    output_values: dict[str, str] = {}
    for logical_name, pair in attributes.items():
        attr_name = pair[pair_index]
        if attr_name in row:
            output_values[output_keys[logical_name][pair_index]] = row[attr_name]
    return output_values


def _resolve_output_keys(attributes: dict[str, tuple[str, str]]) -> dict[str, tuple[str, str]]:
    output_keys: dict[str, tuple[str, str]] = {}
    for logical_name, (source_attr, target_attr) in attributes.items():
        is_mapping = logical_name != source_attr or logical_name != target_attr or source_attr != target_attr
        if is_mapping:
            output_keys[logical_name] = (f"{logical_name}_{source_attr}", f"{logical_name}_{target_attr}")
        else:
            output_keys[logical_name] = (source_attr, target_attr)
    return output_keys


def _resolve_reference_output_keys(attributes: dict[str, tuple[str, str]]) -> dict[str, tuple[str, str]]:
    output_keys = _resolve_output_keys(attributes)
    return {
        logical_name: (f"ref_{pair[0]}", f"ref_{pair[1]}")
        for logical_name, pair in output_keys.items()
    }


def _resolve_output_pairs(output_keys: dict[str, tuple[str, str]]) -> list[tuple[str, str]]:
    return list(output_keys.values())


def _build_compare_pairs(job: JobConfig, source_columns: list[str], target_columns: list[str], artifacts) -> dict[str, tuple[str, str]]:
    source_cols = set(source_columns)
    target_cols = set(target_columns)
    mapping_pairs: dict[str, tuple[str, str]] = {}
    mapped_source_cols = set()
    mapped_target_cols = set()
    for mapping in job.attribute_mappings:
        name = mapping.get("name") or mapping.get("logical_name") or mapping.get("source") or mapping.get("target")
        source_attr = mapping["source"]
        if source_attr not in source_cols:
            _append_mapping_missing_record(
                job,
                artifacts,
                "MAPPING_SOURCE_COLUMN_MISSING",
                "マッピング元属性列がsource CSVに存在しない",
                {"attribute": name, "source_column": source_attr},
            )
            continue
        target_attr = _resolve_candidate_column(mapping, "target", target_cols)
        if target_attr is None:
            details = {"attribute": name, "source_column": source_attr}
            if mapping.get("target"):
                details["target_column"] = mapping["target"]
            if mapping.get("target_candidates"):
                details["target_candidates"] = "|".join(mapping["target_candidates"])
            _append_mapping_missing_record(
                job,
                artifacts,
                "MAPPING_TARGET_COLUMN_MISSING",
                "マッピング先属性列がtarget CSVに存在しない",
                details,
            )
            continue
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
    included = _resolve_included_attributes(job)
    return {
        name: pair
        for name, pair in compare_pairs.items()
        if (not included or name in included or pair[0] in included or pair[1] in included)
        and name not in excluded
        and pair[0] not in excluded
        and pair[1] not in excluded
    }


def _resolve_reference_attributes(job: JobConfig, compare_pairs: dict[str, tuple[str, str]]):
    excluded = set(job.exclude_attributes)
    included = _resolve_included_attributes(job)
    return {
        name: pair
        for name, pair in compare_pairs.items()
        if name in excluded
        or pair[0] in excluded
        or pair[1] in excluded
        or (included and name not in included and pair[0] not in included and pair[1] not in included)
    }


def _resolve_candidate_column(mapping: dict[str, str], side: str, available_columns: set[str]) -> str | None:
    direct = mapping.get(side)
    if direct:
        return direct if direct in available_columns else None
    candidates = mapping.get(f"{side}_candidates", [])
    for candidate in candidates:
        if candidate in available_columns:
            return candidate
    return None


def _append_mapping_missing_record(job, artifacts, code: str, message: str, details: dict[str, str]) -> None:
    if job.type == "document":
        artifacts.warnings.append(
            WarningRecord(
                job.name,
                code,
                message,
                details=details,
            )
        )
        return
    artifacts.errors.append(
        ErrorRecord(
            job.name,
            code,
            message,
            details=details,
        )
    )


def _compare_rows(job, source_id, target_id, source_row, target_row, attributes, reference_attributes, normalize_config, artifacts, sql_row=None):
    diff_attributes: list[str] = []
    source_values: dict[str, str] = {}
    target_values: dict[str, str] = {}
    output_keys = _resolve_output_keys(attributes)
    reference_output_keys = _resolve_reference_output_keys(reference_attributes)
    output_pairs = _resolve_output_pairs(output_keys) + _resolve_output_pairs(reference_output_keys)
    multi_value_set = set(job.multi_value_attributes)
    sql_diff_attributes = set(filter(None, (sql_row or {}).get("sql_diff_attributes", "").split("|")))
    for logical_name, (source_attr, target_attr) in attributes.items():
        if source_attr not in source_row or target_attr not in target_row:
            artifacts.errors.append(
                ErrorRecord(
                    job.name,
                    "ATTRIBUTE_COLUMN_MISSING",
                    "必要な属性列がCSVに存在しない",
                    source_id=source_id,
                    target_id=target_id,
                    details={"attribute": logical_name, "source_column": source_attr, "target_column": target_attr},
                )
            )
            continue
        left = source_row.get(source_attr, "")
        right = target_row.get(target_attr, "")
        source_values[output_keys[logical_name][0]] = left
        target_values[output_keys[logical_name][1]] = right
        compare_type = "multi_value" if _is_multi_value(source_attr, multi_value_set) or _is_multi_value(target_attr, multi_value_set) else "normal"
        summary = artifacts.attribute_summary.setdefault(logical_name, AttributeSummaryRecord(logical_name, compare_type))
        summary.compared_count += 1
        if compare_type == "normal":
            has_diff = logical_name in sql_diff_attributes or normalize_scalar(left) != normalize_scalar(right)
        else:
            has_diff = logical_name in sql_diff_attributes or not values_equal(left, right, True, normalize_config)
        if has_diff:
            diff_attributes.append(logical_name)
            summary.diff_count += 1
    source_values.update(_select_reference_output_values(source_row, reference_attributes, reference_output_keys, 0))
    target_values.update(_select_reference_output_values(target_row, reference_attributes, reference_output_keys, 1))
    result_type = "MATCH" if not diff_attributes else "DIFF"
    return ResultRecord(job.name, result_type, source_id, target_id, source_values, target_values, diff_attributes, output_pairs)


def _is_multi_value(attribute: str, configured: set[str]) -> bool:
    if attribute in configured:
        return True
    return any(pattern.endswith("*") and attribute.startswith(pattern[:-1]) for pattern in configured)


def _resolve_included_attributes(job: JobConfig) -> set[str]:
    return set(job.single_attributes) | set(job.repeat_attributes)

