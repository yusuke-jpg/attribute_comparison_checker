from __future__ import annotations

import csv
from pathlib import Path

from attribute_comparison_checker.models import AttributeSummaryRecord, ErrorRecord, JobArtifacts, ResultRecord
from attribute_comparison_checker.normalizer import normalize_output_value


def write_job_outputs(base_dir: Path, job_name: str, artifacts: JobArtifacts, display_mode: str) -> None:
    job_dir = base_dir / job_name
    job_dir.mkdir(parents=True, exist_ok=True)
    results = _filter_results(artifacts.results, display_mode)
    _write_results(job_dir / f"{job_name}_result.csv", results)
    _write_errors(job_dir / f"{job_name}_error.csv", artifacts.errors)
    _write_summary(job_dir / f"{job_name}_summary.csv", artifacts)
    _write_attribute_summary(job_dir / f"{job_name}_attribute_summary.csv", artifacts.attribute_summary)


def _filter_results(results: list[ResultRecord], display_mode: str) -> list[ResultRecord]:
    if display_mode == "all":
        return results
    return [record for record in results if record.result_type != "MATCH"]


def _write_results(path: Path, records: list[ResultRecord]) -> None:
    attributes = sorted({*{k for r in records for k in r.source_values}, *{k for r in records for k in r.target_values}})
    header = [
        "job_name",
        "result_type",
        "source_id",
        "target_id",
        "diff_attribute_count",
        "diff_attributes",
    ]
    for attr in attributes:
        header.append(f"source_{attr}")
        header.append(f"target_{attr}")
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
            for attr in attributes:
                row[f"source_{attr}"] = normalize_output_value(record.source_values.get(attr, ""))
                row[f"target_{attr}"] = normalize_output_value(record.target_values.get(attr, ""))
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


def _write_summary(path: Path, artifacts: JobArtifacts) -> None:
    counts = {"source_count": 0, "target_count": 0, "match_count": 0, "diff_count": 0, "source_only_count": 0, "target_only_count": 0, "error_count": len(artifacts.errors)}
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
