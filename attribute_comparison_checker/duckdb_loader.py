from __future__ import annotations

from pathlib import Path

import duckdb


def create_connection() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(database=":memory:")


def register_csv(connection: duckdb.DuckDBPyConnection, table_name: str, csv_path: Path) -> None:
    escaped = str(csv_path).replace("\\", "\\\\").replace("'", "''")
    connection.execute(
        f"""
        create or replace temp table {quote_identifier(table_name)} as
        select * from read_csv_auto('{escaped}', header=true, all_varchar=true)
        """
    )


def fetch_rows(connection: duckdb.DuckDBPyConnection, query: str, params: tuple | None = None) -> list[dict[str, str]]:
    cursor = connection.execute(query, params or ())
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def fetch_column_names(connection: duckdb.DuckDBPyConnection, table_name: str) -> list[str]:
    rows = connection.execute(f"describe select * from {quote_identifier(table_name)}").fetchall()
    return [row[0] for row in rows]


def quote_identifier(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'
