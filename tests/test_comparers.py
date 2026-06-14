from __future__ import annotations

import csv
import os
import tempfile
import unittest
from pathlib import Path

from app.cli import (
    BASE_CONFIG_NAME,
    CONFIG_DIR,
    DEFAULT_DOCUMENT_EXCLUDES,
    DEFAULT_DOCUMENT_MAPPINGS,
    DEFAULT_FOLDER_LIKE_EXCLUDES,
    LOCAL_CONFIG_NAME,
    DEFAULT_MULTI_VALUE_ATTRIBUTES,
    _resolve_job_definition,
    _multi_file_match_key,
    _merge_job_defaults,
    _run_job,
    default_config_path,
)
from app.config_loader import load_config
from app.content_compare import run_content_compare
from app.build_gui import _bump_semver, _normalize_semver_text
from app.gui import ComparisonToolApp
from app.idcorr_loader import load_idcorr
from app.duckdb_loader import register_csv
from app.models import ErrorRecord, IdCorrConfig, JobArtifacts, JobConfig, MultiValueNormalizeConfig, ResultRecord, SqlExportConfig, WarningRecord
from app.models import AppConfig, GlobalConfig, OutputConfig, StandardDefinition, OverrideDefinition
from app.normalizer import normalize_output_value
from app.result_writer import write_job_outputs
from app.result_writer import write_overall_outputs
from app.sql_export import export_sql_files
from app.standard_compare import run_standard_compare
from app.vd_structure_compare import run_vd_structure_compare


