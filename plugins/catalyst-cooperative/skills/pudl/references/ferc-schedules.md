<!-- markdownlint-disable MD013 -->

# FERC Schedules and Their Tables

Each FERC form is divided into numbered schedules, and the CFR defines the schedule numbers.
The blank form's page numbers are the schedule numbers: each page is labeled with the schedule whose contents it holds, rather than counting pages from the start of the form.
Users refer to schedules either way ("Schedule 301", "Page 400a").
`fercN_schedules.json` maps every schedule of a form to the PUDL, XBRL and DBF tables that hold its data and to the accounts it cites.

**Do not read the JSON whole.**
Query it with jq, as below, so that only the matching schedules enter context.
`python scripts/fetch_descriptor.py` caches the files, and the queries read them from `$CACHE`, the directory that `python scripts/fetch_descriptor.py --print-dir` prints.

| Form | Filers                        | Schedules | Schedule index           | PUDL tables  | Raw Parquet directories                       |
| ---- | ----------------------------- | --------- | ------------------------ | ------------ | --------------------------------------------- |
| 1    | Electric utilities            | 76        | `ferc1_schedules.json`   | 20 schedules | `nightly/ferc1_xbrl/`, `nightly/ferc1_dbf/`   |
| 2    | Natural gas companies         | 84        | `ferc2_schedules.json`   | none         | `nightly/ferc2_xbrl/`, `nightly/ferc2_dbf/`   |
| 6    | Oil pipelines                 | 42        | `ferc6_schedules.json`   | none         | `nightly/ferc6_xbrl/`, `nightly/ferc6_dbf/`   |
| 60   | Centralized service companies | 23        | `ferc60_schedules.json`  | none         | `nightly/ferc60_xbrl/`, `nightly/ferc60_dbf/` |
| 714  | Balancing authorities         | 10        | `ferc714_schedules.json` | 2 schedules  | `nightly/ferc714_xbrl/` (no DBF)              |

See [Raw per-form Parquet directories](./data-access.md#raw-per-form-parquet-directories) for how to load the raw tables.

## Querying the schedule index

Every file is a flat array of records with the same fields.
`schedule` is the schedule number as printed on the form, and the table and account fields are typed arrays.
Form 714 schedules are keyed `<part>_<schedule>` (for example `03_2`) to match its XBRL table names, and have no DBF tables.

```json
{
  "schedule": "204",
  "title": "Electric Plant in Service",
  "description": "Original cost of electric plant in service (Accounts 101-106) with beginning-of-year balances, additions, retirements, and end-of-year balances by prescribed account.",
  "pudl_tables": ["out_ferc1__yearly_plant_in_service_sched204"],
  "xbrl_tables": ["electric_plant_in_service_204_duration", "electric_plant_in_service_204_instant"],
  "dbf_tables": ["f1_plant", "f1_plant_in_srvce"],
  "ferc_accounts": ["101", "102", "103", "104", "105", "106"],
  "other_form_accounts": {}
}
```

- `pudl_tables`: integrated PUDL tables for the schedule.
    An empty array means the schedule is not integrated into PUDL; fall back to the raw tables.
- `ferc_accounts`: accounts the schedule cites that resolve in the form's own chart of accounts.
- `other_form_accounts`: an object keyed by form number, for accounts the schedule cites from another form's chart.
    Form 1 cites Form 2 gas accounts on schedules 110 and 114.
    Form 2 cites Form 1 electric accounts on schedules 110, 112, 114 and 118.
    Form 60 cites Forms 1 and 2 on schedules 101 and 303.
    Forms 6 and 714 never do.
    Resolve each reference against the chart named by its key; see [FERC Charts of Accounts](./ferc-accounts-general.md).

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# Find schedules whose description mentions a topic
jq '[.[] | select(.description | test("storage"; "i"))] | .[] | {schedule, title}' \
    $CACHE/ferc2_schedules.json

# Find schedules linked to a specific FERC account number
jq '[.[] | select(.ferc_accounts[] == "182.3")] | .[] | {schedule, title}' \
    $CACHE/ferc1_schedules.json

# Get the PUDL tables for a specific schedule
jq '.[] | select(.schedule == "204") | .pudl_tables[]' $CACHE/ferc1_schedules.json

# Get the XBRL and DBF tables for a specific schedule
jq '.[] | select(.schedule == "300") | {xbrl_tables, dbf_tables}' $CACHE/ferc2_schedules.json

# List the schedules that have integrated PUDL tables
jq '[.[] | select(.pudl_tables | length > 0)] | .[] | {schedule, title, pudl_tables}' \
    $CACHE/ferc1_schedules.json
```

Joining a schedule to the definitions of its accounts takes two files; see [Cross-referencing FERC schedules and accounts](./ferc-cross-referencing.md).

## Choosing which tables to use

Use the integrated `out_ferc1__*` PUDL tables first.
They combine DBF and XBRL data, apply entity resolution, and are the most analysis-ready.
Fall back to the raw tables only when the schedule's `pudl_tables` is empty, or when the user asks for the raw data.
Forms 2, 6 and 60 have no integrated tables, so their schedules always use the raw tables.

Raw tables come in two formats, by filing year:

- **XBRL** (2021 onward): Parquet tables in `nightly/<form>_xbrl/`.
    The schedule number is embedded in the name just before the `_duration` or `_instant` suffix.
    Duration tables record values over a period (income, expenses, changes in a plant balance).
    Instant tables record point-in-time balances (the balance sheet, end-of-year plant totals).
    Many schedules are split across several sub-tables, one per section, account type or monthly period.
- **DBF** (earlier years): Parquet tables in `nightly/<form>_dbf/`.
    Table names are the original FERC identifiers, prefixed `f1_`, `f2_`, `f6_` or `f60_`.

## Form 1 composite tables

These `out_ferc1__*` tables combine several schedules and are often more useful than a per-schedule table for broad financial or plant-level analysis.

| PUDL Table                                             | Schedules Combined | Description                                                                          |
| ------------------------------------------------------ | ------------------ | ------------------------------------------------------------------------------------ |
| `out_ferc1__yearly_all_plants`                         | 402, 406, 408, 410 | All generating plant types (steam, hydro, pumped storage, small plants) in one table |
| `out_ferc1__yearly_detailed_income_statements`         | 114, 336, 320, 300 | Income statement line items with account labels and hierarchy                        |
| `out_ferc1__yearly_detailed_balance_sheet_assets`      | 110, 200, 204, 219 | Balance sheet asset line items with account labels and hierarchy                     |
| `out_ferc1__yearly_detailed_balance_sheet_liabilities` | 110, 118           | Balance sheet liability line items with account labels and hierarchy                 |
| `out_ferc1__yearly_rate_base`                          | multiple           | Rate base calculation inputs drawn from several schedules                            |

## Where the schedule text comes from

Titles and descriptions are compiled from each form's blank form (the XBRL list of schedules for Form 714).
The blank form and filer instructions are also the best source for what a schedule or line item asks respondents to report.
See [Blank forms and filer instructions](./data-sources.md#blank-forms-and-filer-instructions) for how to find the current and historical editions.
When a form's `sources` record has no `documentation` page, use the source agency's own page from its `path` field.
The DBF table names for Form 1 are documented in the [FERC Form 1 DBF data dictionary](https://docs.catalyst.coop/pudl/en/nightly/data_dictionaries/ferc1_db.html).
