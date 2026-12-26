# Source Metadata

## Use this when

- The user asks about a specific source dataset (EIA-860, FERC Form 714, EPA CEMS, ...): its short code, title, license, DOI or docs link.
- Sweeping the descriptor's `sources` for whether PUDL covers a topic.
- Finding which source datasets sit behind a given table, for provenance or citation.
- Resolving a short code for a raw-archive S3 path (see [Raw input archives](./raw-input-archives.md)).

**Query the top-level `sources` array of the PUDL descriptor with jq.**

## Where this data lives

PUDL's `pudl_parquet_datapackage.json` descriptor carries a top-level `sources` array
listing every dataset PUDL ingests, each with source-level provenance, licensing, and a
docs link. Locate or fetch it the same way as any other PUDL metadata — see step 1 of
the workflow in `SKILL.md`, or run `python scripts/fetch_descriptor.py` for an offline
copy cached as `pudl_parquet_datapackage.json` in the descriptor cache directory. Querying this array
directly keeps this reference synced with PUDL's nightly build automatically, with no
separate file to keep up to date.

## The `sources` schema

`sources` itself is a standard Frictionless Data Package field — it also appears
per-resource (see [Resource-level sources](#resource-level-sources-joining-a-table-to-its-provenance) below).
The **rich schema PUDL populates it with** is the PUDL-specific part, layered on top of
the bare `name`/`title` the spec requires. Every record in the top-level array has:

| Field           | Meaning                                                                                                                    |
| --------------- | -------------------------------------------------------------------------------------------------------------------------- |
| `name`          | short code identifier (e.g. `eia860`) — the same short code used elsewhere in PUDL                                         |
| `title`         | human-readable full name of the source                                                                                     |
| `path`          | the source's homepage URL (not a data file)                                                                                |
| `description`   | one-sentence description of what the source contains                                                                       |
| `email`         | contact email for the source agency, if known                                                                              |
| `keywords`      | list of search terms associated with the source                                                                            |
| `concept_doi`   | Zenodo **concept DOI** for the raw input archive's lineage as a whole — see [Raw input archives](./raw-input-archives.md)  |
| `license_raw`   | the license the *original* agency published the data under                                                                 |
| `license_pudl`  | the license PUDL republishes the data under (almost always CC-BY-4.0)                                                      |
| `contributors`  | list of contributor/publisher records (usually just Catalyst Cooperative)                                                  |
| `doi`           | DOI for this dataset within PUDL's own citation record                                                                     |
| `documentation` | link to the source's PUDL docs page (`.html`); `null` if no docs page exists yet — **fetch the `.html.md` mirror instead** |

**Example record** (`eia860`, `keywords` truncated for brevity):

```json
{
  "name": "eia860",
  "title": "EIA Form 860 -- Annual Electric Generator Report",
  "path": "https://www.eia.gov/electricity/data/eia860",
  "email": "infoelectric@eia.gov",
  "description": "US Energy Information Administration (EIA) Form 860 data for electric power plants with 1 megawatt or greater combined nameplate capacity.",
  "keywords": ["eia860", "generators", "capacity", "fuel", "..."],
  "concept_doi": "https://doi.org/10.5281/zenodo.4127026",
  "license_raw": { "name": "other-pd", "title": "U.S. Government Works", "path": "..." },
  "license_pudl": { "name": "CC-BY-4.0", "title": "Creative Commons Attribution 4.0", "path": "..." },
  "contributors": [{ "name": "catalyst-cooperative", "title": "Catalyst Cooperative", "roles": ["publisher"] }],
  "doi": "https://doi.org/10.5281/zenodo.20380530",
  "documentation": "https://docs.catalyst.coop/pudl/en/nightly/data_sources/eia860.html"
}
```

Count the entries and list any without a `documentation` page with the jq recipes below rather than assuming a number.
The `pudl` entry refers to PUDL-derived data itself (entity resolution and other PUDL-authored tables), not an external source it ingests.
It is otherwise an ordinary, queryable entry.
The FERC EQR is not listed in the main descriptor's `sources`; its own descriptor (`ferceqr_datapackage.json`) carries it in `sources[0]`, including a `documentation` link.
That page lists the EQR data dictionary editions and filing requirements; see [FERC EQR: documentation and regulations](./ferc-eqr.md#eqr-documentation-and-regulations), which also covers the eCFR provisions.

The **`name`** field is the short code used in:

- Cached raw-archive paths: `s3://pudl.catalyst.coop/zenodo/<name>/<concrete-doi>/`
- Table name prefixes (second component): e.g. `out_eia923__generation`
- Raw per-form FERC directory names: e.g. `nightly/ferc1_xbrl/` (each such directory
    holds a `datapackage.json` plus one Parquet file per table — see
    [Raw FERC Parquet: per-form Parquet directories](./ferc-raw-parquet.md#raw-per-form-parquet-directories))

---

## jq examples

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)
PKG=$CACHE/pudl_parquet_datapackage.json

# Find a source by keyword in the title or keyword list
jq '[.sources[] | select(.title | test("balancing authority"; "i"))]' "$PKG"
jq '[.sources[] | select(.keywords[]? | test("emissions"; "i")) | {name, title}]' "$PKG"

# Get the short code for a specific source
jq '.sources[] | select(.title | test("CEMS"; "i")) | .name' "$PKG"

# Get the docs URL for a known short code
jq -r '.sources[] | select(.name == "ferc1") | .documentation' "$PKG"

# Count the sources
jq '.sources | length' "$PKG"

# List all sources with no docs page yet
jq '[.sources[] | select(.documentation == null) | .name]' "$PKG"

# List every source's short code and title
jq -r '.sources[] | "\(.name)\t\(.title)"' "$PKG"
```

## Resource-level `sources`: joining a table to its provenance

Each resource's `sources` array holds a short `name` (such as `eia860`) and a `title` for each source dataset it draws on.
The full provenance record lives once, in the package-level `sources` array, and is found by matching on `name`, the same field the package-level records use.
Descriptors published before the `name` field was added carry only the `title`, so the recipes below use `(.name // .title)` as the key and match it against either field of the package record.

Two practical notes when quoting a record:

- `license_raw` is the license the *original* agency published the data under, and `license_pudl` is the license PUDL republishes it under (almost always CC-BY-4.0).
    Cite `license_pudl` when telling a user how they may use PUDL's output, and mention `license_raw` only if they ask about the original terms.
    Each resource also has its own `licenses` array, and the package has one too.
- `documentation` is a direct link to the source's PUDL docs page.
    Prefer it over constructing a docs URL from the short code.
    Fetch its `.html.md` mirror yourself, and give the user the plain `.html` URL (see [Source documentation pages](./source-documentation.md)).

```bash
# Source keys behind one table (the name, or the title in older descriptors)
jq -r '.resources[] | select(.name == "out_eia923__generation") | .sources[] | .name // .title' "$PKG"

# Full provenance (name, documentation, license_pudl) for the sources behind one table
jq --arg t "out_eia923__generation" '
    . as $pkg
    | [.resources[] | select(.name == $t) | .sources[] | .name // .title] as $keys
    | [$pkg.sources[] | select(.name as $n | .title as $x | $keys | any(. == $n or . == $x))
       | {name, documentation, license_pudl: .license_pudl.name}]' "$PKG"
```
