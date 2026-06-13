from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from app.models import AppConfig


SUPPORTED_DATABASES = {"oracle", "sqlserver"}
GENERATED_JOB_TYPES = {"cabinet", "folder", "document", "content", "vd_structure", "d2snapshot", "snapshot", "snapshot_structure"}
MULTI_TYPE_JOB_TYPES = {"document", "cabinet", "folder"}

_OUTPUT_DIR_BY_JOB_TYPE = {
    "cabinet": "cabinet",
    "content": "content",
    "d2snapshot": "d2snapshot",
    "document": "document",
    "folder": "folder",
    "snapshot": "legacy_snapshots",
    "snapshot_structure": "snapshot_structure",
    "vd_structure": "vd_structure",
}

_DEFAULT_SQL_FILE_PREFIXES = {
    "cabinet": "SQL02",
    "folder": "SQL05",
    "document": "SQL10",
    "content": "SQL01",
    "vd_structure": "SQL06",
    "snapshot_structure": "SQL08",
    "d2snapshot": "SQL09",
    "snapshot": "SQL09",
}


@dataclass(slots=True)
class SqlExportResult:
    output_dir: Path
    generated_files: list[Path]


def export_sql_files(config: AppConfig) -> SqlExportResult:
    source_db = config.sql_export.source_db.lower()
    target_db = config.sql_export.target_db.lower()
    if source_db not in SUPPORTED_DATABASES:
        raise ValueError(f"Unsupported source_db: {config.sql_export.source_db}")
    if target_db not in SUPPORTED_DATABASES:
        raise ValueError(f"Unsupported target_db: {config.sql_export.target_db}")

    output_dir = config.sql_export.output_dir
    generated_files: list[Path] = []

    for relative_path, source_text, target_text in _iter_sql_outputs(config, source_db, target_db):
        source_output = output_dir / "source" / _with_side_name(relative_path, "source")
        target_output = output_dir / "target" / _with_side_name(relative_path, "target")
        source_output.parent.mkdir(parents=True, exist_ok=True)
        target_output.parent.mkdir(parents=True, exist_ok=True)
        source_output.write_text(source_text, encoding="utf-8")
        target_output.write_text(target_text, encoding="utf-8")
        generated_files.extend([source_output, target_output])

    return SqlExportResult(output_dir=output_dir, generated_files=sorted(generated_files))


def _iter_sql_outputs(
    config: AppConfig,
    source_db: str,
    target_db: str,
):
    yield from _iter_generated_folder_like_outputs(config, source_db, target_db)
    yield from _iter_generated_document_outputs(config, source_db, target_db)
    yield from _iter_generated_content_outputs(config, source_db, target_db)
    yield from _iter_generated_vd_structure_outputs(config, source_db, target_db)
    yield from _iter_generated_standard_single_type_outputs(config, source_db, target_db)
    yield from _iter_generated_snapshot_structure_outputs(config, source_db, target_db)


def _iter_generated_folder_like_outputs(config: AppConfig, source_db: str, target_db: str):
    enabled_job_types = {job.type for job in config.comparison_jobs if job.enabled}
    if "cabinet" in enabled_job_types:
        standard_type = _standard_type_name(config, "cabinet", "dm_cabinet")
        yield (
            _sql_output_relative_path(config, "cabinet", standard_type),
            _render_folder_like_sql(config, "cabinet", standard_type, source_db, "source"),
            _render_folder_like_sql(config, "cabinet", standard_type, target_db, "target"),
        )
        for object_type in sorted(config.type_overrides.get("cabinet", {}).keys()):
            yield (
                _sql_output_relative_path(config, "cabinet", object_type),
                _render_folder_like_sql(config, "cabinet", object_type, source_db, "source"),
                _render_folder_like_sql(config, "cabinet", object_type, target_db, "target"),
            )
    if "folder" in enabled_job_types:
        standard_type = _standard_type_name(config, "folder", "dm_folder")
        yield (
            _sql_output_relative_path(config, "folder", standard_type),
            _render_folder_like_sql(config, "folder", standard_type, source_db, "source"),
            _render_folder_like_sql(config, "folder", standard_type, target_db, "target"),
        )
        for object_type in sorted(config.type_overrides.get("folder", {}).keys()):
            yield (
                _sql_output_relative_path(config, "folder", object_type),
                _render_folder_like_sql(config, "folder", object_type, source_db, "source"),
                _render_folder_like_sql(config, "folder", object_type, target_db, "target"),
            )


def _iter_generated_document_outputs(config: AppConfig, source_db: str, target_db: str):
    enabled_job_types = {job.type for job in config.comparison_jobs if job.enabled}
    if "document" not in enabled_job_types:
        return
    standard_type = _standard_type_name(config, "document", "dm_document")
    yield (
        _sql_output_relative_path(config, "document", standard_type),
        _render_document_generated_sql(config, standard_type, source_db, "source"),
        _render_document_generated_sql(config, standard_type, target_db, "target"),
    )
    for object_type in sorted(config.type_overrides.get("document", {}).keys()):
        yield (
            _sql_output_relative_path(config, "document", object_type),
            _render_document_generated_sql(config, object_type, source_db, "source"),
            _render_document_generated_sql(config, object_type, target_db, "target"),
        )


