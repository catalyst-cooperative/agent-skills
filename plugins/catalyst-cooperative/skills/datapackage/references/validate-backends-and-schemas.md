# Validate: Storage Backends, Spec Versions and Schemas

## Use this when

- Validating Parquet, SQLite or DuckDB resources, where frictionless behaves differently from CSV.
- Validating a raw file against a separately stored schema, or inferring a schema from raw files.
- A validation result mentions the spec version or a backend limitation.

## Storage backend behavior

Not all backends are equal. The `type` field in JSON output reveals what frictionless
actually checked:

| Backend | Recommended flags                                 | `type` in output | Row-level validation   | Integrity check (bytes/hash) |
| ------- | ------------------------------------------------- | ---------------- | ---------------------- | ---------------------------- |
| CSV     | *(none)*                                          | `table`          | Yes — all rows         | Yes                          |
| Parquet | `--skip-errors byte-count,type-error,primary-key` | `table`          | No — errors suppressed | No (fastparquet limitation)  |
| SQLite  | *(none)*                                          | `file`           | No — existence only    | Yes (file-level)             |
| DuckDB  | *(none)*                                          | `file`           | No — existence only    | Yes (file-level)             |

When you see `"type": "file"` in the output, frictionless confirmed the file exists and
checked file-level integrity, but did **not** read or validate any rows or field types.
To validate the tabular content of SQLite and DuckDB resources, use DuckDB SQL queries
directly (see [Loading with DuckDB](./loading-with-duckdb.md)).

**Parquet: use descriptor-only validation.** fastparquet (frictionless's Parquet backend)
has two problems that prevent meaningful row-level validation:

1. `type-error` / `primary-key` cascade — fastparquet misreads `date32` columns,
    returning raw nanosecond epoch integers instead of calendar dates. frictionless
    cannot validate these integers against `"type": "date"` fields, and the resulting
    null-parse cascade causes every `(id, null)` pair to look like a primary-key
    violation.
1. `byte-count` — fastparquet doesn't expose the raw file byte count that frictionless
    needs for the `bytes` integrity check.

Note: `--limit-rows 0` does **not** help — fastparquet loads the entire file into memory
when it opens it, so frictionless receives all rows regardless of the limit.

The correct approach is to run frictionless in descriptor-only mode by suppressing all
three row-level artefacts:

```bash
uvx frictionless validate --skip-errors byte-count,type-error,primary-key datapackage.json
```

**This is not a Parquet format problem.** The Parquet files correctly encode date columns
as `INT32` with a `DATE` logical type annotation. Every conforming Parquet reader
(pyarrow, DuckDB) handles this correctly. To validate Parquet data content, use
DuckDB directly (see [Loading with DuckDB](./loading-with-duckdb.md)).

## Spec version handling

```bash
uvx frictionless validate --standards v1 datapackage.json
uvx frictionless validate --standards v2 datapackage.json
```

The `--standards` flag signals which version of the spec to apply. In practice,
frictionless's content validation (type checking, constraint checking, foreign keys) is
largely version-agnostic. The main effect is on how the descriptor itself is parsed —
for example, whether `"profile"` or `"$schema"` is expected as the version declaration.

When you encounter an unknown descriptor in the wild: try `--standards v1` if the
descriptor has a `"profile"` key; `--standards v2` if it has `"$schema"`. If neither
is present, try both and compare.

## Attaching an external schema

```bash
# Validate a raw file against a separately stored schema
uvx frictionless validate --schema path/to/schema.json data.csv
```

The schema must be a Frictionless Table Schema JSON file (the value of the `"schema"`
key in a resource descriptor). Useful when you have a schema from a descriptor but want
to validate a standalone file, or when you want to test a schema against a new data
file before publishing.

## Inferring schemas from raw files

When you encounter a data file with no descriptor, use `describe` to infer a schema:

```bash
# Infer schema from a CSV file
uvx frictionless describe --json data.csv
```

The output is a full resource descriptor with inferred field types. This is useful for:

- Bootstrapping a new descriptor from existing data
- Cross-checking that inferred types match what the publisher declared in their descriptor
- Quickly understanding the structure of an undescribed file

```bash
# Increase sample size for better inference on sparse data
uvx frictionless describe --sample-size 500 --json data.csv
```
