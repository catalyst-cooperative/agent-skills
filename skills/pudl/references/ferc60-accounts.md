<!-- markdownlint-disable MD013 -->

# FERC Form 60 Chart of Accounts (Centralized Service Companies)

**Authoritative source**: 18 C.F.R. Part 367, *Uniform System of Accounts for Centralized Service Companies Subject to the Provisions of the Public Utility Holding Company Act of 2005, Federal Power Act and Natural Gas Act*.
[18 C.F.R. Part 367 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-U/part-367)

Form 60's numbering resembles Form 1's, but the accounts are defined separately.
Always resolve a Form 60 schedule's `ferc_accounts` against `ferc60_accounts.json` in `$CACHE`.
The fields and generic queries are in [FERC Charts of Accounts](./ferc-accounts-general.md), and the eCFR recipes in [Reading the eCFR](./ferc-ecfr.md).

`chart` is one of `balance_sheet`, `service_company_property`, `income`, `retained_earnings`, `operating_revenue`, `om_expenses`.
There is no `major_only` or `nonmajor_only`, and `section` is always `null`.
`uses_form` is `null` except on the two range records.
Part 367 has one eCFR section per account, so `cfr_cite` points straight at it (account `930.2` is also at `https://www.ecfr.gov/current/title-18/section-367.9302`).

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# List current and accrued liability accounts
jq '[.accounts[] | select(.chart == "balance_sheet" and .group == "Current and Accrued Liabilities")] |
    .[] | {account, description}' $CACHE/ferc60_accounts.json

# List accounts that the CFR defines only as a range
jq '[.accounts[] | select(.account | test("-"))] | .[] | {account, description, cfr_cite}' \
    $CACHE/ferc60_accounts.json

# Print the full text of one account
python scripts/fetch_ferc_account.py 60 930.2
```

## Notes

- The operation and maintenance accounts for electric (`500-598`) and gas (`800-894`) service are defined by one section each rather than per account.
    Those two records have a range as `account` and `uses_form` set: the CFR says to use the Part 101 accounts `500` through `598` (form `1`) and the Part 201 accounts `800` through `894` (form `2`).
    A schedule that cites them lists the range in `ferc_accounts` and the accounts inside it under `other_form_accounts["1"]` or `["2"]`.
- Parents such as `407` (with `407.3` and `407.4`) are `implied: true` records; `fetch_ferc_account.py 60 407` prints their sub-accounts' sections.
- Balance sheet accounts `101`-`111` have a `null` group because the CFR does not place them in a subject group.
