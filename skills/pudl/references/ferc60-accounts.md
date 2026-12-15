<!-- markdownlint-disable MD013 -->

# FERC Form 60 Chart of Accounts (Centralized Service Companies)

**Authoritative source**: 18 C.F.R. Part 367, *Uniform System of Accounts for Centralized Service Companies Subject to the Provisions of the Public Utility Holding Company Act of 2005, Federal Power Act and Natural Gas Act*.
[18 C.F.R. Part 367 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-U/part-367)

Form 60 has its own chart of accounts.
Its numbering resembles Form 1's but the accounts are defined separately.
Always resolve a Form 60 schedule's `ferc_accounts` against `ferc60_accounts.json`.

**Do not load the eCFR page or the whole part into context.**
Query [`ferc60_accounts.json`](../assets/ferc60_accounts.json) for account numbers and titles, and print one account's regulatory text with `scripts/fetch_ferc_account.py`.
See [FERC Charts of Accounts and the eCFR](./ferc-accounts-and-ecfr.md) for the eCFR API recipes shared by all forms.

## Querying the machine-readable index

The fields are described in [Account file fields](./ferc-accounts-and-ecfr.md#account-file-fields) except that Form 60 has no `major_only` or `nonmajor_only`, and `section` is always `null`.
The extra field `uses_form` is `null` except on the two range records.
`chart` is one of `balance_sheet`, `service_company_property`, `income`, `retained_earnings`, `operating_revenue`, `om_expenses`.

```bash
# Look up a specific account and find its eCFR section
jq '.[] | select(.account == "930.2")' assets/ferc60_accounts.json

# List current and accrued liability accounts
jq '[.[] | select(.chart == "balance_sheet" and .group == "Current and Accrued Liabilities")] |
    .[] | {account, description}' assets/ferc60_accounts.json

# List accounts that the CFR defines only as a range
jq '[.[] | select(.account | test("-"))] | .[] | {account, description, cfr_cite}' \
    assets/ferc60_accounts.json
```

To join accounts with the Form 60 schedules that reference them, see [Cross-referencing FERC schedules and accounts](../SKILL.md#cross-referencing-ferc-schedules-and-accounts) in `SKILL.md`.

## Reading the full text of one account

```bash
python scripts/fetch_ferc_account.py 60 930.2
```

Part 367 has one eCFR section per account, so `cfr_cite` points straight at it; this one is also at `https://www.ecfr.gov/current/title-18/section-367.9302`.

## Notes

- The operation and maintenance accounts for electric (`500-598`) and gas (`800-894`) service are defined by one section each rather than per account.
    Those two records have a range as `account` and `uses_form` set: the CFR says to use the Part 101 accounts `500` through `598` (form `1`) and the Part 201 accounts `800` through `894` (form `2`).
    A schedule that cites them lists the range in `ferc_accounts` and the accounts inside it under `other_form_accounts["1"]` or `["2"]`.
- Parents such as `407` (with `407.3` and `407.4`) are `implied: true` records; `fetch_ferc_account.py 60 407` prints their sub-accounts' sections.
- Balance sheet accounts `101`-`111` have a `null` group because the CFR does not place them in a subject group.
