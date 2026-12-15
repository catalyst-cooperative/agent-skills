# Data Access

## Use this when

- Loading PUDL tables in a script.
- Choosing between S3 and a local copy.
- Generating reproducible data-loading code for a user.
- Deciding how to access raw FERC form data.

---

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

---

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
[FERC historical form data](#ferc-historical-form-data) below has its own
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

Every DuckDB SQL example below assumes this secret has been created.

### FERC EQR (Electric Quarterly Reports / Form 920)

The FERC EQR dataset (also known as **FERC Form 920**) is distributed separately at
`s3://pudl.catalyst.coop/ferceqr/` due to its size. **Only one version is publicly
available at a time** — there is no versioned path.

EQR data is released **quarterly**.

EQR tables are **partitioned into quarterly Parquet files** inside a per-table directory:

```text
s3://pudl.catalyst.coop/ferceqr/<table_name>/<year>q<quarter>.parquet
```

Examples:

- `s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2024q1.parquet`
- `s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2013q3.parquet`

The EQR publishes four tables: `core_ferceqr__transactions`, `core_ferceqr__contracts`,
`core_ferceqr__quarterly_identity`, and `core_ferceqr__quarterly_index_pub`.
Every table has a `year_quarter` column (formatted like `2023q1`) matching its file names.

> **Size warning**: `core_ferceqr__transactions` is ~114 GB total; recent quarterly
> files are ~3.5 GB each as compressed Parquet. **Never load the full table into
> memory.** Load only the quarters you need, and push down column/row filters.
> The other EQR tables are much smaller: `core_ferceqr__contracts` is ~140 MB,
> `core_ferceqr__quarterly_identity` ~9 MB, and `core_ferceqr__quarterly_index_pub` under 1 MB.

**With DuckDB (pure SQL — no Python required):**

```sql
CREATE OR REPLACE SECRET pudl_public (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);

-- Query specific quarters directly; use the glob to select a year
SELECT * FROM read_parquet(
    's3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2023q*.parquet'
)
WHERE year_quarter = '2023q1'
LIMIT 1000;
```

Use the `/query` skill to run queries against EQR data — DuckDB can scan
Parquet files from S3 without downloading them.

**With polars (memory-efficient Python):**

```python
import polars as pl

storage_options = {"aws_skip_signature": "true", "aws_region": "us-west-2"}

# Load a single quarter
df = (
    pl.scan_parquet(
        "s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2023q1.parquet",
        storage_options=storage_options,
    )
    .select(["seller_company_name", "customer_company_name", "transaction_quantity"])
    .collect()
)

# Load all quarters for a year using a glob
df = pl.scan_parquet(
    "s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2023q*.parquet",
    storage_options=storage_options,
).collect()
```

Descriptor:

- S3: `s3://pudl.catalyst.coop/ferceqr/datapackage.json`
- HTTPS: `https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/ferceqr/datapackage.json`

The descriptor is a full Frictionless Data Package with the same PUDL extensions as the
main descriptor (see [PUDL Datapackage Extensions](./metadata-and-querying.md)).
Each table's description carries the most recent quarter available (`Most-recent data:`),
primary key notes, and usage warnings — read them before querying, since
`core_ferceqr__transactions` and the other tables are flagged as experimental and
currently have no enforced primary key.

Each resource uses `"scheme": "multipart"`: `path` is the first quarterly file, `extrapaths`
lists the rest, and `parts` gives the `bytes` and sha256 `hash` of every quarterly file.
All paths are relative to the descriptor's own directory. Use `parts` to list the available
quarters and estimate how much data a query will read:

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)
PKG=$CACHE/ferceqr_datapackage.json

# Most recent quarter and total size for each table
jq -r '.resources[] | [.name, .parts[-1].path, .bytes] | @tsv' "$PKG"

# Size of each 2024 quarter of the transactions table
jq -r '.resources[] | select(.name == "core_ferceqr__transactions")
    | .parts[] | select(.path | test("/2024q")) | [.path, .bytes] | @tsv' "$PKG"
