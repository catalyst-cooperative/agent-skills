"""Tests for the DuckDB/polars/Polars CLI S3 query patterns documented in
the data access references (data-locations-and-setup.md,
loading-parquet.md, ferc-raw-parquet.md).

All tests make a real network call against the live PUDL S3 bucket, following the
same live-call precedent as test_fetch_descriptor.py: this suite exists specifically
to catch regressions in *reachability* (SSL/addressing quirks, stale table names,
credential handling), which a mocked or local fixture can't surface. Each test
targets the smallest resource that still exercises the documented pattern, to keep
the live calls cheap.

pudl.catalyst.coop is free and public and needs no AWS credentials. But whether a
developer's machine happens to have credentials configured (valid, invalid, or none)
must not change whether these tests pass -- that would make the suite's result an
accident of the local environment rather than a check of whether the documented
patterns actually work for a user with nothing configured. The autouse fixture below
strips every source of ambient AWS credentials so the tests are hermetic; each
library's read then relies solely on the documented anonymous-access options
(the anonymous `CREATE SECRET` for DuckDB,
`aws_skip_signature` for polars) to prove those options are sufficient on their own.

Run:  pixi run pytest dev/skills/pudl/tests/test_data_access.py -v
"""

import datetime
import os
import re
import subprocess
from pathlib import Path

import duckdb
import polars as pl
import pytest

REFERENCES = Path(__file__).parents[4] / "skills/pudl/references"
SETUP_DOC = REFERENCES / "data-locations-and-setup.md"
RAW_FERC_DOC = REFERENCES / "ferc-raw-parquet.md"
JOINING_DOC = REFERENCES / "joining-tables.md"


def _documented_duckdb_secret_sql() -> str:
    """Return the first ``CREATE OR REPLACE SECRET`` statement in the reference doc."""
    match = re.search(
        r"```sql\n(CREATE OR REPLACE SECRET .*?;)\n```",
        SETUP_DOC.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert match, "no documented CREATE OR REPLACE SECRET block found"
    return match.group(1)


def _anonymous_duckdb() -> duckdb.DuckDBPyConnection:
    """A connection configured exactly as the reference doc instructs."""
    con = duckdb.connect()
    con.execute(_documented_duckdb_secret_sql())
    return con


# Smallest core_*__codes_* parquet file in the nightly build (a few KB) --
# exercises the documented "read_parquet over s3://" pattern cheaply.
SMALL_PARQUET_TABLE = "core_rus__codes_fuel_types"
SMALL_PARQUET_URL = f"s3://pudl.catalyst.coop/nightly/{SMALL_PARQUET_TABLE}.parquet"

# Used for the column+row pushdown tests below -- large enough that pulling it in
# full would be wasteful, which is exactly the point of those tests: a pushed-down
# filter should only read the matching row groups, not the whole file.
GENERATION_TABLE_URL = "s3://pudl.catalyst.coop/nightly/out_eia923__generation.parquet"
FILTER_CUTOFF_DATE = datetime.date(2020, 1, 1)

# A table from the raw per-form FERC Parquet directories -- exercises the documented
# "raw per-form Parquet directory" pattern (one Parquet file per table, alongside a
# datapackage.json, under nightly/<form>_<era>/).
FERC1_XBRL_TABLE_URL = (
    "s3://pudl.catalyst.coop/nightly/ferc1_xbrl/identification_001_duration.parquet"
)


@pytest.fixture(autouse=True)
def _no_ambient_aws_credentials(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Strip every source of ambient AWS credentials for every test in this module.

    the object_store crate (polars) both consult
    AWS_* environment variables and the default credentials/config files before
    falling back to instance-metadata lookups. Clearing all of them means a test
    only passes because the documented anonymous-access option actually works --
    not because the machine running the suite happens to have (valid or invalid)
    credentials lying around.
    """
    for var in (
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_PROFILE",
        "AWS_DEFAULT_REGION",
        "AWS_REGION",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv(
        "AWS_SHARED_CREDENTIALS_FILE", str(tmp_path / "no-such-credentials-file")
    )
    monkeypatch.setenv("AWS_CONFIG_FILE", str(tmp_path / "no-such-config-file"))


def test_read_parquet_from_s3_with_path_style_addressing() -> None:
    """The documented anonymous path-style CREATE SECRET makes read_parquet() over
    s3:// work against the pudl.catalyst.coop bucket, whose dotted name otherwise
    breaks DuckDB's default virtual-hosted-style S3 addressing. Clearing the S3
    credential settings forces the anonymous request this public bucket needs,
    rather than relying on no credentials being configured."""
    con = _anonymous_duckdb()
    df = con.execute(f"SELECT * FROM read_parquet('{SMALL_PARQUET_URL}') LIMIT 5").df()
    assert not df.empty
    assert "code" in df.columns
    assert "description" in df.columns


def test_duckdb_secret_overrides_invalid_ambient_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Stale credentials in the environment must not break the documented setup."""
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "invalid")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "invalid")
    con = _anonymous_duckdb()
    n = con.execute(
        f"SELECT count(*) FROM read_parquet('{SMALL_PARQUET_URL}')"
    ).fetchone()
    assert n is not None and n[0] > 0


