# Loading PUDL Parquet Tables

## Use this when

- Writing code to read, sample or aggregate a PUDL table with DuckDB, Polars or the Polars CLI.
- Estimating a table's size before loading it, or listing the tables in the nightly build.
- Read [Data Locations and Setup](./data-locations-and-setup.md) first: the examples here assume its anonymous S3 secret and tool setup.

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
[Using units safely when combining data](./units.md#using-units-safely-when-combining-data).

The examples below use DuckDB, Polars, and the Polars CLI because they read remote Parquet quickly and push selections down.
They are working examples, not requirements: any tool that reads Parquet (pandas, R, Spark, ...) is fine, and if the user already works in one, use it.
Hand results to pandas with DuckDB's `.df()` or polars' `.to_pandas()`.

## With DuckDB (efficient for large tables or SQL-style queries)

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

## With polars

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

## With the Polars CLI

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
