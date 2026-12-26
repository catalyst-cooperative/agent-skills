"""Tests for backend-loading workflows documented in references/loading-with-duckdb.md,
loading-with-pandas.md and database-files.md.

These tests stay focused on the documented loading patterns themselves. Fresh
generation and descriptor validation of the example assets are covered
separately in test_generate_examples.py.

Run:  pixi run pytest dev/skills/datapackage/tests/test_backends.py -v
"""

import json
import sqlite3

import duckdb
import pandas as pd
import pytest

from .conftest import (
    EXAMPLES,
    READING_COLUMNS,
    READING_COUNT,
    STATION_COLUMNS,
    STATION_COUNT,
)

# ---------------------------------------------------------------------------
# Helper: load a descriptor
# ---------------------------------------------------------------------------


def load_descriptor(version: str, backend: str) -> dict:
    path = EXAMPLES / version / backend / "datapackage.json"
    return json.loads(path.read_text())


def resource_by_name(descriptor: dict, name: str) -> dict:
    return next(r for r in descriptor["resources"] if r["name"] == name)


# ---------------------------------------------------------------------------
# DuckDB — .df() shorthand for pandas output
# Reference: "Getting a pandas DataFrame from DuckDB" section
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_duckdb_sql_df_stations(version: str) -> None:
    """duckdb.sql(...).df() returns a pandas DataFrame for a Parquet file."""
    path = str(EXAMPLES / version / "parquet" / "stations.parquet")
    df = duckdb.sql(f"SELECT * FROM read_parquet('{path}') LIMIT 100").df()  # pyrefly: ignore [missing-attribute]
    assert isinstance(df, pd.DataFrame), (
        f"{version}/parquet/stations: expected pandas DataFrame from .df(), "
        f"got {type(df)}"
    )
    assert df.shape == (STATION_COUNT, len(STATION_COLUMNS)), (
        f"{version}/parquet/stations: expected shape ({STATION_COUNT}, {len(STATION_COLUMNS)}), "
        f"got {df.shape}"
    )
    assert list(df.columns) == STATION_COLUMNS


# ---------------------------------------------------------------------------
# DuckDB — read_csv
# Reference: "DuckDB" section, "SELECT * FROM read_csv(...)"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_duckdb_read_csv_stations(version: str) -> None:
    """read_csv loads 5 station rows with the expected column names."""
    path = str(EXAMPLES / version / "csv" / "stations.csv")
    con = duckdb.connect()
    df = con.execute(f"SELECT * FROM read_csv('{path}')").df()
    assert df.shape == (STATION_COUNT, len(STATION_COLUMNS)), (
        f"{version}/csv/stations: expected shape ({STATION_COUNT}, {len(STATION_COLUMNS)}), "
        f"got {df.shape}"
    )
    assert list(df.columns) == STATION_COLUMNS


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_duckdb_read_csv_readings(version: str) -> None:
    """read_csv loads 150 reading rows."""
    path = str(EXAMPLES / version / "csv" / "daily-readings.csv")
    con = duckdb.connect()
    count = con.execute(f"SELECT count(*) FROM read_csv('{path}')").fetchall()[0][0]
    assert count == READING_COUNT, (
        f"{version}/csv/daily-readings: expected {READING_COUNT} rows, got {count}"
    )


# ---------------------------------------------------------------------------
# DuckDB ATTACH — SQLite backend
# Reference: "SQLite" section — "Via DuckDB (preferred)"
#
# The resource's sqlite_table extension field identifies which table inside the
# .sqlite file corresponds to this resource.  Using it is the correct approach
# per database-files.md.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "version,resource_name,expected_count",
    [
        ("v1", "stations", STATION_COUNT),
        ("v1", "daily-readings", READING_COUNT),
        ("v2", "stations", STATION_COUNT),
        ("v2", "daily-readings", READING_COUNT),
    ],
)
def test_duckdb_attach_sqlite(
    version: str, resource_name: str, expected_count: int
) -> None:
    """ATTACH sqlite reads the table named by the sqlite_table extension field."""
    descriptor = load_descriptor(version, "sqlite")
    resource = resource_by_name(descriptor, resource_name)

    # Use the sqlite_table extension field as documented in database-files.md
    table_name = resource["sqlite_table"]
    db_path = str(EXAMPLES / version / "sqlite" / resource["path"])

    con = duckdb.connect()
    con.execute(f"ATTACH '{db_path}' AS db (TYPE sqlite, READ_ONLY)")
    count = con.execute(f'SELECT count(*) FROM db."{table_name}"').fetchall()[0][0]
    assert count == expected_count, (
        f"{version}/sqlite/{resource_name}: expected {expected_count} rows "
        f"in table '{table_name}', got {count}"
    )


# ---------------------------------------------------------------------------
# DuckDB ATTACH — DuckDB file backend
# Reference: "DuckDB" section — ATTACH for .duckdb files
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "version,resource_name,expected_count",
    [
        ("v1", "stations", STATION_COUNT),
        ("v1", "daily-readings", READING_COUNT),
        ("v2", "stations", STATION_COUNT),
        ("v2", "daily-readings", READING_COUNT),
    ],
)
def test_duckdb_attach_duckdb_file(
    version: str, resource_name: str, expected_count: int
) -> None:
    """ATTACH duckdb reads the table named by the duckdb_table extension field."""
    descriptor = load_descriptor(version, "duckdb")
    resource = resource_by_name(descriptor, resource_name)

    # Use the duckdb_table extension field as documented in database-files.md
    table_name = resource["duckdb_table"]
    db_path = str(EXAMPLES / version / "duckdb" / resource["path"])

    con = duckdb.connect()
    con.execute(f"ATTACH '{db_path}' AS db (READ_ONLY)")
    count = con.execute(f'SELECT count(*) FROM db."{table_name}"').fetchall()[0][0]
    assert count == expected_count, (
        f"{version}/duckdb/{resource_name}: expected {expected_count} rows "
        f"in table '{table_name}', got {count}"
    )