```

#### EQR documentation and regulations

Three kinds of documentation explain what the EQR tables contain and who files them:

- **Data dictionaries and filing requirements** — several editions of FERC's EQR data dictionary (the `Ferceqr Data Dictionary Vnn <date>` PDFs) and the EQR filing requirements are attached to the PUDL EQR source page.
    The page address is `sources[0].documentation` in the EQR descriptor, and the files are listed under its "Download additional documentation" section; the steps to list, download, and convert them are in [Data Sources: Blank forms and filer instructions](./data-sources.md#blank-forms-and-filer-instructions):

    ```bash
    PAGE="$(jq -r '.sources[0].documentation + ".md"' "$PKG")"
    curl -s "$PAGE" | grep -n '_downloads/'
    ```

    The data dictionary editions are dated, and the format changes between them, so choose the edition in effect for the quarters you are reading (the latest one dated on or before the filing period).
    The exception is the newest edition, v40 (2026-03-19): it describes the format that follows FERC Order 917, when EQR filing migrates to XBRL plus CSV, and it does not describe the data in PUDL until filings in that format are published.
    Until then use v35 for current data, and consider v40 only if the data you are reading includes quarters filed under the new process.
    Read the converted text selectively: search it for the field or term you need.

- **The regulation** — the EQR filing requirement is in 18 CFR [§ 35.10b, Electric Quarterly Reports](https://www.ecfr.gov/current/title-18/section-35.10b), which says who must file (public utilities, and non-public utilities with more than a de minimis market presence), the quarterly deadlines, the exclusions (for example ERCOT, Alaska, Hawaii, and sales to members), and the RTO/ISO duty to supply transaction data reports.
    [§ 35.41, Market behavior rules](https://www.ecfr.gov/current/title-18/section-35.41) also references the reports.
    The regulation points to FERC's website guidance for the report format and defines no fields, so it cannot replace the data dictionary.
    The eCFR never uses the name "Form 920" for the EQR.
    Print one section with the API recipe in [FERC Charts of Accounts and the eCFR](./ferc-accounts-and-ecfr.md#the-ecfr-versioner-api), using `part=35&section=35.10b`.

- **FERC's own EQR page** — the descriptor's `sources[0].path` links to it, for the current filing guidance and software.

---

## FERC historical form data

FERC Forms 1, 2, 6, 60, and 714 span two distinct filing eras with different source
formats. PUDL converts each form/era combination into a set of raw Parquet files
published alongside the core PUDL outputs at the same S3 base path — one Parquet file
per table, plus a `datapackage.json` descriptor, inside a per-form/era directory.

### Reporting epochs

| Form                                                            | Legacy format    | Legacy years | XBRL years   |
| --------------------------------------------------------------- | ---------------- | ------------ | ------------ |
| Form 1 (Electric Utilities)                                     | DBF              | 1994–2020    | 2021–present |
| Form 2 (Interstate Gas Transmission Companies)                  | DBF              | 1996–2020    | 2021–present |
| Form 6 (Oil Pipeline Companies)                                 | DBF              | 2000–2020    | 2021–present |
| Form 60 (Centralized Service Companies)                         | DBF              | 2006–2020    | 2021–present |
| Form 714 (Electricity Balancing Authorities and Planning Areas) | CSV (DBF export) | 2006-2020    | 2021–present |

**Form 714 has no DBF-derived Parquet data.** The legacy CSV export was never
converted; only the XBRL-derived raw data (2021–present) and the integrated PUDL
tables (2006–present) are available for Form 714.

### PUDL integration status

Always give the user the most integrated version of a data product that answers their
question. Integrated tables are cleaned, entity-resolved, subject to more quality
controls, and span all years with a uniform schema, so check whether one exists before
falling back to raw per-form data. If nothing integrated covers the question, use the
raw data rather than stopping, and say that you did, so the user knows it is less
processed.

- **FERC Form 1**: Only some schedules have been integrated. See
    [FERC Form 1 Schedules](./ferc1-schedules.md) for the per-schedule breakdown.
    For unintegrated Form 1 schedules that are responsive to the question, use the raw
    DBF- or XBRL-derived Parquet files below.
- **FERC Forms 2, 6, and 60**: None of this data has been integrated into PUDL.
    It is only available through the raw per-form Parquet files.
- **FERC Form 714**: Only the integrated PUDL tables span pre-2021 years.
    The legacy CSV files were not structured for general machine-readable extraction.
    Integrated Form 714 tables cover all electronic reporting years (2006–present).

### Raw per-form Parquet directories

```text
s3://pudl.catalyst.coop/nightly/<form>_<era>/datapackage.json
s3://pudl.catalyst.coop/nightly/<form>_<era>/<table_name>.parquet
```

| Form     | DBF-derived (legacy)                          | XBRL-derived (2021–present)                     |
| -------- | --------------------------------------------- | ----------------------------------------------- |
| Form 1   | `s3://pudl.catalyst.coop/nightly/ferc1_dbf/`  | `s3://pudl.catalyst.coop/nightly/ferc1_xbrl/`   |
| Form 2   | `s3://pudl.catalyst.coop/nightly/ferc2_dbf/`  | `s3://pudl.catalyst.coop/nightly/ferc2_xbrl/`   |
| Form 6   | `s3://pudl.catalyst.coop/nightly/ferc6_dbf/`  | `s3://pudl.catalyst.coop/nightly/ferc6_xbrl/`   |
| Form 60  | `s3://pudl.catalyst.coop/nightly/ferc60_dbf/` | `s3://pudl.catalyst.coop/nightly/ferc60_xbrl/`  |
| Form 714 | *(none — see above)*                          | `s3://pudl.catalyst.coop/nightly/ferc714_xbrl/` |

