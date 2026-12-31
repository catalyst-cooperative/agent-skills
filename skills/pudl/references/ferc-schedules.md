<!-- markdownlint-disable MD013 -->

# FERC Schedules and Their Tables

Each FERC form is divided into schedules, and the blank form is the authority on what each one is called; FERC's regulations prescribe the forms but do not define their schedules.
Every schedule has a name and the page number it starts on, and users refer to either ("Schedule 301", "Page 400a", "Schedule II"):

- **Forms 1, 2 and 6** identify schedules only by page number, so the two are the same (`204`).
- **Form 60** uses roman numerals: Schedule `II` starts on page `103`.
- **Form 714** uses parts: `Part II - Schedule 1` starts on page `2`.

`fercN_schedules.json` maps every schedule of a form to the PUDL, XBRL and DBF tables that hold its data and to the accounts it cites.

**Do not read the JSON whole.**
Query it with jq, as below, so that only the matching schedules enter context.
`python scripts/fetch_descriptor.py` caches the files, and the queries read them from `$CACHE`, the directory that `python scripts/fetch_descriptor.py --print-dir` prints.

| Form | Filers                        | Schedules       | Schedule index           | PUDL tables  | Raw Parquet directories                       |
| ---- | ----------------------------- | --------------- | ------------------------ | ------------ | --------------------------------------------- |
| 1    | Electric utilities            | 81 + 11 dropped | `ferc1_schedules.json`   | 21 schedules | `nightly/ferc1_xbrl/`, `nightly/ferc1_dbf/`   |
| 2    | Natural gas companies         | 84              | `ferc2_schedules.json`   | none         | `nightly/ferc2_xbrl/`, `nightly/ferc2_dbf/`   |
| 6    | Oil pipelines                 | 42              | `ferc6_schedules.json`   | none         | `nightly/ferc6_xbrl/`, `nightly/ferc6_dbf/`   |
| 60   | Centralized service companies | 23 + 4 dropped  | `ferc60_schedules.json`  | none         | `nightly/ferc60_xbrl/`, `nightly/ferc60_dbf/` |
| 714  | Balancing authorities         | 10              | `ferc714_schedules.json` | 2 schedules  | `nightly/ferc714_xbrl/` (no DBF)              |

