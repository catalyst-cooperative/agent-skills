# Raw FERC Form Parquet Data

## Use this when

- The user needs the minimally processed FERC Forms 1, 2, 6, 60 or 714 data rather than the integrated `out_ferc1_*` tables.
- Finding the Parquet directory and `datapackage.json` for a FERC form and filing era (DBF or XBRL).
- Checking which years each era covers, and which forms have PUDL-integrated tables.

FERC Forms 1, 2, 6, 60, and 714 span two distinct filing eras with different source
formats. PUDL converts each form/era combination into a set of raw Parquet files
published alongside the core PUDL outputs at the same S3 base path — one Parquet file
per table, plus a `datapackage.json` descriptor, inside a per-form/era directory.

### Reporting epochs

| Form                                                            | Legacy format    | Legacy years | XBRL years   |
| --------------------------------------------------------------- | ---------------- | ------------ | ------------ |
| Form 1 (Electric Utilities)                                     | DBF              | 1994–2020    | 2021–present |
| Form 2 (Interstate Gas Transmission Companies)                  | DBF              | 1996–2020    | 2021–present |
| Form 6 (Oil Pipeline Companies)                                 | DBF              | 2000–2020    | 2021–present |
| Form 60 (Centralized Service Companies)                         | DBF              | 2006–2020    | 2021–present |
| Form 714 (Electricity Balancing Authorities and Planning Areas) | CSV (DBF export) | 2006-2020    | 2021–present |

**Form 714 has no DBF-derived Parquet data.** The legacy CSV export was never
converted; only the XBRL-derived raw data (2021–present) and the integrated PUDL
tables (2006–present) are available for Form 714.

### PUDL integration status

Always give the user the most integrated version of a data product that answers their
question. Integrated tables are cleaned, entity-resolved, subject to more quality
controls, and span all years with a uniform schema, so check whether one exists before
falling back to raw per-form data. If nothing integrated covers the question, use the
raw data rather than stopping, and say that you did, so the user knows it is less
processed.

- **FERC Form 1**: Only some schedules have been integrated. See
    [FERC Schedules and Their Tables](./ferc-schedules.md) for the per-schedule breakdown.
    For unintegrated Form 1 schedules that are responsive to the question, use the raw
    DBF- or XBRL-derived Parquet files below.
- **FERC Forms 2, 6, and 60**: None of this data has been integrated into PUDL.
    It is only available through the raw per-form Parquet files.
- **FERC Form 714**: Only the integrated PUDL tables span pre-2021 years.
    The legacy CSV files were not structured for general machine-readable extraction.
    Integrated Form 714 tables cover all electronic reporting years (2006–present).

### Raw per-form Parquet directories

```text
s3://pudl.catalyst.coop/nightly/<form>_<era>/datapackage.json
s3://pudl.catalyst.coop/nightly/<form>_<era>/<table_name>.parquet
```

| Form     | DBF-derived (legacy)                          | XBRL-derived (2021–present)                     |
| -------- | --------------------------------------------- | ----------------------------------------------- |
| Form 1   | `s3://pudl.catalyst.coop/nightly/ferc1_dbf/`  | `s3://pudl.catalyst.coop/nightly/ferc1_xbrl/`   |
| Form 2   | `s3://pudl.catalyst.coop/nightly/ferc2_dbf/`  | `s3://pudl.catalyst.coop/nightly/ferc2_xbrl/`   |
| Form 6   | `s3://pudl.catalyst.coop/nightly/ferc6_dbf/`  | `s3://pudl.catalyst.coop/nightly/ferc6_xbrl/`   |
| Form 60  | `s3://pudl.catalyst.coop/nightly/ferc60_dbf/` | `s3://pudl.catalyst.coop/nightly/ferc60_xbrl/`  |
| Form 714 | *(none — see above)*                          | `s3://pudl.catalyst.coop/nightly/ferc714_xbrl/` |

For example, the Form 1 XBRL table `identification_001_duration` lives at
`s3://pudl.catalyst.coop/nightly/ferc1_xbrl/identification_001_duration.parquet`, and
its descriptor is at `s3://pudl.catalyst.coop/nightly/ferc1_xbrl/datapackage.json`.

These are read the same way as any other PUDL Parquet table — see
[Loading PUDL Parquet Tables](./loading-parquet.md), substituting the
form/era directory for `nightly/`. Use the `datapackage` skill against each
directory's `datapackage.json` to discover table and column names before querying.

DBF-derived table names are the original (often cryptic) FERC identifiers, e.g.
`f1_adit_amrt_prop`. PUDL publishes a schedule-to-table index for every form it
carries raw data for (Forms 1, 2, 6, 60 and 714); see
[FERC Schedules and Their Tables](./ferc-schedules.md).

### Listing tables in a raw per-form directory

Using DuckDB:

```sql
CREATE OR REPLACE SECRET pudl_public (
    TYPE s3, PROVIDER config, KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path'
);

SELECT file
FROM glob('s3://pudl.catalyst.coop/nightly/ferc1_xbrl/*.parquet');
```

