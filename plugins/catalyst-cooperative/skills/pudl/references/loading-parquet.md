# Loading PUDL Parquet Tables

## Use this when

- Writing code to read, sample or aggregate a PUDL table with DuckDB.
- Estimating a table's size before loading it, or listing the tables in the nightly build.
- Read [Data Locations and Setup](./data-locations-and-setup.md) first: the examples here assume its anonymous S3 secret and tool setup.

**Sample or aggregate by default rather than pulling a full table.** Some PUDL tables
are multiple gigabytes; loading one in full to answer a question that a `LIMIT`, a row
filter, a column selection, or an aggregate query would have answered just as well
wastes time and memory for no benefit. DuckDB's `LIMIT`/`WHERE` push the selection down to the Parquet reader itself, so only
the requested data is ever transferred. Narrow the read before reaching for a full load. You should estimate a table's size before a full,
unfiltered load, and only load the full table if the job genuinely needs every row.

**Summing or joining quantity columns?** Check each field's `unit` first — a matching
column name doesn't guarantee a matching unit, and mismatched-scale units (e.g. `Mcf` vs
`MMcf`) combine silently into a wrong-but-plausible number. See
[Using units safely when combining data](./units.md#using-units-safely-when-combining-data).

The examples below use DuckDB because it reads remote Parquet quickly and pushes selections down.
They are working examples, not requirements: any tool that reads Parquet (pandas, R, Spark, ...) is fine, and if the user already works in one, use it.
Hand results to pandas with DuckDB's `.df()`.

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
""").df()  # .df() returns a pandas DataFrame
```

DuckDB can scan Parquet files from S3 without downloading them. Useful for large
hourly tables (e.g., `out_ferc714__respondents_hourly`).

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

Or query the descriptor with jq (see the `datapackage` skill for full querying patterns):

```bash
jq -r '.resources[].name' pudl_parquet_datapackage.json
```
