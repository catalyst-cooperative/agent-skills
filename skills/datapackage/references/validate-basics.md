# Validating a Package with frictionless

## Use this when

- The user wants to know whether the data matches the descriptor, or you meet an unfamiliar `datapackage.json`.
- Running `frictionless validate` on a local or remote package and reading its JSON output.
- See also [Validate: scope and checks](./validate-scope-and-checks.md) and [Validate: backends and schemas](./validate-backends-and-schemas.md).

The `frictionless` CLI can validate packages and individual resources, confirm
structural conformance, surface data quality errors, and infer schemas from raw files.
It is especially useful when encountering an unfamiliar datapackage.json in the wild:
even a quick validation run tells you whether the data matches what the descriptor
claims.

## Dependency check

```bash
command -v frictionless
```

If not found, run it without installing it into the user's environment:

- `uvx frictionless validate ...` — cached outside the user's environments (slower on
    first run)

Parquet support requires fastparquet as an extra dependency:

- `uvx --with fastparquet frictionless validate ...`

Run `uv tool install frictionless --with fastparquet` only if the user asks to keep the
tool.

Without `fastparquet`, Parquet resources report an installation error and the run exits
non-zero. Note that fastparquet has a known limitation with `date32` columns (see
[Storage backend behavior](./validate-backends-and-schemas.md#storage-backend-behavior)); the recommended Parquet workflow
suppresses all row-level artefacts with `--skip-errors byte-count,type-error,primary-key`.

## Basic usage

```bash
# Validate an entire package
frictionless validate path/to/datapackage.json

# Validate a single data file directly (frictionless infers the schema)
frictionless validate path/to/data.csv

# Validate one named resource within a package (skip the rest)
frictionless validate --resource-name stations datapackage.json
```

Exit code is `0` on success, non-zero on any validation failure. The default output
is a human-readable table. Always use `--json` when processing output programmatically.

## Machine-readable output

```bash
frictionless validate --json datapackage.json
```

The JSON structure:

```jsonc
{
  "valid": true,
  "stats": { "tasks": 2, "errors": 0, "warnings": 0, "seconds": 0.025 },
  "tasks": [
    {
      "name": "stations",
      "type": "table",          // "table" if rows were read; "file" if only existence checked
      "valid": true,
      "place": "stations.csv",
      "labels": ["station_id", ...],
      "stats": {
        "errors": 0,
        "md5": "...",
        "sha256": "...",
        "bytes": 401,
        "fields": 7,
        "rows": 5
      },
      "errors": []
    }
  ]
}
```

Key fields to extract:

- `valid` (top-level) — overall pass/fail
- `tasks[].type` — `"table"` means rows were read and checked; `"file"` means only
    file-level integrity was checked (see [Validate: backends and schemas](./validate-backends-and-schemas.md))
- `tasks[].stats.rows` — how many rows were validated
- `tasks[].errors[]` — each error has `type`, `message`, `rowNumber`, `fieldNumber`

### Extracting errors in jq

```bash
frictionless validate --json datapackage.json \
    | jq '.tasks[] | select(.valid == false) | {name, errors: [.errors[] | {row: .rowNumber, field: .fieldNumber, type: .type, msg: .message}]}'
```

## Diagnosing an unknown descriptor

When encountering an unfamiliar `datapackage.json` for the first time, this sequence
gives a useful picture with minimal cost:

```bash
# 1. Quick structural check — does frictionless understand the descriptor?
frictionless validate --limit-rows 0 --json datapackage.json

# 2. Spot-check the first 100 rows of each resource
frictionless validate --limit-rows 100 --limit-errors 20 --json datapackage.json

# 3. Full validation (potentially slow on large datasets)
frictionless validate --parallel --limit-errors 50 --json datapackage.json \
    | jq '.tasks[] | select(.valid == false) | {name, error_count: .stats.errors}'
```

Step 1 (`--limit-rows 0`) effectively validates the descriptor structure and checks
file accessibility without reading any data rows — fast even for remote or large files.

## Working with remote descriptors

frictionless can validate remote packages directly:

```bash
frictionless validate https://example.com/path/to/datapackage.json
```

For large remote packages, always use `--limit-rows` to avoid downloading and
validating the entire dataset:

```bash
frictionless validate --limit-rows 50 --json \
    https://s3.amazonaws.com/bucket/datapackage.json
```