def _iter_generated_content_outputs(config: AppConfig, source_db: str, target_db: str):
    enabled_job_types = {job.type for job in config.comparison_jobs if job.enabled}
    if "content" not in enabled_job_types:
        return
    object_name = _resolved_sql_object_name(config, "content", "dmr_content") or "dmr_content"
    yield (
        _sql_output_relative_path(config, "content", object_name),
        _render_content_sql(config, source_db, "source"),
        _render_content_sql(config, target_db, "target"),
    )


def _iter_generated_vd_structure_outputs(config: AppConfig, source_db: str, target_db: str):
    enabled_job_types = {job.type for job in config.comparison_jobs if job.enabled}
    if "vd_structure" not in enabled_job_types:
        return
    object_name = _resolved_sql_object_name(config, "vd_structure", "dmr_containment") or "dmr_containment"
    yield (
        _sql_output_relative_path(config, "vd_structure", object_name),
        _render_vd_structure_sql(source_db),
        _render_vd_structure_sql(target_db),
    )


def _iter_generated_standard_single_type_outputs(config: AppConfig, source_db: str, target_db: str):
    enabled_job_types = {job.type for job in config.comparison_jobs if job.enabled}
    for job_type in ("d2snapshot", "snapshot"):
        if job_type not in enabled_job_types:
            continue
        object_name = _resolved_sql_object_name(config, job_type, None)
        if not object_name:
            continue
        yield (
            _sql_output_relative_path(config, job_type, object_name),
            _render_standard_single_type_sql(config, job_type, object_name, source_db),
            _render_standard_single_type_sql(config, job_type, object_name, target_db),
        )


def _iter_generated_snapshot_structure_outputs(config: AppConfig, source_db: str, target_db: str):
    enabled_job_types = {job.type for job in config.comparison_jobs if job.enabled}
    if "snapshot_structure" not in enabled_job_types:
        return
    object_name = _resolved_sql_object_name(config, "snapshot_structure", "dm_assembly") or "dm_assembly"
    yield (
        _sql_output_relative_path(config, "snapshot_structure", object_name),
        _render_snapshot_structure_sql(source_db),
        _render_snapshot_structure_sql(target_db),
    )


def _standard_type_name(config: AppConfig, job_type: str, fallback: str) -> str:
    standard = config.standard_definitions.get(job_type)
    return standard.standard_type_name if standard and standard.standard_type_name else fallback


def _sql_output_relative_path(config: AppConfig, job_type: str, object_type: str) -> Path:
    prefix = config.sql_export.file_prefixes.get(job_type) or _DEFAULT_SQL_FILE_PREFIXES.get(job_type, "SQL")
    output_dir_name = _OUTPUT_DIR_BY_JOB_TYPE.get(job_type, job_type)
    return Path(output_dir_name) / f"{prefix}_{{side}}_{object_type}.sql"


def _resolved_sql_object_name(config: AppConfig, job_type: str, object_type: str | None) -> str | None:
    if job_type in MULTI_TYPE_JOB_TYPES:
        return object_type
    standard = config.standard_definitions.get(job_type)
    if standard and standard.sql_object_name:
        return standard.sql_object_name
    return object_type


def _with_side_name(path_or_name: Path | str, side: str) -> Path | str:
    if isinstance(path_or_name, Path):
        return path_or_name.with_name(_with_side_name(path_or_name.name, side))
    return (
        path_or_name
        .replace("_{side}_", f"_{side}_")
        .replace("_source_", f"_{side}_")
        .replace("_target_", f"_{side}_")
    )
def _replace_folder_object_type_condition(sql_text: str, object_type: str, dialect: str) -> str:
    literal = f"'{object_type}'" if dialect == "oracle" else f"N'{object_type}'"
    return re.sub(
        r"d\.r_object_type LIKE .*$",
        f"d.r_object_type = {literal}",
        sql_text,
        count=1,
        flags=re.MULTILINE,
    )


def _replace_object_type_equals_condition(sql_text: str, object_type: str, dialect: str) -> str:
    literal = f"'{object_type}'" if dialect == "oracle" else f"N'{object_type}'"
    return re.sub(
        r"d\.r_object_type\s*=\s*N?'[^']+'",
        f"d.r_object_type = {literal}",
        sql_text,
        count=1,
    )


def _parent_override_name(config: AppConfig, job_type: str) -> str | None:
    for object_type, override in config.type_overrides.get(job_type, {}).items():
        if override.use_as_parent:
            return object_type
    return None


def _resolved_custom_attributes(config: AppConfig, job_type: str, object_type: str) -> tuple[list[str], list[str]]:
    overrides = config.type_overrides.get(job_type, {})
    parent_name = _parent_override_name(config, job_type)
    parent_single: list[str] = []
    parent_repeat: list[str] = []
    if parent_name and parent_name in overrides:
        parent_single = list(overrides[parent_name].custom_single_attributes)
        parent_repeat = list(overrides[parent_name].custom_repeat_attributes)
    if object_type == parent_name:
        return parent_single, parent_repeat
    current = overrides.get(object_type)
    if current is None:
        return [], []
    return (
        list(dict.fromkeys([*parent_single, *current.custom_single_attributes])),
        list(dict.fromkeys([*parent_repeat, *current.custom_repeat_attributes])),
    )


