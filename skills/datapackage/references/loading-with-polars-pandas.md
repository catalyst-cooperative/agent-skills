# Loading Data with Polars and pandas

## Use this when

- Writing a reusable Python script that loads a resource into polars or pandas.
- Working with a large dataset in Python, where polars' lazy scans push filters into the reader.
- DuckDB is the default for ad-hoc queries; see [Loading with DuckDB](./loading-with-duckdb.md).

## Polars (preferred for large Python workflows)

Polars (2.2 or newer) is preferred over pandas for large datasets — it is faster, more
memory-efficient, and supports lazy evaluation. If the user ultimately needs a pandas
DataFrame, convert at the end:

```python
import polars as pl

# Parquet — lazy (pushes filters and column selection into the reader)
lf = pl.scan_parquet("/path/to/data/my_table.parquet")
df_polars = (
    lf.select(["id", "date", "value"]).filter(pl.col("date") >= "2020-01-01").collect()
)

# Convert to pandas only if needed downstream
df_pandas = df_polars.to_pandas()
```

```python
# CSV — lazy
lf = pl.scan_csv("/path/to/data/my_table.csv")
df_polars = lf.select(["id", "date", "value"]).collect()
df_pandas = df_polars.to_pandas()  # only if needed
```

## pandas

Use pandas when the user specifically needs a pandas-idiomatic workflow.

```python
import pandas as pd

# Parquet (local files; remote URLs need fsspec plus s3fs for S3 — if those aren't
# already installed, read remotely with DuckDB or polars instead of installing them)
df = pd.read_parquet("/path/to/data/my_table.parquet")

# Column projection (much faster for wide tables)
df = pd.read_parquet("/path/to/data/my_table.parquet", columns=["id", "date", "value"])
```

## CSV

```python
df = pd.read_csv("/path/to/data/my_table.csv")
```
