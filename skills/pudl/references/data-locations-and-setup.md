# Data Locations and Setup

## Use this when

- Deciding whether to read a local copy of PUDL or S3.
- Building the S3 path for a core PUDL table.
- Setting up DuckDB or Polars to read the public bucket, or getting a tool without changing the user's environment.
- Not for: code that loads or samples a table ([Loading Parquet](./loading-parquet.md)), the FERC EQR ([FERC EQR](./ferc-eqr.md)), or raw FERC form data ([Raw FERC Parquet](./ferc-raw-parquet.md)).

## Choosing local vs. remote data

**Prefer a complete, recent local copy over S3.** Local reads are much faster than remote
ones. Follow this decision tree every time you are about to generate data-loading code:

1. **Check environment variables** — run `echo $PUDL_OUTPUT` and `echo $PUDL_DATA`
    in the user's shell. If either is set and points to a directory that exists, it
    may contain a local copy of the PUDL Parquet files:

    - `$PUDL_DATA` — the standard download location for the distributed Parquet bundle
    - `$PUDL_OUTPUT` — the output directory of a local PUDL pipeline run; Parquet
        files are under `$PUDL_OUTPUT/parquet/`, and the raw per-form FERC Parquet
        directories (e.g. `ferc1_dbf/`) sit alongside them

    Check that the directory is usable: the tables you need exist, and they look
    recent (file modification times, or the local descriptor if one is present). The
    descriptor for the core tables is normally `$PUDL_OUTPUT/parquet/datapackage.json`
    (same content as S3's `pudl_parquet_datapackage.json`, top-level `name` of `pudl`);
    a FERC EQR run that writes to the same directory can replace it, so check
    `jq -r .name` and use the cached S3 descriptor if it says `ferceqr`. If it
    is complete and recent, **use it by default without asking**. If it is partial,
    clearly old, or missing the tables you need, use S3 for those tables instead.

    **Whenever you use local data, tell the user in your response** which directory you
    read from and how recent it appears to be, and that they can ask you to use the
    current S3 nightly build instead.

1. **Ask if neither is set** — if neither variable is set (or neither points to a
    real directory), ask: *"Do you have a local copy of the PUDL data somewhere?
    If so, reading locally will be faster than S3."* In a non-interactive session,
    don't wait for an answer: use S3 and mention that a local copy would be faster.

1. **Suggest downloading if queries are slow** — if you find yourself making many
    long or slow remote queries, suggest that the user download the full Parquet bundle:

    ```text
    https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly/pudl_parquet.zip
    ```

    > **Size warning**: `pudl_parquet.zip` is approximately 10 GB. Ask the user where
    > they would like to save it before downloading.

    After downloading, suggest they set `$PUDL_DATA` to point at the unzipped
    directory so future sessions can find it automatically. Show them the export line
    (e.g. `export PUDL_DATA=/path/to/pudl_parquet`) and let them add it to their own
    shell startup file; do not edit shell startup files yourself.

## Data locations

All PUDL outputs — Parquet files and datapackage.json descriptors — are free and
publicly accessible on AWS S3. No AWS credentials or account needed.

### Core PUDL outputs

| Location                                    | Path pattern                                              |
| ------------------------------------------- | --------------------------------------------------------- |
| S3 nightly (latest)                         | `s3://pudl.catalyst.coop/nightly/<table_name>.parquet`    |
| S3 versioned                                | `s3://pudl.catalyst.coop/v2024.11.0/<table_name>.parquet` |
| Local download (`$PUDL_DATA`)               | `$PUDL_DATA/<table_name>.parquet`                         |
| Local PUDL pipeline output (`$PUDL_OUTPUT`) | `$PUDL_OUTPUT/parquet/<table_name>.parquet`               |

The core PUDL Parquet outputs share a single descriptor at the same base path:
`pudl_parquet_datapackage.json`. The raw per-form FERC data described in
[Raw FERC Form Parquet Data](./ferc-raw-parquet.md) has its own
`datapackage.json` per form/era directory.

**Use S3 nightly** for most exploratory work. For production pipelines or academic
citation, use a fixed versioned path (e.g. `v2024.11.0`) so results are reproducible
and the data never changes under you.

### DuckDB and S3: setup

Requires **DuckDB 2.0 or newer** (and Polars 2.2 or newer if using Polars): both read Parquet from S3 much faster than earlier versions.
Check with `duckdb --version` or `python -c "import duckdb; print(duckdb.__version__)"`, and ask the user before upgrading.

The bucket is free and public and needs **no** AWS credentials.
On a machine with no AWS configuration, `s3://pudl.catalyst.coop/...` reads and globs work with no setup at all.
If the user has AWS credentials configured (even invalid or expired ones, such as a stale SSO token), DuckDB signs requests with them, and a should-just-work public read fails with `403 Forbidden` / `InvalidAccessKeyId`.

Run this once per DuckDB session before any query touching `s3://pudl.catalyst.coop/...` (including through `/query`).
It forces anonymous requests regardless of the environment, and uses path-style addressing, which avoids the TLS certificate mismatch that the dotted bucket name causes with virtual-hosted-style addressing:

```sql
CREATE OR REPLACE SECRET pudl_public (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);
```

Every DuckDB SQL example in these references assumes this secret has been created.

## Getting the tools without changing the user's environment

Prefer approaches that don't modify an existing environment or project; if one doesn't work, use whatever you would normally do.

```bash
# DuckDB CLI: use the one on PATH if `duckdb --version` is 2.0 or newer, else run it ephemerally
uvx --from "duckdb-cli>=2" duckdb

# Polars CLI (SQL over Parquet; see [Loading Parquet](./loading-parquet.md))
uvx --from polars-cli polars --help

# Python scripts with DuckDB and/or Polars; --no-project leaves the user's project and lockfile alone
uv run --no-project --with "duckdb>=2" --with "polars>=2.2" python script.py
```

Leave the DuckDB CLI's agent mode on: its output is compact and carries the same information in fewer tokens (DuckDB measured about 59% fewer output tokens on a benchmark suite).
It turns on by itself when an agent's environment variable is set (`AI_AGENT`, `CLAUDECODE`, `CODEX_CI`, `CURSOR_AGENT`, and others), stdout isn't a terminal, and no output-format flag is given.
Passing `-csv`, `-json`, `-markdown`, or any other format flag turns it off, so leave format flags out of your own queries.
`-agent` or `DUCKDB_AGENT_MODE=1` forces it on, and `-no-agent` or `DUCKDB_AGENT_MODE=0` forces it off.
Use `-markdown` or `-no-agent` only for output meant for a person to read.

In agent mode:

- Results are compact markdown tables whose headers carry column types (`a:INTEGER`).
    A result over 1000 rows or 10000 bytes shows only its first and last 20 rows, and the footer says so.
    Read the footer before concluding anything from a large result, and aggregate or filter in SQL rather than raising `.maxrows` / `.maxbytes`.
- Errors are JSON on stderr, with fields such as `exception_type`, `exception_message`, and `location`.
- `DESCRIBE <query>` returns a query's result columns without running it, `SUMMARIZE <table-or-file>` profiles columns, and `SET max_execution_time=<ms>` bounds a slow query.
- A statement expected to read about a million rows or more prints a cost estimate on stderr before it runs.
- `.help agent` describes the mode in full, and `duckdb -manual <function>` documents a SQL function.

DuckDB has no `ILIKE ANY (...)` (it is a syntax error).
Match several patterns with a regular expression, e.g. `regexp_matches(col, 'lobby|campaign|political', 'i')` or `col ~* 'lobby|campaign|political'`.

`uvx` and `uv run --with` cache the tools outside the user's environments.
Say what is being downloaded the first time.
Run `uv tool install` or `uv add` only if the user asks to keep a tool.
If `uv` is not installed, suggest the user install it rather than running an installer yourself.