def _build_single_attribute_expressions(attributes: list[str], dialect: str) -> list[str]:
    expressions: list[str] = []
    for attr in attributes:
        if _is_date_like_attribute(attr):
            if dialect == "oracle":
                expressions.append(f"TO_CHAR(d.{attr}, 'YYYY-MM-DD HH24:MI:SS') AS {attr},")
            else:
                expressions.append(f"CONVERT(nvarchar(19), d.{attr}, 120) AS {attr},")
        else:
            expressions.append(f"d.{attr},")
    if expressions:
        expressions[-1] = expressions[-1].removesuffix(",")
    return expressions


def _build_repeat_attribute_expressions(
    attributes: list[str],
    dialect: str,
    *,
    sqlserver_order_by_folder_id: bool = False,
    order_by_i_position: bool = False,
) -> list[str]:
    expressions: list[str] = []
    for attr in attributes:
        order_by = f"rp.{attr}"
        value_expr = f"rp.{attr}"
        if attr == "object_name":
            value_expr = "f.object_name"
            order_by = "rp.i_folder_id"
        if order_by_i_position:
            order_by = "rp.i_position DESC"
        elif dialect == "sqlserver" and sqlserver_order_by_folder_id:
            order_by = "rp.i_folder_id"
        if dialect == "oracle":
            expressions.append(
                "LISTAGG(NULLIF(TRIM(TO_CHAR("
                f"{value_expr}"
                ")), ''), '|')\n"
                f"            WITHIN GROUP (ORDER BY {order_by}) AS {attr}"
            )
        else:
            convert_expr = f"CONVERT(nvarchar(max), {value_expr})"
            if _is_date_like_attribute(attr):
                convert_expr = f"CONVERT(nvarchar(19), {value_expr}, 120)"
            expressions.append(
                "STRING_AGG(NULLIF(LTRIM(RTRIM("
                f"{convert_expr}"
                ")), N''), N'|')\n"
                f"            WITHIN GROUP (ORDER BY {order_by}) AS {attr}"
            )
    return expressions


def _render_document_generated_sql(config: AppConfig, object_type: str, dialect: str, side: str) -> str:
    single_attrs, repeat_attrs = _resolved_document_attributes(config, object_type, side)
    repeat_projection_attrs = list(dict.fromkeys([*[attr for attr in repeat_attrs if attr != "object_name"], "folder_name"]))
    outer_select_exprs = _build_document_single_attribute_expressions(single_attrs, dialect)
    outer_select_exprs.extend(f"rp_agg.{attr}" for attr in repeat_projection_attrs)
    single_block = ",\n".join(f"    {expr}" for expr in outer_select_exprs)
    repeat_block = ",\n\n".join(f"        {expr}" for expr in _build_document_repeat_attribute_expressions(repeat_projection_attrs, dialect))
    object_type_literal = _sql_string_literal(object_type, dialect)
    if dialect == "oracle":
        return (
            "SELECT\n"
            f"{single_block}"
            "\n\nFROM "
            f"{object_type}_sp d\n\n"
            "JOIN dm_cabinet_sp c\n"
            "  ON d.i_cabinet_id = c.r_object_id\n\n"
            "LEFT JOIN (\n"
            "    SELECT\n"
            "        rp.r_object_id,\n\n"
            f"{repeat_block}\n\n"
            "    FROM "
            f"{object_type}_rp rp\n\n"
            "    LEFT JOIN dm_folder_sp f\n"
            "      ON f.r_object_id = rp.i_folder_id\n\n"
            "    GROUP BY rp.r_object_id\n"
            ") rp_agg\n"
            "  ON rp_agg.r_object_id = d.r_object_id\n\n"
            "WHERE c.object_name IN ({{CABINET_LIST}})\n"
            f"  AND d.r_object_type = {object_type_literal}\n"
            "  AND d.r_assembled_from_id = '0000000000000000'\n"
            "  AND d.i_is_deleted = 0\n"
            "  AND c.i_has_folder = 1\n"
            "  AND c.i_is_deleted = 0\n\n"
            "ORDER BY d.object_name DESC\n"
        )
    return (
        "SELECT\n"
        f"{single_block}"
        "\n\nFROM "
        f"{object_type}_sp d\n\n"
        "JOIN dm_cabinet_sp c\n"
        "  ON d.i_cabinet_id = c.r_object_id\n\n"
        "OUTER APPLY (\n"
        "    SELECT\n"
        f"{repeat_block}\n\n"
        "    FROM "
        f"{object_type}_rp rp\n\n"
        "    LEFT JOIN dm_folder_sp f\n"
        "      ON f.r_object_id = rp.i_folder_id\n"
        "    WHERE rp.r_object_id = d.r_object_id\n"
        ") rp_agg\n\n"
        "WHERE c.object_name IN ({{CABINET_LIST}})\n"
        f"  AND d.r_object_type = {object_type_literal}\n"
        "  AND d.r_assembled_from_id = N'0000000000000000'\n"
        "  AND d.i_is_deleted = 0\n"
        "  AND c.i_has_folder = 1\n"
        "  AND c.i_is_deleted = 0\n\n"
        "ORDER BY d.object_name DESC;\n"
    )


