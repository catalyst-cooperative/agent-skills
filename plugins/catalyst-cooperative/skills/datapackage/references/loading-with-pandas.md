# Loading Data with pandas

## Use this when

- Writing a reusable Python script that loads a resource into pandas.
- DuckDB is the default, including for large datasets in Python, where `.df()` hands the result to pandas; see [Loading with DuckDB](./loading-with-duckdb.md).

## pandas

Use pandas when the user specifically needs a pandas-idiomatic workflow.

```python
import pandas as pd

# Parquet (local files; remote URLs need fsspec plus s3fs for S3 — if those aren't
# already installed, read remotely with DuckDB instead of installing them)
df = pd.read_parquet("/path/to/data/my_table.parquet")

# Column projection (much faster for wide tables)
df = pd.read_parquet("/path/to/data/my_table.parquet", columns=["id", "date", "value"])
```

## CSV

```python
df = pd.read_csv("/path/to/data/my_table.csv")
```
