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
from app.models import ErrorRecord, IdCorrConfig, JobArtifacts, JobConfig, MultiValueNormalizeConfig, ResultRecord, WarningRecord
from app.normalizer import normalize_output_value
from app.result_writer import write_job_outputs
from app.result_writer import write_overall_outputs
from app.standard_compare import run_standard_compare
from app.vd_structure_compare import run_vd_structure_compare


class ComparerTests(unittest.TestCase):
    def test_gui_header_reader_returns_csv_headers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.csv"
            path.write_text("col1,col2,col3\n1,2,3\n", encoding="utf-8")
            self.assertEqual(["col1", "col2", "col3"], ComparisonToolApp._read_csv_headers(path))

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
            self.assertEqual("A,B", rows[0]["source_title"])
            self.assertEqual("line1\\nline2", rows[0]["source_memo"])
            self.assertEqual("", rows[0]["source_date_attr"])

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
            artifacts = _run_job(
                root,
                job,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
                {},
            )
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
            artifacts = _run_job(
                root,
                job,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
                {},
            )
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
            artifacts = _run_job(
                root,
                job,
                load_idcorr(IdCorrConfig(file=idcorr_path)),
                MultiValueNormalizeConfig(),
                {},
            )
            self.assertEqual(2, len(artifacts.results))
            self.assertTrue(all(item.result_type == "MATCH" for item in artifacts.results))
            self.assertEqual(0, len(artifacts.errors))


if __name__ == "__main__":
    unittest.main()