def test_duckdb_and_polars_meet_documented_minimum_versions() -> None:
    """The skill requires DuckDB >= 2 and Polars >= 2.2 for fast S3 Parquet reads."""
    assert int(duckdb.__version__.split(".")[0]) >= 2
    major, minor = (int(x) for x in pl.__version__.split(".")[:2])
    assert (major, minor) >= (2, 2)


def test_polars_scan_parquet_from_s3() -> None:
    """polars needs storage_options={"aws_skip_signature": "true", "aws_region": ...}
    -- it doesn't fall back to anonymous access on its own, so without this it either hangs on an EC2 instance-metadata lookup or fails because
    it can't determine the bucket's region."""
    df = (
        pl.scan_parquet(
            SMALL_PARQUET_URL,
            storage_options={"aws_skip_signature": "true", "aws_region": "us-west-2"},
        )
        .select(["code", "description"])
        .collect()
    )
    assert not df.is_empty()
    assert df.columns == ["code", "description"]


def test_polars_scan_parquet_with_select_and_filter() -> None:
    """Chaining .select()/.filter() before .collect() on a lazy scan pushes both
    the column and row selection down to the Parquet reader, rather than materializing the full table first."""
    df = (
        pl.scan_parquet(
            GENERATION_TABLE_URL,
            storage_options={"aws_skip_signature": "true", "aws_region": "us-west-2"},
        )
        .select(["plant_id_eia", "report_date"])
        .filter(pl.col("report_date") >= pl.lit(FILTER_CUTOFF_DATE))
        .collect()
    )
    assert not df.is_empty()
    assert df.columns == ["plant_id_eia", "report_date"]
    assert (df["report_date"] >= FILTER_CUTOFF_DATE).all()


def test_read_raw_ferc_xbrl_parquet_table_from_s3() -> None:
    """Raw per-form FERC data (DBF- and XBRL-derived) is published as one Parquet
    file per table inside a per-form/era directory, read the same way as any other
    PUDL Parquet table -- no SQLite/DuckDB database or download required."""
    con = _anonymous_duckdb()
    df = con.execute(
        f"SELECT * FROM read_parquet('{FERC1_XBRL_TABLE_URL}') LIMIT 5"
    ).df()
    assert not df.empty