def _resolved_document_attributes(config: AppConfig, object_type: str, side: str) -> tuple[list[str], list[str]]:
    standard = config.standard_definitions.get("document")
    standard_single = list(standard.single_attributes if standard else [])
    standard_repeat = list(standard.repeat_attributes if standard else [])
    overrides = config.type_overrides.get("document", {})
    parent_name = _parent_override_name(config, "document")
    parent_single: list[str] = []
    parent_repeat: list[str] = []
    if parent_name and parent_name in overrides:
        parent_single = list(overrides[parent_name].custom_single_attributes)
        parent_repeat = list(overrides[parent_name].custom_repeat_attributes)
    if object_type == (standard.standard_type_name if standard else None):
        single_attrs, repeat_attrs = standard_single, standard_repeat
    else:
        current = overrides.get(object_type)
        if current is None:
            single_attrs, repeat_attrs = standard_single, standard_repeat
        elif object_type == parent_name:
            single_attrs = list(dict.fromkeys([*standard_single, *parent_single]))
            repeat_attrs = list(dict.fromkeys([*standard_repeat, *parent_repeat]))
        else:
            single_attrs = list(dict.fromkeys([*standard_single, *parent_single, *current.custom_single_attributes]))
            repeat_attrs = list(dict.fromkeys([*standard_repeat, *parent_repeat, *current.custom_repeat_attributes]))
    return _filter_target_only_attributes(config, "document", object_type, single_attrs, repeat_attrs, side)


def _build_document_single_attribute_expressions(attributes: list[str], dialect: str) -> list[str]:
    expressions: list[str] = []
    repeat_alias_attributes = {"r_version_label"}
    for attr in attributes:
        if attr in repeat_alias_attributes:
            expressions.append(f"rp_agg.{attr}")
        elif attr == "is_private":
            expressions.append(f"{_sql_string_literal('-', dialect)} AS is_private")
        elif _is_date_like_attribute(attr):
            if dialect == "oracle":
                expressions.append(f"TO_CHAR(d.{attr}, 'YYYY-MM-DD HH24:MI:SS') AS {attr}")
            else:
                expressions.append(f"CONVERT(nvarchar(19), d.{attr}, 120) AS {attr}")
        else:
            expressions.append(f"d.{attr}")
    return expressions


def _build_document_repeat_attribute_expressions(attributes: list[str], dialect: str) -> list[str]:
    expressions: list[str] = []
    for attr in attributes:
        order_by = "rp.i_position DESC"
        value_expr = f"rp.{attr}"
        if attr == "folder_name":
            value_expr = "f.object_name"
        if dialect == "oracle":
            expressions.append(
                "LISTAGG(NULLIF(TRIM(TO_CHAR("
                f"{value_expr}"
                ")), ''), '|')\n"
                f"            WITHIN GROUP (ORDER BY {order_by}) AS {attr}"
            )
        else:
            convert_expr = f"CONVERT(nvarchar(max), {value_expr})"
            if _is_date_like_attribute(attr):
                convert_expr = f"CONVERT(nvarchar(19), {value_expr}, 120)"
            expressions.append(
                "STRING_AGG(NULLIF(LTRIM(RTRIM("
                f"{convert_expr}"
                ")), N''), N'|')\n"
                f"            WITHIN GROUP (ORDER BY {order_by}) AS {attr}"
            )
    return expressions


def _render_content_sql(config: AppConfig, dialect: str, side: str) -> str:
    standard = config.standard_definitions.get("content")
    selected_attributes = list(standard.single_attributes if standard else [])
    selected_attributes = [attr for attr in selected_attributes if attr not in {"parent_id", "object_name"}]
    parent_cte_name = "source_parent" if side == "source" else "target_parent"
    parent_agg_expr = (
        "LISTAGG(parent_id, '|') WITHIN GROUP (ORDER BY parent_id) AS parent_id"
        if dialect == "oracle"
        else "STRING_AGG(CONVERT(nvarchar(max), parent_id), N'|')\n            WITHIN GROUP (ORDER BY parent_id) AS parent_id"
    )
    select_lines = ["    pa.parent_id"] + [f"    r.{attr}" for attr in selected_attributes]
    select_block = ",\n".join(select_lines)
    return (
        f"WITH {parent_cte_name} AS (\n"
        "    SELECT DISTINCT\n"
        "        cr.r_object_id,\n"
        "        cr.parent_id\n"
        "    FROM dmr_content_r cr\n"
        "    JOIN dm_document_sp s\n"
        "      ON s.r_object_id = cr.parent_id\n"
        "    JOIN dm_cabinet_sp c\n"
        "      ON c.r_object_id = s.i_cabinet_id\n"
        "    WHERE c.object_name IN ({{CABINET_LIST}})\n"
        "      AND s.i_is_deleted = 0\n"
        "      AND c.i_has_folder = 1\n"
        "      AND c.i_is_deleted = 0\n"
        "),\n"
        "parent_agg AS (\n"
        "    SELECT\n"
        "        r_object_id,\n"
        f"        {parent_agg_expr}\n"
        f"    FROM {parent_cte_name}\n"
        "    GROUP BY r_object_id\n"
        ")\n"
        "SELECT\n"
        f"{select_block}\n"
        "FROM dmr_content_sp r\n"
        "JOIN parent_agg pa\n"
        "  ON pa.r_object_id = r.r_object_id\n"
        "WHERE r.rendition IN (0, 1, 2,3)\n"
        "ORDER BY\n"
        "    r.r_object_id,\n"
        "    r.rendition,\n"
        "    r.full_format\n"
    )


