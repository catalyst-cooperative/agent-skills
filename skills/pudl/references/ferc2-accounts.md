<!-- markdownlint-disable MD013 -->

# FERC Form 2 Chart of Accounts (Natural Gas Companies)

**Authoritative source**: 18 C.F.R. Part 201, *Uniform System of Accounts Prescribed for Natural Gas Companies Subject to the Provisions of the Natural Gas Act*.
[18 C.F.R. Part 201 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-F/part-201)

Form 2 has its own chart of accounts, independent of Form 1.
The same account number can mean different things in [Form 1](./ferc1-accounts.md), [Form 6](./ferc6-accounts.md), and [Form 60](./ferc60-accounts.md).
Always resolve a Form 2 schedule's `ferc_accounts` against `ferc2_accounts.json`.

**Do not load the eCFR page or the whole part into context.**
Query [`ferc2_accounts.json`](../assets/ferc2_accounts.json) for account numbers and titles, and print one account's regulatory text with `scripts/fetch_ferc_account.py`.
See [FERC Charts of Accounts and the eCFR](./ferc-accounts-and-ecfr.md) for the eCFR API recipes shared by all forms.

## Querying the machine-readable index

The fields are described in [Account file fields](./ferc-accounts-and-ecfr.md#account-file-fields).
`chart` is one of `balance_sheet`, `gas_plant`, `income`, `retained_earnings`, `operating_revenue`, `om_expenses`.
`group` joins nested headings with `/` (for example `Natural Gas Production Plant / Products Extraction Plant`).
`major_only` and `nonmajor_only` are set for the few Form 2 accounts that the CFR restricts.

```bash
# Look up a specific account
jq '.[] | select(.account == "489.2")' assets/ferc2_accounts.json

# List underground storage plant accounts
jq '[.[] | select(.chart == "gas_plant" and .group == "Underground Storage Plant")] |
    .[] | {account, description}' assets/ferc2_accounts.json

# List transmission operation expense accounts
jq '[.[] | select(.chart == "om_expenses" and .section == "3. Transmission Expenses"
    and .operation_type == "Operation")] | .[] | {account, description}' assets/ferc2_accounts.json
```

To join accounts with the Form 2 schedules that reference them, see [Cross-referencing FERC schedules and accounts](../SKILL.md#cross-referencing-ferc-schedules-and-accounts) in `SKILL.md`.

## Reading the full text of one account

```bash
python scripts/fetch_ferc_account.py 2 489.2
```

## Notes

- `cfr_cite` is `18 CFR Part 201` for every record; Part 201 has no per-account sections.
- Section numbers in `section` follow the current CFR.
    Match on the title text when a number may have shifted.
- Form 2 schedules 110, 112, 114, and 118 have lines for electric service that cite Part 101 accounts (`120.5`, `158.1`, `411.8`).
    They are in the schedule's `other_form_accounts` under `"1"`; look them up in [`ferc1_accounts.json`](../assets/ferc1_accounts.json).
    See [Joining schedules to accounts](./ferc-accounts-and-ecfr.md#joining-schedules-to-accounts).
- Parents such as `117` (`117.1` to `117.4`) and `164` are `implied: true` records with `description: null`; `jq '.[] | select(.parent == "117")'` lists their sub-accounts.
- Accounts defined in Part 201 but absent from a chart list (for example `175`, `219`, `339`) are placed beside the nearest lower listed account.