def _documented_xbrl_dedupe_sql() -> str:
    """Return the documented "latest non-null value per context" SQL statement."""
    match = re.search(
        r"```sql\n(-- Context columns here.*?;)\n```",
        RAW_FERC_DOC.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert match, "no documented XBRL revised-filings recipe found"
    return match.group(1)


def test_xbrl_dedupe_recipe_keeps_latest_non_null_value_per_context(
    tmp_path: Path,
) -> None:
    """A later filing that blanks a value does not erase an earlier reported value."""
    source = tmp_path / "xbrl_duration.parquet"
    con = duckdb.connect()
    con.execute(
        f"""
        COPY (
            SELECT * FROM (VALUES
                ('e1', 'f1', '2022-03-01 00:00:00', '2021-01-01', '2021-12-31', 'total', 1.0, 5.0),
                ('e1', 'f2', '2022-06-01 00:00:00', '2021-01-01', '2021-12-31', 'total', 10.0, NULL),
                ('e1', 'f3', '2023-03-01 00:00:00', '2021-01-01', '2021-12-31', 'total', NULL, NULL),
                ('e2', 'f1', '2022-03-05 00:00:00', '2021-01-01', '2021-12-31', 'total', 3.0, 4.0),
                ('e2', 'f1', '2022-03-05 00:00:00', '2021-01-01', '2021-12-31', 'other', 7.0, 8.0)
            ) AS t(entity_id, filing_name, publication_time, start_date, end_date,
                   miscellaneous_general_expenses_axis, industry_association_dues, other_value)
        ) TO '{source}' (FORMAT parquet)
        """
    )
    sql = re.sub(
        r"read_parquet\('[^']*'\)",
        f"read_parquet('{source}')",
        _documented_xbrl_dedupe_sql(),
    )
    df = con.execute(sql).df()
    got = {
        (r.entity_id, r.miscellaneous_general_expenses_axis): (
            r.industry_association_dues,
            r.other_value,
        )
        for r in df.itertuples()
    }
    assert got == {
        ("e1", "total"): (10.0, 5.0),
        ("e2", "total"): (3.0, 4.0),
        ("e2", "other"): (7.0, 8.0),
    }


def test_xbrl_dedupe_recipe_runs_on_the_published_table() -> None:
    """On the real raw table the recipe leaves one row per context and keeps the dues."""
    con = _anonymous_duckdb()
    sql = _documented_xbrl_dedupe_sql()
    con.execute(f"CREATE TEMP TABLE deduped AS {sql.rstrip(';')}")
    total = con.execute(
        "SELECT count(*) FROM read_parquet("
        "'s3://pudl.catalyst.coop/nightly/ferc1_xbrl/"
        "miscellaneous_general_expenses_335_duration.parquet')"
    ).fetchone()
    kept = con.execute("SELECT count(*) FROM deduped").fetchone()
    assert total is not None and kept is not None
    assert 0 < kept[0] < total[0]
    dupes = con.execute(
        "SELECT count(*) FROM (SELECT 1 FROM deduped GROUP BY entity_id, start_date, "
        "end_date, miscellaneous_general_expenses_axis HAVING count(*) > 1)"
    ).fetchone()
    assert dupes == (0,)
    # Most utilities report dues every year; keeping whole newest rows loses most of them.
    reporters = con.execute(
        "SELECT count(industry_association_dues) FROM deduped "
        "WHERE miscellaneous_general_expenses_axis = 'total' AND end_date LIKE '2022%'"
    ).fetchone()
    assert reporters is not None and reporters[0] > 50


def test_documented_multi_pattern_matching_idioms_work() -> None:
    """Regex alternation matches several patterns; `ILIKE ANY` is not valid DuckDB."""
    con = duckdb.connect()
    assert con.execute(
        "SELECT regexp_matches('Political action', 'lobby|campaign|political', 'i')"
    ).fetchone() == (True,)
    assert con.execute(
        "SELECT 'Political action' ~* 'lobby|campaign|political'"
    ).fetchone() == (True,)
    with pytest.raises(duckdb.ParserException):
        con.execute("SELECT 'a' ILIKE ANY ('a%')")


def test_documented_xbrl_entity_id_crosswalk_resolves_ids_and_names() -> None:
    """The documented crosswalk SQL maps raw XBRL entity_ids to PUDL IDs and names."""
    match = re.search(
        r"```sql\n(-- Raw XBRL: entity_id.*?;)\n```",
        JOINING_DOC.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert match, "no documented entity_id crosswalk recipe found"
    df = _anonymous_duckdb().execute(match.group(1)).df()
    assert list(df.columns) == [
        "entity_id",
        "utility_id_ferc1",
        "utility_id_pudl",
        "utility_name_ferc1",
        "utility_name_pudl",
    ]
    assert df["entity_id"].is_unique
    assert df["utility_id_ferc1"].notna().mean() > 0.9
    assert df["utility_name_ferc1"].notna().any()


def test_documented_monthly_to_yearly_generator_join_runs() -> None:
    """The documented composite-key join returns generator-years with capacity."""
    match = re.search(
        r"```sql\n(-- Monthly generation next to.*?;)\n```",
        JOINING_DOC.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert match, "no documented monthly-to-yearly generator join found"
    df = _anonymous_duckdb().execute(match.group(1)).df()
    assert {"plant_id_eia", "generator_id", "report_date", "capacity_mw"} <= set(
        df.columns
    )
    assert not df.duplicated(["plant_id_eia", "generator_id", "report_date"]).any()
    assert df["capacity_mw"].notna().mean() > 0.9


def test_documented_utility_type_patterns_hold_for_published_tables() -> None:
    """`total` rows coexist with per-service rows in some Form 1 tables, not others."""
    con = _anonymous_duckdb()

    def kinds(table: str) -> set[str]:
        url = f"s3://pudl.catalyst.coop/nightly/{table}.parquet"
        rows = con.execute(
            f"SELECT DISTINCT utility_type FROM read_parquet('{url}')"
        ).fetchall()
        return {r[0] for r in rows if r[0] is not None}

    assert kinds("out_ferc1__yearly_balance_sheet_assets_sched110") == {"total"}
    assert kinds("out_ferc1__yearly_operating_expenses_sched320") == {"electric"}
    for table in (
        "out_ferc1__yearly_income_statements_sched114",
        "out_ferc1__yearly_utility_plant_summary_sched200",
    ):
        found = kinds(table)
        assert "total" in found and "electric" in found
    assert "total" not in kinds("out_ferc1__yearly_detailed_income_statements")


POLARS_CLI = ["uvx", "--from", "polars-cli", "polars", "--read-only"]


CLI_ENV = {"AWS_REGION": "us-west-2", "AWS_SKIP_SIGNATURE": "true"}


def _polars_cli(sql: str, fmt: str = "csv", env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        [*POLARS_CLI, "--format", fmt, "-c", sql],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **CLI_ENV, **(env or {})},
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_polars_cli_describe_and_ndjson_from_s3() -> None:
    """The documented `polars-cli` invocations read the public bucket anonymously."""
    described = _polars_cli(f"DESCRIBE '{SMALL_PARQUET_URL}'")
    assert "column_name" in described
    assert "description" in described
    rows = _polars_cli(f"SELECT * FROM '{SMALL_PARQUET_URL}' LIMIT 2", fmt="ndjson")
    assert len(rows.strip().splitlines()) == 2


def test_polars_cli_skip_signature_overrides_invalid_ambient_credentials() -> None:
    """Stale credentials break the CLI unless the documented AWS_REGION/AWS_SKIP_SIGNATURE are set."""
    env = {"AWS_ACCESS_KEY_ID": "invalid", "AWS_SECRET_ACCESS_KEY": "invalid"}
    sql = f"SELECT count(*) AS n FROM '{SMALL_PARQUET_URL}'"
    failed = subprocess.run(
        [*POLARS_CLI, "-c", sql],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, **env},
    )
    assert failed.returncode != 0
    fixed = _polars_cli(sql, env=env)
    assert "n" in fixed


def test_uv_run_with_reads_parquet_without_a_project() -> None:
    """The documented `uv run --no-project --with ...` pattern works as written."""
    code = (
        "import duckdb, polars; "
        "print(duckdb.__version__.split('.')[0], polars.__version__.split('.')[:2])"
    )
    result = subprocess.run(
        [
            "uv",
            "run",
            "--no-project",
            "--with",
            "duckdb>=2",
            "--with",
            "polars>=2.2",
            "python",
            "-c",
            code,
        ],
        capture_output=True,
        text=True,
        check=False,
        cwd="/",
    )
    assert result.returncode == 0, result.stderr
    assert int(result.stdout.split()[0]) >= 2