Or query the descriptor with jq (see the `datapackage` skill for full querying patterns).
The remote filename inside every form/era directory is always `datapackage.json` — download
it and give the local copy a disambiguated name so you can tell descriptors apart once
you've fetched more than one:

```bash
curl -o ferc1_xbrl_datapackage.json \
    https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly/ferc1_xbrl/datapackage.json
jq -r '.resources[].name' ferc1_xbrl_datapackage.json
```

Notes on raw per-form directories and descriptors:

- The same `<form>_<era>/` directories exist under `stable/` and each versioned release from `v2026.5.0` on (e.g. `s3://pudl.catalyst.coop/v2026.12.0/ferc1_xbrl/`), not only `nightly/`.
- A flat `nightly/<form>_<era>_datapackage.json` file (note: no directory) describes the SQLite database, not the Parquet files.
    Use the `<form>_<era>/datapackage.json` inside the directory for Parquet.
- These descriptors follow Data Package v1 conventions and are less complete than the main PUDL descriptor: XBRL ones use `primary_key` rather than `primaryKey`, DBF ones declare no keys, some titles are placeholders, and there is no `provenance_metadata`.
    Do not assume the PUDL descriptor's richer structure here.

#### Revised filings in raw XBRL tables

A raw XBRL table holds every filing, so an entity that revised its report, or re-reported a prior year as a comparison in a later report, appears more than once for the same period, with the same values or different ones.
Summing or counting such a table without deduplicating double-counts.
Every raw XBRL table has `entity_id`, `filing_name`, and `publication_time` (an ISO-formatted timestamp that sorts as text), plus either `start_date` and `end_date` (duration tables, names ending `_duration`) or `date` (instant tables, names ending `_instant`).

**Do not keep just the newest filing's rows.**
A later filing often repeats a prior period with some facts left empty, so the newest row for a period can be null where an older one has the value.
Keeping whole newest rows can silently drop most of a column's values.
Instead take, for each column, the most recent *non-null* value within each context, which is also what PUDL does when it builds its integrated tables.
The context is the table's `primary_key` in its descriptor, minus `filing_name` and `publication_time`.
DuckDB's `arg_max(value, order_by)` ignores rows where `value` is NULL, and `COLUMNS(* EXCLUDE (...))` applies it to every other column:

```sql
-- Context columns here: the table's primary_key without filing_name and publication_time.
-- (An instant table has `date` instead of `start_date, end_date`.)
SELECT entity_id, start_date, end_date, miscellaneous_general_expenses_axis,
    arg_max(COLUMNS(* EXCLUDE (entity_id, start_date, end_date, miscellaneous_general_expenses_axis, publication_time)), publication_time)
FROM read_parquet('s3://pudl.catalyst.coop/nightly/ferc1_xbrl/miscellaneous_general_expenses_335_duration.parquet')
GROUP BY entity_id, start_date, end_date, miscellaneous_general_expenses_axis;
```

In the result, `filing_name` is the latest filing that reported a non-null `filing_name`, not a statement that every value came from that filing.
Prefer the integrated `core_ferc1__*` and `out_ferc1__*` tables when one answers the question, because they are already deduplicated; apply this recipe when you must use a raw XBRL table.
This keeps a value that a later filing omitted or blanked out, which PUDL accepts because it is rare.
Raw DBF tables hold one filing per respondent and year and need no such step.

#### Finding out what raw columns and rows mean

The raw descriptors carry little human-readable documentation, and what exists differs by era:

- **DBF descriptors**: table descriptions repeat the table name (`f1_xmssn_adds`) and no field has a description.
    Column names are the original FoxPro abbreviations.
    A column named `<name>_f` is a footnote flag for `<name>`.
- **XBRL descriptors**: field descriptions are taken from the FERC XBRL taxonomy and are usually informative (definitions, units, allowed values).
    Table descriptions are taxonomy element names (e.g. `ferc:ScheduleTransmissionLinesAddedAbstract`), not prose.
- **Literal tables inside the DBF Parquet directories** hold the row and column labels FERC printed on the original forms, one set per report year, so labels can change from year to year:
    - Form 1: `f1_row_lit_tbl` (row labels per table and year), `f1_sched_lit_tbl` (schedule titles with their schedule numbers; 1994–2001 only), and `f1_col_lit_tbl` (empty).
    - Forms 2, 6, and 60: `f<N>_s0_row_literals` and `f<N>_s0_col_literals` (the column-literal tables have content for some years).
    - Many rows are labelled only "Line N", so the label alone often doesn't say what a row is.
- When the descriptor and literal tables don't answer a question, use the form's blank forms and filer instructions (see [Blank forms and filer instructions](./blank-forms-and-instructions.md)), and the XBRL field descriptions for the same schedule in later years.

State this limitation to the user when you rely on raw tables: column meanings may be inferred, not documented.
