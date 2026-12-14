<!-- markdownlint-disable MD013 -->

# FERC Form 6 Chart of Accounts (Oil Pipelines)

**Authoritative source**: 18 C.F.R. Part 352, *Uniform Systems of Accounts Prescribed for Oil Pipeline Companies Subject to the Provisions of the Interstate Commerce Act*.
[18 C.F.R. Part 352 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-Q/part-352)

Form 6 has its own chart of accounts with different numbering from Forms 1, 2, and 60.
Always resolve a Form 6 schedule's `ferc_accounts` against `ferc6_accounts.json`.

**Do not load the eCFR page or the whole part into context.**
Query [`ferc6_accounts.json`](../assets/ferc6_accounts.json) for account numbers and titles, and print one account's regulatory text with `scripts/fetch_ferc_account.py`.
See [FERC Charts of Accounts and the eCFR](./ferc-accounts-and-ecfr.md) for the eCFR API recipes shared by all forms.

## Querying the machine-readable index

The fields are described in [Account file fields](./ferc-accounts-and-ecfr.md#account-file-fields) except that Form 6 has no `major_only` or `nonmajor_only`.
`chart` is one of `balance_sheet`, `carrier_property`, `operating_revenue`, `operating_expenses`, `income`, `retained_income`.

```bash
# Look up a specific account
jq '.[] | select(.account == "19-5")' assets/ferc6_accounts.json

# List current liability accounts
jq '[.[] | select(.chart == "balance_sheet" and .group == "Current Liabilities")] |
    .[] | {account, description}' assets/ferc6_accounts.json

# Find carrier property accounts by title keyword
jq '[.[] | select(.chart == "carrier_property" and (.description | test("pipe"; "i")))] |
    .[] | {account, description}' assets/ferc6_accounts.json
```

To join accounts with the Form 6 schedules that reference them, see [Cross-referencing FERC schedules and accounts](../SKILL.md#cross-referencing-ferc-schedules-and-accounts) in `SKILL.md`.

## Reading the full text of one account

```bash
python scripts/fetch_ferc_account.py 6 19-5
```

## Notes

- Sub-accounts use a hyphen (`10-5`, `19-5`), as in the CFR's account headings; `parent` of `19-5` is `19`.
- Form 6 schedules cite only Form 6 accounts, so `other_form_accounts` is always empty.
- Carrier property accounts come in three numbering series with the same title: gathering lines (`101` series), trunk lines (`151` series), and general (`171` series).
    For example `101`, `151`, and `171` are all `Land`.
- `cfr_cite` is `18 CFR Part 352` for every record; Part 352 has no per-account sections.
- Account `75` (unappropriated retained income) is in the balance sheet chart and also appears in the retained income statement.
