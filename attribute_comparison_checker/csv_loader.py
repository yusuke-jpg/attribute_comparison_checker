from __future__ import annotations

import csv
from pathlib import Path

from attribute_comparison_checker.duckdb_loader import fetch_rows, register_csv


def load_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows: list[dict[str, str]] = []
        for row in reader:
            rows.append({(k or "").strip(): (v or "").strip() for k, v in row.items()})
        return rows


def load_csv_into_duckdb(connection, table_name: str, path: Path) -> None:
    register_csv(connection, table_name, path)


def load_duckdb_rows(connection, query: str, params: tuple | None = None) -> list[dict[str, str]]:
    return [{key: "" if value is None else str(value) for key, value in row.items()} for row in fetch_rows(connection, query, params)]
