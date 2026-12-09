"""Read-only SQLite adapter for the project's generated synthetic CSV fixture."""

from __future__ import annotations

import csv
import sqlite3
import time
from pathlib import Path
from uuid import uuid4

from .schemas import QueryResult, ValidatedSQL
from .sql_guard import ROW_LIMIT

DATA_PATH = Path(__file__).resolve().parents[2] / "data" / "synthetic_covid_global.csv"


class RepositoryError(RuntimeError):
    """A bounded fixture query failed safely."""


class FixtureRepository:
    source_label = "SYNTHETIC DEMO DATA — fictional countries; not real Covid statistics"
    query_timeout_seconds = 2.0

    def execute(self, query: ValidatedSQL) -> QueryResult:
        """Load the small CSV into SQLite, then query under SQLite query-only mode."""

        if not DATA_PATH.exists():
            raise RepositoryError("Synthetic dataset is missing; run scripts/generate_synthetic_data.py.")
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        try:
            connection.execute(
                "CREATE TABLE covid (country TEXT NOT NULL, date TEXT NOT NULL, "
                "cases INTEGER, deaths INTEGER, population INTEGER, continent TEXT)"
            )
            with DATA_PATH.open(newline="", encoding="utf-8") as file:
                reader = csv.DictReader(file)
                connection.executemany(
                    "INSERT INTO covid(country,date,cases,deaths,population,continent) VALUES (?,?,?,?,?,?)",
                    (
                        (
                            row["country"],
                            row["date"],
                            int(row["cases"]) if row["cases"] else None,
                            int(row["deaths"]) if row["deaths"] else None,
                            int(row["population"]) if row["population"] else None,
                            row["continent"] or None,
                        )
                        for row in reader
                    ),
                )

            # This is a fixture, but the same safety boundary as a DB read role
            # is enforced: all seed writes finish before query_only is enabled.
            connection.execute("CREATE INDEX covid_country_date_idx ON covid(country, date)")
            connection.execute("PRAGMA query_only = ON")
            started = time.perf_counter()
            connection.set_progress_handler(
                lambda: int(time.perf_counter() - started > self.query_timeout_seconds),
                1000,
            )
            cursor = connection.execute(query.sql, query.parameters)
            fetched = cursor.fetchmany(ROW_LIMIT + 1)
            truncated = len(fetched) > ROW_LIMIT
            rows = [dict(row) for row in fetched[:ROW_LIMIT]]
            elapsed_ms = (time.perf_counter() - started) * 1000
            return QueryResult(
                columns=[column[0] for column in cursor.description or []],
                rows=rows,
                query_id=uuid4().hex,
                elapsed_ms=round(elapsed_ms, 3),
                truncated=truncated,
                source_label=self.source_label,
            )
        except sqlite3.Error as exc:
            reason = "query exceeded its timeout" if "interrupt" in str(exc).casefold() else "query failed"
            raise RepositoryError(f"The guarded read-only fixture {reason}.") from exc
        finally:
            connection.close()
