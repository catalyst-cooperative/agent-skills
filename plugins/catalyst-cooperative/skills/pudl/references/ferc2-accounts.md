<!-- markdownlint-disable MD013 -->

# FERC Form 2 Chart of Accounts (Natural Gas Companies)

**Authoritative source**: 18 C.F.R. Part 201, *Uniform System of Accounts Prescribed for Natural Gas Companies Subject to the Provisions of the Natural Gas Act*.
[18 C.F.R. Part 201 on eCFR](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-F/part-201)

Form 2's chart is independent of Form 1's, even where the numbers look alike.
Always resolve a Form 2 schedule's `ferc_accounts` against `ferc2_accounts.json` in `$CACHE`.
The fields and generic queries are in [FERC Charts of Accounts](./ferc-accounts-general.md), and the eCFR recipes in [Reading the eCFR](./ferc-ecfr.md).

`chart` is one of `balance_sheet`, `gas_plant`, `income`, `retained_earnings`, `operating_revenue`, `om_expenses`.
`group` joins nested headings with `/` (for example `Natural Gas Production Plant / Products Extraction Plant`).
`major_only` and `nonmajor_only` are set for the few accounts that the CFR restricts.

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# List underground storage plant accounts
jq '[.accounts[] | select(.chart == "gas_plant" and .group == "Underground Storage Plant")] |
    .[] | {account, description}' $CACHE/ferc2_accounts.json

# List transmission operation expense accounts
jq '[.accounts[] | select(.chart == "om_expenses" and .section == "3. Transmission Expenses"
    and .operation_type == "Operation")] | .[] | {account, description}' $CACHE/ferc2_accounts.json

# Print the full text of one account
python scripts/fetch_ferc_account.py 2 489.2
```

## Notes

- Many parents are `implied: true` records, for example `117` (with `117.1` to `117.4`) and `164`.
- Schedules 110, 112, 114 and 118 have lines for electric service that cite Part 101 accounts (`120.5`, `158.1`, `411.8`).
    They are in the schedule's `other_form_accounts` under `"1"`; look them up in `ferc1_accounts.json`.
    See [Joining schedules to accounts](./ferc-accounts-general.md#joining-schedules-to-accounts).
