# Loading Data with DuckDB

## Use this when

- The user has asked to query or load the data files a descriptor describes.
- Querying Parquet, CSV or JSON, local or remote (HTTPS, S3), with SQL.
- Handing a resource path from jq to DuckDB, or combining descriptor metadata with data in one session.
- **Only proceed if the user has explicitly asked to query or load data.** Metadata exploration does not touch data files.

## How datapackage.json describes data files

Each resource has:

- `path`: relative path **or URL** to the data file. If relative, resolve it against
    the base directory or base URL of the descriptor (see [Locating a descriptor](./locating-descriptor.md)).
- `format`: file format string (e.g. `"parquet"`, `"csv"`, `"sqlite"`, `"duckdb"`)
- `mediatype`: MIME type (e.g. `"application/parquet"`, `"text/csv"`)

```bash
# Get all resource names, paths, and formats
jq -r '.resources[] | "\(.name)\t\(.path)\t\(.format // "unknown")"' datapackage.json
```

**Format preference**: when a dataset offers the same data in multiple formats, prefer
Parquet or DuckDB over SQLite or CSV — they are faster, typed, and support remote
access without downloading. SQLite files **must be local** (see [DuckDB and SQLite database files](./database-files.md)).

## DuckDB (preferred)

DuckDB is the preferred tool for data querying. It is a standalone CLI tool — no Python
environment required. Use DuckDB 2.0 or newer, which reads remote Parquet much faster
than earlier versions; check with `duckdb --version`, and ask the user before upgrading.
If the CLI is not installed, follow
[Getting the tools](../SKILL.md#getting-the-tools-without-changing-the-users-environment)
rather than installing it into the user's environment. It handles Parquet, CSV, and DuckDB files with a unified
SQL interface, reads remote files over HTTPS or S3 without downloading them, and can
combine descriptor metadata queries with data queries in a single session.

If the optional `/query` and `/attach-db` skills are installed, use `/query` to run SQL
or natural language queries and `/attach-db` to register database files; otherwise run
the SQL below with the DuckDB CLI directly.

You are not limited to `read_parquet` — DuckDB can query any supported format
directly:

```sql
-- Parquet (local or remote)
SELECT * FROM read_parquet('/path/to/my_table.parquet') LIMIT 100;
SELECT * FROM read_parquet('https://example.com/data/my_table.parquet') LIMIT 100;
SELECT * FROM read_parquet('s3://my-bucket/my_table.parquet') LIMIT 100;

-- JSON
SELECT * FROM read_json('/path/to/data.json', format='auto') LIMIT 100;

-- Multiple files as one table (glob)
SELECT * FROM read_parquet('/data/part-*.parquet') LIMIT 100;

-- Attached DuckDB or SQLite database (via attach-db)
SELECT * FROM my_db.my_table LIMIT 100;
```

**Public S3 buckets.** For a public bucket, force anonymous requests. Otherwise any AWS
credentials in the user's environment, even expired ones, are used to sign the request,
and a should-just-work read fails with `403 Forbidden` / `InvalidAccessKeyId`:

```sql
CREATE OR REPLACE SECRET public_s3 (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);
```

Set `REGION` to the bucket's region. Path-style addressing also avoids TLS certificate
mismatches on bucket names that contain dots. Dataset-specific skills may give the exact
statement for their bucket.

```sql
SELECT * FROM read_csv('/path/to/my_table.csv') LIMIT 100;
SELECT * FROM read_csv('https://example.com/data/my_table.csv') LIMIT 100;
```

```sql
ATTACH '/path/to/my_database.duckdb' AS db (READ_ONLY);
SELECT * FROM db.my_table LIMIT 100;
```

### Exploring unfamiliar tables

Always start with a small `LIMIT` — **10 to 100 rows** is enough to understand
structure, spot nulls, and get a feel for the data. Only increase the limit once you
know what you're working with. The `/query` skill (if installed) warns before
executing queries that would return more than 1M rows, but that is a safety ceiling,
not a target. To interrupt a running query, press `Ctrl+C` in the terminal.

### Combining descriptor metadata with data queries

```sql
-- Find tables with a specific column, then sample one
WITH tables_with_col AS (
    SELECT r->>'$.name' AS table_name, r->>'$.path' AS path
    FROM (SELECT unnest(resources) AS r FROM read_json('datapackage.json', format='auto'))
    WHERE list_contains(
        [f->>'$.name' FOR f IN r->'$.schema.fields'],
        'plant_id_eia'
    )
)
SELECT * FROM read_parquet(base_url || '/' || path)
FROM tables_with_col
LIMIT 10;
```

### Getting a pandas DataFrame from DuckDB

```python
import duckdb

df = duckdb.sql("SELECT * FROM read_parquet('my_table.parquet') LIMIT 100").df()
```

## Handing a resource path from jq to DuckDB

DuckDB is a standalone CLI tool — no Python environment required.
If it is not installed, follow [Getting the tools](../SKILL.md#getting-the-tools-without-changing-the-users-environment) rather than installing it into the user's environment.
If the optional `/query` skill is installed, use it to run queries — it handles CLI invocation, session state, natural language, and large result warnings.
Once jq has identified the resource path, switch to DuckDB for the actual data query.

Keep these concerns separate:

- jq: descriptor metadata (`resources`, `schema`, descriptions, paths)
- DuckDB: table/file contents

```bash
# In jq: get the resource path
REL_PATH=$(jq -r '.resources[] | select(.name == "my_table") | .path' "$PKG")

# Resolve local path (if relative) and query data with DuckDB
uvx --from "duckdb-cli>=2" duckdb -c "SELECT * FROM read_parquet('$REL_PATH') LIMIT 10"
uvx --from "duckdb-cli>=2" duckdb -c "SELECT * FROM read_csv('$REL_PATH') LIMIT 10"
```

For `.duckdb` and `.sqlite` resources, follow the attach-and-query patterns in
[DuckDB and SQLite database files](./database-files.md).
