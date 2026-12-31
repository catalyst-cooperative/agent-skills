<!-- markdownlint-disable MD013 -->

# FERC Form 6 Chart of Accounts (Oil Pipelines)

**Authoritative source**: 18 C.F.R. Part 352, *Uniform Systems of Accounts Prescribed for Oil Pipeline Companies Subject to the Provisions of the Interstate Commerce Act*.
[18 C.F.R. Part 352 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-Q/part-352)

Form 6 numbers its accounts differently from Forms 1, 2 and 60.
Always resolve a Form 6 schedule's `ferc_accounts` against `ferc6_accounts.json` in `$CACHE`.
The fields and generic queries are in [FERC Charts of Accounts](./ferc-accounts-general.md), and the eCFR recipes in [Reading the eCFR](./ferc-ecfr.md).

`chart` is one of `balance_sheet`, `carrier_property`, `operating_revenue`, `operating_expenses`, `income`, `retained_income`.
There is no `major_only` or `nonmajor_only`, and no `implied` or `reserved` record.

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# List current liability accounts
jq '[.accounts[] | select(.chart == "balance_sheet" and .group == "Current Liabilities")] |
    .[] | {account, description}' $CACHE/ferc6_accounts.json

# Find carrier property accounts by title keyword
jq '[.accounts[] | select(.chart == "carrier_property" and (.description | test("pipe"; "i")))] |
    .[] | {account, description}' $CACHE/ferc6_accounts.json

# Print the full text of one account
python scripts/fetch_ferc_account.py 6 19-5
```

## Notes

- Sub-accounts use a hyphen (`10-5`, `19-5`), as in the CFR's account headings; the `parent` of `19-5` is `19`.
- Form 6 schedules cite only Form 6 accounts, so `other_form_accounts` is always empty.
- Carrier property accounts come in three numbering series with the same titles: gathering lines (`101` series), trunk lines (`151` series) and general (`171` series).
    For example `101`, `151` and `171` are all `Land`.
- Account `75` (unappropriated retained income) is in the balance sheet chart and also appears in the retained income statement.
