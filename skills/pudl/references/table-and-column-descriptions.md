# Table and Column Descriptions

## Use this when

- Finding tables or columns by keyword in a PUDL descriptor, or reading a table's full description.
- Quoting a `description` field, which is RST-formatted with docstring-style sections.
- Deciding whether something in a descriptor is a PUDL extension or standard Frictionless structure.
- For generic descriptor mechanics (locating, validating, jq basics), use the `datapackage` skill as well.

The jq examples assume `PKG=$(python scripts/fetch_descriptor.py --print-dir)/pudl_parquet_datapackage.json`.

## Descriptions: RST, docstrings, and structured sections

**PUDL descriptions are ReStructuredText (RST), not plain text or Markdown.** When
reading `description` fields, apply these rules:

- Sphinx inline roles like `:py:class:`, `:py:func:`, `:py:attr:` — extract the name
    inside the backticks (e.g. `` :py:func:`pudl.helpers.fix_eia_na` `` → `fix_eia_na`).
- `` :ref:`label` `` cross-references do not resolve to accessible URLs; treat them as
    internal documentation pointers only — do not attempt to construct a URL.
- Underlined headers (e.g. `Usage Warnings` followed by a line of `^^^^^^^^^^^^^^`) mark
    RST sections within the description body. See
    [Usage Warnings](./usage-warnings.md) for what the `Usage Warnings`
    section means and how to surface it.

**Resource descriptions also follow a docstring convention**: every PUDL resource
description begins with a single-line summary, followed by a blank line, followed by a
longer body (identical to the Python docstring convention). The body is often a
structured RST field list (`Most-recent data:`, `Processing:`, `Source:`, `Primary key:`)
followed by RST sections such as `Usage Warnings` or `Additional Details`. Some
descriptions are hundreds of words long. **To decide whether a table is relevant without
loading the full description into context, read only the first line first** — if the
summary looks promising, then fetch the full description.

```bash
# List all resource names with just the first line of their description
jq -r '.resources[] | "\(.name): \(.description | split("\n")[0])"' "$PKG"

# Scan first-line summaries for a keyword (e.g. "generator")
jq -r '.resources[] | select(.description | split("\n")[0] | test("generator"; "i"))
     | "\(.name): \(.description | split("\n")[0])"' "$PKG"

# Once a table looks relevant, fetch the full description
jq -r '.resources[] | select(.name == "core_eia860__scd_generators") | .description' "$PKG"
```

## Other field-level extensions

Some schema fields carry a `geometry_format` key (e.g. on spatial/geometry columns) in
addition to the standard `name`/`type`/`description`/`constraints`/`unit`. Treat it, like
any other non-standard field, as informational metadata describing how to interpret the
column's values — not as an error or a sign of a malformed descriptor.
