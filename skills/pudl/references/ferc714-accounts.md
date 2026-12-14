<!-- markdownlint-disable MD013 -->

# FERC Form 714 and Accounts

**FERC Form 714 has no chart of accounts.**
It is the *Annual Electric Balancing Authority Area and Planning Area Report*.
It collects hourly demand, planning-area forecasts, and related operating data, not financial statements.
There is no `ferc714_accounts.json`, and no schedule in `ferc714_schedules.json` references an account number.

Do not resolve Form 714 data against the chart of accounts of Forms 1, 2, 6, or 60.
For financial questions, use [Form 1](./ferc1-accounts.md) (electric utilities), [Form 2](./ferc2-accounts.md) (natural gas), [Form 6](./ferc6-accounts.md) (oil pipelines), or [Form 60](./ferc60-accounts.md) (service companies).

## Where Form 714 is defined

**Authoritative source**: 18 C.F.R. § 141.51, *FERC Form No. 714, Annual Electric Balancing Authority Area and Planning Area Report*.
[18 C.F.R. § 141.51 on eCFR](https://www.ecfr.gov/current/title-18/section-141.51)

The regulation says who must file (balancing authority areas, and planning areas with a peak load above 200 MW), when (June 1 for the preceding calendar year), and what to file.
It does not define the data items; those are in the form and its instructions.
For the schedules and their XBRL tables, query [`ferc714_schedules.json`](../assets/ferc714_schedules.json).
