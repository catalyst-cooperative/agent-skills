# Cross-referencing FERC Schedules and Accounts

## Use this when

- Going from an account number to the schedules and tables that cite it, or from a schedule to its account definitions.
- Sweeping financial or operating topics, whose line items are rows in a table rather than column names.
- Joining `fercN_schedules.json` to `fercN_accounts.json`, including the other-form accounts that Forms 1, 2 and 60 cite.

The `fercN_schedules.json` files share one structure, defined in
`ferc_schedules.schema.json` (and the account files' in `ferc_accounts.schema.json`). Each
record in their `schedules` list has two account fields, pre-extracted for direct lookup:

- `ferc_accounts` — account numbers in the form's *own* chart of accounts
- `other_form_accounts` — accounts from another form's chart, keyed by form number
    (for example `{"2": ["164.1", "191"]}`); empty (`{}`) when there are none

Each form has its own chart of accounts, so resolve `ferc_accounts` against
`fercN_accounts.json` for the same form `N`, and `other_form_accounts["M"]` against
`fercM_accounts.json`. Forms 1 and 2 carry lines for the other service (Form 1 cites gas
accounts, Form 2 cites electric accounts), and Form 60 uses Form 1 and Form 2 accounts
(its `500-598` and `800-894`). Form 714 has no accounts. Use `description` for topical
keyword search and the account fields for account-number cross-referencing.

A sub-account belongs to its parent: `117.1` to `117.4` are part of `117`, and a
reference to `117` covers them. A parent the CFR lists only through its sub-accounts is
in the accounts file as a record with `implied: true` and a `null` description; every
sub-account has a `parent`. A range in a form's text is stored as the accounts the chart
has inside it, not every number between the endpoints.

**Quick lookup patterns (jq):**

```bash
CACHE=$(python scripts/fetch_descriptor.py --print-dir)

# Find all Form 1 schedules that reference a specific account number
jq '[.schedules[] | select(.ferc_accounts[] == "182.3")] | .[] | {schedule, title}' \
    $CACHE/ferc1_schedules.json

# Find schedules that reference an account or any of its sub-accounts (164, 164.1, ...)
jq '[.schedules[] | select(any(.ferc_accounts[]; split(".")[0] == "164"))] | .[] | {schedule, title}' \
    $CACHE/ferc2_schedules.json

# List an account's sub-accounts
jq '.accounts[] | select(.parent == "117") | {account, description}' $CACHE/ferc2_accounts.json

# Get all account definitions for a specific Form 1 schedule
SCHED="232"
jq --arg s "$SCHED" '.schedules[] | select(.schedule == $s) | .ferc_accounts[]' \
    $CACHE/ferc1_schedules.json |
xargs -I{} jq --arg a {} '.accounts[] | select(.account == $a)' $CACHE/ferc1_accounts.json
```

**From an account to its tables (reverse lookup, jq):** given an account number and the
form whose chart it belongs to, list every schedule that cites it, with that schedule's
PUDL, XBRL, and DBF tables. The query also matches the account's parent and
sub-accounts, because a schedule that cites `426` covers `426.4`, and it checks the other
forms' schedules through `other_form_accounts`. An empty `pudl_tables` means the data
exists only in the raw XBRL/DBF tables. A `final_report_year` marks a schedule that FERC
has dropped, so its data ends there. A schedule cites many accounts, so the tables
hold the account's data among other lines; look at the table's rows or columns for the
account's line item.

```bash
FORM=1 ACCT=426.4   # the form whose chart defines the account, and the account
jq -c --arg form "$FORM" --arg a "$ACCT" --slurpfile acc $CACHE/ferc${FORM}_accounts.json '
  ($acc[0].accounts | map(select(.account == $a)) | .[0].parent) as $parent
  | ($acc[0].accounts | map(select(.parent == $a) | .account)) as $subs
  | ([$a, $parent] | map(select(. != null)) + $subs) as $wanted
  | (input_filename | capture("ferc(?<n>[0-9]+)_schedules").n) as $n
  | .schedules[]
  | select(any((if $n == $form then .ferc_accounts else (.other_form_accounts[$form] // []) end)[];
               . as $x | $wanted | index($x)))
  | {form: $n, schedule, page, title, final_report_year,
     pudl_tables, derived_pudl_tables, xbrl_tables, dbf_tables}
' $CACHE/ferc*_schedules.json
```

**Joining schedules to accounts (jq):** load the same form's accounts file with
`--slurpfile` and use `INDEX()` to build an account-number lookup, then join it against
each schedule's `ferc_accounts` array. Swap `1` for `2`, `6`, or `60` to join another form:

```bash
# Find PUDL tables and account definitions for a Form 1 topic (e.g. "regulatory assets")
jq --slurpfile accounts $CACHE/ferc1_accounts.json '
  ($accounts[0].accounts | INDEX(.account)) as $acct_lookup
  | .schedules[]
  | select(.description | test("regulatory asset"; "i"))
  | .schedule as $sched | .title as $title | .pudl_tables as $tables
  | .ferc_accounts[]
  | {schedule: $sched, title: $title, pudl_tables: $tables,
     account: ., account_description: $acct_lookup[.].description}
' $CACHE/ferc1_schedules.json

# Resolve the gas accounts that Form 1 schedule 110 cites, using the Form 2 chart
jq --slurpfile gas $CACHE/ferc2_accounts.json '
  ($gas[0].accounts | INDEX(.account)) as $lookup
  | .schedules[] | select(.schedule == "110") | .other_form_accounts["2"][]
  | {account: ., description: $lookup[.].description}
' $CACHE/ferc1_schedules.json

# Find Form 2 XBRL tables for a topic (e.g. "storage") — single file, no join needed
jq '[.schedules[] | select(.description | test("storage"; "i"))] |
    .[] | {schedule, title, xbrl_tables}' $CACHE/ferc2_schedules.json
```

An implied parent has `description: null`; guard text searches over account
descriptions with `(.description // "") | test(...)`.