def _render_vd_structure_sql(dialect: str) -> str:
    if dialect == "oracle":
        return (
            "SELECT\n"
            "  dc.parent_id,\n"
            "  dd1.object_name AS parent_name,\n"
            "  dc.component_id,\n"
            "  dd2.object_name AS component_name,\n"
            "  dc.r_object_id,\n"
            "  dc.version_label,\n"
            "  dc.order_no,\n"
            "  dc.use_node_ver_label,\n"
            "  dc.follow_assembly,\n"
            "  dc.copy_child\n"
            "FROM dmr_containment_sp dc\n"
            "JOIN dm_document_sp dd1\n"
            "  ON dc.parent_id = dd1.r_object_id\n"
            "JOIN dm_document_sp dd2\n"
            "  ON dc.component_id = dd2.r_object_id\n"
            "JOIN dm_cabinet_sp c\n"
            "  ON dd1.i_cabinet_id = c.r_object_id\n"
            "WHERE c.object_name IN ({{CABINET_LIST}})\n"
            "  AND dd1.i_is_deleted = 0\n"
            "  AND dd2.i_is_deleted = 0\n"
            "  AND c.i_is_deleted = 0\n"
            "ORDER BY dd1.object_name DESC, dd2.object_name DESC\n"
        )
    return (
        "SELECT\n"
        "    dc.parent_id,\n"
        "    dd1.object_name AS parent_name,\n"
        "    dc.component_id,\n"
        "    dd2.object_name AS component_name,\n"
        "    dc.r_object_id,\n"
        "    dc.version_label,\n"
        "    dc.order_no,\n"
        "    dc.use_node_ver_label,\n"
        "    dc.follow_assembly,\n"
        "    dc.copy_child\n"
        "FROM dmr_containment_sp AS dc\n"
        "JOIN dm_document_sp AS dd1\n"
        "  ON dc.parent_id = dd1.r_object_id\n"
        "JOIN dm_document_sp AS dd2\n"
        "  ON dc.component_id = dd2.r_object_id\n"
        "JOIN dm_cabinet_sp AS c\n"
        "  ON dd1.i_cabinet_id = c.r_object_id\n"
        "WHERE c.object_name IN ({{CABINET_LIST}})\n"
        "  AND dd1.i_is_deleted = 0\n"
        "  AND dd2.i_is_deleted = 0\n"
        "  AND c.i_is_deleted = 0\n"
        "ORDER BY dd1.object_name DESC, dd2.object_name DESC;\n"
    )


def _render_standard_single_type_sql(config: AppConfig, job_type: str, object_name: str, dialect: str) -> str:
    standard = config.standard_definitions.get(job_type)
    single_attrs = list(standard.single_attributes if standard else [])
    repeat_attrs = list(standard.repeat_attributes if standard else [])
    outer_select_exprs = _build_standard_single_type_single_expressions(single_attrs)
    outer_select_exprs.extend(f"rp_agg.{attr}" for attr in repeat_attrs)
    single_block = ",\n".join(f"    {expr}" for expr in outer_select_exprs)
    repeat_block = ",\n".join(
        f"        {expr}"
        for expr in _build_repeat_attribute_expressions(
            repeat_attrs,
            dialect,
            sqlserver_order_by_folder_id=(dialect == "sqlserver"),
            order_by_i_position=(job_type == "snapshot"),
        )
    )
    object_type_literal = _sql_string_literal(object_name, dialect)
    type_filter = "" if job_type == "snapshot" else f"  AND d.r_object_type = {object_type_literal}\n"
    exists_clause = (
        "  AND EXISTS (\n"
        "      SELECT 1\n"
        "      FROM dm_assembly_sp da\n"
        "      WHERE da.book_id = d.r_object_id\n"
        "  )\n"
    )
    table_alias = f"{object_name}_sp"
    rp_alias = f"{object_name}_rp"
    if dialect == "oracle":
        return (
            "SELECT\n"
            f"{single_block}\n"
            f"FROM {table_alias} d\n"
            "JOIN dm_cabinet_sp c\n"
            "  ON d.i_cabinet_id = c.r_object_id\n"
            "LEFT JOIN (\n"
            "    SELECT\n"
            "        rp.r_object_id,\n"
            f"{repeat_block}\n"
            f"    FROM {rp_alias} rp\n"
            "    GROUP BY rp.r_object_id\n"
            ") rp_agg\n"
            "  ON rp_agg.r_object_id = d.r_object_id\n"
            "WHERE c.object_name IN ({{CABINET_LIST}})\n"
            f"{type_filter}"
            "  AND d.i_is_deleted = 0\n"
            "  AND c.i_has_folder = 1\n"
            "  AND c.i_is_deleted = 0\n"
            f"{exists_clause}"
            "ORDER BY d.object_name DESC\n"
        )
    return (
        "SELECT\n"
        f"{single_block}\n"
        f"FROM {table_alias} d\n"
        "JOIN dm_cabinet_sp c\n"
        "  ON d.i_cabinet_id = c.r_object_id\n"
        "LEFT JOIN (\n"
        "    SELECT\n"
        "        rp.r_object_id,\n"
        f"{repeat_block}\n"
        f"    FROM {rp_alias} rp\n"
        "    GROUP BY rp.r_object_id\n"
        ") rp_agg\n"
        "  ON rp_agg.r_object_id = d.r_object_id\n"
        "WHERE c.object_name IN ({{CABINET_LIST}})\n"
        f"{type_filter}"
        "  AND d.i_is_deleted = 0\n"
        "  AND c.i_has_folder = 1\n"
        "  AND c.i_is_deleted = 0\n"
        f"{exists_clause}"
        "ORDER BY d.object_name DESC\n"
    )


