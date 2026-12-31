<!-- markdownlint-disable MD013 -->

# FERC Charts of Accounts

Each FERC form that PUDL covers has its own chart of accounts, defined in a different part of 18 C.F.R.
The charts are independent: the same account number can mean different things in different forms, and some accounts exist in only one.
Resolve an account against the file for the same form.

**Do not read an eCFR page or a whole CFR part into context.**
Query the account file with jq for the number and title, then print the text of the one account you need with `scripts/fetch_ferc_account.py`; see [Reading the eCFR](./ferc-ecfr.md).
`python scripts/fetch_descriptor.py` caches the account files, and the queries read them from `$CACHE`, the directory that `python scripts/fetch_descriptor.py --print-dir` prints.

| Form | Filers                        | Regulation      | Account file                                        | Form page                                | Full text of one account                      |
| ---- | ----------------------------- | --------------- | --------------------------------------------------- | ---------------------------------------- | --------------------------------------------- |
| 1    | Electric utilities            | 18 CFR Part 101 | `ferc1_accounts.json`                               | [Form 1 accounts](./ferc1-accounts.md)   | Heading in the part (no per-account sections) |
| 2    | Natural gas companies         | 18 CFR Part 201 | `ferc2_accounts.json`                               | [Form 2 accounts](./ferc2-accounts.md)   | Heading in the part (no per-account sections) |
| 6    | Oil pipelines                 | 18 CFR Part 352 | `ferc6_accounts.json`                               | [Form 6 accounts](./ferc6-accounts.md)   | Heading in the part (no per-account sections) |
| 60   | Centralized service companies | 18 CFR Part 367 | `ferc60_accounts.json`                              | [Form 60 accounts](./ferc60-accounts.md) | One eCFR section per account                  |
| 714  | Balancing authorities         | 18 CFR § 141.51 | none: [no chart of accounts](./ferc714-accounts.md) | [Form 714](./ferc714-accounts.md)        | Not applicable: no chart of accounts          |

The form pages hold only what is specific to one form: its `chart` values, field differences, example queries and quirks.
Read the page for the form in question and the sections below as needed.

## Account file fields

Each account file is an object with the records in `accounts`, and a `metadata` object that gives the CFR part, the eCFR date they were compiled from, and a link to that edition.
The records have these fields:

| Field                         | Meaning                                                                                                                                                                    |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `account`                     | Account number as a string, unique within the file (`182.3`, `19-5`).                                                                                                      |
| `description`                 | Account title from the CFR; `null` for an implied parent.                                                                                                                  |
| `chart`                       | Chart the CFR lists it in (`balance_sheet`, `om_expenses`, ...); the values are listed on each form's page.                                                                |
| `section`, `group`            | Headings above the account in the chart; `null` when the chart has none.                                                                                                   |
| `operation_type`              | `Operation` or `Maintenance` for O&M expense accounts, else `null`.                                                                                                        |
| `placement_inferred`          | `true` when the CFR does not list the account in a chart, so the four fields above are copied from a related account.                                                      |
| `major_only`, `nonmajor_only` | Forms 1 and 2 only: the CFR restricts the account to Major or Nonmajor filers.                                                                                             |
| `reserved`                    | `true` when the CFR lists the number as `[Reserved]`.                                                                                                                      |
| `parent`                      | For a sub-account (`117.1`; Form 6 also `19-5`), the parent's number (`117`); otherwise `null`.                                                                            |
| `implied`                     | `true` for a parent the CFR lists only through its sub-accounts; it has no description and shares its first sub-account's placement.                                       |
| `uses_form`                   | Form 60 only: set on the ranges `500-598` and `800-894`, which the CFR defines as "use accounts 500 through 598 in part 101" (form `1`) and the gas equivalent (form `2`). |
| `cfr_cite`                    | `18 CFR Part N`, or `18 CFR 367.NNNN` for Form 60, whose accounts each have an eCFR section.                                                                               |

A record looks like this (Form 1, illustrative only; query the JSON for the current listing):

```json
{
  "account": "930.2",
  "description": "Miscellaneous general expenses",
  "chart": "om_expenses",
  "section": "9. Administrative and General Expenses",
  "group": null,
  "operation_type": "Operation",
  "placement_inferred": false,
  "major_only": false,
  "nonmajor_only": false,
  "reserved": false,
  "parent": "930",
  "implied": false,
  "cfr_cite": "18 CFR Part 101"
}
```

Accounts are often split into more detailed sub-accounts over time, so a sub-account is part of its parent: `117.1`-`117.4` are all part of `117`.
Notes that apply to every chart:

- `section` and `group` come from the headings in the CFR chart.
    Section numbers (such as `9. Administrative and General Expenses`) follow the current CFR and can change when FERC adds accounts.
    Match on the title text when a number may have shifted.
- A parent the CFR lists only through its sub-accounts is a record with `implied: true` and `description: null`.
    Search descriptions with `(.description // "") | test(...)` so that these records do not raise an error.
- Accounts that the CFR defines but a chart list omits take their placement from a related account, usually the nearest lower one listed, and have `placement_inferred: true`.

## Querying an account file

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# Look up a specific account
jq '.accounts[] | select(.account == "182.3")' $CACHE/ferc1_accounts.json

# List the accounts in a numeric range
jq '[.accounts[] | select(.account | test("^18[0-9]"))] | .[] | {account, description}' \
    $CACHE/ferc1_accounts.json

# List the sub-accounts of a parent
jq '.accounts[] | select(.parent == "117") | {account, description}' $CACHE/ferc2_accounts.json

# Search titles by keyword
jq '[.accounts[] | select((.description // "") | test("regulatory"; "i"))] | .[] | {account, description}' \
    $CACHE/ferc1_accounts.json
```

To join accounts with the schedules that cite them, see [Cross-referencing FERC schedules and accounts](./ferc-cross-referencing.md) and [Joining schedules to accounts](#joining-schedules-to-accounts) below.

## Joining schedules to accounts

Each `fercN_schedules.json` record has two fields (see [Cross-referencing FERC schedules and accounts](./ferc-cross-referencing.md)):

- `ferc_accounts`: references that resolve in the form's own chart (listed accounts, implied parents, and for Form 60 the `500-598` and `800-894` ranges).
- `other_form_accounts`: references that resolve in another form's chart, keyed by form number.

The compiler classifies each reference found in the form text:

- A single account is the form's own if its chart has it; otherwise it goes to the other charts the form can cite.
    Forms 1 and 2 cite each other's charts, because each has lines for the other service (Form 1's balance sheet has gas accounts such as `164.1` and `191`; Form 2's has electric accounts such as `120.5` and `158.1`).
    Form 60 cites Forms 1 and 2.
    Form 6 cites only its own chart.
- A range resolves to the chart accounts inside it, sub-accounts included, so `Accounts 480-495` never invents a `486` the chart lacks.
    A range with nothing in the form's own chart resolves in the first other chart that has members (Form 60's `700-798` resolves to Form 2).
- A shared number cannot be attributed from the text alone; a hand override assigns it (Form 2's `(183)` line is the electric account).
- A reference no chart confirms is left out and recorded for review.
    Two such references remain: Form 2 `402.2` (the CFR number is `404.2`) and Form 60 `409.4` (the CFR number is `409.3`).
