# DuckDB and SQLite Database Files

## Use this when

- A resource's `path` points at a `.duckdb` or `.sqlite` file rather than a single table.
- Finding which table in a database file holds a resource.
- Reading SQLite data, which must be local.

## Finding the correct table name in a database file

The Frictionless spec has no standard field for specifying which table inside a
`.duckdb` or `.sqlite` file a resource refers to — the `path` field only points to the
database file itself. Table names are indicated by non-standard extension fields, and
practice varies by publisher. Work through these in order:

**1. Check the resource for a table-name extension field.** Common field names:

```bash
jq '.resources[] | select(.name == "my_resource") | {table, duckdb_table, sqlite_table}' datapackage.json
```

If any of those is non-null, that is the table name to use.

**2. Try the resource `name` or `title`.** Publishers often name the table to match
the resource identifier. Try both as-is and with hyphens replaced by underscores
(SQL identifiers cannot contain hyphens).

**3. List all tables in the database** and match by inspection:

```sql
-- After attaching the file as `db`:

-- DuckDB file: SHOW TABLES only lists the in-memory database; use SHOW ALL TABLES
-- and filter to the attached database name.
SELECT name FROM (SHOW ALL TABLES) WHERE database = 'db' ORDER BY name;

-- SQLite file
SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name;
```

Compare the table names against the resource `name`, `title`, and `description` to
find the right one.

## SQLite

**SQLite files must be local.** DuckDB and the Python `sqlite3` module cannot read
SQLite over HTTP or S3 — download the file first if it is remote. Prefer Parquet or
DuckDB formats if the dataset offers them.

```bash
# Download first if remote
curl -O https://example.com/data/my_database.sqlite
```

Via DuckDB (preferred — use `/attach-db` if installed):

```sql
-- the attach-db skill does this; shown here for reference
ATTACH '/path/to/my_database.sqlite' AS db (TYPE sqlite, READ_ONLY);
SELECT * FROM db.my_table LIMIT 100;
```

To find the correct table name, follow the same process as for DuckDB files — see
**Finding the correct table name in a database file** above.

Via Python stdlib (when DuckDB is unavailable):

```python
import sqlite3, pandas as pd

con = sqlite3.connect("/path/to/data/my_database.sqlite")
df = pd.read_sql("SELECT * FROM my_table LIMIT 100", con)
con.close()
```
