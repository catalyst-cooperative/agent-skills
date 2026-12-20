# FERC EQR Access

## Use this when

- The user asks about FERC EQR (Electric Quarterly Reports, Form 920) data, contracts or transactions.
- Reading EQR Parquet from S3 by quarter, or estimating how much of the EQR to load.

The FERC EQR dataset (also known as **FERC Form 920**) is distributed separately at
`s3://pudl.catalyst.coop/ferceqr/` due to its size. **Only one version is publicly
available at a time** — there is no versioned path.

EQR data is released **quarterly**.

EQR tables are **partitioned into quarterly Parquet files** inside a per-table directory:

```text
s3://pudl.catalyst.coop/ferceqr/<table_name>/<year>q<quarter>.parquet
```

Examples:

- `s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2024q1.parquet`
- `s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2013q3.parquet`

The EQR publishes four tables: `core_ferceqr__transactions`, `core_ferceqr__contracts`,
`core_ferceqr__quarterly_identity`, and `core_ferceqr__quarterly_index_pub`.
Every table has a `year_quarter` column (formatted like `2023q1`) matching its file names.

> **Size warning**: `core_ferceqr__transactions` is ~114 GB total; recent quarterly
> files are ~3.5 GB each as compressed Parquet. **Never load the full table into
> memory.** Load only the quarters you need, and push down column/row filters.
> The other EQR tables are much smaller: `core_ferceqr__contracts` is ~140 MB,
> `core_ferceqr__quarterly_identity` ~9 MB, and `core_ferceqr__quarterly_index_pub` under 1 MB.

**With DuckDB (pure SQL — no Python required):**

```sql
CREATE OR REPLACE SECRET pudl_public (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);

-- Query specific quarters directly; use the glob to select a year
SELECT * FROM read_parquet(
    's3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2023q*.parquet'
)
WHERE year_quarter = '2023q1'
LIMIT 1000;
```

Use the `/query` skill to run queries against EQR data — DuckDB can scan
Parquet files from S3 without downloading them.

**With polars (memory-efficient Python):**

```python
import polars as pl

storage_options = {"aws_skip_signature": "true", "aws_region": "us-west-2"}

# Load a single quarter
df = (
    pl.scan_parquet(
        "s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2023q1.parquet",
        storage_options=storage_options,
    )
    .select(["seller_company_name", "customer_company_name", "transaction_quantity"])
    .collect()
)

# Load all quarters for a year using a glob
df = pl.scan_parquet(
    "s3://pudl.catalyst.coop/ferceqr/core_ferceqr__transactions/2023q*.parquet",
    storage_options=storage_options,
).collect()
```

Descriptor:

- S3: `s3://pudl.catalyst.coop/ferceqr/datapackage.json`
- HTTPS: `https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/ferceqr/datapackage.json`

The descriptor is a full Frictionless Data Package with the same PUDL extensions as the
main descriptor (see [Table and Column Descriptions](./table-and-column-descriptions.md)).
Each table's description carries the most recent quarter available (`Most-recent data:`),
primary key notes, and usage warnings — read them before querying, since
`core_ferceqr__transactions` and the other tables are flagged as experimental and
currently have no enforced primary key.

Each resource uses `"scheme": "multipart"`: `path` is the first quarterly file, `extrapaths`
lists the rest, and `parts` gives the `bytes` and sha256 `hash` of every quarterly file.
All paths are relative to the descriptor's own directory. Use `parts` to list the available
quarters and estimate how much data a query will read:

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)
PKG=$CACHE/ferceqr_datapackage.json

# Most recent quarter and total size for each table
jq -r '.resources[] | [.name, .parts[-1].path, .bytes] | @tsv' "$PKG"

# Size of each 2024 quarter of the transactions table
jq -r '.resources[] | select(.name == "core_ferceqr__transactions")
    | .parts[] | select(.path | test("/2024q")) | [.path, .bytes] | @tsv' "$PKG"
```

## EQR documentation and regulations

Three kinds of documentation explain what the EQR tables contain and who files them:

- **Data dictionaries and filing requirements** — several editions of FERC's EQR data dictionary (the `Ferceqr Data Dictionary Vnn <date>` PDFs) and the EQR filing requirements are attached to the PUDL EQR source page.
    The page address is `sources[0].documentation` in the EQR descriptor, and the files are listed under its "Download additional documentation" section; the steps to list, download, and convert them are in [Data Sources: Blank forms and filer instructions](./blank-forms-and-instructions.md):

    ```bash
    PAGE="$(jq -r '.sources[0].documentation + ".md"' "$PKG")"
    curl -s "$PAGE" | grep -n '_downloads/'
    ```

    The data dictionary editions are dated, and the format changes between them, so choose the edition in effect for the quarters you are reading (the latest one dated on or before the filing period).
    The exception is the newest edition, v40 (2026-03-19): it describes the format that follows FERC Order 917, when EQR filing migrates to XBRL plus CSV, and it does not describe the data in PUDL until filings in that format are published.
    Until then use v35 for current data, and consider v40 only if the data you are reading includes quarters filed under the new process.
    Read the converted text selectively: search it for the field or term you need.

- **The regulation** — the EQR filing requirement is in 18 CFR [§ 35.10b, Electric Quarterly Reports](https://www.ecfr.gov/current/title-18/section-35.10b), which says who must file (public utilities, and non-public utilities with more than a de minimis market presence), the quarterly deadlines, the exclusions (for example ERCOT, Alaska, Hawaii, and sales to members), and the RTO/ISO duty to supply transaction data reports.
    [§ 35.41, Market behavior rules](https://www.ecfr.gov/current/title-18/section-35.41) also references the reports.
    The regulation points to FERC's website guidance for the report format and defines no fields, so it cannot replace the data dictionary.
    The eCFR never uses the name "Form 920" for the EQR.
    Print one section with the API recipe in [Reading the eCFR](./ferc-ecfr.md#the-ecfr-versioner-api), using `part=35&section=35.10b`.

- **FERC's own EQR page** — the descriptor's `sources[0].path` links to it, for the current filing guidance and software.
