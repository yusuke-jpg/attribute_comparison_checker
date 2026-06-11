from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re

from app.models import AppConfig


SUPPORTED_DATABASES = {"oracle", "sqlserver"}

_TEMPLATE_JOB_BY_DIR = {
    "cabinet": "cabinet",
    "content": "content",
    "d2snapshot": "d2snapshot",
    "document": "document",
    "folder": "folder",
    "legacy_snapshots": "snapshot",
    "snapshot_structure": "snapshot_structure",
    "vd_structure": "vd_structure",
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

    template_dir = config.sql_export.template_dir
    if not template_dir.exists():
        raise FileNotFoundError(f"SQL template directory not found: {template_dir}")

    enabled_jobs = {job.name for job in config.comparison_jobs if job.enabled}
    output_dir = config.sql_export.output_dir
    generated_files: list[Path] = []
    grouped_templates = _group_templates(template_dir, enabled_jobs)

    for relative_path, source_text, target_text in _iter_sql_outputs(config, grouped_templates, source_db, target_db):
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
    grouped_templates: dict[Path, dict[str, Path]],
    source_db: str,
    target_db: str,
):
    folder_custom_types = sorted(config.type_overrides.get("folder", {}).keys())
    cabinet_custom_types = sorted(config.type_overrides.get("cabinet", {}).keys())
    for relative_path, dialect_templates in grouped_templates.items():
        source_template = dialect_templates[source_db]
        target_template = dialect_templates[target_db]
        source_text = source_template.read_text(encoding="utf-8")
        target_text = target_template.read_text(encoding="utf-8")

        if relative_path.as_posix() == "cabinet/SQL02_{side}_dm_cabinet.sql" and cabinet_custom_types:
            for object_type in cabinet_custom_types:
                yield (
                    relative_path.with_name(relative_path.name.replace("dm_cabinet", object_type)),
                    _replace_object_type_equals_condition(source_text, object_type, source_db),
                    _replace_object_type_equals_condition(target_text, object_type, target_db),
                )
            continue

        if relative_path.as_posix() == "folder/SQL04_{side}_dm_folder.sql" and folder_custom_types:
            for object_type in folder_custom_types:
                yield (
                    relative_path.with_name(relative_path.name.replace("dm_folder", object_type)),
                    _replace_folder_object_type_condition(source_text, object_type, source_db),
                    _replace_folder_object_type_condition(target_text, object_type, target_db),
                )
            continue

        yield relative_path, source_text, target_text


def _group_templates(template_dir: Path, enabled_jobs: set[str]) -> dict[Path, dict[str, Path]]:
    grouped: dict[Path, dict[str, Path]] = {}
    for path in sorted(template_dir.rglob("*.sql")):
        job_name = _TEMPLATE_JOB_BY_DIR.get(path.parent.name)
        if not job_name or job_name not in enabled_jobs:
            continue
        lowered = path.stem.lower()
        if "_source_" in lowered:
            relative_path = path.relative_to(template_dir).with_name(_logical_template_name(path.name))
            grouped.setdefault(relative_path, {})["oracle"] = path
        elif "_target_" in lowered:
            relative_path = path.relative_to(template_dir).with_name(_logical_template_name(path.name))
            grouped.setdefault(relative_path, {})["sqlserver"] = path
    missing = [str(path) for path, dialects in grouped.items() if {"oracle", "sqlserver"} - set(dialects)]
    if missing:
        raise ValueError(f"SQL templates missing dialect pair: {', '.join(missing)}")
    return grouped


def _with_side_name(path_or_name: Path | str, side: str) -> Path | str:
    if isinstance(path_or_name, Path):
        return path_or_name.with_name(_with_side_name(path_or_name.name, side))
    return (
        path_or_name
        .replace("_{side}_", f"_{side}_")
        .replace("_source_", f"_{side}_")
        .replace("_target_", f"_{side}_")
    )


def _logical_template_name(name: str) -> str:
    return name.replace("_source_", "_{side}_").replace("_target_", "_{side}_")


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