def _build_standard_single_type_single_expressions(attributes: list[str]) -> list[str]:
    repeat_alias_attrs = {
        "r_version_label",
        "authors",
        "keywords",
        "a_effective_date",
        "a_effective_flag",
        "a_effective_label",
        "a_expiration_date",
        "a_extended_properties",
        "a_publish_formats",
        "i_folder_id",
        "i_retainer_id",
        "r_aspect_name",
        "r_component_label",
        "r_composite_id",
        "r_composite_label",
        "r_order_no",
    }
    expressions: list[str] = []
    for attr in attributes:
        if attr in repeat_alias_attrs:
            expressions.append(f"rp_agg.{attr}")
        else:
            expressions.append(f"d.{attr}")
    return expressions


def _render_snapshot_structure_sql(dialect: str) -> str:
    d2_literal = _sql_string_literal("d2c_snapshot", dialect)
    legacy_doc_literal = _sql_string_literal("dm_document", dialect)
    return (
        "SELECT\n"
        "    ds.r_object_type AS snapshot_type,\n"
        "    da.book_id,\n"
        "    da.parent_id,\n"
        "    da.component_id,\n"
        "    da.component_chron_id,\n"
        "    da.order_no,\n"
        "    da.depth_no,\n"
        "    da.path_name,\n"
        "    da.r_object_id,\n"
        "    da.a_contain_type,\n"
        "    da.a_contain_desc,\n"
        "    da.i_partition,\n"
        "    da.i_is_replica,\n"
        "    da.i_vstamp\n"
        "FROM dm_assembly_sp da\n"
        "JOIN dm_sysobject_sp ds\n"
        "  ON ds.r_object_id = da.book_id\n"
        "WHERE ds.i_is_deleted = 0\n"
        "  AND ds.i_has_folder = 1\n"
        "  AND EXISTS (\n"
        "      SELECT 1\n"
        "      FROM dm_cabinet_sp c\n"
        "      WHERE c.r_object_id = ds.i_cabinet_id\n"
        "        AND c.object_name IN ({{CABINET_LIST}})\n"
        "        AND c.i_has_folder = 1\n"
        "        AND c.i_is_deleted = 0\n"
        "  )\n"
        "ORDER BY\n"
        "    da.book_id,\n"
        "    da.depth_no,\n"
        "    da.order_no,\n"
        "    da.r_object_id\n"
    )


def _is_date_like_attribute(attr: str) -> bool:
    lowered = attr.lower()
    return lowered.endswith("_date") or "_date_" in lowered


def _augment_folder_like_sql(config: AppConfig, job_type: str, object_type: str, sql_text: str, dialect: str, side: str) -> str:
    sql_text = _normalize_string_literals(sql_text, dialect)
    single_attrs, repeat_attrs = _resolved_folder_like_attributes(config, job_type, object_type, side)
    existing_single = _existing_top_level_attributes(sql_text)
    existing_repeat = _existing_repeat_attributes(sql_text)
    missing_single = [attr for attr in single_attrs if attr not in existing_single]
    missing_repeat = [attr for attr in repeat_attrs if attr not in existing_repeat]
    rendered = _insert_single_attributes(sql_text, missing_single, dialect)
    rendered = _insert_repeat_attributes(rendered, missing_repeat, dialect, sqlserver_order_by_folder_id=True)
    return rendered


