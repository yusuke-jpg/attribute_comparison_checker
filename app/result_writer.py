from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from app.models import AttributeSummaryRecord, ErrorRecord, JobArtifacts, ResultRecord, WarningRecord
from app.normalizer import normalize_output_value

SUMMARY_JOB_ORDER = [
    "cabinet",
    "folder",
    "document",
    "content",
    "d2snapshot",
    "snapshot",
    "vd_structure",
    "snapshot_structure",
]

SUMMARY_JOB_LABELS = {
    "cabinet": "キャビネット",
    "folder": "フォルダ",
    "document": "文書(VDも含む)",
    "content": "コンテンツ",
    "d2snapshot": "D2スナップショット",
    "snapshot": "標準スナップショット",
    "vd_structure": "VD構造",
    "snapshot_structure": "スナップショット構造",
}


def write_job_outputs(base_dir: Path, job_name: str, artifacts: JobArtifacts, display_mode: str) -> None:
    job_dir = base_dir / job_name
    job_dir.mkdir(parents=True, exist_ok=True)
    results = _filter_results(artifacts.results, display_mode)
    _write_results(job_dir / f"{job_name}_result.csv", results)
    _write_errors(job_dir / f"{job_name}_error.csv", artifacts.errors)
    _write_warnings(job_dir / f"{job_name}_warning.csv", artifacts.warnings)
    _write_summary(job_dir / f"{job_name}_summary.csv", artifacts)
    _write_attribute_summary(job_dir / f"{job_name}_attribute_summary.csv", artifacts.attribute_summary)


def write_overall_outputs(base_dir: Path, artifacts_by_job: dict[str, JobArtifacts], display_mode: str) -> None:
    base_dir.mkdir(parents=True, exist_ok=True)
    _write_overall_summary(base_dir / "overall_summary.csv", artifacts_by_job, display_mode)
    _write_overall_error_summary(base_dir / "overall_error_summary.csv", artifacts_by_job)
    _write_overall_error_detail(base_dir / "overall_error_detail.csv", artifacts_by_job)
    _write_overall_warning_summary(base_dir / "overall_warning_summary.csv", artifacts_by_job)
    _write_overall_warning_detail(base_dir / "overall_warning_detail.csv", artifacts_by_job)
    _write_overall_text_summary(base_dir / "overall_result_summary.txt", artifacts_by_job, display_mode)


def _filter_results(results: list[ResultRecord], display_mode: str) -> list[ResultRecord]:
    if display_mode == "all":
        return results
    return [record for record in results if record.result_type != "MATCH"]


def _write_results(path: Path, records: list[ResultRecord]) -> None:
    ordered_pairs: list[tuple[str, str]] = []
    seen_pairs: set[tuple[str, str]] = set()
    for record in records:
        pairs = record.output_pairs or [(attr, attr) for attr in sorted(set(record.source_values) | set(record.target_values))]
        for pair in pairs:
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            ordered_pairs.append(pair)
    header = [
        "job_name",
        "result_type",
        "source_id",
        "target_id",
        "diff_attribute_count",
        "diff_attributes",
    ]
    for source_attr, target_attr in ordered_pairs:
        header.append(f"sre_{source_attr}")
        header.append(f"tgt_{target_attr}")
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for record in records:
            row = {
                "job_name": normalize_output_value(record.job_name),
                "result_type": normalize_output_value(record.result_type),
                "source_id": normalize_output_value(record.source_id),
                "target_id": normalize_output_value(record.target_id),
                "diff_attribute_count": len(record.diff_attributes),
                "diff_attributes": normalize_output_value("|".join(record.diff_attributes)),
            }
            for source_attr, target_attr in ordered_pairs:
                row[f"sre_{source_attr}"] = normalize_output_value(record.source_values.get(source_attr, ""))
                row[f"tgt_{target_attr}"] = normalize_output_value(record.target_values.get(target_attr, ""))
            writer.writerow(row)


def _write_errors(path: Path, records: list[ErrorRecord]) -> None:
    detail_keys = sorted({key for record in records for key in record.details})
    header = ["job_name", "error_code", "message", "source_id", "target_id", "details", *[f"detail_{key}" for key in detail_keys]]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for record in records:
            row = {
                "job_name": normalize_output_value(record.job_name),
                "error_code": normalize_output_value(record.error_code),
                "message": normalize_output_value(record.message),
                "source_id": normalize_output_value(record.source_id),
                "target_id": normalize_output_value(record.target_id),
                "details": normalize_output_value("|".join(f"{k}={v}" for k, v in sorted(record.details.items()))),
            }
            for key in detail_keys:
                row[f"detail_{key}"] = normalize_output_value(str(record.details.get(key, "")))
            writer.writerow(row)


