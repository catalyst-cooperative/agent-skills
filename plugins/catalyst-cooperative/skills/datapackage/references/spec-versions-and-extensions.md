# Spec Versions and Extensions

## Use this when

- Telling whether a descriptor is Data Package v1 or v2, and which fields differ.
- Meeting a non-standard field, a resource with no `schema`, or a compressed resource.
- Validating a descriptor against the bundled JSON Schemas.

## Spec reference

The Frictionless Data Package v2.0 specification and its JSON Schema are at
<https://datapackage.org/>. The JSON Schema itself (useful for validation) is at:
<https://datapackage.org/profiles/2.0/datapackage.json>

The spec is intentionally permissive: it defines a set of standard fields but allows
implementors to add non-standard keys anywhere — at the package, resource, or field
level. When you encounter unrecognized keys (like `unit`, `warning`, `bytes`, `hash`,
or source-specific metadata), treat them as informative extensions, not errors.

**Non-tabular resources**: not all resources have a `schema`. A resource may describe
an opaque file (PDF, ZIP, CSV without column metadata) and omit `schema.fields`
entirely. When `schema` is absent, the resource is still valid — just treat it as a
file reference rather than a queryable table.

## Community patterns and recipes

The datapackage standard is permissive: publishers frequently add non-standard fields.
Two conventions are worth knowing immediately:

- **Custom fields** — non-standard keys added by publishers are common and valid.
    The `_` prefix convention marks system-generated or platform-specific keys (e.g.
    `_cache`, `_platformVersion`). Some publishers add custom keys without the prefix
    (e.g. a package-level unit registry, or per-resource provenance metadata). Treat
    unknown fields as informational metadata, not errors.
- **Compressed resources** — a resource with a `.gz` or `.zip` path may have an
    explicit `"compression": "gz"` field. The `bytes` and `hash` fields apply to the
    compressed file, not the uncompressed original.

For other patterns (catalogs, versioning, external foreign keys, translation support,
field relationships, etc.), fetch the relevant page on demand:

- v1 patterns: <https://specs.frictionlessdata.io/patterns/>
- v2 recipes: <https://datapackage.org/recipes/caching-of-resources/> (navigate via
    sidebar or next/previous links — no index page exists)

Both pages cover largely the same set of community conventions; consult whichever
matches the descriptor version you're working with.

## Schema reference and version detection

Two versions of the Frictionless Data Package standard are in common use. Identify the
version from the top-level descriptor before parsing:

| Field present | Version                          | Example value                                             |
| ------------- | -------------------------------- | --------------------------------------------------------- |
| `"$schema"`   | v2.0                             | `"https://datapackage.org/profiles/2.0/datapackage.json"` |
| `"profile"`   | v1.0                             | `"tabular-data-package"` or `"data-package"`              |
| neither       | ambiguous (treat as v1 baseline) | —                                                         |

Key differences between versions that affect parsing:

- **Contributors** — v1 has `"role": "author"` (singular string); v2 has
    `"roles": ["author"]` (array). Both may appear in the wild.
- **Name pattern** — v1 enforces strictly lowercase `[-a-z0-9._/]`; v2 is unrestricted.
- **`version` field** — present in v2, absent in v1.

Bundled schemas:

- [`assets/datapackage-v1.schema.json`](../assets/datapackage-v1.schema.json) — v1.0
    (JSON Schema draft-04). Used by FERC XBRL packages and many older datasets.
- [`assets/datapackage-v2.schema.json`](../assets/datapackage-v2.schema.json) — v2.0
    (JSON Schema draft-07). The current standard. Canonical version always at:
    <https://datapackage.org/profiles/2.0/datapackage.json>

Read the appropriate schema when you need to understand which fields are valid in a
descriptor or validate one programmatically.
