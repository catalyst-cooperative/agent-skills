<!-- markdownlint-disable MD013 -->

# FERC Form 1 Chart of Accounts (Electric Utilities)

**Authoritative source**: 18 C.F.R. Part 101, *Uniform System of Accounts Prescribed for Public Utilities and Licensees Subject to the Provisions of the Federal Power Act*.
[18 C.F.R. Part 101 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-C/part-101)

Each FERC form has its own independent chart of accounts.
Account numbers from this file do not apply to Forms 2, 6, 60, or 714.
See [FERC Form 2 accounts](./ferc2-accounts.md), [FERC Form 6 accounts](./ferc6-accounts.md), [FERC Form 60 accounts](./ferc60-accounts.md), and [FERC Form 714](./ferc714-accounts.md).

**Do not load the eCFR page or the whole part into context.**
Query [`ferc1_accounts.json`](../assets/ferc1_accounts.json) for account numbers and titles, and print one account's regulatory text with `scripts/fetch_ferc_account.py`.
See [FERC Charts of Accounts and the eCFR](./ferc-accounts-and-ecfr.md) for the eCFR API recipes shared by all forms.

The JSON lists account numbers and short titles from the chart-of-accounts lists in Part 101.
Accounts marked `major_only` apply only to Major utilities.
Accounts marked `nonmajor_only` apply only to Nonmajor utilities.
Unmarked accounts apply to both.

## Querying the machine-readable index

Fields: `account`, `description`, `chart`, `section`, `group`, `operation_type`, `major_only`, `nonmajor_only`, `reserved`, `parent`, `implied`, `cfr_cite`; see [Account file fields](./ferc-accounts-and-ecfr.md#account-file-fields).
`chart` is one of `balance_sheet`, `electric_plant`, `income`, `retained_earnings`, `operating_revenue`, `om_expenses`.
Every `account` value is unique within the file.

```bash
# Look up a specific account
jq '.[] | select(.account == "182.3")' assets/ferc1_accounts.json

# Find all accounts in a numeric range
jq '[.[] | select(.account | test("^18[0-9]"))] | .[] | {account, description}' \
    assets/ferc1_accounts.json

# List all O&M transmission expense accounts
jq '[.[] | select(.chart == "om_expenses" and .section == "2. Transmission Expenses")] |
    .[] | {account, description, operation_type}' assets/ferc1_accounts.json

# Find all Major-only accounts
jq '[.[] | select(.major_only)] | .[].account' assets/ferc1_accounts.json
```

To join accounts with the Form 1 schedules that reference them, see [Cross-referencing FERC schedules and accounts](../SKILL.md#cross-referencing-ferc-schedules-and-accounts) in `SKILL.md`.

## Reading the full text of one account

```bash
python scripts/fetch_ferc_account.py 1 182.3
```

## Shape of the data

`ferc1_accounts.json` is a flat array of records like these two (illustrative only; query the JSON for the current listing):

```json
[
  {
    "account": "101",
    "description": "Electric plant in service",
    "chart": "balance_sheet",
    "section": "Assets and Other Debits",
    "group": "Utility Plant",
    "operation_type": null,
    "major_only": true,
    "nonmajor_only": false,
    "reserved": false,
    "parent": null,
    "implied": false,
    "cfr_cite": "18 CFR Part 101"
  },
  {
    "account": "930.2",
    "description": "Miscellaneous general expenses",
    "chart": "om_expenses",
    "section": "9. Administrative and General Expenses",
    "group": null,
    "operation_type": "Operation",
    "major_only": false,
    "nonmajor_only": false,
    "reserved": false,
    "parent": null,
    "implied": false,
    "cfr_cite": "18 CFR Part 101"
  }
]
```

## Notes

- `section` and `group` come from the headings in the CFR chart.
    Section numbers (such as `9. Administrative and General Expenses`) follow the current CFR and can change when FERC adds accounts.
    Match on the title text when a number may have shifted.
- Account 420 appears in two groups of the income chart; the record keeps the first listing.
- Accounts that Part 101 defines but does not list in a chart (for example `403.1`) are placed beside the nearest lower account with the same integer part.
- A parent the CFR lists only through its sub-accounts (for example `120`, with `120.1` to `120.6`) is a record with `implied: true` and `description: null`.
    Search descriptions with `(.description // "") | test(...)`.
- `reserved` accounts have the description `[Reserved]`.
- Form 1 schedules 110 and 114 have lines for gas service that cite Part 201 accounts (`164.1`, `191`, `407.2`).
    They are in the schedule's `other_form_accounts` under `"2"`; look them up in [`ferc2_accounts.json`](../assets/ferc2_accounts.json).
    See [Joining schedules to accounts](./ferc-accounts-and-ecfr.md#joining-schedules-to-accounts).