class ComparerTests(unittest.TestCase):
    @staticmethod
    def _app_config_for_jobs(*jobs: JobConfig, standard_definitions=None, type_overrides=None, job_overrides=None) -> AppConfig:
        return AppConfig(
            idcorr=IdCorrConfig(file=Path("idcorr.csv")),
            global_config=GlobalConfig(),
            output=OutputConfig(),
            sql_export=SqlExportConfig(),
            comparison_jobs=list(jobs),
            root_dir=Path("."),
            standard_definitions=standard_definitions or {},
            type_overrides=type_overrides or {},
            job_overrides=job_overrides or {},
            defaults_by_job_type={},
        )

    def test_gui_header_reader_returns_csv_headers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            path.write_text("col1,col2,col3\n1,2,3\n", encoding="utf-8")
            self.assertEqual(["col1", "col2", "col3"], ComparisonToolApp._read_csv_headers(path))

    def test_gui_validate_run_inputs_reports_missing_single_file(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_data = {
            "comparison_jobs": [
                {"name": "content", "type": "content", "enabled": True, "source": "C:/missing/source.csv", "target": "C:/missing/target.csv"}
            ]
        }
        errors = app._validate_run_inputs()
        self.assertEqual(2, len(errors))
        self.assertIn("コンテンツ", errors[0])

    def test_gui_validate_run_inputs_reports_missing_multi_file_pair(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source_dir = Path(tmp) / "source"
            target_dir = Path(tmp) / "target"
            source_dir.mkdir()
            target_dir.mkdir()
            (source_dir / "SQL01_source_dm_document.csv").write_text("r_object_id\n0900\n", encoding="utf-8")
            app = ComparisonToolApp.__new__(ComparisonToolApp)
            app.config_data = {
                "comparison_jobs": [
                    {
                        "name": "document",
                        "type": "document",
                        "enabled": True,
                        "source_dir": str(source_dir),
                        "target_dir": str(target_dir),
                        "csv_file_condition": "*.csv",
                    }
                ]
            }
            errors = app._validate_run_inputs()
            self.assertEqual(1, len(errors))
            self.assertIn("対象の移行先CSVファイルが存在しません", errors[0])

    def test_register_csv_uses_posix_path_for_duckdb(self) -> None:
        class FakeConnection:
            def __init__(self) -> None:
                self.queries: list[str] = []

            def execute(self, query: str):
                self.queries.append(query)
                if "describe select *" in query:
                    return type("DescribeResult", (), {"fetchall": lambda _self: [("ColA",)]})()
                return self

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            path.write_text("ColA\n1\n", encoding="utf-8")
            connection = FakeConnection()
            register_csv(connection, "sample", path)
            self.assertIn(path.resolve().as_posix(), connection.queries[0])

    def test_normalize_semver_text_accepts_v_prefix(self) -> None:
        self.assertEqual("1.2.3", _normalize_semver_text("v1.2.3"))

    def test_bump_semver_updates_each_part(self) -> None:
        self.assertEqual("1.2.4", _bump_semver("1.2.3", "patch"))
        self.assertEqual("1.3.0", _bump_semver("1.2.3", "minor"))
        self.assertEqual("2.0.0", _bump_semver("1.2.3", "major"))

    def test_default_config_path_prefers_local_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                (Path(tmp) / CONFIG_DIR).mkdir()
                (Path(tmp) / CONFIG_DIR / LOCAL_CONFIG_NAME).write_text(
                    "output:\n  base_dir: ./output\ncomparison_jobs: []\nidcorr:\n  file: ./input/idcorr.csv\n",
                    encoding="utf-8",
                )
                self.assertEqual((Path(tmp) / CONFIG_DIR / LOCAL_CONFIG_NAME).resolve(), Path(default_config_path()).resolve())
            finally:
                os.chdir(cwd)

    def test_default_config_path_falls_back_to_config_directory_base_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                (Path(tmp) / CONFIG_DIR).mkdir()
                (Path(tmp) / CONFIG_DIR / BASE_CONFIG_NAME).write_text(
                    "output:\n  base_dir: ./output\ncomparison_jobs: []\nidcorr:\n  file: ./input/idcorr.csv\n",
                    encoding="utf-8",
                )
                self.assertEqual((Path(tmp) / CONFIG_DIR / BASE_CONFIG_NAME).resolve(), Path(default_config_path()).resolve())
            finally:
                os.chdir(cwd)

    def test_document_default_mappings_include_target_candidates(self) -> None:
        legacy_mapping = next(item for item in DEFAULT_DOCUMENT_MAPPINGS if item["name"] == "legacy_object_id")
        self.assertIn("att_legacy_object_id", legacy_mapping["target_candidates"])
        self.assertIn("att_legacy_object_id_2026", legacy_mapping["target_candidates"])

    def test_cli_merge_job_defaults_replaces_mapping_by_source(self) -> None:
        job = JobConfig(name="document", type="document")
        job.attribute_mappings = [{"name": "att_legacy_object_id_2026", "source": "r_object_id", "target": "att_legacy_object_id_2026"}]
        _merge_job_defaults(job, {"attribute_mappings": list(DEFAULT_DOCUMENT_MAPPINGS)})
        self.assertEqual(4, len(job.attribute_mappings))
        target_mapping = next(item for item in job.attribute_mappings if item["source"] == "r_object_id")
        self.assertEqual("att_legacy_object_id_2026", target_mapping["target"])

    def test_gui_merge_lines_preserves_defaults_and_job_values(self) -> None:
        merged = ComparisonToolApp._merge_lines(["authors", "keywords"], ["keywords", "custom_attr"])
        self.assertEqual(["authors", "keywords", "custom_attr"], merged)

    def test_gui_diff_lines_keeps_job_specific_values_only(self) -> None:
        diff = ComparisonToolApp._diff_lines(["authors", "keywords", "custom_attr"], ["authors", "keywords"])
        self.assertEqual(["custom_attr"], diff)

    def test_gui_sorted_unique_sorts_case_insensitively(self) -> None:
        self.assertEqual(["alpha", "Beta", "zeta"], ComparisonToolApp._sorted_unique(["zeta", "Beta", "alpha"]))

    def test_load_config_reads_sql_export_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "compare_config.yaml"
            config_path.write_text(
                "idcorr:\n"
                "  file: ./input/idcorr.csv\n"
                "output:\n"
                "  base_dir: ./output\n"
                "sql_export:\n"
                "  source_db: sqlserver\n"
                "  target_db: oracle\n"
                "  output_dir: ./generated_sql\n"
                "  file_prefixes:\n"
                "    cabinet: CAB\n"
                "    folder: FLD\n"
                "comparison_jobs: []\n",
                encoding="utf-8",
            )
            config = load_config(config_path)
            self.assertEqual("sqlserver", config.sql_export.source_db)
            self.assertEqual("oracle", config.sql_export.target_db)
            self.assertEqual((Path(tmp) / "generated_sql").resolve(), config.sql_export.output_dir)
            self.assertEqual("CAB", config.sql_export.file_prefixes["cabinet"])
            self.assertEqual("FLD", config.sql_export.file_prefixes["folder"])

    def test_export_sql_files_uses_selected_dialects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(source_db="sqlserver", target_db="oracle", output_dir=output_dir),
                comparison_jobs=[JobConfig(name="content", type="content", enabled=True)],
                root_dir=root,
                standard_definitions={"content": StandardDefinition(sql_object_name="dmr_content", single_attributes=["parent_id", "rendition", "full_format", "r_object_id"])},
            )
            result = export_sql_files(config)
            source_output = output_dir / "source" / "content" / "SQL01_source_dmr_content.sql"
            target_output = output_dir / "target" / "content" / "SQL01_target_dmr_content.sql"
            self.assertEqual(output_dir, result.output_dir)
            self.assertIn("STRING_AGG(CONVERT(nvarchar(max), parent_id), N'|')", source_output.read_text(encoding="utf-8"))
            self.assertIn("JOIN dm_document_sp s", source_output.read_text(encoding="utf-8"))
            self.assertIn("LISTAGG(parent_id, '|')", target_output.read_text(encoding="utf-8"))
            self.assertIn("JOIN dm_document_sp s", target_output.read_text(encoding="utf-8"))

    def test_export_sql_files_expands_folder_custom_types(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir, file_prefixes={"folder": "FOLDERX"}),
                comparison_jobs=[JobConfig(name="folder", type="folder", enabled=True)],
                root_dir=root,
                standard_definitions={"folder": StandardDefinition(standard_type_name="dm_folder", single_attributes=["r_object_id", "object_name"], repeat_attributes=["authors"])},
                type_overrides={"folder": {"ft_folder": OverrideDefinition(), "ft_reg_folder": OverrideDefinition()}},
            )
            export_sql_files(config)
            self.assertFalse((output_dir / "source" / "folder" / "SQL04_source_dm_folder.sql").exists())
            self.assertTrue((output_dir / "source" / "folder" / "FOLDERX_source_ft_folder.sql").exists())
            self.assertTrue((output_dir / "target" / "folder" / "FOLDERX_target_ft_reg_folder.sql").exists())
            self.assertIn("d.r_object_type = 'ft_folder'", (output_dir / "source" / "folder" / "FOLDERX_source_ft_folder.sql").read_text(encoding="utf-8"))
            self.assertIn("d.r_object_type = N'ft_reg_folder'", (output_dir / "target" / "folder" / "FOLDERX_target_ft_reg_folder.sql").read_text(encoding="utf-8"))
            self.assertIn("FROM dm_folder_sp d", (output_dir / "source" / "folder" / "FOLDERX_source_dm_folder.sql").read_text(encoding="utf-8"))

    def test_export_sql_files_expands_cabinet_custom_types(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir, file_prefixes={"cabinet": "CABX"}),
                comparison_jobs=[JobConfig(name="cabinet", type="cabinet", enabled=True)],
                root_dir=root,
                standard_definitions={"cabinet": StandardDefinition(standard_type_name="dm_cabinet", single_attributes=["r_object_id", "object_name"], repeat_attributes=["authors"])},
                type_overrides={"cabinet": {"ct_main_cabinet": OverrideDefinition(), "ct_reg_cabinet": OverrideDefinition()}},
            )
            export_sql_files(config)
            self.assertTrue((output_dir / "source" / "cabinet" / "CABX_source_dm_cabinet.sql").exists())
            self.assertTrue((output_dir / "source" / "cabinet" / "CABX_source_ct_main_cabinet.sql").exists())
            self.assertTrue((output_dir / "target" / "cabinet" / "CABX_target_ct_reg_cabinet.sql").exists())
            self.assertIn("d.r_object_type = 'ct_main_cabinet'", (output_dir / "source" / "cabinet" / "CABX_source_ct_main_cabinet.sql").read_text(encoding="utf-8"))
            self.assertIn("d.r_object_type = N'ct_reg_cabinet'", (output_dir / "target" / "cabinet" / "CABX_target_ct_reg_cabinet.sql").read_text(encoding="utf-8"))

    def test_export_sql_files_generates_folder_like_sql_without_template_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[JobConfig(name="cabinet", type="cabinet", enabled=True), JobConfig(name="folder", type="folder", enabled=True)],
                root_dir=root,
                standard_definitions={
                    "cabinet": StandardDefinition(standard_type_name="dm_cabinet", single_attributes=["r_object_id", "object_name"], repeat_attributes=["authors"]),
                    "folder": StandardDefinition(standard_type_name="dm_folder", single_attributes=["r_object_id", "object_name"], repeat_attributes=["authors"]),
                },
            )
            export_sql_files(config)
            source_sql = (output_dir / "source" / "cabinet" / "SQL02_source_dm_cabinet.sql").read_text(encoding="utf-8")
            folder_target_sql = (output_dir / "target" / "folder" / "SQL05_target_dm_folder.sql").read_text(encoding="utf-8")
            self.assertIn("d.r_object_id,", source_sql)
            self.assertIn("d.object_name", source_sql)
            self.assertIn("FROM dm_cabinet_sp d", source_sql)
            self.assertIn("d.r_object_type = 'dm_cabinet'", source_sql)
            self.assertIn("WITHIN GROUP (ORDER BY rp.i_position DESC) AS authors", source_sql)
            self.assertIn("OUTER APPLY", folder_target_sql)
            self.assertIn("d.r_object_type = N'dm_folder'", folder_target_sql)
            self.assertIn("WITHIN GROUP (ORDER BY rp.i_position DESC) AS authors", folder_target_sql)

    def test_export_sql_files_generates_vd_structure_without_template_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[JobConfig(name="vd_structure", type="vd_structure", enabled=True)],
                root_dir=root,
                standard_definitions={"vd_structure": StandardDefinition(sql_object_name="dmr_containment", single_attributes=["parent_id", "parent_name", "component_id", "component_name"])},
            )
            export_sql_files(config)
            source_sql = (output_dir / "source" / "vd_structure" / "SQL06_source_dmr_containment.sql").read_text(encoding="utf-8")
            target_sql = (output_dir / "target" / "vd_structure" / "SQL06_target_dmr_containment.sql").read_text(encoding="utf-8")
            self.assertIn("FROM dmr_containment_sp dc", source_sql)
            self.assertIn("JOIN dm_document_sp dd1", source_sql)
            self.assertIn("FROM dmr_containment_sp AS dc", target_sql)
            self.assertIn("ORDER BY dd1.object_name DESC, dd2.object_name DESC;", target_sql)

    def test_export_sql_files_generates_snapshot_and_d2snapshot_without_template_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[
                    JobConfig(name="snapshot", type="snapshot", enabled=True),
                    JobConfig(name="d2snapshot", type="d2snapshot", enabled=True),
                ],
                root_dir=root,
                standard_definitions={
                    "snapshot": StandardDefinition(sql_object_name="dm_document", single_attributes=["r_object_id", "object_name", "r_object_type"], repeat_attributes=["authors"]),
                    "d2snapshot": StandardDefinition(sql_object_name="d2c_snapshot", single_attributes=["r_object_id", "object_name", "r_object_type"], repeat_attributes=["authors"]),
                },
            )
            export_sql_files(config)
            snapshot_sql = (output_dir / "source" / "legacy_snapshots" / "SQL09_source_dm_document.sql").read_text(encoding="utf-8")
            d2snapshot_sql = (output_dir / "target" / "d2snapshot" / "SQL09_target_d2c_snapshot.sql").read_text(encoding="utf-8")
            self.assertIn("FROM dm_document_sp d", snapshot_sql)
            self.assertIn("FROM dm_document_rp rp", snapshot_sql)
            self.assertIn("EXISTS (", snapshot_sql)
            self.assertNotIn("d.r_object_type = 'dm_document'", snapshot_sql)
            self.assertIn("WITHIN GROUP (ORDER BY rp.i_position DESC) AS authors", snapshot_sql)
            self.assertIn("FROM d2c_snapshot_sp d", d2snapshot_sql)
            self.assertIn("FROM d2c_snapshot_rp rp", d2snapshot_sql)
            self.assertIn("d.r_object_type = N'd2c_snapshot'", d2snapshot_sql)

    def test_export_sql_files_generates_snapshot_structure_without_template_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[JobConfig(name="snapshot_structure", type="snapshot_structure", enabled=True)],
                root_dir=root,
                standard_definitions={"snapshot_structure": StandardDefinition(sql_object_name="dm_assembly", single_attributes=["snapshot_type", "book_id"])},
            )
            export_sql_files(config)
            source_sql = (output_dir / "source" / "snapshot_structure" / "SQL08_source_dm_assembly.sql").read_text(encoding="utf-8")
            target_sql = (output_dir / "target" / "snapshot_structure" / "SQL08_target_dm_assembly.sql").read_text(encoding="utf-8")
            self.assertIn("ds.r_object_type AS snapshot_type", source_sql)
            self.assertIn("ds.r_object_type AS snapshot_type", target_sql)
            self.assertIn("FROM dm_assembly_sp da", source_sql)
            self.assertIn("JOIN dm_sysobject_sp ds", source_sql)
            self.assertIn("AND ds.i_has_folder = 1", source_sql)
            self.assertNotIn("ds.r_object_type IN", source_sql)
            self.assertNotIn("LEFT JOIN dm_document_sp dd", source_sql)
            self.assertIn("ORDER BY", target_sql)

    def test_export_sql_files_rebuilds_document_custom_columns_from_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template_dir = root / "sql"
            (template_dir / "document").mkdir(parents=True)
            source_template = (
                "SELECT\n"
                "    d.r_object_id,\n"
                "    /* ===== 繧ｫ繧ｹ繧ｿ繝螻樊ｧ ===== */\n"
                "    d.old_attr\n"
                "FROM dt_all_document_sp d\n"
                "LEFT JOIN (\n"
                "    SELECT\n"
                "        rp.r_object_id,\n"
                "        /* ===== 繧ｫ繧ｹ繧ｿ繝郢ｰ繧願ｿ斐＠螻樊ｧ ===== */\n"
                "        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.old_repeat)), ''), '|')\n"
                "            WITHIN GROUP (ORDER BY rp.old_repeat) AS old_repeat\n"
                "    FROM dt_all_document_rp rp\n"
                "    GROUP BY rp.r_object_id\n"
                ") rp_agg\n"
                "  ON rp_agg.r_object_id = d.r_object_id\n"
                "WHERE d.r_object_type = 'dt_all_document'\n"
            )
            target_template = (
                "SELECT\n"
                "    d.r_object_id,\n"
                "    /* ===== 繧ｫ繧ｹ繧ｿ繝螻樊ｧ ===== */\n"
                "    d.old_attr\n"
                "FROM dt_all_document_sp d\n"
                "LEFT JOIN (\n"
                "    SELECT\n"
                "        rp.r_object_id,\n"
                "        /* ===== 繧ｫ繧ｹ繧ｿ繝郢ｰ繧願ｿ斐＠螻樊ｧ ===== */\n"
                "        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.old_repeat))), N''), N'|')\n"
                "            WITHIN GROUP (ORDER BY rp.i_folder_id) AS old_repeat\n"
                "    FROM dt_all_document_rp rp\n"
                "    GROUP BY rp.r_object_id\n"
                ") rp_agg\n"
                "  ON rp_agg.r_object_id = d.r_object_id\n"
                "WHERE d.r_object_type = N'dt_all_document'\n"
            )
            (template_dir / "document" / "SQL09_source_dt_all_document.sql").write_text(source_template, encoding="utf-8")
            (template_dir / "document" / "SQL09_target_dt_all_document.sql").write_text(target_template, encoding="utf-8")
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[JobConfig(name="document", type="document", enabled=True)],
                root_dir=root,
                standard_definitions={
                    "document": StandardDefinition(
                        standard_type_name="dm_document",
                        single_attributes=["object_name"],
                    )
                },
                type_overrides={
                    "document": {
                        "dt_all_document": OverrideDefinition(
                            custom_single_attributes=["att_parent_date"],
                            custom_repeat_attributes=["att_link_author"],
                            use_as_parent=True,
                        ),
                        "dt_new_document": OverrideDefinition(
                            custom_single_attributes=["att_new_flag"],
                            custom_repeat_attributes=["att_new_repeat"],
                        ),
                    }
                },
            )
            export_sql_files(config)
            source_sql = (output_dir / "source" / "document" / "SQL10_source_dt_new_document.sql").read_text(encoding="utf-8")
            target_sql = (output_dir / "target" / "document" / "SQL10_target_dt_new_document.sql").read_text(encoding="utf-8")
            self.assertIn("d.object_name", source_sql)
            self.assertNotIn("rp_agg.object_name", source_sql)
            self.assertIn("AS folder_name", source_sql)
            self.assertIn("LISTAGG(NULLIF(TRIM(TO_CHAR(f.object_name)), ''), '|')", source_sql)
            self.assertIn("TO_CHAR(d.att_parent_date, 'YYYY-MM-DD HH24:MI:SS') AS att_parent_date", source_sql)
            self.assertIn("d.att_new_flag", source_sql)
            self.assertIn("LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_link_author)), ''), '|')", source_sql)
            self.assertIn("LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_new_repeat)), ''), '|')", source_sql)
            self.assertIn("FROM dt_new_document_sp d", source_sql)
            self.assertIn("FROM dt_new_document_rp rp", source_sql)
            self.assertIn("d.r_object_type = 'dt_new_document'", source_sql)
            self.assertIn("d.r_assembled_from_id = '0000000000000000'", source_sql)
            self.assertIn("d.object_name", target_sql)
            self.assertNotIn("rp_agg.object_name", target_sql)
            self.assertIn("AS folder_name", target_sql)
            self.assertIn("WITHIN GROUP (ORDER BY rp.i_position DESC) AS att_link_author", target_sql)
            self.assertIn("WITHIN GROUP (ORDER BY rp.i_position DESC) AS att_new_repeat", target_sql)
            self.assertIn("CONVERT(nvarchar(19), d.att_parent_date, 120) AS att_parent_date", target_sql)
            self.assertIn("d.r_object_type = N'dt_new_document'", target_sql)
            self.assertIn("d.r_assembled_from_id = N'0000000000000000'", target_sql)

    def test_export_sql_files_excludes_document_target_only_attributes_from_source_sql(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template_dir = root / "sql"
            (template_dir / "document").mkdir(parents=True)
            source_template = (
                "SELECT\n"
                "    d.r_object_id,\n"
                "    /* ===== 繧ｫ繧ｹ繧ｿ繝螻樊ｧ ===== */\n"
                "FROM dt_all_document_sp d\n"
                "LEFT JOIN (\n"
                "    SELECT\n"
                "        rp.r_object_id,\n"
                "        /* ===== 繧ｫ繧ｹ繧ｿ繝郢ｰ繧願ｿ斐＠螻樊ｧ ===== */\n"
                "    FROM dt_all_document_rp rp\n"
                "    GROUP BY rp.r_object_id\n"
                ") rp_agg\n"
                "  ON rp_agg.r_object_id = d.r_object_id\n"
                "WHERE d.r_object_type = 'dt_all_document'\n"
            )
            target_template = source_template.replace("'dt_all_document'", "N'dt_all_document'")
            (template_dir / "document" / "SQL09_source_dt_all_document.sql").write_text(source_template, encoding="utf-8")
            (template_dir / "document" / "SQL09_target_dt_all_document.sql").write_text(target_template, encoding="utf-8")
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[JobConfig(name="document", type="document", enabled=True)],
                root_dir=root,
                type_overrides={
                    "document": {
                        "dt_all_document": OverrideDefinition(use_as_parent=True),
                        "dt_new_document": OverrideDefinition(
                            custom_single_attributes=["att_both", "att_target_only_single"],
                            custom_repeat_attributes=["att_repeat_both", "att_target_only_repeat"],
                            target_only_attributes=["att_target_only_single", "att_target_only_repeat"],
                        ),
                    }
                },
            )
            export_sql_files(config)
            source_sql = (output_dir / "source" / "document" / "SQL10_source_dt_new_document.sql").read_text(encoding="utf-8")
            target_sql = (output_dir / "target" / "document" / "SQL10_target_dt_new_document.sql").read_text(encoding="utf-8")
            self.assertIn("d.att_both", source_sql)
            self.assertNotIn("d.att_target_only_single", source_sql)
            self.assertIn("rp.att_repeat_both", source_sql)
            self.assertNotIn("rp.att_target_only_repeat", source_sql)
            self.assertIn("d.att_target_only_single", target_sql)
            self.assertIn("rp.att_target_only_repeat", target_sql)

    def test_export_sql_files_augments_folder_columns_from_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template_dir = root / "sql"
            (template_dir / "folder").mkdir(parents=True)
            source_template = (
                "SELECT\n"
                "    d.r_object_id,\n"
                "    rp_agg.authors\n"
                "FROM ft_folder_sp d\n"
                "LEFT JOIN (\n"
                "    SELECT\n"
                "        rp.r_object_id,\n"
                "        LISTAGG(NULLIF(TRIM(TO_CHAR(rp.authors)), ''), '|')\n"
                "            WITHIN GROUP (ORDER BY rp.authors) AS authors\n"
                "    FROM ft_folder_rp rp\n"
                "    GROUP BY rp.r_object_id\n"
                ") rp_agg\n"
                "  ON rp_agg.r_object_id = d.r_object_id\n"
                "WHERE d.r_object_type = 'ft_folder'\n"
            )
            target_template = (
                "SELECT\n"
                "    d.r_object_id,\n"
                "    rp_agg.authors\n"
                "FROM ft_folder_sp d\n"
                "LEFT JOIN (\n"
                "    SELECT\n"
                "        rp.r_object_id,\n"
                "        STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.authors))), N''), N'|')\n"
                "            WITHIN GROUP (ORDER BY rp.i_folder_id) AS authors\n"
                "    FROM ft_folder_rp rp\n"
                "    GROUP BY rp.r_object_id\n"
                ") rp_agg\n"
                "  ON rp_agg.r_object_id = d.r_object_id\n"
                "WHERE d.r_object_type = N'ft_folder'\n"
            )
            (template_dir / "folder" / "SQL04_source_dm_folder.sql").write_text(source_template, encoding="utf-8")
            (template_dir / "folder" / "SQL04_target_dm_folder.sql").write_text(target_template, encoding="utf-8")
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[JobConfig(name="folder", type="folder", enabled=True)],
                root_dir=root,
                standard_definitions={"folder": StandardDefinition(standard_type_name="dm_folder", single_attributes=["r_object_id"], repeat_attributes=["authors"])},
                type_overrides={
                    "folder": {
                        "ft_folder": OverrideDefinition(custom_single_attributes=["att_parent_flag"], custom_repeat_attributes=["att_parent_repeat"], use_as_parent=True),
                        "ft_reg_folder": OverrideDefinition(custom_single_attributes=["att_new_flag"], custom_repeat_attributes=["att_new_repeat"]),
                    }
                },
            )
            export_sql_files(config)
            source_sql = (output_dir / "source" / "folder" / "SQL05_source_ft_reg_folder.sql").read_text(encoding="utf-8")
            target_sql = (output_dir / "target" / "folder" / "SQL05_target_ft_reg_folder.sql").read_text(encoding="utf-8")
            self.assertIn("d.att_parent_flag", source_sql)
            self.assertIn("d.att_new_flag", source_sql)
            self.assertIn("LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_parent_repeat)), ''), '|')", source_sql)
            self.assertIn("LISTAGG(NULLIF(TRIM(TO_CHAR(rp.att_new_repeat)), ''), '|')", source_sql)
            self.assertIn("STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.att_parent_repeat))), N''), N'|')", target_sql)
            self.assertIn("STRING_AGG(NULLIF(LTRIM(RTRIM(CONVERT(nvarchar(max), rp.att_new_repeat))), N''), N'|')", target_sql)

    def test_export_sql_files_excludes_folder_target_only_attributes_from_source_sql(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            template_dir = root / "sql"
            (template_dir / "folder").mkdir(parents=True)
            source_template = (
                "SELECT\n"
                "    d.r_object_id\n"
                "FROM ft_folder_sp d\n"
                "LEFT JOIN (\n"
                "    SELECT\n"
                "        rp.r_object_id\n"
                "    FROM ft_folder_rp rp\n"
                "    GROUP BY rp.r_object_id\n"
                ") rp_agg\n"
                "  ON rp_agg.r_object_id = d.r_object_id\n"
                "WHERE d.r_object_type = 'ft_folder'\n"
            )
            target_template = source_template.replace("'ft_folder'", "N'ft_folder'")
            (template_dir / "folder" / "SQL04_source_dm_folder.sql").write_text(source_template, encoding="utf-8")
            (template_dir / "folder" / "SQL04_target_dm_folder.sql").write_text(target_template, encoding="utf-8")
            output_dir = root / "generated"
            config = AppConfig(
                idcorr=IdCorrConfig(file=root / "idcorr.csv"),
                global_config=GlobalConfig(),
                output=OutputConfig(),
                sql_export=SqlExportConfig(output_dir=output_dir),
                comparison_jobs=[JobConfig(name="folder", type="folder", enabled=True)],
                root_dir=root,
                standard_definitions={"folder": StandardDefinition(standard_type_name="dm_folder", single_attributes=["r_object_id"], repeat_attributes=[])},
                type_overrides={"folder": {"ft_folder": OverrideDefinition(custom_single_attributes=["att_both", "att_target_only"], target_only_attributes=["att_target_only"])}} ,
            )
            export_sql_files(config)
            source_sql = (output_dir / "source" / "folder" / "SQL05_source_ft_folder.sql").read_text(encoding="utf-8")
            target_sql = (output_dir / "target" / "folder" / "SQL05_target_ft_folder.sql").read_text(encoding="utf-8")
            self.assertIn("d.att_both", source_sql)
            self.assertNotIn("d.att_target_only", source_sql)
            self.assertIn("d.att_target_only", target_sql)

    def test_gui_reads_multi_value_sections_from_structured_config(self) -> None:
        standard, custom = ComparisonToolApp._get_multi_value_sections(
            {"standard": ["authors", "r_version_label"], "custom": ["att_link_author", "att_safe_admin"]}
        )
        self.assertEqual(["authors", "r_version_label"], standard)
        self.assertEqual(["att_link_author", "att_safe_admin"], custom)

    def test_gui_merge_mappings_replaces_default_when_source_is_same(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        merged = app._merge_mappings(
            [{"name": "legacy_object_id", "source": "r_object_id", "target_candidates": ["att_legacy_object_id", "att_legacy_object_id_2026"]}],
            [{"name": "att_legacy_object_id_2026", "source": "r_object_id", "target": "att_legacy_object_id_2026"}],
        )
        self.assertEqual(1, len(merged))
        self.assertEqual("att_legacy_object_id_2026", merged[0]["name"])
        self.assertEqual("r_object_id", merged[0]["source"])

    def test_gui_deep_merge_dicts_merges_comparison_jobs_by_name(self) -> None:
        merged = ComparisonToolApp._deep_merge_dicts(
            {
                "comparison_jobs": [
                    {"name": "document", "type": "document", "source_dir": "./input/document"},
                    {"name": "content", "type": "content", "source": "./default_source.csv", "target": "./default_target.csv"},
                ]
            },
            {
                "comparison_jobs": [
                    {"name": "content", "enabled": False, "source": "./local_source.csv"},
                    {"name": "document", "csv_file_condition": "SQL*_*.csv"},
                ]
            },
        )
        jobs_by_name = {job["name"]: job for job in merged["comparison_jobs"]}
        self.assertEqual("./input/document", jobs_by_name["document"]["source_dir"])
        self.assertEqual("SQL*_*.csv", jobs_by_name["document"]["csv_file_condition"])
        self.assertEqual("./local_source.csv", jobs_by_name["content"]["source"])
        self.assertEqual("./default_target.csv", jobs_by_name["content"]["target"])

    def test_gui_save_scope_models_writes_new_config_sections(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_data = {"global": {}}
        app.standard_attribute_active_job = "document"
        app.standard_type_name_var = type("Var", (), {"get": lambda self: "dm_document"})()
        app.standard_sql_object_name_var = type("Var", (), {"get": lambda self: "dm_document"})()
        app.standard_type_name_models = {"document": "dm_document", "snapshot": ""}
        app.standard_sql_object_name_models = {"document": "dm_document", "snapshot": ""}
        app.job_scope_inherited_states = {job_name: {} for job_name in ["document", "cabinet", "folder", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_scope_states = {job_name: {} for job_name in ["document", "cabinet", "folder", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_scope_states["document"] = {
            "standard": {"single": ["object_name"], "repeat": ["authors"], "exclude": ["i_contents_id"], "exclude_details": {"i_contents_id": "標準除外"}, "mappings": [{"name": "legacy_object_id", "source": "r_object_id", "target_candidates": ["att_legacy_object_id"]}], "target_only": ["att_target_only"], "pool": [], "dump_classifications": {}, "use_as_parent": False},
            "dm_document": {"single": ["att_legacy_object_id"], "repeat": ["object_name"], "exclude": ["acl_name"], "exclude_details": {"acl_name": "親除外"}, "mappings": [{"name": "legacy_object_id", "source": "r_object_id", "target": "att_legacy_object_id"}], "target_only": ["att_target_custom"], "pool": [], "dump_classifications": {}, "use_as_parent": True},
        }
        app.job_scope_states["snapshot"] = {
            "standard": {"single": ["object_name"], "repeat": [], "exclude": ["r_object_id"], "exclude_details": {"r_object_id": "ID差分除外"}, "mappings": [], "target_only": [], "pool": [], "dump_classifications": {}, "use_as_parent": False},
            "job_override": {"single": [], "repeat": ["authors"], "exclude": [], "exclude_details": {}, "mappings": [], "target_only": ["att_snapshot_target_only"], "pool": [], "dump_classifications": {}, "use_as_parent": False},
        }
        app._save_scope_models()
        self.assertEqual("dm_document", app.config_data["global"]["standard_definitions"]["document"]["standard_type_name"])
        self.assertEqual("dm_document", app.config_data["global"]["standard_definitions"]["document"]["sql_object_name"])
        self.assertEqual(["object_name"], app.config_data["global"]["standard_definitions"]["document"]["single_attributes"])
        self.assertEqual(["authors"], app.config_data["global"]["standard_definitions"]["document"]["repeat_attributes"])
        self.assertEqual(["att_target_only"], app.config_data["global"]["standard_definitions"]["document"]["target_only_attributes"])
        self.assertEqual("標準除外", app.config_data["global"]["standard_definitions"]["document"]["exclude_attribute_details"]["i_contents_id"])
        self.assertEqual("att_legacy_object_id", app.config_data["type_overrides"]["document"]["dm_document"]["attribute_mappings"][0]["target"])
        self.assertEqual("att_legacy_object_id", app.config_data["global"]["standard_definitions"]["document"]["attribute_mappings"][0]["target_candidates"][0])
        self.assertEqual(["att_legacy_object_id"], app.config_data["type_overrides"]["document"]["dm_document"]["custom_single_attributes"])
        self.assertEqual(["object_name"], app.config_data["type_overrides"]["document"]["dm_document"]["custom_repeat_attributes"])
        self.assertEqual("親除外", app.config_data["type_overrides"]["document"]["dm_document"]["exclude_attribute_details"]["acl_name"])
        self.assertEqual(["att_target_custom"], app.config_data["type_overrides"]["document"]["dm_document"]["target_only_attributes"])
        self.assertTrue(app.config_data["type_overrides"]["document"]["dm_document"]["use_as_parent"])
        self.assertEqual(["authors"], app.config_data["job_overrides"]["snapshot"]["custom_repeat_attributes"])

    def test_gui_load_scope_models_defaults_custom_excludes_and_mappings_from_standard(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_data = {
            "global": {
                "standard_definitions": {
                    "document": {
                        "single_attributes": ["object_name"],
                        "repeat_attributes": ["authors"],
                        "exclude_attributes": ["i_contents_id"],
                        "exclude_attribute_details": {"i_contents_id": "標準除外"},
                        "attribute_mappings": [{"name": "legacy_object_id", "source": "r_object_id", "target_candidates": ["att_legacy_object_id"]}],
                        "target_only_attributes": ["att_target_only"],
                    }
                }
            },
            "type_overrides": {
                "document": {
                    "dm_document": {
                        "custom_single_attributes": ["att_custom"],
                        "custom_repeat_attributes": ["object_name"],
                        "use_as_parent": True,
                    }
                }
            },
        }
        app._load_scope_models()
        custom_state = app.job_scope_states["document"]["dm_document"]
        self.assertEqual(["att_custom"], custom_state["single"])
        self.assertEqual(["object_name"], custom_state["repeat"])
        self.assertEqual(["i_contents_id"], custom_state["exclude"])
        self.assertEqual("標準除外", custom_state["exclude_details"]["i_contents_id"])
        self.assertEqual(["att_target_only"], custom_state["target_only"])
        self.assertEqual("att_legacy_object_id", custom_state["mappings"][0]["target_candidates"][0])
        self.assertTrue(custom_state["use_as_parent"])

    def test_gui_build_custom_scope_state_from_standard_uses_standard_defaults(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_scope_states = {
            "document": {
                "standard": {
                    "single": ["object_name"],
                    "repeat": ["authors"],
                    "exclude": ["i_contents_id"],
                    "mappings": [{"name": "legacy_object_id", "source": "r_object_id", "target_candidates": ["att_legacy_object_id"]}],
                    "target_only": ["att_target_only"],
                    "pool": [],
                    "dump_classifications": {},
                }
            }
        }
        state = app._build_custom_scope_state_from_standard("document")
        self.assertEqual([], state["single"])
        self.assertEqual([], state["repeat"])
        self.assertEqual(["i_contents_id"], state["exclude"])
        self.assertEqual(["att_target_only"], state["target_only"])
        self.assertEqual("att_legacy_object_id", state["mappings"][0]["target_candidates"][0])

    def test_gui_load_scope_models_defaults_custom_target_only_from_standard_and_parent(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_data = {
            "global": {
                "standard_definitions": {
                    "document": {
                        "single_attributes": ["object_name"],
                        "repeat_attributes": ["authors"],
                        "exclude_attributes": ["i_contents_id"],
                        "attribute_mappings": [],
                        "target_only_attributes": ["att_standard_target_only"],
                    }
                }
            },
            "type_overrides": {
                "document": {
                    "dt_all_document": {
                        "custom_single_attributes": ["att_parent"],
                        "target_only_attributes": ["att_parent_target_only"],
                        "use_as_parent": True,
                    },
                    "dt_reg_document": {
                        "custom_single_attributes": ["att_child"],
                    },
                }
            },
        }
        app._load_scope_models()
        child_state = app.job_scope_states["document"]["dt_reg_document"]
        self.assertEqual(["att_parent_target_only", "att_standard_target_only"], child_state["target_only"])

    def test_gui_load_scope_into_views_merges_parent_target_only_for_custom_scope(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_scope_states = {
            "document": {
                "standard": {
                    "single": [],
                    "repeat": [],
                    "exclude": [],
                    "mappings": [],
                    "target_only": ["att_standard_target_only"],
                },
                "dt_all_document": {
                    "single": [],
                    "repeat": [],
                    "exclude": [],
                    "mappings": [],
                    "target_only": ["att_parent_target_only"],
                    "use_as_parent": True,
                },
                "dt_reg_document": {
                    "single": [],
                    "repeat": [],
                    "exclude": [],
                    "mappings": [],
                    "target_only": ["att_child_target_only"],
                    "use_as_parent": False,
                },
            }
        }
        app.job_active_scope_keys = {}
        app.job_single_attribute_models = {"document": []}
        app.job_repeat_attribute_models = {"document": []}
        app.job_exclude_models = {"document": []}
        app.job_target_only_models = {"document": []}
        app.job_mapping_models = {"document": []}
        app.job_attribute_pool_models = {"document": []}
        app.job_dump_classifications = {"document": {}}
        app.job_single_attribute_views = {"document": None}
        app.job_repeat_attribute_views = {"document": None}
        app.job_exclude_views = {"document": None}
        app.job_target_only_views = {"document": None}
        app.job_attribute_pool_views = {"document": None}
        app._refresh_attribute_table = lambda tree, values: None
        app._refresh_mapping_view = lambda job_name: None
        app._load_scope_into_views("document", "dt_reg_document")
        self.assertEqual(
            ["att_child_target_only", "att_parent_target_only", "att_standard_target_only"],
            app.job_target_only_models["document"],
        )

    def test_gui_propagate_standard_excludes_to_parent_and_children(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_scope_states = {
            "document": {
                "standard": {"exclude": ["std_a"], "mappings": [], "target_only": [], "use_as_parent": False},
                "dt_all_document": {"exclude": ["parent_only"], "mappings": [], "target_only": [], "use_as_parent": True},
                "dt_reg_document": {"exclude": ["child_only"], "mappings": [], "target_only": [], "use_as_parent": False},
            }
        }
        app._propagate_scope_list_values("document", "standard", "exclude")
        self.assertEqual(["parent_only", "std_a"], app.job_scope_states["document"]["dt_all_document"]["exclude"])
        self.assertEqual(["child_only", "std_a"], app.job_scope_states["document"]["dt_reg_document"]["exclude"])

    def test_gui_remove_standard_excludes_from_parent_and_children(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_active_scope_keys = {"document": "standard"}
        app.job_scope_states = {
            "document": {
                "standard": {"exclude": ["std_a"], "mappings": [], "target_only": [], "use_as_parent": False},
                "dt_all_document": {"exclude": ["parent_only", "std_a"], "mappings": [], "target_only": [], "use_as_parent": True},
                "dt_reg_document": {"exclude": ["child_only", "std_a"], "mappings": [], "target_only": [], "use_as_parent": False},
            }
        }
        app._propagate_scope_attribute_removal("document", "exclude", ["std_a"])
        self.assertEqual([], app.job_scope_states["document"]["standard"]["exclude"])
        self.assertEqual(["parent_only"], app.job_scope_states["document"]["dt_all_document"]["exclude"])
        self.assertEqual(["child_only"], app.job_scope_states["document"]["dt_reg_document"]["exclude"])

    def test_gui_propagate_standard_mappings_distinct_to_parent_and_children(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_scope_states = {
            "document": {
                "standard": {
                    "exclude": [],
                    "mappings": [{"name": "m1", "source": "r_object_id", "target": "att_legacy_object_id_2026"}],
                    "target_only": [],
                    "use_as_parent": False,
                },
                "dt_all_document": {"exclude": [], "mappings": [], "target_only": [], "use_as_parent": True},
                "dt_reg_document": {
                    "exclude": [],
                    "mappings": [{"name": "existing", "source": "other", "target": "other_tgt"}],
                    "target_only": [],
                    "use_as_parent": False,
                },
            }
        }
        app._propagate_scope_mappings("document", "standard")
        self.assertEqual(1, len(app.job_scope_states["document"]["dt_all_document"]["mappings"]))
        self.assertEqual(2, len(app.job_scope_states["document"]["dt_reg_document"]["mappings"]))

    def test_gui_scope_switch_saves_previous_scope_not_selected_scope(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_scope_states = {
            "document": {
                "standard": {
                    "single": ["object_name", "title"],
                    "repeat": ["authors", "keywords"],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                },
                "dm_document": {
                    "single": ["att_custom_single"],
                    "repeat": ["att_custom_repeat"],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                },
            }
        }
        app.job_scope_value_maps = {"document": {"標準": "standard", "dm_document": "dm_document"}}
        app.job_scope_vars = {"document": type("Var", (), {"get": lambda self: "dm_document"})()}
        app.job_active_scope_keys = {"document": "standard"}
        app.job_single_attribute_models = {"document": []}
        app.job_repeat_attribute_models = {"document": []}
        app.job_exclude_models = {"document": []}
        app.job_target_only_models = {"document": []}
        app.job_mapping_models = {"document": []}
        app.job_attribute_pool_models = {"document": []}
        app.job_dump_classifications = {"document": {}}
        app.job_single_attribute_views = {"document": None}
        app.job_repeat_attribute_views = {"document": None}
        app.job_exclude_views = {"document": None}
        app.job_target_only_views = {"document": None}
        app.job_attribute_pool_views = {"document": None}
        app._refresh_attribute_table = lambda tree, values: None
        app._refresh_mapping_view = lambda job_name: None
        app.job_single_attribute_models["document"] = ["object_name", "title"]
        app.job_repeat_attribute_models["document"] = ["authors", "keywords"]
        app._on_scope_selected("document")
        self.assertEqual(["object_name", "title"], app.job_scope_states["document"]["standard"]["single"])
        self.assertEqual(["authors", "keywords"], app.job_scope_states["document"]["standard"]["repeat"])
        self.assertEqual(["att_custom_single"], app.job_single_attribute_models["document"])
        self.assertEqual(["att_custom_repeat"], app.job_repeat_attribute_models["document"])

    def test_gui_scope_display_name_marks_parent_scope(self) -> None:
        self.assertEqual("標準", ComparisonToolApp._scope_display_name("standard"))
        self.assertEqual("dt_all_document [親]", ComparisonToolApp._scope_display_name("dt_all_document", True))

    def test_gui_toggle_parent_scope_allows_only_one_document_parent(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_scope_states = {
            "document": {
                "standard": {"use_as_parent": False},
                "dt_all_document": {"use_as_parent": True},
                "dt_reg_document": {"use_as_parent": False},
            }
        }
        app.job_active_scope_keys = {"document": "dt_reg_document"}
        app.job_scope_value_maps = {"document": {"dt_reg_document": "dt_reg_document"}}
        app.job_scope_vars = {"document": type("Var", (), {"get": lambda self: "dt_reg_document", "set": lambda self, value: None})()}
        app.job_parent_scope_vars = {"document": type("BVar", (), {"get": lambda self: True, "set": lambda self, value: None})()}
        app.job_parent_scope_checks = {"document": type("Chk", (), {"configure": lambda self, **kwargs: None})()}
        app._configure_scope_selector = lambda job_name: None
        app._refresh_parent_scope_control = lambda job_name: None
        app._toggle_parent_scope("document")
        self.assertFalse(app.job_scope_states["document"]["dt_all_document"]["use_as_parent"])
        self.assertTrue(app.job_scope_states["document"]["dt_reg_document"]["use_as_parent"])

    def test_gui_auto_assign_dump_attributes_skips_standard_attributes_for_custom_scope(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_active_scope_keys = {"document": "dt_reg_document"}
        app.job_scope_states = {
            "document": {
                "standard": {
                    "single": ["object_name"],
                    "repeat": ["authors"],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": False,
                }
            }
        }
        app.job_dump_classifications = {"document": {"object_name": "single", "authors": "repeat", "att_custom_single": "single", "att_custom_repeat": "repeat"}}
        app.job_single_attribute_models = {"document": []}
        app.job_repeat_attribute_models = {"document": []}
        app.job_attribute_pool_models = {"document": ["object_name", "authors", "att_custom_single", "att_custom_repeat"]}
        app.job_single_attribute_views = {"document": None}
        app.job_repeat_attribute_views = {"document": None}
        app.job_attribute_pool_views = {"document": None}
        app._refresh_attribute_table = lambda tree, values: None
        app._auto_assign_dump_attributes("document")
        self.assertEqual(["att_custom_single"], app.job_single_attribute_models["document"])
        self.assertEqual(["att_custom_repeat"], app.job_repeat_attribute_models["document"])

    def test_gui_excluded_attributes_for_dump_pool_skips_standard_and_parent_scope_attributes(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_active_scope_keys = {"document": "dt_reg_document"}
        app.job_scope_states = {
            "document": {
                "standard": {
                    "single": ["object_name"],
                    "repeat": ["authors"],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": False,
                },
                "dt_all_document": {
                    "single": ["att_parent_single"],
                    "repeat": ["att_parent_repeat"],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": True,
                },
                "dt_reg_document": {
                    "single": [],
                    "repeat": [],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": False,
                },
            }
        }
        excluded = app._excluded_attributes_for_dump_pool("document")
        self.assertEqual({"object_name", "authors", "att_parent_single", "att_parent_repeat"}, excluded)

    def test_gui_copy_custom_type_attributes_copies_single_and_repeat_only(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_scope_states = {
            "document": {
                "dt_source": {
                    "single": ["b_attr", "a_attr"],
                    "repeat": ["d_attr", "c_attr"],
                    "exclude": ["x"],
                    "mappings": [{"name": "m1"}],
                    "target_only": [],
                },
                "dt_target": {
                    "single": ["old_single"],
                    "repeat": ["old_repeat"],
                    "exclude": ["keep_exclude"],
                    "mappings": [{"name": "keep_mapping"}],
                    "target_only": ["keep_target_only"],
                },
            }
        }
        copied = app._copy_custom_type_attributes("document", "dt_source", "dt_target")
        self.assertTrue(copied)
        self.assertEqual(["a_attr", "b_attr"], app.job_scope_states["document"]["dt_target"]["single"])
        self.assertEqual(["c_attr", "d_attr"], app.job_scope_states["document"]["dt_target"]["repeat"])
        self.assertEqual(["keep_exclude"], app.job_scope_states["document"]["dt_target"]["exclude"])
        self.assertEqual([{"name": "keep_mapping"}], app.job_scope_states["document"]["dt_target"]["mappings"])
        self.assertEqual(["keep_target_only"], app.job_scope_states["document"]["dt_target"]["target_only"])

    def test_cli_resolve_job_definition_uses_standard_mappings_and_override_effective_excludes(self) -> None:
        job = JobConfig(name="document", type="document")
        config = self._app_config_for_jobs(
            job,
            standard_definitions={
                "document": StandardDefinition(
                    single_attributes=["object_name"],
                    repeat_attributes=["authors"],
                    exclude_attributes=["i_contents_id"],
                    attribute_mappings=[{"name": "legacy_object_id", "source": "r_object_id", "target_candidates": ["att_legacy_object_id"]}],
                )
            },
            type_overrides={
                "document": {
                    "dm_document": OverrideDefinition(
                        custom_single_attributes=["att_custom"],
                        exclude_attributes=["acl_name"],
                        attribute_mappings=[{"name": "legacy_object_id", "source": "r_object_id", "target": "att_legacy_object_id_2026"}],
                    )
                }
            },
        )
        resolved_standard = _resolve_job_definition(config, job, None)
        self.assertEqual(["i_contents_id"], resolved_standard.exclude_attributes)
        self.assertEqual("att_legacy_object_id", resolved_standard.attribute_mappings[0]["target_candidates"][0])
        resolved_custom = _resolve_job_definition(config, job, "dm_document")
        self.assertEqual(["object_name", "att_custom"], resolved_custom.single_attributes)
        self.assertEqual(["acl_name"], resolved_custom.exclude_attributes)
        self.assertEqual("att_legacy_object_id_2026", resolved_custom.attribute_mappings[0]["target"])

    def test_cli_resolve_job_definition_uses_parent_override_when_flagged(self) -> None:
        job = JobConfig(name="document", type="document")
        config = self._app_config_for_jobs(
            job,
            standard_definitions={
                "document": StandardDefinition(
                    standard_type_name="dm_document",
                    single_attributes=["object_name"],
                    repeat_attributes=["authors"],
                    exclude_attributes=["i_contents_id"],
                    attribute_mappings=[{"name": "legacy_object_id", "source": "r_object_id", "target_candidates": ["att_legacy_object_id"]}],
                )
            },
            type_overrides={
                "document": {
                    "dt_all_document": OverrideDefinition(
                        custom_single_attributes=["att_parent_single"],
                        custom_repeat_attributes=["att_parent_repeat"],
                        exclude_attributes=["acl_name"],
                        attribute_mappings=[{"name": "legacy_object_id", "source": "r_object_id", "target": "att_legacy_object_id_2026"}],
                        use_as_parent=True,
                    ),
                    "dt_reg_document": OverrideDefinition(custom_single_attributes=["att_child_single"]),
                }
            },
        )
        resolved_parent = _resolve_job_definition(config, job, "dt_all_document")
        self.assertEqual(["object_name", "att_parent_single"], resolved_parent.single_attributes)
        self.assertEqual(["acl_name"], resolved_parent.exclude_attributes)
        self.assertEqual("att_legacy_object_id_2026", resolved_parent.attribute_mappings[0]["target"])
        resolved_child = _resolve_job_definition(config, job, "dt_reg_document")
        self.assertEqual(["object_name", "att_parent_single", "att_child_single"], resolved_child.single_attributes)
        self.assertEqual(["acl_name"], resolved_child.exclude_attributes)
        self.assertEqual("att_legacy_object_id_2026", resolved_child.attribute_mappings[0]["target"])

    def test_cli_resolve_job_definition_aligns_child_mapping_names_to_parent(self) -> None:
        job = JobConfig(name="document", type="document")
        config = self._app_config_for_jobs(
            job,
            standard_definitions={"document": StandardDefinition(standard_type_name="dm_document")},
            type_overrides={
                "document": {
                    "dt_all_document": OverrideDefinition(
                        attribute_mappings=[
                            {"name": "MPG1", "source": "r_object_id", "target": "att_legacy_object_id_2026"},
                            {"name": "MPG2", "source": "r_modifier", "target": "att_legacy_modifier_2026"},
                        ],
                        use_as_parent=True,
                    ),
                    "dt_reg_document": OverrideDefinition(
                        attribute_mappings=[
                            {"name": "att_legacy_object_id_2026", "source": "r_object_id", "target": "att_legacy_object_id_2026"},
                            {"name": "att_legacy_modifier_2026", "source": "r_modifier", "target": "att_legacy_modifier_2026"},
                        ]
                    ),
                }
            },
        )
        resolved_child = _resolve_job_definition(config, job, "dt_reg_document")
        self.assertEqual("MPG1", resolved_child.attribute_mappings[0]["name"])
        self.assertEqual("MPG2", resolved_child.attribute_mappings[1]["name"])

    def test_document_multi_file_standard_type_does_not_inherit_default_document_mappings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            document_dir = root / "document"
            document_dir.mkdir()
            idcorr_path.write_text("Revision,SRC_DOC_10,TGT_DOC_10\n", encoding="utf-8")
            (document_dir / "SQL10_source_dm_document.csv").write_text(
                "r_object_id,object_name\nSRC_DOC_10,Doc 10\n",
                encoding="utf-8",
            )
            (document_dir / "SQL10_target_dm_document.csv").write_text(
                "r_object_id,object_name\nTGT_DOC_10,Doc 10\n",
                encoding="utf-8",
            )
            job = JobConfig(
                name="document",
                type="document",
                source_dir="./document",
                target_dir="./document",
                options={"csv_file_condition": "*.csv"},
            )
            config = self._app_config_for_jobs(
                job,
                standard_definitions={
                    "document": StandardDefinition(
                        standard_type_name="dm_document",
                        single_attributes=["object_name"],
                        repeat_attributes=[],
                        exclude_attributes=[],
                        attribute_mappings=[],
                    )
                },
                type_overrides={
                    "document": {
                        "dt_all_document": OverrideDefinition(
                            attribute_mappings=[{"name": "MPG1", "source": "r_object_id", "target": "att_legacy_object_id_2026"}],
                            use_as_parent=True,
                        )
                    }
                },
            )
            config.root_dir = root
            artifacts = _run_job(config, job, load_idcorr(IdCorrConfig(file=idcorr_path)), MultiValueNormalizeConfig())
            self.assertEqual(0, len(artifacts.warnings))
            self.assertEqual("MATCH", artifacts.results[0].result_type)

    def test_gui_split_common_base_for_file_paths(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_path = Path.cwd() / "compare_config.yaml"
        detail_dir, source_name, target_name = app._split_common_base(
            "./input/content/SQL01_source_dmr_content.csv",
            "./input/content/SQL01_target_dmr_content.csv",
        )
        self.assertTrue(detail_dir.endswith("input\\content") or detail_dir.endswith("input/content"))
        self.assertEqual("SQL01_source_dmr_content.csv", source_name)
        self.assertEqual("SQL01_target_dmr_content.csv", target_name)

    def test_gui_split_common_base_for_document_dirs(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_path = Path.cwd() / "compare_config.yaml"
        detail_dir, source_name, target_name = app._split_common_base(
            "./input/document",
            "./input/document",
        )
        self.assertTrue(detail_dir.endswith("input") or detail_dir.endswith("input"))
        self.assertEqual("document", source_name)
        self.assertEqual("document", target_name)

    def test_gui_split_common_base_for_folder_dirs(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_path = Path.cwd() / "config" / "compare_config.yaml"
        source_dir, target_dir, csv_condition = app._split_multi_file_job_paths(
            "folder",
            {"source_dir": "./input/folder", "target_dir": "./input/folder", "csv_file_condition": "*.csv"},
        )
        self.assertTrue(source_dir.endswith("input\\folder") or source_dir.endswith("input/folder"))
        self.assertTrue(target_dir.endswith("input\\folder") or target_dir.endswith("input/folder"))
        self.assertEqual("*.csv", csv_condition)

    def test_gui_normalize_full_path_resolves_relative_path(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_path = Path.cwd() / "compare_config.yaml"
        normalized = app._normalize_full_path("./input/content", True)
        self.assertTrue(Path(normalized).is_absolute())

    def test_gui_build_run_summary_lines_reads_overall_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            (output_dir / "overall_summary.csv").write_text(
                '"job_name","result_count","match_count","diff_count","source_only_count","target_only_count","error_count","warning_count"\n'
                '"content","10","8","1","1","0","2","3"\n',
                encoding="utf-8",
            )
            (output_dir / "overall_error_summary.csv").write_text(
                '"job_name","error_code","count"\n'
                '"content","SOURCE_REVISION_CONTENT_MISSING","2"\n',
                encoding="utf-8",
            )
            (output_dir / "overall_warning_summary.csv").write_text(
                '"job_name","warning_code","count"\n'
                '"content","BOTH_REVISION_CONTENT_MISSING","3"\n',
                encoding="utf-8",
            )
            lines = ComparisonToolApp._build_run_summary_lines(output_dir)
            self.assertIn("処理結果サマリ", lines)
            self.assertIn("  content: result=10 match=8 diff=1 source_only=1 target_only=0 error=2 warning=3", lines)
            self.assertIn("  content: SOURCE_REVISION_CONTENT_MISSING=2", lines)
            self.assertIn("  content: BOTH_REVISION_CONTENT_MISSING=3", lines)

    def test_parse_documentum_dump_classifies_single_and_repeat_attributes(self) -> None:
        dump_text = (
            "USER ATTRIBUTES\n\n"
            "  object_name                     : test\n"
            "  authors                       []: <none>\n"
            "  owner_name                      : dmadmin\n"
            "  r_version_label              [0]: 0.1\n"
            "                               [1]: CURRENT\n"
        )
        result = ComparisonToolApp._parse_documentum_dump(dump_text)
        self.assertEqual("repeat", result["authors"])
        self.assertEqual("single", result["owner_name"])
        self.assertEqual("repeat", result["r_version_label"])
        self.assertNotIn("[1]", result)

    def test_parse_documentum_dump_without_object_name(self) -> None:
        dump_text = (
            "USER ATTRIBUTES\n\n"
            "  r_object_id                     : 0900000180000001\n"
            "  keywords                      []: alpha\n"
            "                               [1]: beta\n"
            "  r_object_type                   : d2c_snapshot\n"
        )
        result = ComparisonToolApp._parse_documentum_dump(dump_text)
        self.assertEqual("single", result["r_object_id"])
        self.assertEqual("repeat", result["keywords"])
        self.assertEqual("single", result["r_object_type"])

    def test_dump_load_restarts_single_and_repeat_lists_from_empty_pool_basis(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_active_scope_keys = {"document": "standard"}
        app.job_scope_states = {"document": {"standard": {"single": [], "repeat": [], "exclude": [], "mappings": [], "pool": [], "dump_classifications": {}, "use_as_parent": False}}}
        app.job_dump_classifications = {"document": {}}
        app.job_single_attribute_models = {"document": ["old_single"]}
        app.job_repeat_attribute_models = {"document": ["old_repeat"]}
        app.job_attribute_pool_models = {"document": []}
        app.job_single_attribute_views = {"document": None}
        app.job_repeat_attribute_views = {"document": None}
        app.job_attribute_pool_views = {"document": None}
        app._refresh_attribute_table = lambda tree, values: None
        classifications = app._parse_documentum_dump(
            "USER ATTRIBUTES\n\n"
            "  object_name                     : test\n"
            "  authors                       []: <none>\n"
            "  custom_a                        : x\n"
        )
        app.job_dump_classifications["document"] = classifications
        app.job_single_attribute_models["document"] = []
        app.job_repeat_attribute_models["document"] = []
        excluded = app._excluded_attributes_for_dump_pool("document")
        app.job_attribute_pool_models["document"] = app._sorted_unique([attr for attr in classifications if attr not in excluded])
        self.assertEqual([], app.job_single_attribute_models["document"])
        self.assertEqual([], app.job_repeat_attribute_models["document"])
        self.assertEqual(["authors", "custom_a", "object_name"], app.job_attribute_pool_models["document"])

    def test_single_type_job_dump_pool_does_not_exclude_standard_attributes(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_active_scope_keys = {"d2snapshot": "job_override"}
        app.job_scope_states = {
            "d2snapshot": {
                "standard": {
                    "single": ["object_name", "title"],
                    "repeat": ["authors"],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": False,
                },
                "job_override": {
                    "single": [],
                    "repeat": [],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": False,
                },
            }
        }
        self.assertEqual(set(), app._excluded_attributes_for_dump_pool("d2snapshot"))

    def test_auto_assign_dump_attributes_for_single_type_job_assigns_standard_attributes(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.job_active_scope_keys = {"d2snapshot": "job_override"}
        app.job_scope_states = {
            "d2snapshot": {
                "standard": {
                    "single": ["object_name", "title"],
                    "repeat": ["authors"],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": False,
                },
                "job_override": {
                    "single": [],
                    "repeat": [],
                    "exclude": [],
                    "mappings": [],
                    "target_only": [],
                    "pool": [],
                    "dump_classifications": {},
                    "use_as_parent": False,
                },
            }
        }
        app.job_dump_classifications = {
            "d2snapshot": {
                "object_name": "single",
                "title": "single",
                "authors": "repeat",
                "i_direct_dsc": "single",
            }
        }
        app.job_single_attribute_models = {"d2snapshot": []}
        app.job_repeat_attribute_models = {"d2snapshot": []}
        app.job_attribute_pool_models = {"d2snapshot": ["object_name", "title", "authors", "i_direct_dsc"]}
        app.job_single_attribute_views = {"d2snapshot": None}
        app.job_repeat_attribute_views = {"d2snapshot": None}
        app.job_attribute_pool_views = {"d2snapshot": None}
        app._refresh_attribute_table = lambda tree, values: None
        app._auto_assign_dump_attributes("d2snapshot")
        self.assertEqual(["i_direct_dsc", "object_name", "title"], app.job_single_attribute_models["d2snapshot"])
        self.assertEqual(["authors"], app.job_repeat_attribute_models["d2snapshot"])
        self.assertEqual([], app.job_attribute_pool_models["d2snapshot"])

    def test_run_autosave_saves_current_config_without_announcement(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app._suspend_autosave = False
        app._autosave_after_id = "after-1"
        app.config_path = Path("config/compare_config.local.yaml")
        captured: list[tuple[Path, bool, bool]] = []

        def fake_save(path=None, update_current_path=True, announce=True):
            captured.append((path, update_current_path, announce))

        app.save_config = fake_save
        app._run_autosave()
        self.assertIsNone(app._autosave_after_id)
        self.assertEqual([(Path("config/compare_config.local.yaml"), True, False)], captured)

    def test_queue_autosave_replaces_previous_timer(self) -> None:
        class DummyRoot:
            def __init__(self) -> None:
                self.cancelled: list[str] = []
                self.calls: list[tuple[int, object]] = []

            def after_cancel(self, after_id: str) -> None:
                self.cancelled.append(after_id)

            def after(self, delay: int, callback) -> str:
                self.calls.append((delay, callback))
                return "after-2"

        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.root = DummyRoot()
        app._suspend_autosave = False
        app._autosave_after_id = "after-1"
        app.config_path = Path("config/compare_config.local.yaml")
        app._queue_autosave()
        self.assertEqual(["after-1"], app.root.cancelled)
        self.assertEqual(1, len(app.root.calls))
        self.assertEqual(250, app.root.calls[0][0])
        self.assertEqual("after-2", app._autosave_after_id)

    def test_update_window_size_state_updates_config_and_label(self) -> None:
        class DummyVar:
            def __init__(self) -> None:
                self.value = ""

            def set(self, value: str) -> None:
                self.value = value

        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.window_size_var = DummyVar()
        app.config_data = {}
        queued: list[str] = []
        app._queue_autosave = lambda: queued.append("autosave")
        app._update_window_size_state(1600, 1000)
        self.assertEqual("現在サイズ: 1600 x 1000", app.window_size_var.value)
        self.assertEqual({"width": 1600, "height": 1000}, app.config_data["ui_window"])
        self.assertEqual(["autosave"], queued)

    def test_apply_config_to_form_loads_single_type_jobs_from_standard_scope(self) -> None:
        app = ComparisonToolApp.__new__(ComparisonToolApp)
        app.config_data = {
            "global": {
                "standard_definitions": {
                    "d2snapshot": {
                        "single_attributes": ["object_name", "title"],
                        "repeat_attributes": ["authors"],
                    }
                }
            },
            "comparison_jobs": [{"name": "d2snapshot", "type": "d2snapshot", "enabled": True}],
        }
        app.path_vars = {key: type("Var", (), {"set": lambda self, value: None, "get": lambda self: ""})() for key in [
            "idcorr.file", "output.base_dir", "sql_export.output_dir",
            "cabinet.source_dir", "cabinet.target_dir", "cabinet.csv_condition",
            "folder.source_dir", "folder.target_dir", "folder.csv_condition",
            "document.source_dir", "document.target_dir", "document.csv_condition",
            "content.detail_dir", "content.source_name", "content.target_name",
            "d2snapshot.detail_dir", "d2snapshot.source_name", "d2snapshot.target_name",
            "snapshot.detail_dir", "snapshot.source_name", "snapshot.target_name",
            "vd_structure.detail_dir", "vd_structure.source_name", "vd_structure.target_name",
            "snapshot_structure.detail_dir", "snapshot_structure.source_name", "snapshot_structure.target_name",
        ]}
        app.display_mode_var = type("Var", (), {"set": lambda self, value: None})()
        app.sql_export_source_db_var = type("Var", (), {"set": lambda self, value: None})()
        app.sql_export_target_db_var = type("Var", (), {"set": lambda self, value: None})()
        app.sql_file_prefix_vars = {job: type("Var", (), {"set": lambda self, value: None})() for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_enabled_vars = {job: type("Var", (), {"set": lambda self, value: None})() for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_scope_states = {job: {} for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_scope_inherited_states = {job: {} for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_scope_vars = {}
        app.job_scope_selectors = {}
        app.job_scope_value_maps = {}
        app.job_active_scope_keys = {}
        app.header_preview_widgets = {}
        app.job_exclude_widgets = {}
        app.job_multi_standard_widgets = {}
        app.job_multi_custom_widgets = {}
        app.job_mapping_models = {job: [] for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_single_attribute_models = {job: [] for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_repeat_attribute_models = {job: [] for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_exclude_models = {job: [] for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_target_only_models = {job: [] for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_attribute_pool_models = {job: [] for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        app.job_dump_classifications = {job: {} for job in ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]}
        jobs = ["cabinet", "folder", "document", "content", "d2snapshot", "snapshot", "vd_structure", "snapshot_structure"]
        app.job_single_attribute_views = {job: None for job in jobs}
        app.job_repeat_attribute_views = {job: None for job in jobs}
        app.job_exclude_views = {job: None for job in jobs}
        app.job_target_only_views = {job: None for job in jobs}
        app.job_attribute_pool_views = {job: None for job in jobs}
        app._refresh_attribute_table = lambda tree, values: None
        app._refresh_mapping_view = lambda job_name: None
        app._refresh_standard_attribute_view = lambda: None
        app._configure_scope_selector = lambda job_name: None
        app._resolve_config_path = lambda value, directory: value
        app._get_nested = ComparisonToolApp._get_nested.__get__(app, ComparisonToolApp)
        app._split_multi_file_job_paths = lambda job_name, job: ("", "", "")
        app._split_job_paths = lambda job_name, job: ("", "", "")
        app._effective_job_settings = lambda job_name, job: job
        app._load_standard_attribute_models = lambda: None
        app._load_scope_models = ComparisonToolApp._load_scope_models.__get__(app, ComparisonToolApp)
        app._apply_config_to_form()
        self.assertEqual("standard", app.job_active_scope_keys["d2snapshot"])
        self.assertEqual(["object_name", "title"], app.job_single_attribute_models["d2snapshot"])
        self.assertEqual(["authors"], app.job_repeat_attribute_models["d2snapshot"])

    def test_config_loader_flattens_structured_multi_value_attributes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "config.yaml"
            config_path.write_text(
                "idcorr:\n"
                "  file: ./input/idcorr.csv\n"
                "global:\n"
                "  defaults:\n"
                "    document:\n"
                "      multi_value_attributes:\n"
                "        standard:\n"
                "        - authors\n"
                "        custom:\n"
                "        - att_link_author\n"
                "output:\n"
                "  base_dir: ./output\n"
                "comparison_jobs:\n"
                "- name: document\n"
                "  type: document\n"
                "  multi_value_attributes:\n"
                "    standard:\n"
                "    - keywords\n"
                "    custom:\n"
                "    - att_link_qa\n",
                encoding="utf-8",
            )
            config = load_config(config_path)
            self.assertEqual(["authors", "att_link_author"], config.defaults_by_job_type["document"]["multi_value_attributes"])
            self.assertEqual(["keywords", "att_link_qa"], config.comparison_jobs[0].multi_value_attributes)

    def test_config_loader_merges_local_override_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_path = Path(tmp) / "compare_config.yaml"
            local_path = Path(tmp) / "compare_config.local.yaml"
            base_path.write_text(
                "idcorr:\n"
                "  file: ./input/idcorr.csv\n"
                "output:\n"
                "  base_dir: ./output\n"
                "comparison_jobs:\n"
                "- name: content\n"
                "  type: content\n"
                "  source: ./input/content/default_source.csv\n"
                "  target: ./input/content/default_target.csv\n",
                encoding="utf-8",
            )
            local_path.write_text(
                "output:\n"
                "  base_dir: ./custom_output\n"
                "comparison_jobs:\n"
                "- name: content\n"
                "  type: content\n"
                "  source: ./input/content/local_source.csv\n"
                "  target: ./input/content/local_target.csv\n",
                encoding="utf-8",
            )
            config = load_config(base_path)
            self.assertTrue(str(config.output.base_dir).endswith("custom_output"))
            self.assertEqual("./input/content/local_source.csv", config.comparison_jobs[0].source)

    def test_config_loader_reads_new_standard_and_override_structures(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config_path = Path(tmp) / "compare_config.yaml"
            config_path.write_text(
                "idcorr:\n"
                "  file: ./input/idcorr.csv\n"
                "global:\n"
                "  standard_definitions:\n"
                "    document:\n"
                "      standard_type_name: dm_document\n"
                "      sql_object_name: dm_document\n"
                "      single_attributes:\n"
                "      - r_object_id\n"
                "      - object_name\n"
                "      repeat_attributes:\n"
                "      - authors\n"
                "      exclude_attributes:\n"
                "      - i_contents_id\n"
                "output:\n"
                "  base_dir: ./output\n"
                "comparison_jobs:\n"
                "- name: document\n"
                "  type: document\n"
                "type_overrides:\n"
                "  document:\n"
                "    dm_document:\n"
                "      custom_single_attributes:\n"
                "      - att_legacy_object_id\n"
                "      custom_repeat_attributes:\n"
                "      - object_name\n"
                "      exclude_attributes:\n"
                "      - acl_name\n"
                "      attribute_mappings:\n"
                "      - name: legacy_object_id\n"
                "        source: r_object_id\n"
                "        target: att_legacy_object_id\n"
                "job_overrides:\n"
                "  content:\n"
                "    custom_repeat_attributes:\n"
                "    - keywords\n",
                encoding="utf-8",
            )
            config = load_config(config_path)
            self.assertEqual(["r_object_id", "object_name"], config.standard_definitions["document"].single_attributes)
            self.assertEqual(["authors"], config.standard_definitions["document"].repeat_attributes)
            self.assertEqual(["i_contents_id"], config.standard_definitions["document"].exclude_attributes)
            self.assertEqual(["att_legacy_object_id"], config.type_overrides["document"]["dm_document"].custom_single_attributes)
            self.assertEqual(["object_name"], config.type_overrides["document"]["dm_document"].custom_repeat_attributes)
            self.assertEqual(["acl_name"], config.type_overrides["document"]["dm_document"].exclude_attributes)
            self.assertEqual("att_legacy_object_id", config.type_overrides["document"]["dm_document"].attribute_mappings[0]["target"])
            self.assertFalse(config.type_overrides["document"]["dm_document"].use_as_parent)
            self.assertEqual(["keywords"], config.job_overrides["content"].custom_repeat_attributes)
            self.assertEqual("dm_document", config.standard_definitions["document"].standard_type_name)
            self.assertEqual("dm_document", config.standard_definitions["document"].sql_object_name)

    def test_config_loader_merges_local_jobs_by_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base_path = Path(tmp) / "compare_config.yaml"
            local_path = Path(tmp) / "compare_config.local.yaml"
            base_path.write_text(
                "idcorr:\n"
                "  file: ./input/idcorr.csv\n"
                "output:\n"
                "  base_dir: ./output\n"
                "comparison_jobs:\n"
                "- name: document\n"
                "  type: document\n"
                "  enabled: true\n"
                "  source_dir: ./input/document\n"
                "  target_dir: ./input/document\n"
                "- name: content\n"
                "  type: content\n"
                "  source: ./input/content/default_source.csv\n"
                "  target: ./input/content/default_target.csv\n",
                encoding="utf-8",
            )
            local_path.write_text(
                "comparison_jobs:\n"
                "- name: content\n"
                "  enabled: false\n"
                "  source: ./input/content/local_source.csv\n"
                "- name: document\n"
                "  csv_file_condition: SQL*_*.csv\n",
                encoding="utf-8",
            )
            config = load_config(base_path)
            document_job = next(job for job in config.comparison_jobs if job.name == "document")
            content_job = next(job for job in config.comparison_jobs if job.name == "content")
            self.assertEqual("document", document_job.type)
            self.assertEqual("SQL*_*.csv", document_job.options["csv_file_condition"])
            self.assertEqual("./input/content/local_source.csv", content_job.source)
            self.assertEqual("./input/content/default_target.csv", content_job.target)
            self.assertFalse(content_job.enabled)

    def test_standard_compare_handles_multi_value_match(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source.csv"
            target_path = root / "target.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,object_name,authors,keywords,r_modify_date,r_creation_date,r_modifier\n"
                "SRC_DOC_1,Doc A,Alice|Bob,alpha|beta,2026-01-01,2025-12-31,user1\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,object_name,authors,keywords,att_legacy_object_id_2026,att_legacy_modify_date_2026,att_legacy_create_date_2026,att_legacy_modifier_2026\n"
                "TGT_DOC_1,Doc A,Bob|Alice,beta|alpha,SRC_DOC_1,2026-01-01,2025-12-31,user1\n",
                encoding="utf-8",
            )
            job = JobConfig(name="document_test", type="document")
            job.attribute_mappings = list(DEFAULT_DOCUMENT_MAPPINGS)
            job.exclude_attributes = list(DEFAULT_DOCUMENT_EXCLUDES)
            job.multi_value_attributes = list(DEFAULT_MULTI_VALUE_ATTRIBUTES) + ["att_link_*"]
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual([], artifacts.results[0].diff_attributes)

    def test_document_compare_scopes_idcorr_to_current_file_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source.csv"
            target_path = root / "target.csv"
            idcorr_path.write_text(
                "Revision,SRC_DOC_1,TGT_DOC_1\n"
                "Revision,SRC_OTHER,TGT_OTHER\n",
                encoding="utf-8",
            )
            source_path.write_text(
                "r_object_id,object_name,r_modify_date,r_creation_date,r_modifier\n"
                "SRC_DOC_1,Doc A,2026-01-01,2025-12-31,user1\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,object_name,att_legacy_object_id_2026,att_legacy_modify_date_2026,att_legacy_create_date_2026,att_legacy_modifier_2026\n"
                "TGT_DOC_1,Doc A,SRC_DOC_1,2026-01-01,2025-12-31,user1\n",
                encoding="utf-8",
            )
            job = JobConfig(name="document_test", type="document")
            job.attribute_mappings = [{"name": "att_legacy_object_id_2026", "source": "r_object_id", "target": "att_legacy_object_id_2026"}]
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertFalse(any(error.error_code in {"SOURCE_ID_NOT_FOUND", "TARGET_ID_NOT_FOUND"} for error in artifacts.errors))

    def test_snapshot_compare_scopes_idcorr_to_current_file_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source.csv"
            target_path = root / "target.csv"
            idcorr_path.write_text(
                "Revision,SRC_DOC_1,TGT_DOC_1\n"
                "Revision,SRC_OTHER,TGT_OTHER\n",
                encoding="utf-8",
            )
            source_path.write_text(
                "r_object_id,object_name,r_modify_date,r_creation_date,r_modifier\n"
                "SRC_DOC_1,Snapshot A,2026-01-01,2025-12-31,user1\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,object_name,att_legacy_object_id_2026,att_legacy_modify_date_2026,att_legacy_create_date_2026,att_legacy_modifier_2026\n"
                "TGT_DOC_1,Snapshot A,SRC_DOC_1,2026-01-01,2025-12-31,user1\n",
                encoding="utf-8",
            )
            job = JobConfig(name="snapshot_test", type="snapshot")
            job.attribute_mappings = [{"name": "att_legacy_object_id_2026", "source": "r_object_id", "target": "att_legacy_object_id_2026"}]
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertFalse(any(error.error_code in {"SOURCE_ID_NOT_FOUND", "TARGET_ID_NOT_FOUND"} for error in artifacts.errors))

    def test_document_mapping_missing_target_column_is_reported_not_crash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source.csv"
            target_path = root / "target.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,object_name,r_modify_date,r_creation_date,r_modifier\n"
                "SRC_DOC_1,Doc A,2026-01-01,2025-12-31,user1\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,object_name,att_legacy_object_id,att_legacy_modify_date,att_legacy_creation_date\n"
                "TGT_DOC_1,Doc A,SRC_DOC_1,2026-01-01,2025-12-31\n",
                encoding="utf-8",
            )
            job = JobConfig(name="document_test", type="document")
            job.attribute_mappings = [
                {"name": "att_legacy_object_id_2026", "source": "r_object_id", "target": "att_legacy_object_id_2026"},
                {"name": "att_legacy_modify_date_2026", "source": "r_modify_date", "target": "att_legacy_modify_date_2026"},
            ]
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertTrue(any(warning.warning_code == "MAPPING_TARGET_COLUMN_MISSING" for warning in artifacts.warnings))

    def test_excluded_attribute_is_output_as_ref_without_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source.csv"
            target_path = root / "target.csv"
            idcorr_path.write_text("Folder,0bSRC_1,0bTGT_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,object_name,r_creator_name\n"
                "0bSRC_1,Folder A,user_src\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,object_name,r_creator_name\n"
                "0bTGT_1,Folder A,user_tgt\n",
                encoding="utf-8",
            )
            job = JobConfig(name="folder_test", type="folder")
            job.exclude_attributes = ["r_creator_name", "r_object_id"]
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual([], artifacts.results[0].diff_attributes)
            self.assertEqual("user_src", artifacts.results[0].source_values["ref_r_creator_name"])
            self.assertEqual("user_tgt", artifacts.results[0].target_values["ref_r_creator_name"])

    def test_result_writer_normalizes_newlines_and_null_dates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            artifacts = JobArtifacts(
                results=[
                    ResultRecord(
                        job_name="test",
                        result_type="DIFF",
                        source_id="1",
                        target_id="2",
                        source_values={"title": "A,B", "memo": "line1\nline2", "date_attr": "01/01/1753 00:00:00"},
                        target_values={"title": "A,B", "memo": "line1\r\nline2", "date_attr": ""},
                        diff_attributes=["memo"],
                    )
                ]
            )
            write_job_outputs(output_dir, "sample", artifacts, "all")
            with (output_dir / "sample" / "sample_result.csv").open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual("A,B", rows[0]["sre_title"])
            self.assertEqual("line1\\nline2", rows[0]["sre_memo"])
            self.assertEqual("", rows[0]["sre_date_attr"])

    def test_result_writer_uses_mapping_based_result_headers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            artifacts = JobArtifacts(
                results=[
                    ResultRecord(
                        job_name="test",
                        result_type="DIFF",
                        source_id="1",
                        target_id="2",
                        source_values={"legacy_object_id_r_object_id": "SRC001"},
                        target_values={"legacy_object_id_att_legacy_object_id_2026": "SRC001"},
                        diff_attributes=[],
                    )
                ]
            )
            write_job_outputs(output_dir, "sample", artifacts, "all")
            with (output_dir / "sample" / "sample_result.csv").open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual("SRC001", rows[0]["sre_legacy_object_id_r_object_id"])
            self.assertEqual("SRC001", rows[0]["tgt_legacy_object_id_att_legacy_object_id_2026"])

    def test_result_writer_interleaves_source_and_target_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            artifacts = JobArtifacts(
                results=[
                    ResultRecord(
                        job_name="test",
                        result_type="DIFF",
                        source_id="1",
                        target_id="2",
                        source_values={"A": "a1", "B_src": "b1"},
                        target_values={"A": "a2", "B_tgt": "b2"},
                        diff_attributes=["A"],
                        output_pairs=[("A", "A"), ("B_src", "B_tgt")],
                    )
                ]
            )
            write_job_outputs(output_dir, "sample", artifacts, "all")
            with (output_dir / "sample" / "sample_result.csv").open("r", encoding="utf-8", newline="") as handle:
                header = next(csv.reader(handle))
            self.assertEqual(
                ["sre_A", "tgt_A", "sre_B_src", "tgt_B_tgt"],
                header[6:10],
            )

    def test_error_writer_expands_structured_detail_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            artifacts = JobArtifacts(
                errors=[
                    ErrorRecord(
                        job_name="test",
                        error_code="ATTRIBUTE_COLUMN_MISSING",
                        message="missing",
                        source_id="src1",
                        target_id="tgt1",
                        details={"attribute": "legacy_object_id", "source_column": "r_object_id", "target_column": "att_legacy_object_id_2026"},
                    )
                ]
            )
            write_job_outputs(output_dir, "sample", artifacts, "all")
            with (output_dir / "sample" / "sample_error.csv").open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual("legacy_object_id", rows[0]["detail_attribute"])
            self.assertEqual("r_object_id", rows[0]["detail_source_column"])
            self.assertEqual("att_legacy_object_id_2026", rows[0]["detail_target_column"])

    def test_write_overall_outputs_creates_summary_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            artifacts_by_job = {
                "content": JobArtifacts(
                    results=[
                        ResultRecord("content", "DIFF", "s1", "t1", {"title": "A"}, {"title": "B"}, ["title"]),
                        ResultRecord("content", "SOURCE_ONLY", "s2", "", {"title": "C"}, {}, []),
                    ],
                    errors=[
                        ErrorRecord("content", "DUPLICATE_SOURCE_CONTENT_KEY", "dup", source_id="s1", details={"missing_side": "source"}),
                    ],
                    warnings=[
                        WarningRecord("content", "BOTH_REVISION_CONTENT_MISSING", "warn", source_id="s2", target_id="t2", details={"missing_side": "both"}),
                    ],
                ),
                "document": JobArtifacts(
                    results=[ResultRecord("document", "MATCH", "d1", "d2", {"name": "X"}, {"name": "X"}, [])],
                    errors=[],
                ),
            }
            write_overall_outputs(output_dir, artifacts_by_job, "all")
            self.assertTrue((output_dir / "overall_summary.csv").exists())
            self.assertTrue((output_dir / "overall_error_summary.csv").exists())
            self.assertTrue((output_dir / "overall_error_detail.csv").exists())
            self.assertTrue((output_dir / "overall_warning_summary.csv").exists())
            self.assertTrue((output_dir / "overall_warning_detail.csv").exists())
            self.assertTrue((output_dir / "overall_result_summary.txt").exists())
            with (output_dir / "overall_error_summary.csv").open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual("content", rows[0]["job_name"])
            self.assertEqual("DUPLICATE_SOURCE_CONTENT_KEY", rows[0]["error_code"])
            with (output_dir / "overall_error_detail.csv").open("r", encoding="utf-8", newline="") as handle:
                detail_rows = list(csv.DictReader(handle))
            self.assertEqual("content", detail_rows[0]["job_name"])
            self.assertEqual("source", detail_rows[0]["detail_missing_side"])
            with (output_dir / "overall_warning_summary.csv").open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertEqual("content", rows[0]["job_name"])
            self.assertEqual("BOTH_REVISION_CONTENT_MISSING", rows[0]["warning_code"])
            with (output_dir / "overall_warning_detail.csv").open("r", encoding="utf-8", newline="") as handle:
                detail_rows = list(csv.DictReader(handle))
            self.assertEqual("content", detail_rows[0]["job_name"])
            self.assertEqual("both", detail_rows[0]["detail_missing_side"])
            summary_text = (output_dir / "overall_result_summary.txt").read_text(encoding="utf-8")
            self.assertIn("【コンテンツ】", summary_text)
            self.assertIn("比較対象レコード件数: 2", summary_text)
            self.assertIn("差異レコード件数: 1", summary_text)
            self.assertIn("DUPLICATE_SOURCE_CONTENT_KEY: 1件", summary_text)
            self.assertIn("BOTH_REVISION_CONTENT_MISSING: 1件", summary_text)

    def test_normalize_output_value_handles_nullish_date(self) -> None:
        self.assertEqual("", normalize_output_value("01/01/0001 00:00:00"))
        self.assertEqual("", normalize_output_value("1753-01-01 00:00:00"))

    def test_content_compare_expands_parent_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_content.csv"
            target_path = root / "target_content.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "SRC_CNT_1,SRC_DOC_1|IGNORED,0,pdf,Content A\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "TGT_CNT_1,TGT_DOC_1,0,pdf,Content A\n",
                encoding="utf-8",
            )
            artifacts = run_content_compare(
                JobConfig(name="content", type="content"),
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual(0, len(artifacts.errors))

    def test_content_compare_uses_parent_and_full_format_in_compare_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_content.csv"
            target_path = root / "target_content.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "SRC_CNT_1,SRC_DOC_1,2,pdf,Content A\n"
                "SRC_CNT_2,SRC_DOC_1,2,c2pdf,Content A\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "TGT_CNT_1,TGT_DOC_1,2,pdf,Content A\n"
                "TGT_CNT_2,TGT_DOC_1,2,c2pdf,Content A\n",
                encoding="utf-8",
            )
            artifacts = run_content_compare(
                JobConfig(name="content", type="content"),
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(2, len(artifacts.results))
            self.assertEqual(0, len(artifacts.errors))

    def test_content_compare_treats_rendition_difference_as_diff_not_target_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_content.csv"
            target_path = root / "target_content.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "SRC_CNT_1,SRC_DOC_1,3,pdf,Content A\n"
                "SRC_CNT_2,SRC_DOC_1,3,c2pdf,Content A\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "TGT_CNT_1,TGT_DOC_1,2,pdf,Content A\n"
                "TGT_CNT_2,TGT_DOC_1,2,c2pdf,Content A\n",
                encoding="utf-8",
            )
            artifacts = run_content_compare(
                JobConfig(name="content", type="content"),
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(2, len(artifacts.results))
            self.assertTrue(all(item.result_type == "DIFF" for item in artifacts.results))
            self.assertTrue(all("rendition" in item.diff_attributes for item in artifacts.results))

    def test_content_compare_reports_both_sides_missing_in_single_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_content.csv"
            target_path = root / "target_content.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "SRC_CNT_1,OTHER_SRC,0,pdf,Content A\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,parent_id,rendition,full_format,title\n"
                "TGT_CNT_1,OTHER_TGT,0,pdf,Content A\n",
                encoding="utf-8",
            )
            artifacts = run_content_compare(
                JobConfig(name="content", type="content"),
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(0, len(artifacts.errors))
            self.assertEqual(1, len(artifacts.warnings))
            self.assertEqual("BOTH_REVISION_CONTENT_MISSING", artifacts.warnings[0].warning_code)
            self.assertEqual("both", artifacts.warnings[0].details["missing_side"])

    def test_content_compare_respects_exclude_attributes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_content.csv"
            target_path = root / "target_content.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "r_object_id,parent_id,full_format,data_ticket,set_client,set_file,set_time,format,i_vstamp,parent_count,rendition,title\n"
                "SRC_CNT_1,SRC_DOC_1,pdf,AAA,clientA,fileA,timeA,fmtA,1,2,0,Content A\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "r_object_id,parent_id,full_format,data_ticket,set_client,set_file,set_time,format,i_vstamp,parent_count,rendition,title\n"
                "TGT_CNT_1,TGT_DOC_1,pdf,BBB,clientB,fileB,timeB,fmtB,9,7,3,Content A\n",
                encoding="utf-8",
            )
            artifacts = run_content_compare(
                JobConfig(
                    name="content",
                    type="content",
                    exclude_attributes=[
                        "data_ticket",
                        "set_client",
                        "set_file",
                        "set_time",
                        "format",
                        "i_vstamp",
                        "parent_count",
                        "rendition",
                    ],
                ),
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual([], artifacts.results[0].diff_attributes)

    def test_vd_structure_compare_matches_root_and_sort_seq(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_vd.csv"
            target_path = root / "target_vd.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "parent_id,parent_name,component_id,component_name,r_object_id,version_label,order_no,use_node_ver_label,follow_assembly,copy_child\n"
                "SRC_PARENT_1,Root VD,SRC_DOC_1,Root Doc,SRC_CONT_1,1.0,0,true,false,false\n"
                "SRC_PARENT_1,Root VD,SRC_DOC_1,Root Doc,SRC_CONT_2,1.0,1,true,false,false\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "parent_id,parent_name,component_id,component_name,r_object_id,version_label,order_no,use_node_ver_label,follow_assembly,copy_child\n"
                "TGT_PARENT_1,Root VD,TGT_DOC_1,Root Doc,TGT_CONT_1,1.0,0,true,false,false\n"
                "TGT_PARENT_1,Root VD,TGT_DOC_1,Root Doc,TGT_CONT_2,1.0,1,true,false,false\n",
                encoding="utf-8",
            )
            artifacts = run_vd_structure_compare(
                JobConfig(name="vd_structure", type="vd_structure"),
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(2, len(artifacts.results))
            self.assertTrue(all(result.result_type == "MATCH" for result in artifacts.results))
            self.assertEqual(0, len(artifacts.errors))

    def test_vd_structure_compare_respects_exclude_attributes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_vd.csv"
            target_path = root / "target_vd.csv"
            idcorr_path.write_text("Revision,SRC_DOC_1,TGT_DOC_1\n", encoding="utf-8")
            source_path.write_text(
                "parent_id,parent_name,component_id,component_name,r_object_id,version_label,order_no,use_node_ver_label,follow_assembly,copy_child\n"
                "SRC_PARENT_1,Root VD,SRC_DOC_1,Root Doc,SRC_CONT_1,1.0,0,true,false,false\n",
                encoding="utf-8",
            )
            target_path.write_text(
                "parent_id,parent_name,component_id,component_name,r_object_id,version_label,order_no,use_node_ver_label,follow_assembly,copy_child\n"
                "TGT_PARENT_1,Root VD,TGT_DOC_1,Root Doc,TGT_CONT_1,1.0,0,false,false,false\n",
                encoding="utf-8",
            )
            artifacts = run_vd_structure_compare(
                JobConfig(name="vd_structure", type="vd_structure", exclude_attributes=["use_node_ver_label"]),
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual([], artifacts.results[0].diff_attributes)

    def test_folder_like_excludes_object_id_from_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_folder.csv"
            target_path = root / "target_folder.csv"
            idcorr_path.write_text("Folder,0b_source,0b_target\n", encoding="utf-8")
            source_path.write_text("r_object_id,object_name\n0b_source,Folder A\n", encoding="utf-8")
            target_path.write_text("r_object_id,object_name\n0b_target,Folder A\n", encoding="utf-8")
            job = JobConfig(name="folder", type="folder")
            job.exclude_attributes = list(DEFAULT_FOLDER_LIKE_EXCLUDES)
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual("MATCH", artifacts.results[0].result_type)

    def test_cabinet_filters_folder_idcorr_by_0c_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_cabinet.csv"
            target_path = root / "target_cabinet.csv"
            idcorr_path.write_text(
                "Folder,0c_source,0c_target\n"
                "Folder,0b_source,0b_target\n",
                encoding="utf-8",
            )
            source_path.write_text("r_object_id,object_name\n0c_source,Cabinet A\n", encoding="utf-8")
            target_path.write_text("r_object_id,object_name\n0c_target,Cabinet A\n", encoding="utf-8")
            job = JobConfig(name="cabinet", type="cabinet")
            job.exclude_attributes = list(DEFAULT_FOLDER_LIKE_EXCLUDES)
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual(0, len(artifacts.errors))

    def test_folder_filters_folder_idcorr_by_0b_prefix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            source_path = root / "source_folder.csv"
            target_path = root / "target_folder.csv"
            idcorr_path.write_text(
                "Folder,0c_source,0c_target\n"
                "Folder,0b_source,0b_target\n",
                encoding="utf-8",
            )
            source_path.write_text("r_object_id,object_name\n0b_source,Folder A\n", encoding="utf-8")
            target_path.write_text("r_object_id,object_name\n0b_target,Folder A\n", encoding="utf-8")
            job = JobConfig(name="folder", type="folder")
            job.exclude_attributes = list(DEFAULT_FOLDER_LIKE_EXCLUDES)
            artifacts = run_standard_compare(
                job,
                source_path,
                target_path,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
            )
            self.assertEqual(1, len(artifacts.results))
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual(0, len(artifacts.errors))

    def test_multi_file_match_key_normalizes_source_target_stems(self) -> None:
        self.assertEqual("SQL04_dm_folder", _multi_file_match_key("SQL04_source_dm_folder", "source_target_name"))
        self.assertEqual("SQL04_dm_folder", _multi_file_match_key("SQL04_target_dm_folder", "source_target_name"))

    def test_folder_can_run_multiple_csv_files_from_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            folder_dir = root / "folder"
            folder_dir.mkdir()
            idcorr_path.write_text(
                "Folder,0b_source_04,0b_target_04\n"
                "Folder,0b_source_05,0b_target_05\n",
                encoding="utf-8",
            )
            (folder_dir / "SQL04_source_dm_folder.csv").write_text(
                "r_object_id,object_name\n0b_source_04,Folder 04\n",
                encoding="utf-8",
            )
            (folder_dir / "SQL04_target_dm_folder.csv").write_text(
                "r_object_id,object_name\n0b_target_04,Folder 04\n",
                encoding="utf-8",
            )
            (folder_dir / "SQL05_source_dm_folder.csv").write_text(
                "r_object_id,object_name\n0b_source_05,Folder 05\n",
                encoding="utf-8",
            )
            (folder_dir / "SQL05_target_dm_folder.csv").write_text(
                "r_object_id,object_name\n0b_target_05,Folder 05\n",
                encoding="utf-8",
            )
            job = JobConfig(name="folder", type="folder", source_dir="./folder", target_dir="./folder")
            config = self._app_config_for_jobs(job)
            config.root_dir = root
            artifacts = _run_job(config, job, load_idcorr(IdCorrConfig(file=idcorr_path)), MultiValueNormalizeConfig())
            self.assertEqual(2, len(artifacts.results))
            self.assertTrue(all(item.result_type == "MATCH" for item in artifacts.results))
            self.assertEqual(0, len(artifacts.errors))

    def test_document_can_run_multiple_csv_files_from_single_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            document_dir = root / "document"
            document_dir.mkdir()
            idcorr_path.write_text(
                "Revision,SRC_DOC_09,TGT_DOC_09\n"
                "Revision,SRC_DOC_10,TGT_DOC_10\n",
                encoding="utf-8",
            )
            (document_dir / "SQL09_source_dt_reg_document.csv").write_text(
                "r_object_id,object_name\nSRC_DOC_09,Doc 09\n",
                encoding="utf-8",
            )
            (document_dir / "SQL09_target_dt_reg_document.csv").write_text(
                "r_object_id,object_name\nTGT_DOC_09,Doc 09\n",
                encoding="utf-8",
            )
            (document_dir / "SQL10_source_dm_document.csv").write_text(
                "r_object_id,object_name\nSRC_DOC_10,Doc 10\n",
                encoding="utf-8",
            )
            (document_dir / "SQL10_target_dm_document.csv").write_text(
                "r_object_id,object_name\nTGT_DOC_10,Doc 10\n",
                encoding="utf-8",
            )
            job = JobConfig(
                name="document",
                type="document",
                source_dir="./document",
                target_dir="./document",
                options={"csv_file_condition": "*.csv"},
            )
            config = self._app_config_for_jobs(job)
            config.root_dir = root
            artifacts = _run_job(config, job, load_idcorr(IdCorrConfig(file=idcorr_path)), MultiValueNormalizeConfig())
            self.assertEqual(2, len(artifacts.results))
            self.assertEqual({"SRC_DOC_09", "SRC_DOC_10"}, {item.source_id for item in artifacts.results})
            self.assertEqual({"TGT_DOC_09", "TGT_DOC_10"}, {item.target_id for item in artifacts.results})
            self.assertFalse(any(item.result_type in {"SOURCE_ONLY", "TARGET_ONLY"} for item in artifacts.results))

    def test_cabinet_can_run_multiple_csv_files_from_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            cabinet_dir = root / "cabinet"
            cabinet_dir.mkdir()
            idcorr_path.write_text(
                "Folder,0c_source_02,0c_target_02\n"
                "Folder,0c_source_03,0c_target_03\n",
                encoding="utf-8",
            )
            (cabinet_dir / "SQL02_source_dm_cabinet.csv").write_text(
                "r_object_id,object_name\n0c_source_02,Cabinet 02\n",
                encoding="utf-8",
            )
            (cabinet_dir / "SQL02_target_dm_cabinet.csv").write_text(
                "r_object_id,object_name\n0c_target_02,Cabinet 02\n",
                encoding="utf-8",
            )
            (cabinet_dir / "SQL03_source_dm_cabinet.csv").write_text(
                "r_object_id,object_name\n0c_source_03,Cabinet 03\n",
                encoding="utf-8",
            )
            (cabinet_dir / "SQL03_target_dm_cabinet.csv").write_text(
                "r_object_id,object_name\n0c_target_03,Cabinet 03\n",
                encoding="utf-8",
            )
            job = JobConfig(name="cabinet", type="cabinet", source_dir="./cabinet", target_dir="./cabinet", options={"csv_file_condition": "*.csv"})
            config = self._app_config_for_jobs(job)
            config.root_dir = root
            artifacts = _run_job(config, job, load_idcorr(IdCorrConfig(file=idcorr_path)), MultiValueNormalizeConfig())
            self.assertEqual(2, len(artifacts.results))
            self.assertTrue(all(item.result_type == "MATCH" for item in artifacts.results))
            self.assertEqual(0, len(artifacts.errors))

    def test_document_multi_file_job_applies_type_override_from_filename(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idcorr_path = root / "idcorr.csv"
            document_dir = root / "document"
            document_dir.mkdir()
            idcorr_path.write_text("Revision,SRC_DOC_10,TGT_DOC_10\n", encoding="utf-8")
            (document_dir / "SQL10_source_dm_document.csv").write_text(
                "r_object_id,object_name,att_legacy_object_id_2026\n"
                "SRC_DOC_10,Doc 10,SRC_DOC_10\n",
                encoding="utf-8",
            )
            (document_dir / "SQL10_target_dm_document.csv").write_text(
                "r_object_id,object_name,att_legacy_object_id_2026\n"
                "TGT_DOC_10,Doc 10,SRC_DOC_10\n",
                encoding="utf-8",
            )
            job = JobConfig(name="document", type="document", source_dir="./document", target_dir="./document", options={"csv_file_condition": "*.csv"})
            config = self._app_config_for_jobs(
                job,
                standard_definitions={"document": StandardDefinition(single_attributes=["object_name"], repeat_attributes=[], exclude_attributes=[])},
                type_overrides={
                    "document": {
                        "dm_document": OverrideDefinition(
                            custom_single_attributes=["att_legacy_object_id_2026"],
                            attribute_mappings=[{"name": "legacy_object_id", "source": "r_object_id", "target": "att_legacy_object_id_2026"}],
                        )
                    }
                },
            )
            config.root_dir = root
            artifacts = _run_job(config, job, load_idcorr(IdCorrConfig(file=idcorr_path)), MultiValueNormalizeConfig())
            self.assertEqual(1, len(artifacts.results))
            self.assertEqual("MATCH", artifacts.results[0].result_type)
            self.assertEqual("SRC_DOC_10", artifacts.results[0].target_values["legacy_object_id_att_legacy_object_id_2026"])


if __name__ == "__main__":
    unittest.main()


