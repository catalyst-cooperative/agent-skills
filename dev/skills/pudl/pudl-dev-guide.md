# PUDL Dev Maintainer Guide

This file is for repository maintainers only. It is not part of installed skill
content and should not be referenced from distributed skill docs.

## Scope

Use this guide when updating the pudl skill's test fixtures or regenerating the
offline descriptor sample used by `dev/skills/pudl/tests/`.

## Test fixtures

Two kinds of fixture back the pudl test suite:

- **Published FERC indexes** — `ferc{1,2,6,60,714}_schedules.json` and
    `ferc{1,2,6,60}_accounts.json` are compiled, tested and published by the PUDL
    repository (see [FERC schedule and account metadata](#ferc-schedule-and-account-metadata)).
    The tests read them from the descriptor cache, where the `ferc_metadata` fixture in
    `conftest.py` puts them through `fetch_descriptor.py`, and run the documented jq
    examples against them.
    `test_ferc_schedules_integrity.py` checks their structure, that accounts resolve in
    the right chart and, when the gitignored descriptors cached by `fetch_descriptor.py`
    (see `--print-dir`) are present, that every table name exists.

- **`dev/skills/pudl/assets/pudl_parquet_datapackage_sample.json`** — a small,
    offline stand-in for the live, nightly-refreshed
    `pudl_parquet_datapackage.json` descriptor (~4.4 MB, never checked into the
    repo since it would be stale within a day). It backs the tests for the
    live-descriptor jq examples in the descriptions, units, joining and source-metadata references and
    — docstring/RST parsing, per-resource `sources`
    provenance, and the `unit_registry`.

- **FERC EQR descriptor** — `test_ferceqr_descriptor.py` has no checked-in fixture.
    It downloads `ferceqr/datapackage.json` through `skills/pudl/scripts/fetch_descriptor.py`
    into the per-user cache directory (`fetch_descriptor.py --print-dir`; reused for 24 hours) and checks the
    descriptor's shape, the jq snippets, and the column names documented in
    the data access references against it, plus a few small live Parquet reads.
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
- **Version floors** — `test_data_access.py` asserts DuckDB 2+ and Polars 2.2+, the minimums documented in `skills/pudl/references/data-locations-and-setup.md`, and runs the DuckDB `CREATE SECRET` statement read directly from that file.
- **markitdown pin** — the venv fixture installs the version pinned in `references/blank-forms-and-instructions.md` on Python 3.14, the newest version markitdown supports (its dependencies lack wheels for newer releases).

## FERC schedule and account metadata

The compiled indexes are not part of this repository.
PUDL's `compile_ferc_schedules` and `compile_ferc_accounts` scripts write them, and its deployment copies them to the root of every build's outputs (`ferc{N}_schedules.json` and `ferc{N}_accounts.json`, next to `pudl_parquet_datapackage.json`).
Change the compilers, their inputs and their tests there, not here.

To run the suite against files PUDL has not published yet, point `PUDL_SKILL_LOCAL_DIR` at a directory that holds them, such as a local `$PUDL_OUTPUT`:

```bash
PUDL_SKILL_LOCAL_DIR=$PUDL_OUTPUT pixi run test-pudl
```

`fetch_descriptor.py` copies the nine files from that directory into the cache instead of downloading them, and never writes to it.
Without the variable the `ferc_metadata` fixture downloads them from the nightly build, and the FERC tests fail with a message naming the file until PUDL publishes them.

## Running an eval headlessly

`scripts/run_eval.py` runs one prompt from `evals/evals.json` through Claude Code (`--harness claude`) or the Pi coding agent (`--harness pi`) in a scratch project, and records which skills and reference files the agent read, the web pages it fetched, token totals (with reasoning tokens where the harness reports them), time, tool-call counts, errors, and the final answer.
The two harnesses produce the same summary fields, so their runs can be compared directly.

- `--skills-dir` installs the `datapackage` and `pudl` skills from that directory, which is the "with skills" arm. Leave it out for the "without skills" arm.
    Point it at a `git archive <rev> skills` checkout to compare revisions.
- `--model` and `--thinking` pick the model and its thinking level. For Pi the model is `provider/id`, as in `omlx/Qwen4-35B-A3B-oQ8e-mtp`, and the level is one of Pi's thinking levels. For Claude Code the level is passed as `--effort`.
- `--local-metadata-dir` sets `PUDL_SKILL_LOCAL_DIR` in the "with skills" arm only, for metadata that PUDL has not published yet.
- Pi runs use the `pi-web-access` package for web access, in retrieval-only mode so that it makes no model calls of its own. Claude Code gets `WebFetch`.
    Install the package once with `pi install npm:pi-web-access`.
- Web search is off in both arms by default, so that an agent cannot find the skill content itself on the web. Page fetching stays on. Pass `--web-search` to turn search on.
- On macOS each run executes under `sandbox-exec`, which hides the home directory, `/tmp` and mounted volumes except for what the harness needs and the scratch project, and hides the user's own skills and session history. Pass `--no-sandbox` to disable it.
- `scripts/compare_evals.py <results-dir>` prints a markdown table with one row per saved run.
- Repeat each run, because single runs vary by tens of percent:

```bash
pixi run python dev/skills/pudl/scripts/run_eval.py \
    --harness pi --model inference.coop/deepseek-flash-green --thinking medium \
    --skills-dir skills --local-metadata-dir $PUDL_OUTPUT \
    --eval-id 3 --run 1 --out /tmp/evalbed/results
pixi run python dev/skills/pudl/scripts/compare_evals.py /tmp/evalbed/results
```

Run `python scripts/fetch_descriptor.py` once first so every run reads the same warm descriptor cache.
`dev/tests/test_reference_structure.py` keeps each reference short, linked from the `SKILL.md` routing table, and opened by a "Use this when" section.