def _render_folder_like_sql(config: AppConfig, job_type: str, object_type: str, dialect: str, side: str) -> str:
    single_attrs, repeat_attrs = _resolved_folder_like_attributes(config, job_type, object_type, side)
    outer_select_exprs = _build_folder_like_single_attribute_expressions(single_attrs)
    outer_select_exprs.extend(f"rp_agg.{attr}" for attr in repeat_attrs)
    single_block = ",\n".join(f"    {expr}" for expr in outer_select_exprs)
    repeat_block = ",\n\n".join(
        f"        {expr}" for expr in _build_repeat_attribute_expressions(repeat_attrs, dialect, order_by_i_position=True)
    )
    if job_type == "cabinet":
        return _render_cabinet_sql(single_block, repeat_block, object_type, dialect)
    return _render_folder_sql(single_block, repeat_block, object_type, dialect)


def _build_folder_like_single_attribute_expressions(attributes: list[str]) -> list[str]:
    return [f"d.{attr}" for attr in attributes]


def _render_cabinet_sql(single_block: str, repeat_block: str, object_type: str, dialect: str) -> str:
    object_type_literal = _sql_string_literal(object_type, dialect)
    if dialect == "oracle":
        return (
            "SELECT\n"
            f"{single_block}"
            "\n\nFROM dm_cabinet_sp d\n\n"
            "LEFT JOIN (\n"
            "    SELECT\n"
            "        rp.r_object_id,\n\n"
            f"{repeat_block}\n\n"
            "    FROM dm_cabinet_rp rp\n"
            "    GROUP BY rp.r_object_id\n"
            ") rp_agg\n"
            "  ON rp_agg.r_object_id = d.r_object_id\n\n"
            "WHERE d.object_name IN ({{CABINET_LIST}})\n"
            f"  AND d.r_object_type = {object_type_literal}\n"
            "  AND d.i_is_deleted = 0\n"
            "  AND d.i_has_folder = 1\n\n"
            "ORDER BY d.object_name DESC\n"
        )
    return (
        "SELECT\n"
        f"{single_block}"
        "\n\nFROM dm_cabinet_sp d\n\n"
        "OUTER APPLY (\n"
        "    SELECT\n"
        f"{repeat_block}\n\n"
        "    FROM dm_cabinet_rp rp\n"
        "    WHERE rp.r_object_id = d.r_object_id\n"
        ") rp_agg\n\n"
        "WHERE d.object_name IN ({{CABINET_LIST}})\n"
        f"  AND d.r_object_type = {object_type_literal}\n"
        "  AND d.i_is_deleted = 0\n"
        "  AND d.i_has_folder = 1\n\n"
        "ORDER BY d.object_name DESC;\n"
    )


def _render_folder_sql(single_block: str, repeat_block: str, object_type: str, dialect: str) -> str:
    object_type_literal = _sql_string_literal(object_type, dialect)
    if dialect == "oracle":
        return (
            "SELECT\n"
            f"{single_block}"
            "\n\nFROM dm_folder_sp d\n\n"
            "JOIN dm_cabinet_sp c\n"
            "  ON d.i_cabinet_id = c.r_object_id\n\n"
            "LEFT JOIN (\n"
            "    SELECT\n"
            "        rp.r_object_id,\n\n"
            f"{repeat_block}\n\n"
            "    FROM dm_folder_rp rp\n"
            "    GROUP BY rp.r_object_id\n"
            ") rp_agg\n"
            "  ON rp_agg.r_object_id = d.r_object_id\n\n"
            "WHERE c.object_name IN ({{CABINET_LIST}})\n"
            f"  AND d.r_object_type = {object_type_literal}\n"
            "  AND d.i_is_deleted = 0\n"
            "  AND c.i_has_folder = 1\n"
            "  AND c.i_is_deleted = 0\n\n"
            "ORDER BY d.object_name DESC\n"
        )
    return (
        "SELECT\n"
        f"{single_block}"
        "\n\nFROM dm_folder_sp d\n"
        "JOIN dm_cabinet_sp c\n"
        "  ON d.i_cabinet_id = c.r_object_id\n\n"
        "OUTER APPLY (\n"
        "    SELECT\n"
        f"{repeat_block}\n\n"
        "    FROM dm_folder_rp rp\n"
        "    WHERE rp.r_object_id = d.r_object_id\n"
        ") rp_agg\n\n"
        "WHERE c.object_name IN ({{CABINET_LIST}})\n"
        f"  AND d.r_object_type = {object_type_literal}\n"
        "  AND d.i_is_deleted = 0\n"
        "  AND c.i_has_folder = 1\n"
        "  AND c.i_is_deleted = 0\n\n"
        "ORDER BY d.object_name DESC;\n"
    )


def _sql_string_literal(value: str, dialect: str) -> str:
    escaped = value.replace("'", "''")
    return f"'{escaped}'" if dialect == "oracle" else f"N'{escaped}'"