See [Raw per-form Parquet directories](./data-access.md#raw-per-form-parquet-directories) for how to load the raw tables.

## Querying the schedule index

`ferc_schedules.schema.json` is the JSON Schema for every form's file, and the reference for what each field means and its type.
`scripts/fetch_descriptor.py` caches it with the indexes.
It is small enough to read whole, or query it for the fields you need:

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# List every field of a schedule record with its meaning
jq '."$defs".Schedule.properties | map_values(.description)' $CACHE/ferc_schedules.schema.json

# Show the full definition of one field
jq '."$defs".Schedule.properties.other_form_accounts' $CACHE/ferc_schedules.schema.json
```

The records are in `schedules`; `metadata` names the blank forms and the raw data (Zenodo DOIs) they were compiled from.
A record looks like this (illustrative only; query the JSON for the current listing):

```json
{
  "schedule": "204",
  "page": "204",
  "title": "Electric Plant in Service",
  "description": "Original cost of electric plant in service by prescribed plant account, covering Account 101 (Electric Plant in Service, classified), ...",
  "final_report_year": null,
  "pudl_tables": ["core_ferc1__yearly_plant_in_service_sched204", "out_ferc1__yearly_plant_in_service_sched204"],
  "derived_pudl_tables": ["out_ferc1__yearly_detailed_balance_sheet_assets", "out_ferc1__yearly_rate_base"],
  "xbrl_tables": ["electric_plant_in_service_204_duration", "electric_plant_in_service_204_instant"],
  "dbf_tables": ["f1_plant_in_srvce"],
  "ferc_accounts": ["101", "102", "103", "..."],
  "other_form_accounts": {}
}
```

When using the records:

- `page` is a string, because some page numbers have a letter (`400a`).
- Prefer the `out_` tables in `pudl_tables`, which add names and IDs, over the `core_` tables they are built from.
    When the array is empty, fall back to the raw tables; see [Choosing which tables to use](#choosing-which-tables-to-use).
- A schedule with a `final_report_year` is no longer on the form; see [Dropped schedules](#dropped-schedules).
- `ferc_accounts` and `other_form_accounts` include accounts that only older editions of the form cite, so an account listed there may not be on the current form.
- Resolve each reference in `other_form_accounts` against the chart named by its key; see [FERC Charts of Accounts](./ferc-accounts-general.md).
    Form 1 cites Form 2 gas accounts on schedules 110 and 114.
    Form 2 cites Form 1 electric accounts on schedules 110, 112, 114 and 118.
    Form 60 cites Forms 1 and 2 on Schedules I and XVI (pages 101 and 303).
    Forms 6 and 714 never do.

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# Find schedules whose description mentions a topic
jq '[.schedules[] | select(.description | test("storage"; "i"))] | .[] | {schedule, title}' \
    $CACHE/ferc2_schedules.json

# Find schedules linked to a specific FERC account number
jq '[.schedules[] | select(.ferc_accounts[] == "182.3")] | .[] | {schedule, title}' \
    $CACHE/ferc1_schedules.json

# Look up a schedule by its page number, on the current form
jq '.schedules[] | select(.page == "103" and .final_report_year == null) | {schedule, page, title}' \
    $CACHE/ferc60_schedules.json

# Get the PUDL tables for a specific schedule
jq '.schedules[] | select(.schedule == "204") | .pudl_tables[]' $CACHE/ferc1_schedules.json

# Get the XBRL and DBF tables for a specific schedule
jq '.schedules[] | select(.schedule == "300") | {xbrl_tables, dbf_tables}' $CACHE/ferc2_schedules.json

# List the schedules that have integrated PUDL tables
jq '[.schedules[] | select(.pudl_tables | length > 0)] | .[] | {schedule, title, pudl_tables}' \
    $CACHE/ferc1_schedules.json
```

Joining a schedule to the definitions of its accounts takes two files; see [Cross-referencing FERC schedules and accounts](./ferc-cross-referencing.md).

## Dropped schedules

The indexes keep the schedules FERC has dropped, because the DBF data still has them: eleven on Form 1, last required for 2001, and four on Form 60, last required for 2007.
A few Form 1 respondents filed them for 2002 too.
FERC reuses numbers, so the same one can mean two things depending on the year:

| Form | Number                   | Dropped schedule                                   | Current schedule                                    |
| ---- | ------------------------ | -------------------------------------------------- | --------------------------------------------------- |
| 1    | page 106                 | Security Holders and Voting Powers                 | Information on Formula Rates                        |
| 1    | page 429                 | Electric Distribution Meters and Line Transformers | Transactions with Associated (Affiliated) Companies |
| 60   | Schedule XVII            | Expense Distribution by Department (page 305)      | Analysis of Billing, Associate Companies (page 307) |
| 60   | Schedule XVIII, page 308 | Notes to Statement of Income                       | Analysis of Billing, Non-Associate Companies        |

Add `select(.final_report_year == null)` for the current form only, and ask which years the user means when a number has both.

```bash
# List the schedules FERC has dropped from Form 1
jq '.schedules[] | select(.final_report_year) | {page, title, final_report_year, dbf_tables}' \
    $CACHE/ferc1_schedules.json
```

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

These tables, the `derived_pudl_tables` of the schedules they combine, are often more useful than a per-schedule table for broad financial or plant-level analysis.

| PUDL Table                                             | Schedules Combined           | Description                                                                          |
| ------------------------------------------------------ | ---------------------------- | ------------------------------------------------------------------------------------ |
| `out_ferc1__yearly_all_plants`                         | 402, 406, 408, 410           | All generating plant types (steam, hydro, pumped storage, small plants) in one table |
| `out_ferc1__yearly_detailed_income_statements`         | 114, 300, 320, 336           | Income statement line items with account labels and hierarchy                        |
| `out_ferc1__yearly_detailed_balance_sheet_assets`      | 110, 200, 204, 219           | Balance sheet asset line items with account labels and hierarchy                     |
| `out_ferc1__yearly_detailed_balance_sheet_liabilities` | 110, 118                     | Balance sheet liability line items with account labels and hierarchy                 |
| `out_ferc1__yearly_rate_base`                          | 110, 118, 200, 204, 219, 320 | Rate base calculation inputs drawn from several schedules                            |

## Where the schedule text comes from

Titles and descriptions are compiled from each form's blank form (the XBRL list of schedules for Form 714).
The blank form and filer instructions are also the best source for what a schedule or line item asks respondents to report.
See [Blank forms and filer instructions](./data-sources.md#blank-forms-and-filer-instructions) for how to find the current and historical editions.
When a form's `sources` record has no `documentation` page, use the source agency's own page from its `path` field.
The DBF table names for Form 1 are documented in the [FERC Form 1 DBF data dictionary](https://docs.catalyst.coop/pudl/en/nightly/data_dictionaries/ferc1_db.html).
