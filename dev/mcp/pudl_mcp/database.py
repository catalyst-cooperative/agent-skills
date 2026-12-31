"""Run read-only SQL on PUDL's Parquet files, within limits."""

import threading
import time
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import certifi
import duckdb
from catalog import Catalog, Table

NIGHTLY = "s3://pudl.catalyst.coop/nightly"
REGION = "us-west-2"
# SQL's names for the current date and time, which ``today`` replaces.
DATES = ("current_date", "today")
TIMES = ("now", "current_timestamp", "get_current_timestamp", "current_localtimestamp")
DESCRIPTOR = "pudl_parquet_datapackage.json"


class QueryError(Exception):
    """A query that was refused, failed or took too long, and why."""


@dataclass(frozen=True)
class Rows:
    """What a query returned."""

    columns: list[str]
    rows: list[tuple[Any, ...]]
    more: bool
    seconds: float


def read_descriptor(source: str) -> str:
    """The text of the descriptor beside the tables, in a directory or on S3."""
    if not source.startswith("s3://"):
        return (Path(source) / DESCRIPTOR).read_text(encoding="utf-8")
    bucket, _, prefix = source.removeprefix("s3://").partition("/")
    url = f"https://s3.{REGION}.amazonaws.com/{bucket}/{prefix}/{DESCRIPTOR}"
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read().decode("utf-8")


class Database:
    """PUDL's tables as DuckDB views, in a database that can read nothing else."""

    def __init__(
        self,
        source: str,
        catalog: Catalog,
        *,
        timeout: float = 45,
        memory: str = "4GB",
        threads: int = 4,
        today: date | None = None,
    ) -> None:
        """Open a database on the tables in ``source``, then lock it down."""
        remote = source.startswith("s3://")
        self.source = source.rstrip("/") if remote else str(Path(source).resolve())
        self._coverage: dict[str, tuple[int, str | None, str | None]] = {}
        self.catalog = catalog
        self.timeout = timeout
        self._ready: set[str] = set()
        self._lock = threading.Lock()
        self._connection = duckdb.connect()
        setup = [
            "LOAD icu",
            f"SET memory_limit = '{memory}'",
            f"SET threads = {threads}",
            "SET temp_directory = ''",
            # Never use the credentials saved by whoever runs the server.
            "SET allow_persistent_secrets = false",
        ]
        if remote:
            setup += [
                "INSTALL httpfs",
                "LOAD httpfs",
                f"CREATE SECRET (TYPE s3, REGION '{REGION}', URL_STYLE 'path')",
                # HTTPS needs a list of trusted certificates, so allow that file.
                # GLOBAL, because each query runs on a cursor of its own.
                f"SET GLOBAL ca_cert_file = {literal(certifi.where())}",
                f"SET allowed_paths = [{literal(certifi.where())}]",
            ]
        if today:
            setup += [f"CREATE MACRO {f}() AS DATE '{today}'" for f in DATES]
            setup += [f"CREATE MACRO {f}() AS TIMESTAMPTZ '{today}'" for f in TIMES]
        # The order matters: the last two make all the settings final.
        setup += [
            f"SET allowed_directories = [{literal(self.source + '/')}]",
            "SET enable_external_access = false",
            "SET lock_configuration = true",
        ]
        for statement in setup:
            self._connection.execute(statement)

    def prepare(self, table: Table) -> None:
        """Make a table available under its own name.

        Views are made when first needed, because making one reads the file,
        which for hundreds of remote files would take minutes.
        """
        with self._lock:
            if table.name not in self._ready:
                path = literal(f"{self.source}/{table.path}")
                self._connection.cursor().execute(
                    f'CREATE OR REPLACE VIEW "{table.name}" AS '
                    f"SELECT * FROM read_parquet({path})"
                )
                self._ready.add(table.name)

    def coverage(self, table: Table) -> tuple[int, str | None, str | None]:
        """A table's number of rows, and its first and last dates if it has any.

        They come from the statistics in the Parquet file's footer. Scanning a
        billion rows for them on S3 would take minutes.
        """
        if table.name in self._coverage:
            return self._coverage[table.name]
        path = literal(f"{self.source}/{table.path}")
        column = literal(table.time_column or "")
        sql = (
            "SELECT (SELECT sum(num_rows) FROM parquet_file_metadata("
            f"{path})), min(stats_min_value), max(stats_max_value) "
            f"FROM parquet_metadata({path}) WHERE path_in_schema = {column}"
        )
        rows, first, last = self.run(sql, 1).rows[0]
        self._coverage[table.name] = int(rows), first, last
        return self._coverage[table.name]

    def run(self, sql: str, max_rows: int) -> Rows:
        """Run one ``SELECT`` and return up to ``max_rows`` rows.

        Raises:
            QueryError: If the query is not a single ``SELECT``, fails, or runs
                for longer than the timeout.
        """
        cursor = self._connection.cursor()
        start = time.monotonic()
        try:
            statements = cursor.extract_statements(sql)
            if len(statements) != 1:
                raise QueryError("Give exactly one SQL statement.")
            if statements[0].type != duckdb.StatementType.SELECT:
                raise QueryError("Only SELECT queries are allowed.")
            for table in self.catalog.tables_in(sql):
                self.prepare(table)
            timer = threading.Timer(self.timeout, cursor.interrupt)
            timer.start()
            try:
                result = cursor.execute(statements[0])
                columns = [column[0] for column in result.description or []]
                rows = result.fetchmany(max_rows + 1)
            finally:
                timer.cancel()
        except duckdb.InterruptException as error:
            raise QueryError(
                f"The query was stopped after {self.timeout:g} seconds. Filter the "
                "rows, choose fewer columns, or aggregate."
            ) from error
        except duckdb.Error as error:
            raise QueryError(str(error)) from error
        finally:
            cursor.close()
        seconds = time.monotonic() - start
        return Rows(columns, rows[:max_rows], len(rows) > max_rows, seconds)


def literal(text: str) -> str:
    """The text as a SQL string."""
    return "'" + text.replace("'", "''") + "'"


def identifier(name: str) -> str:
    """The name as a quoted SQL identifier."""
    return '"' + name.replace('"', '""') + '"'
