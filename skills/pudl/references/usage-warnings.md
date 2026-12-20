# Usage Warnings

## Use this when

- Surfacing the usage warnings on a table before providing loading code or analysis.
- Explaining what a warning means for the user's analysis.
- A value looks suspicious and the user needs a sequence of checks.

## Usage warnings — what they mean and why they matter

Many tables carry explicit usage warnings in their metadata descriptions. These are not
generic disclaimers — they document **known, specific limitations** that affect
real analyses. The warning section of a resource description starts with the header
"Usage Warnings".

### Common warning types

#### Unstable IDs

> "WARNING: This ID is not guaranteed to be static long term as the input data and
> algorithm may evolve over time."

Applies to `unit_id_pudl` and other algorithmically assigned identifiers. Don't use
these as durable foreign keys across PUDL versions.

#### Temporary tables

> "Published only temporarily and may be removed without notice."

Applies to all `_core_*` tables. These are intermediate products that haven't been
harvested into the main normalized tables yet.

#### Not yet harvested / duplicate data

> "This table has not been harvested with other EIA 923 or 860 data. The same variables
> present in this table may show up in other `_core_*` tables in other years."

Means the same phenomenon is recorded in multiple tables — joining them naively would
double-count.

#### Methodology caveats

Some `out_*` tables contain derived or imputed values. The description will say
"derived from" or reference a methodology doc. Point users to
<https://docs.catalyst.coop/pudl/en/nightly/methodology/index.html> for details.

#### FERC Form 1 `utility_type`: `total` rows duplicate the per-service rows

Many FERC Form 1 tables, in both the `core_ferc1__*` and `out_ferc1__*` layers, carry a `utility_type` column (the service the row describes: `electric`, `gas`, `other`, `common`, and similar).
Whether a table also contains `total` rows differs by table, and the descriptor does not say which, so look at the values before aggregating:

```sql
SELECT utility_type, count(*) AS n FROM '<table>.parquet' GROUP BY ALL ORDER BY n DESC;
```

- **Only `total`**: the schedule reports one combined figure per utility (for example the sched110 balance sheets, sched118 retained earnings, and the detailed balance sheet liabilities).
- **Only `electric`**: the schedule is electric-only (for example sched204 plant in service, sched300 revenues, sched320 operating expenses).
- **`total` alongside the per-service types**: every figure appears twice, once as the combined `total` row and once split by service (for example sched114 income statements, sched200 utility plant summary, and the sched219 depreciation changes).
    Summing across `utility_type` double-counts.
    Filter to `utility_type = 'total'` for a whole-utility figure, or to one service type for that service, and never sum both.
- **Per-service types with no `total`, and some NULLs** (for example the detailed income statements, detailed balance sheet assets, and the rate base tables): a whole-utility figure is the sum over the service types, and NULL rows need a look before you drop them.

A `total` row for a utility that reports only electric service equals its `electric` row.
Separately, many of these tables mix line items with subtotal rows (the usage warning "Some columns contain subtotals" refers to this), so also check the table's row-type or account columns before summing a column.

### How to surface warnings to users

Always quote the relevant warning text verbatim — don't paraphrase it. Explain the
practical implication in plain language. For example:

> The metadata for `out_eia923__generation` notes that `unit_id_pudl` is not stable
> across PUDL versions. This means if you're joining data across different PUDL
> releases — or building a pipeline that updates over time — you shouldn't use this
> column as a join key without checking whether it changed.

## When data seems wrong

If a value looks suspicious, guide the user through this sequence:

1. Check the column description in the metadata for any caveats about the value.
1. Check the table description for usage warnings.
1. Check whether the table is `_core_*` (preliminary, may have known issues).
1. Look up the source form at the agency's website to compare raw values.
1. Search open PUDL GitHub issues for the symptom.
1. For methodology questions (imputation, entity resolution), see <https://docs.catalyst.coop/pudl/en/nightly/methodology/index.html>
1. If you think you've found a data bug, report it at <https://github.com/catalyst-cooperative/pudl/issues/new?template=data_bug_report.yml>
