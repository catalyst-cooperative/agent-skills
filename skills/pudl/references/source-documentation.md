# Source Documentation Pages

## Use this when

- Reading a source's PUDL documentation page for coverage, quality issues and how PUDL processes it.
- Pointing the user to public PUDL docs, the data dictionary or the data viewer.
- Not for: the blank forms and filer instructions, which are in [Blank forms and filer instructions](./blank-forms-and-instructions.md).

The jq examples assume `PKG=$(python scripts/fetch_descriptor.py --print-dir)/pudl_parquet_datapackage.json`.

## Reading per-source documentation

Each source with a `documentation` link has a page describing:

- What the form collects and who files it
- Years and frequency of coverage
- Known data quality issues and gaps
- How PUDL processes and integrates it

**Always fetch the `.html.md` mirror of the `documentation` URL yourself** (replace the trailing `.html` with `.html.md`).
PUDL publishes an LLM-optimized markdown mirror of every docs page, and only at the `.html.md` path (the `llms.txt` convention).
Agents don't discover it automatically unless told — the raw field always points at the `.html` page.
Each release's mirror index is at `/pudl/en/{nightly,stable,latest}/llms.txt`; it lists every page but is mostly API reference, so prefer the `documentation` field to find a source's page.
Two pages are very large (`data_dictionaries/pudl_db.html.md`, several MB, and `codes_and_labels`, ~160 KB): fetch them to a file and search them rather than reading them whole. This `.html.md` URL is for *your* reading only —
if you share the link with the user, give them the plain `.html` URL from the field.
See [Source Metadata](./source-metadata.md#resource-level-sources-joining-a-table-to-its-provenance) for how a table finds its source records.

```bash
# Fetch a source's docs page (markdown version)
curl -s "$(jq -r '.sources[] | select(.name == "eia923") | .documentation + ".md"' "$PKG")"
```

Or use the `WebFetch` tool if available in your environment.

## Public documentation links

Use these when you need to explain source data or point users to authoritative
methodology docs. **Do not reference internal `docs/` or `src/` paths** — they are
only available to people with the source repository.

| Resource                           | URL                                                                                |
| ---------------------------------- | ---------------------------------------------------------------------------------- |
| PUDL documentation home            | <https://docs.catalyst.coop/pudl/>                                                 |
| Data access guide                  | <https://docs.catalyst.coop/pudl/en/nightly/data_access.html>                      |
| Data dictionary (tables + columns) | <https://docs.catalyst.coop/pudl/en/nightly/data_dictionaries/pudl_db.html>        |
| Usage warnings reference           | <https://docs.catalyst.coop/pudl/en/nightly/data_dictionaries/usage_warnings.html> |
| Methodology docs                   | <https://docs.catalyst.coop/pudl/en/nightly/methodology/index.html>                |
| **Data sources index**             | <https://docs.catalyst.coop/pudl/en/nightly/data_sources/index.html>               |
| Web data viewer (preview tables)   | <https://data.catalyst.coop>                                                       |
| GitHub issues / discussions        | <https://github.com/catalyst-cooperative/pudl>                                     |

## Useful links

- Data catalog / table browser: <https://data.catalyst.coop>
- PUDL data access documentation: <https://docs.catalyst.coop/pudl/en/nightly/data_access.html>
- PUDL Data Release Concept DOI (Zenodo): <https://doi.org/10.5281/zenodo.3653158>
- PUDL Software Concept DOI (Zenodo): <https://doi.org/10.5281/zenodo.3404014>
- AWS Open Data Registry: <https://registry.opendata.aws/catalyst-cooperative-pudl/>
