<!-- markdownlint-disable MD013 -->

# FERC Charts of Accounts and the eCFR

Each FERC form that PUDL covers has its own chart of accounts, defined in a different part of 18 C.F.R.
The charts are independent: the same account number can mean different things in different forms, and some accounts exist in only one.
Resolve an account against the file for the same form.

| Form | Filers                        | Regulation      | Account file                                             | Reference page                           | Full text of one account                      |
| ---- | ----------------------------- | --------------- | -------------------------------------------------------- | ---------------------------------------- | --------------------------------------------- |
| 1    | Electric utilities            | 18 CFR Part 101 | [`ferc1_accounts.json`](../assets/ferc1_accounts.json)   | [Form 1 accounts](./ferc1-accounts.md)   | Heading in the part (no per-account sections) |
| 2    | Natural gas companies         | 18 CFR Part 201 | [`ferc2_accounts.json`](../assets/ferc2_accounts.json)   | [Form 2 accounts](./ferc2-accounts.md)   | Heading in the part (no per-account sections) |
| 6    | Oil pipelines                 | 18 CFR Part 352 | [`ferc6_accounts.json`](../assets/ferc6_accounts.json)   | [Form 6 accounts](./ferc6-accounts.md)   | Heading in the part (no per-account sections) |
| 60   | Centralized service companies | 18 CFR Part 367 | [`ferc60_accounts.json`](../assets/ferc60_accounts.json) | [Form 60 accounts](./ferc60-accounts.md) | One eCFR section per account                  |
| 714  | Balancing authorities         | 18 CFR § 141.51 | none                                                     | [Form 714](./ferc714-accounts.md)        | Not applicable: no chart of accounts          |

eCFR pages for the parts:
[Part 101](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-C/part-101),
[Part 201](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-F/part-201),
[Part 352](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-Q/part-352),
[Part 367](https://www.ecfr.gov/current/title-18/chapter-I/subchapter-U/part-367).

## Account file fields

All four account files are flat arrays with these fields:

| Field                         | Meaning                                                                                                                                                                    |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `account`                     | Account number as a string, unique within the file (`182.3`, `19-5`).                                                                                                      |
| `description`                 | Account title from the CFR; `null` for an implied parent.                                                                                                                  |
| `chart`                       | Chart the CFR lists it in (`balance_sheet`, `om_expenses`, ...); the values are listed on each form's page.                                                                |
| `section`, `group`            | Headings above the account in the chart; `null` when the chart has none.                                                                                                   |
| `operation_type`              | `Operation` or `Maintenance` for O&M expense accounts, else `null`.                                                                                                        |
| `major_only`, `nonmajor_only` | Forms 1 and 2 only: the CFR restricts the account to Major or Nonmajor filers.                                                                                             |
| `reserved`                    | `true` when the CFR lists the number as `[Reserved]`.                                                                                                                      |
| `parent`                      | For a sub-account (`117.1`; Form 6 also `19-5`), the parent's number (`117`); otherwise `null`.                                                                            |
| `implied`                     | `true` for a parent the CFR lists only through its sub-accounts; it has no description and shares its first sub-account's placement.                                       |
| `uses_form`                   | Form 60 only: set on the ranges `500-598` and `800-894`, which the CFR defines as "use accounts 500 through 598 in part 101" (form `1`) and the gas equivalent (form `2`). |
| `cfr_cite`                    | `18 CFR Part N`, or `18 CFR 367.NNNN` for Form 60, whose accounts each have an eCFR section.                                                                               |

Accounts are often split into more detailed sub-accounts over time, so a sub-account is part of its parent: `117.1`-`117.4` are all part of `117`.

## Joining schedules to accounts

Each `fercN_schedules.json` record has two fields (see [Cross-referencing FERC schedules and accounts](../SKILL.md#cross-referencing-ferc-schedules-and-accounts)):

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

## Reading the CFR without loading it

Parts 101 and 201 are each about 650 KB of text, Part 352 about 165 KB, Part 367 about 290 KB.
**Do not read an eCFR page or a whole part into context.**
Query the account file for the number and title, then fetch only the text of the account you need:

```bash
python scripts/fetch_ferc_account.py 1 182.3      # Form 1, Part 101
python scripts/fetch_ferc_account.py 6 19-5       # Form 6, Part 352
python scripts/fetch_ferc_account.py 60 930.2     # Form 60, one eCFR section
python scripts/fetch_ferc_account.py 2 489.2 --date 2025-06-30   # historical edition
```

For Parts 101, 201, and 352 the script downloads the part and prints only the text under the account's heading.
Where several accounts share a text (Form 6 `102, 152 Right of way.`), any of the numbers finds it.
For Part 367 it reads `cfr_cite` from `ferc60_accounts.json` and fetches that one section.
The script uses only the Python standard library and needs network access to `www.ecfr.gov`.

### The eCFR versioner API

The script is a thin wrapper over the eCFR API, which you can call directly:

```bash
# Latest date with current text for title 18 (the "up_to_date_as_of" field)
curl -s --compressed https://www.ecfr.gov/api/versioner/v1/titles.json

# One whole part as XML (pipe to a file; never into context)
curl -s --compressed -o part101.xml \
    "https://www.ecfr.gov/api/versioner/v1/full/2026-12-10/title-18.xml?part=101"

# One section of a part (Form 60 accounts, § 141.51 for Form 714,
# or § 35.10b for the FERC EQR with part=35&section=35.10b)
curl -s --compressed \
    "https://www.ecfr.gov/api/versioner/v1/full/2026-12-10/title-18.xml?part=367&section=367.9302"
```

Notes:

- The API refuses requests that do not accept compression: use `curl --compressed`, or send `Accept-Encoding: gzip`.
- The date must not be later than `up_to_date_as_of`, or the API returns an error naming the latest date.
- Parts 101, 201, and 352 list accounts in `<EXTRACT>` blocks and as `<HD5>` headings followed by the account's text; Part 367 has one `<DIV8 TYPE="SECTION">` per account.
- `https://www.ecfr.gov/current/title-18/section-NNN.NNN` opens one section in a browser (for example `section-367.9302` or `section-141.51`).
