# Querying Resources and Fields

## Use this when

- Discovering which resources (tables) a dataset contains.
- Looking up what a resource or field means before loading data, including its warnings.
- Searching for a column by name or topic across all resources.

Metadata discovery in this skill always uses **jq**: it is installed everywhere, reads only what you ask for, and needs no session. Reserve DuckDB for the data files a descriptor points to.

## Golden rule: never load the full datapackage.json into context

A `datapackage.json` can be megabytes with hundreds of resources and thousands of
fields. Always query it selectively — extract only the slice you need.

Use jq for descriptor metadata queries. Use DuckDB for querying the data files
referenced by resource `path`.

## Workflow

1. **Locate the descriptor** — find or download `datapackage.json` and note its base
    URL if remote (needed to resolve relative resource paths).
1. **Identify candidate resources** — search by name or description keyword.
1. **Read the resource description** — it contains source notes, primary key
    conventions, caveats, and processing history. Read it fully before presenting.
1. **Read column descriptions** for the specific columns the user needs.
1. **Confirm the data file path** — the `path` field is either a relative path
    (resolve against the descriptor's base directory or base URL) or an absolute URL.
1. **Load the data** *(only if the user asks)* — see
    [Loading with DuckDB](./loading-with-duckdb.md) or
    [Loading with Polars and pandas](./loading-with-polars-pandas.md).

## jq recipes

jq is the default for selective querying of a local JSON file. It reads only what you
ask for and requires no additional setup. **jq cannot fetch over HTTPS** — if the
descriptor is remote, download it first with `curl -O <URL>`, then point jq at the
local file.

### Identify candidate resources

```bash
# Count total number of resources
jq '.resources | length' "$PKG"

# List all resource names
jq -r '.resources[].name' "$PKG"

# List resource names and their file formats
jq -r '.resources[] | "\(.name)\t\(.format // "unknown")"' "$PKG"

# Find resources whose name contains a keyword
jq -r '.resources[] | select(.name | test("generation"; "i")) | .name' "$PKG"

# Find resources whose description contains a keyword
jq '.resources[] | select(.description | test("capacity factor"; "i")) | {name, description: .description[:300]}' "$PKG"
```

### Read resource and field descriptions

The spec is permissive — resources often carry extra non-spec fields beyond `name`,
`path`, `description`, and `schema`. Explore openly:

```bash
# Full description for one resource (includes processing notes, primary key, caveats)
jq -r '.resources[] | select(.name == "my_table") | .description' "$PKG"

# See all keys present on a resource (not just spec-defined ones)
jq '.resources[] | select(.name == "my_table") | keys' "$PKG"

# See all non-schema fields on a resource
jq '.resources[] | select(.name == "my_table") | del(.schema)' "$PKG"
```

Fields are also permissive — in addition to `name`, `description`, and `type`, a
field may carry extra metadata such as `unit`, `constraints`, `warning`, or
dataset-specific annotations. Always explore the full field object:

```bash
# Column names for a resource
jq -r '.resources[] | select(.name == "my_table") | .schema.fields[].name' "$PKG"

# All metadata for every field (not just name and description)
jq '.resources[] | select(.name == "my_table") | .schema.fields[]' "$PKG"

# Column names, descriptions, and units (unit may be absent on some fields)
jq '.resources[] | select(.name == "my_table") | .schema.fields[] | {name, description, unit}' "$PKG"

# Find fields that have a unit defined
jq '.resources[] | select(.name == "my_table") | .schema.fields[] | select(.unit != null) | {name, unit}' "$PKG"

# Find fields that carry a non-standard warning annotation
jq '.resources[] | select(.name == "my_table") | .schema.fields[] | select(.warning != null) | {name, warning}' "$PKG"

# See all keys used across all fields in a resource (reveals non-spec extensions)
jq '[.resources[] | select(.name == "my_table") | .schema.fields[] | keys[]] | unique' "$PKG"

# Find all resources that contain a specific column name
jq '.resources[] | {table: .name, fields: [.schema.fields[] | select(.name == "plant_id_eia")]} | select(.fields | length > 0)' "$PKG"
```

Package-level metadata follows the same pattern:

```bash
# See all top-level fields (excluding the potentially huge resources array)
jq 'del(.resources)' "$PKG"

# Or just the keys present at the top level
jq 'keys' "$PKG"
```
