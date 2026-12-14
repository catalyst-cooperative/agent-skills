# PUDL Dev Maintainer Guide

This file is for repository maintainers only. It is not part of installed skill
content and should not be referenced from distributed skill docs.

## Scope

Use this guide when updating the pudl skill's test fixtures or regenerating the
offline descriptor sample used by `dev/skills/pudl/tests/`.

## Test fixtures

Two kinds of fixture back the pudl test suite:

- **Static assets** — `skills/pudl/assets/ferc{1,2,6,60}_accounts.json`,
    `ferc1_schedules.json`, and `ferc2_schedules.json` are the same files the
    installed skill ships and queries. Tests run the documented jq examples
    directly against them; no separate dev fixture is needed.

- **FERC schedule indexes** — `ferc{1,2,6,60,714}_schedules.json` in
    `skills/pudl/assets/` are compiled by `dev/skills/pudl/scripts/compile_ferc_schedules.py`
    (see [FERC schedule metadata](#ferc-schedule-metadata)).

- **FERC chart-of-accounts indexes** — `ferc{1,2,6,60}_accounts.json` in
    `skills/pudl/assets/` are compiled by `dev/skills/pudl/scripts/compile_ferc_accounts.py`
    (see [FERC account metadata](#ferc-account-metadata)).
    `test_ferc_schedules_integrity.py` checks their structure and, when the gitignored
    descriptors cached by `fetch_descriptor.py` (see `--print-dir`) are present, that every table name exists.

- **`dev/skills/pudl/assets/pudl_parquet_datapackage_sample.json`** — a small,
    offline stand-in for the live, nightly-refreshed
    `pudl_parquet_datapackage.json` descriptor (~4.4 MB, never checked into the
    repo since it would be stale within a day). It backs the tests for the
    live-descriptor jq examples in `metadata-and-querying.md` and
    `data-sources.md` — docstring/RST parsing, per-resource `sources`
    provenance, and the `unit_registry`.

- **FERC EQR descriptor** — `test_ferceqr_descriptor.py` has no checked-in fixture.
    It downloads `ferceqr/datapackage.json` through `skills/pudl/scripts/fetch_descriptor.py`
    into the per-user cache directory (`fetch_descriptor.py --print-dir`; reused for 24 hours) and checks the
    descriptor's shape, the jq snippets, and the column names documented in
    `data-access.md` against it, plus a few small live Parquet reads.
    Run it with `pixi run pytest dev/skills/pudl/tests/test_ferceqr_descriptor.py`.

## Regenerating the descriptor sample

The sample is extracted verbatim from a real descriptor by
`dev/skills/pudl/scripts/build_metadata_fixture.py` — field values are never
hand-invented, only the set of resources/sources/schema fields is narrowed.
Regenerate it whenever PUDL's upstream schema changes in a way the tests
depend on (a new field, a changed description, a `unit_registry` update):

```bash
pixi run python skills/pudl/scripts/fetch_descriptor.py pudl_parquet_datapackage.json
pixi run python dev/skills/pudl/scripts/build_metadata_fixture.py
pixi run prek run pretty-format-json --files dev/skills/pudl/assets/pudl_parquet_datapackage_sample.json
pixi run test-pudl
```

If a new documented example needs a resource, source, or field the sample
doesn't currently carry, add it to the `SOURCE_NAMES` list or `RESOURCE_FIELDS`
mapping in `build_metadata_fixture.py` — don't hand-edit the generated JSON.

## markitdown is deliberately not a pixi dependency

`test_markitdown_conversion.py` builds its own throwaway `uv`-managed venv rather than
using a pixi-installed `markitdown`. This isn't a stopgap — adding `markitdown[pdf]`
directly to this workspace's pixi environment currently fails to solve at all on
`osx-arm64` with Python ≥ 3.14: its transitive dependency chain
(`magika` → `onnxruntime`) has no wheel matching pixi's default macOS platform-tag
baseline for `cp314`, even though a plain `uv pip install "markitdown[pdf]"` on the
same machine resolves and runs it fine (`uv` resolves against the running machine;
pixi resolves against a portable baseline). If you try `pixi add markitdown` again
after an upstream release and it still fails, that's this same gap, not a fluke —
keep using the `uv`-venv pattern rather than fighting the pixi solver.

## Guardrails

- Keep distributed skill docs free of references to dev-only paths and scripts.
- If runtime agent guidance genuinely depends on an artifact, move that
    artifact into distributed `skills/pudl/` content first.
- **Link check** — `test_skill_links.py` extracts every literal `docs.catalyst.coop` URL from `skills/pudl/` and asserts it returns 200.
    URLs with placeholders are skipped.
    It makes live requests, so a failure may mean the docs site moved a page or is temporarily down.
- **Version floors** — `test_data_access.py` asserts DuckDB 2+ and Polars 2.2+, the minimums documented in `skills/pudl/references/data-access.md`, and runs the DuckDB `CREATE SECRET` statement read directly from that file.
- **markitdown pin** — the venv fixture installs the version pinned in `references/data-sources.md` on Python 3.14, the newest version markitdown supports (its dependencies lack wheels for newer releases).

## FERC schedule metadata

`compile_ferc_schedules.py` relates each schedule ("page") of FERC Forms 1, 2, 6, 60, and 714 to
the XBRL tables, DBF tables, PUDL tables, and FERC accounts that can be confirmed from source data.
Tables and accounts that cannot be traced to a source are left out rather than guessed.

Inputs (set `PUDL_REPO` to a PUDL checkout and `PUDL_OUTPUT` to a PUDL output directory):

- the newest `docs/data_sources/fercN/fercN_blank_*.html` in the PUDL repo, which supplies schedule titles,
    page numbers, and the account references in each schedule's instructions and line labels
- `$PUDL_OUTPUT/fercN_xbrl_datapackage.json` and `$PUDL_OUTPUT/fercN_dbf.sqlite` for table names
- `$PUDL_OUTPUT/parquet/` file names for PUDL tables (`out_ferc1__*_schedNNN`)
- `dev/skills/pudl/assets/ferc_schedule_text/fercN.json`, hand-written titles and descriptions
    (plus `pudl_tables` for Form 714 and `extra_accounts` or `extra_dbf_tables` where a source other than
    the form text confirms them)

Forms 1, 2, and 6 start from the existing `skills/pudl/assets/fercN_schedules.json`.
Existing XBRL assignments are kept when the table still exists, tables the file did not mention are placed
by the schedule number at the end of the table name, DBF/PUDL tables are unioned with what the
file already had, and a description is replaced only when `ferc_schedule_text/fercN.json` provides one.
Forms 60 and 714 are built from the form and databases directly.

Pass `--from-scratch` (Forms 1, 2, and 6) to ignore the existing compiled file.
Schedules then come from the form's List of Schedules, XBRL tables are placed by the table-name rules in
`xbrl_schedule_key` (including Form 2's `_122_1`, `_255_1`, `_108_1`, `_m1`-`_m3`, and `system_map_522` cases),
Form 6 DBF tables come from `FERC6_DBF`, and Forms 1 and 2 DBF tables are placed when their name embeds the page.
Everything not derivable from those sources (curated titles, descriptions, other DBF assignments, and accounts the form text
does not cite) is kept in `ferc_schedule_text/fercN.json` as `title`, `description`, `extra_dbf_tables`, and `extra_accounts`,
so a from-scratch run reproduces the shipped files.

To keep an account out of a schedule, add it to that schedule's `exclude_accounts` in `ferc_schedule_text/fercN.json` as `"account": "reason"`.
The compiler removes it after all other sources are combined, so it stays out even when the previously compiled file or a range in the form text would add it.
The integrity test requires a non-empty reason and checks that the account is absent.

```bash
export PUDL_REPO=/path/to/pudl PUDL_OUTPUT=/path/to/pudl-output
pixi run python dev/skills/pudl/scripts/compile_ferc_schedules.py 1 2 6 60 714
pixi run prek run pretty-format-json --files skills/pudl/assets/ferc*_schedules.json
pixi run pytest dev/skills/pudl/tests/test_ferc_schedules_integrity.py
```

Known limits:

- Form 60 DBF tables `f60_920_dept_salary`, `f60_xvii_expns_dept_srv`, and `f60_stmt_comp_cap_billed`
    are not assigned to a schedule because nothing in the database or the form confirms their placement.
- Form 1 DBF tables with no XBRL counterpart and no schedule page in the current blank form
    (`f1_208_elc_dep`, `f1_324_elc_expns`, `f1_325_elc_cust`, `f1_338_dep_depl`, `f1_399_mth_peak`, and others) are likewise unassigned.
- Account references are never carried over from a previous compiled file; see [FERC account references](#ferc-account-references).

## FERC account metadata

Each FERC form has its own chart of accounts, defined in a different part of 18 C.F.R.:
Form 1 in Part 101, Form 2 in Part 201, Form 6 in Part 352, and Form 60 in Part 367.
Form 714 has no chart of accounts (its governing regulation is 18 CFR § 141.51).

`compile_ferc_accounts.py` downloads each part from the eCFR versioner API, caches the XML under `$TMPDIR/ecfr_cache`, and writes `skills/pudl/assets/ferc{N}_accounts.json`.
Nothing is hand-edited; the generator prints a note for every judgement call it makes:

- an account listed twice in one chart (the first listing is kept),
- an account that the part defines by heading but that no chart list includes (placed beside the nearest lower account).

Part 101 and 201 charts are `<EXTRACT>` blocks of `<FP-n>` lines under `<HD1>`/`<HD2>` headings, Part 352 lists accounts as `<HD5>` headings plus one property table, and Part 367 has one section per account.
The parsing code for each shape is separate in the script.

```bash
pixi run python dev/skills/pudl/scripts/compile_ferc_accounts.py 1 2 6 60   # before the schedules
pixi run prek run pretty-format-json --files skills/pudl/assets/ferc*_accounts.json
pixi run pytest dev/skills/pudl/tests/test_ferc_accounts_integrity.py
```

Pass `--date YYYY-MM-DD` to compile a historical edition.
The compiler reuses the download helpers in `skills/pudl/scripts/fetch_ferc_account.py`.

## FERC account references

Compile the account files first: `compile_ferc_schedules.py` reads `ferc{1,2,6,60}_accounts.json` to classify every account reference it finds in a schedule's form text.

- A reference in the form's own chart goes in `ferc_accounts`; one in a chart the form can cite goes in `other_form_accounts[form]`.
    Forms 1 and 2 cite each other, Form 60 cites Forms 1 and 2 (Part 367's `500-598` and `800-894` use Part 101 and Part 201 accounts), and Form 6 cites none (`CITES` in the script).
- A sub-account (`117.1`) is part of its parent (`117`); the account files carry `parent` and `implied` parents so a reference to `117` resolves.
- A range is kept as a token while the text is parsed and resolved against a chart afterwards, to the accounts it contains.
    It never invents accounts the chart lacks, and a range with nothing in the form's own chart resolves in the first citable chart that has members.
- Text overrides in `ferc_schedule_text/fercN.json`:
    `extra_accounts` adds a reference the form text does not cite, `exclude_accounts` (`"account": "reason"`) removes one, and `other_form_accounts` (`{"1": ["183"]}`) assigns a shared number to another form's chart when the text alone cannot tell (Form 2's `(183)` line is the electric account).
- References no chart confirms are left out and written to `dev/skills/pudl/assets/ferc_unconfirmed_accounts.json`.
    `PENDING` in `tests/test_ferc_accounts_integrity.py` lists the reviewed ones (Form 2 `402.2`, Form 60 `409.4`).
    Fix each by hand, then remove it from `PENDING`; the test fails if the file and the list disagree.
