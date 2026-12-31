<!-- markdownlint-disable MD013 -->

# FERC Form 1 Chart of Accounts (Electric Utilities)

**Authoritative source**: 18 C.F.R. Part 101, *Uniform System of Accounts Prescribed for Public Utilities and Licensees Subject to the Provisions of the Federal Power Act*.
[18 C.F.R. Part 101 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-C/part-101)

Always resolve a Form 1 schedule's `ferc_accounts` against `ferc1_accounts.json` in `$CACHE`.
The fields and generic queries are in [FERC Charts of Accounts](./ferc-accounts-general.md), and the eCFR recipes in [Reading the eCFR](./ferc-ecfr.md).

`chart` is one of `balance_sheet`, `electric_plant`, `income`, `retained_earnings`, `operating_revenue`, `om_expenses`.
Accounts marked `major_only` apply only to Major utilities, and accounts marked `nonmajor_only` only to Nonmajor utilities.
Unmarked accounts apply to both.

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# List all O&M transmission expense accounts
jq '[.accounts[] | select(.chart == "om_expenses" and .section == "2. Transmission Expenses")] |
    .[] | {account, description, operation_type}' $CACHE/ferc1_accounts.json

# Find all Major-only accounts
jq '[.accounts[] | select(.major_only)] | .[].account' $CACHE/ferc1_accounts.json

# Print the full text of one account
python scripts/fetch_ferc_account.py 1 182.3
```

## Notes

- Account 420 appears in two groups of the income chart; the record keeps the first listing.
- `120` is an implied parent, with sub-accounts `120.1` to `120.6`.
- Schedules 110 and 114 have lines for gas service that cite Part 201 accounts (`164.1`, `191`, `407.2`).
    They are in the schedule's `other_form_accounts` under `"2"`; look them up in `ferc2_accounts.json`.
    See [Joining schedules to accounts](./ferc-accounts-general.md#joining-schedules-to-accounts).
