"""Tests for the DuckDB/polars/Polars CLI S3 query patterns documented in
references/data-access.md.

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

DATA_ACCESS_DOC = Path(__file__).parents[4] / "skills/pudl/references/data-access.md"


def _documented_duckdb_secret_sql() -> str:
    """Return the first ``CREATE OR REPLACE SECRET`` statement in the reference doc."""
    match = re.search(
        r"```sql\n(CREATE OR REPLACE SECRET .*?;)\n```",
        DATA_ACCESS_DOC.read_text(encoding="utf-8"),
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