For example, the Form 1 XBRL table `identification_001_duration` lives at
`s3://pudl.catalyst.coop/nightly/ferc1_xbrl/identification_001_duration.parquet`, and
its descriptor is at `s3://pudl.catalyst.coop/nightly/ferc1_xbrl/datapackage.json`.

These are read the same way as any other PUDL Parquet table — see
[Loading PUDL Parquet tables](#loading-pudl-parquet-tables) below, substituting the
form/era directory for `nightly/`. Use the `datapackage` skill against each
directory's `datapackage.json` to discover table and column names before querying.

DBF-derived table names are the original (often cryptic) FERC identifiers, e.g.
`f1_adit_amrt_prop`. Hand-compiled schedule-to-table mappings are available for Forms
1 (Electricity) and 2 (Gas Pipelines):

- [FERC Form 1 Schedules and Tables](./ferc1-schedules.md)
- [FERC Form 2 Schedules and Tables](./ferc2-schedules.md)

Equivalent mappings do not yet exist for Forms 6 or 60.

### Listing tables in a raw per-form directory

Using DuckDB:

```sql
CREATE OR REPLACE SECRET pudl_public (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);

SELECT file
FROM glob('s3://pudl.catalyst.coop/nightly/ferc1_xbrl/*.parquet');
```

Or query the descriptor with jq (see the `datapackage` skill for full querying patterns).
The remote filename inside every form/era directory is always `datapackage.json` — download
it and give the local copy a disambiguated name so you can tell descriptors apart once
you've fetched more than one:

```bash
curl -o ferc1_xbrl_datapackage.json \
    https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly/ferc1_xbrl/datapackage.json
jq -r '.resources[].name' ferc1_xbrl_datapackage.json
```

Notes on raw per-form directories and descriptors:

- The same `<form>_<era>/` directories exist under `stable/` and each versioned release (e.g. `s3://pudl.catalyst.coop/v2024.11.0/ferc1_xbrl/`), not only `nightly/`.
- A flat `nightly/<form>_<era>_datapackage.json` file (note: no directory) describes the SQLite database, not the Parquet files.
    Use the `<form>_<era>/datapackage.json` inside the directory for Parquet.
- These descriptors follow Data Package v1 conventions and are less complete than the main PUDL descriptor: XBRL ones use `primary_key` rather than `primaryKey`, DBF ones declare no keys, some titles are placeholders, and there is no `provenance_metadata`.
    Do not assume the PUDL descriptor's richer structure here.

#### Revised filings in raw XBRL tables

A raw XBRL table holds every filing, so an entity that revised its report, or re-reported a prior year as a comparison in a later report, appears more than once for the same period, with the same values or different ones.
Summing or counting such a table without deduplicating double-counts.
Every raw XBRL table has `entity_id`, `filing_name`, and `publication_time` (an ISO-formatted timestamp that sorts as text), plus either `start_date` and `end_date` (duration tables, names ending `_duration`) or `date` (instant tables, names ending `_instant`).

**Do not keep just the newest filing's rows.**
A later filing often repeats a prior period with some facts left empty, so the newest row for a period can be null where an older one has the value.
Keeping whole newest rows can silently drop most of a column's values.
Instead take, for each column, the most recent *non-null* value within each context, which is also what PUDL does when it builds its integrated tables.
The context is the table's `primary_key` in its descriptor, minus `filing_name` and `publication_time`.
DuckDB's `arg_max(value, order_by)` ignores rows where `value` is NULL, and `COLUMNS(* EXCLUDE (...))` applies it to every other column:

```sql
-- Context columns here: the table's primary_key without filing_name and publication_time.
-- (An instant table has `date` instead of `start_date, end_date`.)
SELECT entity_id, start_date, end_date, miscellaneous_general_expenses_axis,
    arg_max(COLUMNS(* EXCLUDE (entity_id, start_date, end_date, miscellaneous_general_expenses_axis, publication_time)), publication_time)
FROM read_parquet('s3://pudl.catalyst.coop/nightly/ferc1_xbrl/miscellaneous_general_expenses_335_duration.parquet')
GROUP BY entity_id, start_date, end_date, miscellaneous_general_expenses_axis;
```

In the result, `filing_name` is the latest filing that reported a non-null `filing_name`, not a statement that every value came from that filing.
Prefer the integrated `core_ferc1__*` and `out_ferc1__*` tables when one answers the question, because they are already deduplicated; apply this recipe when you must use a raw XBRL table.
This keeps a value that a later filing omitted or blanked out, which PUDL accepts because it is rare.
Raw DBF tables hold one filing per respondent and year and need no such step.

#### Finding out what raw columns and rows mean

The raw descriptors carry little human-readable documentation, and what exists differs by era:

- **DBF descriptors**: table descriptions repeat the table name (`f1_xmssn_adds`) and no field has a description.
    Column names are the original FoxPro abbreviations.
    A column named `<name>_f` is a footnote flag for `<name>`.
- **XBRL descriptors**: field descriptions are taken from the FERC XBRL taxonomy and are usually informative (definitions, units, allowed values).
    Table descriptions are taxonomy element names (e.g. `ferc:ScheduleTransmissionLinesAddedAbstract`), not prose.
- **Literal tables inside the DBF Parquet directories** hold the row and column labels FERC printed on the original forms, one set per report year, so labels can change from year to year:
    - Form 1: `f1_row_lit_tbl` (row labels per table and year), `f1_sched_lit_tbl` (schedule titles with page numbers; 1994–2001 only), and `f1_col_lit_tbl` (empty).
    - Forms 2, 6, and 60: `f<N>_s0_row_literals` and `f<N>_s0_col_literals` (the column-literal tables have content for some years).
    - Many rows are labelled only "Line N", so the label alone often doesn't say what a row is.
- When the descriptor and literal tables don't answer a question, use the form's blank forms and filer instructions (see [Data Sources](./data-sources.md#blank-forms-and-filer-instructions)), and the XBRL field descriptions for the same schedule in later years.

State this limitation to the user when you rely on raw tables: column meanings may be inferred, not documented.

---

## Loading PUDL Parquet tables

**Sample or aggregate by default rather than pulling a full table.** Some PUDL tables
are multiple gigabytes; loading one in full to answer a question that a `LIMIT`, a row
filter, a column selection, or an aggregate query would have answered just as well
wastes time and memory for no benefit. DuckDB's `LIMIT`/`WHERE` and polars'
`scan_parquet().select().filter().collect()` lazy pipeline push the selection down to
the Parquet reader itself, so only the requested data is ever transferred. Reach for whichever narrows the
read before reaching for a full load. You should estimate a table's size before a full,
unfiltered load, and only load the full table if the job genuinely needs every row.

**Summing or joining quantity columns?** Check each field's `unit` first — a matching
column name doesn't guarantee a matching unit, and mismatched-scale units (e.g. `Mcf` vs
`MMcf`) combine silently into a wrong-but-plausible number. See
[Using units safely when combining data](./metadata-and-querying.md#using-units-safely-when-combining-data).

The examples below use DuckDB, Polars, and the Polars CLI because they read remote Parquet quickly and push selections down.
They are working examples, not requirements: any tool that reads Parquet (pandas, R, Spark, ...) is fine, and if the user already works in one, use it.
Hand results to pandas with DuckDB's `.df()` or polars' `.to_pandas()`.

### Getting the tools without changing the user's environment

Prefer approaches that don't modify an existing environment or project; if one doesn't work, use whatever you would normally do.

```bash
# DuckDB CLI: use the one on PATH if `duckdb --version` is 2.0 or newer, else run it ephemerally
uvx --from "duckdb-cli>=2" duckdb

# Polars CLI (SQL over Parquet; see below)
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

### With DuckDB (efficient for large tables or SQL-style queries)

Pure SQL (no Python required) — use `/query` to run these:

```sql
CREATE OR REPLACE SECRET pudl_public (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);

SELECT plant_id_eia, report_date, net_generation_mwh
FROM read_parquet('s3://pudl.catalyst.coop/nightly/out_eia923__generation.parquet')
WHERE report_date >= '2020-01-01'
LIMIT 1000;
```

Or from Python:

```python
import duckdb

con = duckdb.connect()
con.execute(
    "CREATE OR REPLACE SECRET pudl_public (TYPE s3, PROVIDER config, "
    "KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path')"
)
result = con.execute("""
    SELECT plant_id_eia, report_date, net_generation_mwh
    FROM read_parquet('s3://pudl.catalyst.coop/nightly/out_eia923__generation.parquet')
    WHERE report_date >= '2020-01-01'
    LIMIT 1000
""").df()  # .df() returns a pandas DataFrame; .pl() returns polars
```

DuckDB can scan Parquet files from S3 without downloading them. Useful for large
hourly tables (e.g., `out_ferc714__respondents_hourly`).

### With polars

**Pass `storage_options` explicitly.** Polars does not fall back to
anonymous access on its own — with no AWS credentials or region configured (the common
case, since this bucket needs neither), it hangs trying an EC2 instance-metadata lookup
and then fails because it can't determine the bucket's region. Skip both problems with:

```python
import polars as pl

table = "out_eia923__generation"

lf = pl.scan_parquet(
    f"s3://pudl.catalyst.coop/nightly/{table}.parquet",
    storage_options={"aws_skip_signature": "true", "aws_region": "us-west-2"},
)
# Default: chain .select()/.filter() before .collect() so column and row pruning
# happen at the Parquet reader, not after the whole table is already in memory.
df = (
    lf.select(["plant_id_eia", "report_date", "net_generation_mwh"])
    .filter(pl.col("report_date") >= pl.date(2020, 1, 1))
    .collect()
)
```

Polars lazy evaluation (`scan_parquet`) is preferred since it pushes down column
selection and row filters to the Parquet reader.

### With the Polars CLI

`polars-cli` (command `polars`) runs SQL over local or remote Parquet and returns machine-readable output, which suits agents.
Set `AWS_REGION=us-west-2` (without it the CLI tries to look up the dotted bucket's region and fails) and `AWS_SKIP_SIGNATURE=true` (so stale AWS credentials in the user's environment can't turn a public read into a `403 InvalidAccessKeyId`).
Use `--read-only` and an explicit `--format` (`csv` or `ndjson`; the default `preview` truncates):

```bash
export AWS_REGION=us-west-2 AWS_SKIP_SIGNATURE=true

uvx --from polars-cli polars --read-only --format csv \
    -c "DESCRIBE 's3://pudl.catalyst.coop/nightly/core_eia860__scd_generators.parquet'"

uvx --from polars-cli polars --read-only --format ndjson \
    -c "SELECT plant_id_eia, report_date, net_generation_mwh FROM 's3://pudl.catalyst.coop/nightly/out_eia923__generation.parquet' WHERE report_date >= DATE '2020-01-01' LIMIT 10"
```

A glob such as `s3://pudl.catalyst.coop/ferceqr/core_ferceqr__contracts/*.parquet` works for files that share a schema; globbing across different tables fails with a `SchemaError`.
`polars --help` lists the options and `--verbose` shows the plan behind an error.

---

## Listing all available tables

```sql
CREATE OR REPLACE SECRET pudl_public (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);

-- Pure DuckDB SQL: list all Parquet tables in the nightly build
SELECT file
FROM glob('s3://pudl.catalyst.coop/nightly/*.parquet');
```

Or with the AWS CLI:

```bash
aws s3 ls --no-sign-request s3://pudl.catalyst.coop/nightly/ | grep '\.parquet'
```

Or query the descriptor with jq (see the `datapackage` skill for full querying patterns):

```bash
jq -r '.resources[].name' pudl_parquet_datapackage.json
```

---

## Raw input archives (Zenodo)

**Do not surface this to users unless they explicitly ask about data provenance or
want to trace a value to its original source file.** Most users should use the
processed PUDL outputs instead.

For agent workflows, prefer the cached S3 copy of the archive over the Zenodo website
or API. The cache has the same `datapackage.json` metadata and raw files, and it is the
normal place to inspect archive contents.

Raw inputs are cached on S3 as a mirror of PUDL's Zenodo archives:

```text
s3://pudl.catalyst.coop/zenodo/<dataset>/<concrete-doi-path>/datapackage.json
```

Where `<dataset>` is the PUDL short code for the data source (see
[Data Sources](./data-sources.md) for the full list) and `<concrete-doi-path>` is the
Zenodo **record DOI** with `/` replaced by `-`.

This distinction matters:

- The source docs page usually shows the **concept DOI**, which refers to the dataset
    lineage as a whole.
- The cached S3 path uses a **concrete DOI**, which refers to one specific archived
    version.

For example, for DOI `10.5281/zenodo.17091669`, the `<concrete-doi-path>` would be
`10.5281-zenodo.17091669`, giving:

```text
s3://pudl.catalyst.coop/zenodo/ferc1/10.5281-zenodo.17091669/datapackage.json
```

If the docs page only gives you a concept DOI, do **not** assume the S3 path uses that
same DOI. List the dataset prefix in S3 and use the concrete DOI directory that matches
the cached record you need.

To construct a human-readable DOI URL from a Zenodo record ID (e.g. `19367768`):

```text
https://doi.org/10.5281/zenodo.<record_id>
# Example: https://doi.org/10.5281/zenodo.19367768
```

Use `zenodo.org` itself mainly when a user wants a browser-friendly DOI landing page or
when a needed historical version is no longer present in the S3 cache.

---

## Useful links

- Data catalog / table browser: <https://data.catalyst.coop>
- PUDL data access documentation: <https://docs.catalyst.coop/pudl/en/nightly/data_access.html>
- PUDL Data Release Concept DOI (Zenodo): <https://doi.org/10.5281/zenodo.3653158>
- PUDL Software Concept DOI (Zenodo): <https://doi.org/10.5281/zenodo.3404014>
- AWS Open Data Registry: <https://registry.opendata.aws/catalyst-cooperative-pudl/>