def _write_warnings(path: Path, records: list[WarningRecord]) -> None:
    detail_keys = sorted({key for record in records for key in record.details})
    header = ["job_name", "warning_code", "message", "source_id", "target_id", "details", *[f"detail_{key}" for key in detail_keys]]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for record in records:
            row = {
                "job_name": normalize_output_value(record.job_name),
                "warning_code": normalize_output_value(record.warning_code),
                "message": normalize_output_value(record.message),
                "source_id": normalize_output_value(record.source_id),
                "target_id": normalize_output_value(record.target_id),
                "details": normalize_output_value("|".join(f"{k}={v}" for k, v in sorted(record.details.items()))),
            }
            for key in detail_keys:
                row[f"detail_{key}"] = normalize_output_value(str(record.details.get(key, "")))
            writer.writerow(row)


def _write_summary(path: Path, artifacts: JobArtifacts) -> None:
    counts = {
        "source_count": 0,
        "target_count": 0,
        "match_count": 0,
        "diff_count": 0,
        "source_only_count": 0,
        "target_only_count": 0,
        "error_count": len(artifacts.errors),
        "warning_count": len(artifacts.warnings),
    }
    source_ids = {record.source_id for record in artifacts.results if record.source_id}
    target_ids = {record.target_id for record in artifacts.results if record.target_id}
    counts["source_count"] = len(source_ids)
    counts["target_count"] = len(target_ids)
    for record in artifacts.results:
        key = f"{record.result_type.lower()}_count"
        if key in counts:
            counts[key] += 1
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(counts), quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerow(counts)


def _write_attribute_summary(path: Path, records: dict[str, AttributeSummaryRecord]) -> None:
    header = ["attribute_name", "compare_type", "compared_count", "diff_count", "diff_rate"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for record in sorted(records.values(), key=lambda item: item.attribute_name):
            compared = record.compared_count or 0
            diff_rate = (record.diff_count / compared) if compared else 0
            writer.writerow(
                {
                    "attribute_name": normalize_output_value(record.attribute_name),
                    "compare_type": normalize_output_value(record.compare_type),
                    "compared_count": compared,
                    "diff_count": record.diff_count,
                    "diff_rate": f"{diff_rate:.6f}",
                }
            )


def _write_overall_summary(path: Path, artifacts_by_job: dict[str, JobArtifacts], display_mode: str) -> None:
    header = ["job_name", "result_count", "match_count", "diff_count", "source_only_count", "target_only_count", "error_count", "warning_count"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for job_name in sorted(artifacts_by_job):
            artifacts = artifacts_by_job[job_name]
            results = _filter_results(artifacts.results, display_mode)
            counts = Counter(record.result_type for record in results)
            writer.writerow(
                {
                    "job_name": normalize_output_value(job_name),
                    "result_count": len(results),
                    "match_count": counts.get("MATCH", 0),
                    "diff_count": counts.get("DIFF", 0),
                    "source_only_count": counts.get("SOURCE_ONLY", 0),
                    "target_only_count": counts.get("TARGET_ONLY", 0),
                    "error_count": len(artifacts.errors),
                    "warning_count": len(artifacts.warnings),
                }
            )


def _write_overall_error_summary(path: Path, artifacts_by_job: dict[str, JobArtifacts]) -> None:
    header = ["job_name", "error_code", "count"]
    rows: list[dict[str, str | int]] = []
    for job_name in sorted(artifacts_by_job):
        counts = Counter(error.error_code for error in artifacts_by_job[job_name].errors)
        for error_code, count in sorted(counts.items()):
            rows.append({"job_name": normalize_output_value(job_name), "error_code": normalize_output_value(error_code), "count": count})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)


def _write_overall_error_detail(path: Path, artifacts_by_job: dict[str, JobArtifacts]) -> None:
    all_errors = [error for job_name in sorted(artifacts_by_job) for error in artifacts_by_job[job_name].errors]
    detail_keys = sorted({key for record in all_errors for key in record.details})
    header = ["job_name", "error_code", "message", "source_id", "target_id", "details", *[f"detail_{key}" for key in detail_keys]]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for record in all_errors:
            row = {
                "job_name": normalize_output_value(record.job_name),
                "error_code": normalize_output_value(record.error_code),
                "message": normalize_output_value(record.message),
                "source_id": normalize_output_value(record.source_id),
                "target_id": normalize_output_value(record.target_id),
                "details": normalize_output_value("|".join(f"{k}={v}" for k, v in sorted(record.details.items()))),
            }
            for key in detail_keys:
                row[f"detail_{key}"] = normalize_output_value(str(record.details.get(key, "")))
            writer.writerow(row)


def _write_overall_warning_summary(path: Path, artifacts_by_job: dict[str, JobArtifacts]) -> None:
    header = ["job_name", "warning_code", "count"]
    rows: list[dict[str, str | int]] = []
    for job_name in sorted(artifacts_by_job):
        counts = Counter(warning.warning_code for warning in artifacts_by_job[job_name].warnings)
        for warning_code, count in sorted(counts.items()):
            rows.append({"job_name": normalize_output_value(job_name), "warning_code": normalize_output_value(warning_code), "count": count})
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        writer.writerows(rows)


def _write_overall_warning_detail(path: Path, artifacts_by_job: dict[str, JobArtifacts]) -> None:
    all_warnings = [warning for job_name in sorted(artifacts_by_job) for warning in artifacts_by_job[job_name].warnings]
    detail_keys = sorted({key for record in all_warnings for key in record.details})
    header = ["job_name", "warning_code", "message", "source_id", "target_id", "details", *[f"detail_{key}" for key in detail_keys]]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, quoting=csv.QUOTE_ALL)
        writer.writeheader()
        for record in all_warnings:
            row = {
                "job_name": normalize_output_value(record.job_name),
                "warning_code": normalize_output_value(record.warning_code),
                "message": normalize_output_value(record.message),
                "source_id": normalize_output_value(record.source_id),
                "target_id": normalize_output_value(record.target_id),
                "details": normalize_output_value("|".join(f"{k}={v}" for k, v in sorted(record.details.items()))),
            }
            for key in detail_keys:
                row[f"detail_{key}"] = normalize_output_value(str(record.details.get(key, "")))
            writer.writerow(row)