# ---------------------------------------------------------------------------
# Joining tables via foreignKeys metadata
# Reference: "Joining tables safely" section
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_duckdb_join_driven_by_foreign_keys(version: str) -> None:
    """The documented join uses column names read from foreignKeys, not guessed ones."""
    descriptor = load_descriptor(version, "csv")
    readings = resource_by_name(descriptor, "daily-readings")

    fk = readings["schema"]["foreignKeys"][0]
    local_field = fk["fields"][0]
    ref_resource_name = fk["reference"]["resource"]
    ref_field = fk["reference"]["fields"][0]
    assert (local_field, ref_resource_name, ref_field) == (
        "station_id",
        "stations",
        "station_id",
    )

    stations = resource_by_name(descriptor, ref_resource_name)
    readings_path = str(EXAMPLES / version / "csv" / readings["path"])
    stations_path = str(EXAMPLES / version / "csv" / stations["path"])

    # pyrefly: ignore [missing-attribute]
    df = duckdb.sql(f"""
        SELECT r.{local_field}, r.date, r.temp_max_c, s.station_name, s.elevation_m
        FROM read_csv('{readings_path}') AS r
        JOIN read_csv('{stations_path}') AS s
          ON r.{local_field} = s.{ref_field}
        LIMIT 10
    """).df()
    assert not df.empty
    assert {"station_id", "date", "temp_max_c", "station_name", "elevation_m"}.issubset(
        df.columns
    )

    # Every reading should find its station -- if the foreignKeys fields were wrong,
    # this join would silently drop rows instead of erroring.
    # pyrefly: ignore [missing-attribute]
    joined_count = duckdb.sql(f"""
        SELECT count(*)
        FROM read_csv('{readings_path}') AS r
        JOIN read_csv('{stations_path}') AS s ON r.{local_field} = s.{ref_field}
    """).fetchall()[0][0]
    assert joined_count == READING_COUNT, (
        f"{version}/csv: expected all {READING_COUNT} readings to join to a station, "
        f"got {joined_count}"
    )


# ---------------------------------------------------------------------------
# DuckDB results handed to pandas
# Reference: "Quick reference" (large datasets in Python)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_duckdb_result_to_pandas_stations(version: str) -> None:
    """DuckDB's .df() hands a column- and row-selected Parquet read to pandas."""
    path = str(EXAMPLES / version / "parquet" / "stations.parquet")
    # pyrefly: ignore [missing-attribute]
    df = duckdb.sql(
        f"SELECT station_id, commissioned_date, latitude "
        f"FROM read_parquet('{path}') WHERE latitude > -90"
    ).df()
    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert {"station_id", "commissioned_date", "latitude"}.issubset(df.columns)


# ---------------------------------------------------------------------------
# pandas
# Reference: "pandas" section
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_pandas_read_parquet_stations(version: str) -> None:
    """pandas read_parquet loads stations with the expected shape."""
    path = str(EXAMPLES / version / "parquet" / "stations.parquet")
    df = pd.read_parquet(path)
    assert df.shape == (STATION_COUNT, len(STATION_COLUMNS)), (
        f"{version}/parquet/stations: expected shape ({STATION_COUNT}, {len(STATION_COLUMNS)}), "
        f"got {df.shape}"
    )
    assert list(df.columns) == STATION_COLUMNS


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_pandas_read_parquet_readings(version: str) -> None:
    """pandas read_parquet loads daily-readings with the expected shape."""
    path = str(EXAMPLES / version / "parquet" / "daily-readings.parquet")
    df = pd.read_parquet(path)
    assert df.shape == (READING_COUNT, len(READING_COLUMNS)), (
        f"{version}/parquet/daily-readings: expected shape "
        f"({READING_COUNT}, {len(READING_COLUMNS)}), got {df.shape}"
    )


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_pandas_read_csv_stations(version: str) -> None:
    """pandas read_csv loads stations as a DataFrame."""
    path = str(EXAMPLES / version / "csv" / "stations.csv")
    df = pd.read_csv(path)

    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "station_id" in df.columns


# ---------------------------------------------------------------------------
# Python sqlite3 stdlib
# Reference: "SQLite" section — "Via Python stdlib (when DuckDB is unavailable)"
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("version", ["v1", "v2"])
def test_sqlite3_stations(version: str) -> None:
    """Python sqlite3 + pandas.read_sql pattern works for a sqlite-backed resource."""
    descriptor = load_descriptor(version, "sqlite")
    resource = resource_by_name(descriptor, "stations")
    table_name = resource["sqlite_table"]
    db_path = str(EXAMPLES / version / "sqlite" / resource["path"])

    con = sqlite3.connect(db_path)
    df = pd.read_sql(f'SELECT * FROM "{table_name}" LIMIT 100', con)
    con.close()

    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert "station_id" in df.columns