def _resolved_folder_like_attributes(config: AppConfig, job_type: str, object_type: str, side: str) -> tuple[list[str], list[str]]:
    standard = config.standard_definitions.get(job_type)
    standard_single = list((standard.single_attributes if standard else []))
    standard_repeat = list((standard.repeat_attributes if standard else []))
    overrides = config.type_overrides.get(job_type, {})
    parent_name = _parent_override_name(config, job_type)
    parent_single: list[str] = []
    parent_repeat: list[str] = []
    if parent_name and parent_name in overrides:
        parent_single = list(overrides[parent_name].custom_single_attributes)
        parent_repeat = list(overrides[parent_name].custom_repeat_attributes)
    if object_type == (standard.standard_type_name if standard else None):
        single_attrs, repeat_attrs = standard_single, standard_repeat
    else:
        current = overrides.get(object_type)
        if current is None:
            single_attrs, repeat_attrs = standard_single, standard_repeat
        else:
            single_attrs, repeat_attrs = (
                list(dict.fromkeys([*standard_single, *parent_single, *current.custom_single_attributes])),
                list(dict.fromkeys([*standard_repeat, *parent_repeat, *current.custom_repeat_attributes])),
            )
    return _filter_target_only_attributes(config, job_type, object_type, single_attrs, repeat_attrs, side)


def _filter_target_only_attributes(
    config: AppConfig,
    job_type: str,
    object_type: str,
    single_attrs: list[str],
    repeat_attrs: list[str],
    side: str,
) -> tuple[list[str], list[str]]:
    if side == "target":
        return single_attrs, repeat_attrs
    target_only = set(_resolved_target_only_attributes(config, job_type, object_type))
    return [attr for attr in single_attrs if attr not in target_only], [attr for attr in repeat_attrs if attr not in target_only]


def _resolved_target_only_attributes(config: AppConfig, job_type: str, object_type: str) -> list[str]:
    standard = config.standard_definitions.get(job_type)
    standard_target_only = list((standard.target_only_attributes if standard else []))
    overrides = config.type_overrides.get(job_type, {})
    if job_type not in {"document", "folder", "cabinet"}:
        override = config.job_overrides.get(job_type)
        return list(dict.fromkeys([*standard_target_only, *((override.target_only_attributes if override else []))]))
    if object_type == (standard.standard_type_name if standard else None):
        return standard_target_only
    parent_name = _parent_override_name(config, job_type)
    parent_target_only: list[str] = []
    if parent_name and parent_name in overrides:
        parent_target_only = list(overrides[parent_name].target_only_attributes)
    current = overrides.get(object_type)
    if current is None:
        return standard_target_only
    if object_type == parent_name:
        return list(dict.fromkeys([*standard_target_only, *parent_target_only]))
    return list(dict.fromkeys([*standard_target_only, *parent_target_only, *current.target_only_attributes]))


def _existing_top_level_attributes(sql_text: str) -> set[str]:
    match = re.search(r"SELECT(.*?)\nFROM ", sql_text, flags=re.DOTALL)
    if not match:
        return set()
    block = match.group(1)
    attrs = set(re.findall(r"\bd\.(\w+)\b", block))
    attrs.update(re.findall(r"\brp_agg\.(\w+)\b", block))
    attrs.update(re.findall(r"AS (\w+)", block))
    return attrs


def _existing_repeat_attributes(sql_text: str) -> set[str]:
    match = re.search(r"SELECT\s+.*?\n\s*FROM .*?_rp rp", sql_text, flags=re.DOTALL)
    if not match:
        return set()
    block = match.group(0)
    attrs = set(re.findall(r"AS (\w+)", block))
    attrs.update(re.findall(r"\brp\.(\w+)\b", block))
    return attrs


def _insert_single_attributes(sql_text: str, attributes: list[str], dialect: str) -> str:
    expressions = _build_single_attribute_expressions(attributes, dialect)
    if not expressions:
        return sql_text
    block = "\n".join(f"    {expr}" for expr in expressions) + "\n\n"
    match = re.search(r"\nFROM ", sql_text)
    if not match:
        return sql_text
    prefix = _ensure_trailing_comma_before_index(sql_text, match.start())
    return prefix + "\n" + block + sql_text[match.start() + 1:]


def _insert_repeat_attributes(sql_text: str, attributes: list[str], dialect: str, *, sqlserver_order_by_folder_id: bool) -> str:
    expressions = _build_repeat_attribute_expressions(attributes, dialect, sqlserver_order_by_folder_id=sqlserver_order_by_folder_id)
    if not expressions:
        return sql_text
    block = "\n".join(f"        {expr}" for expr in expressions) + "\n\n"
    match = re.search(r"\n\s*FROM .*?_rp rp", sql_text)
    if not match:
        return sql_text
    prefix = _ensure_trailing_comma_before_index(sql_text, match.start())
    return prefix + "\n" + block + sql_text[match.start():]


def _ensure_trailing_comma_before_index(sql_text: str, boundary: int) -> str:
    prefix = sql_text[:boundary]
    lines = prefix.splitlines()
    for index in range(len(lines) - 1, -1, -1):
        stripped = lines[index].strip()
        if not stripped:
            continue
        if stripped.endswith(","):
            return prefix
        lines[index] = lines[index] + ","
        return "\n".join(lines)
    return prefix


def _normalize_string_literals(sql_text: str, dialect: str) -> str:
    if dialect == "oracle":
        return re.sub(r"\bN'([^']*)'", r"'\1'", sql_text)
    return sql_text