def _write_overall_text_summary(path: Path, artifacts_by_job: dict[str, JobArtifacts], display_mode: str) -> None:
    lines: list[str] = []
    lines.append("比較結果サマリ")
    lines.append("")
    ordered_job_names = [job_name for job_name in SUMMARY_JOB_ORDER if job_name in artifacts_by_job]
    ordered_job_names.extend(sorted(job_name for job_name in artifacts_by_job if job_name not in SUMMARY_JOB_ORDER))
    for job_name in ordered_job_names:
        artifacts = artifacts_by_job[job_name]
        results = _filter_results(artifacts.results, display_mode)
        counts = Counter(record.result_type for record in results)
        label = SUMMARY_JOB_LABELS.get(job_name, job_name)
        lines.append(f"【{label}】")
        lines.append("  レコード件数:")
        lines.append(f"    - 比較対象レコード件数: {len(results)}")
        lines.append(f"    - 一致レコード件数: {counts.get('MATCH', 0)}")
        lines.append(f"    - 差異レコード件数: {counts.get('DIFF', 0)}")
        lines.append(f"    - 移行元のみレコード件数: {counts.get('SOURCE_ONLY', 0)}")
        lines.append(f"    - 移行先のみレコード件数: {counts.get('TARGET_ONLY', 0)}")
        lines.append(f"    - エラー件数: {len(artifacts.errors)}")
        lines.append(f"    - ワーニング件数: {len(artifacts.warnings)}")
        diff_attributes = [
            record for record in sorted(artifacts.attribute_summary.values(), key=lambda item: (-item.diff_count, item.attribute_name))
            if record.diff_count > 0
        ]
        if diff_attributes:
            lines.append("  差異のある属性件数:")
            total_diff_attribute_count = 0
            for record in diff_attributes:
                total_diff_attribute_count += record.diff_count
                lines.append(
                    f"    - {record.attribute_name}: {record.diff_count}件"
                )
            lines.append(f"    - 合計: {total_diff_attribute_count}件")
        error_counts = Counter(error.error_code for error in artifacts.errors)
        if error_counts:
            lines.append("  エラー内訳:")
            for error_code, count in sorted(error_counts.items()):
                lines.append(f"    - {error_code}: {count}件")
        warning_counts = Counter(warning.warning_code for warning in artifacts.warnings)
        if warning_counts:
            lines.append("  ワーニング内訳:")
            for warning_code, count in sorted(warning_counts.items()):
                lines.append(f"    - {warning_code}: {count}件")
        lines.append("")
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

