# Validate: Scope, Extra Checks and Error Filtering

## Use this when

- Validating a large or remote package without reading every row.
- Adding checks frictionless does not run by default (duplicate rows, table dimensions).
- Limiting or filtering the errors that are reported.

## Controlling validation scope

### Validate only N rows (fast spot check on large files)

```bash
uvx frictionless validate --limit-rows 1000 datapackage.json
```

`--limit-rows` caps how many rows are actually read and validated. Use this for a quick
sanity check on large datasets where full validation would be slow.

### Cap error output (don't drown in 10,000 identical errors)

```bash
uvx frictionless validate --limit-errors 20 datapackage.json
```

Default is 1000. If the first N errors all say the same thing, you've already learned
what you need. Lower this to keep output readable.

### Schema inference sample size

```bash
uvx frictionless validate --sample-size 200 datapackage.json
```

`--sample-size` controls how many rows frictionless reads to *infer* field types when
no schema is declared. It does **not** limit which rows are validated — if a schema is
present, all rows are validated regardless of `--sample-size`. Raise it when type
inference is getting fields wrong (usually a sign of sparse or late-appearing values).

### Parallel resource validation

```bash
uvx frictionless validate --parallel datapackage.json
```

Useful for packages with many resources. Validates each resource in a separate process.

## Adding extra checks

```bash
# Check for duplicate rows (not run by default)
uvx frictionless validate --checks duplicate-row datapackage.json

# Check exact table dimensions
uvx frictionless validate --checks "table-dimensions:numRows=5" stations.csv

# Combine: duplicate-row check plus dimension check
uvx frictionless validate --checks "duplicate-row table-dimensions:numRows=150" datapackage.json
```

## Filtering error types

```bash
# Only surface type errors and constraint violations (ignore everything else)
uvx frictionless validate --pick-errors "type-error,constraint-error" datapackage.json

# Descriptor-only validation for Parquet (suppress all fastparquet row-level artefacts)
uvx frictionless validate --skip-errors byte-count,type-error,primary-key datapackage.json
```

Common error type codes:

| Code               | What it means                                              |
| ------------------ | ---------------------------------------------------------- |
| `type-error`       | Cell value doesn't match the declared field type           |
| `constraint-error` | Constraint violation (e.g. `minimum`, `pattern`)           |
| `unique-error`     | Unique constraint violated on a field                      |
| `primary-key`      | Primary key uniqueness violated                            |
| `foreign-key`      | Foreign key reference not found in the referenced resource |
| `blank-row`        | Row with all empty cells                                   |
| `duplicate-row`    | Identical row found earlier (only with `--checks`)         |
| `byte-count`       | File size doesn't match `bytes` in descriptor              |
| `hash-count`       | File hash doesn't match `hash` in descriptor               |
| `row-count`        | Row count doesn't match declared `rows` field              |
| `field-count`      | Number of fields doesn't match declared count              |
