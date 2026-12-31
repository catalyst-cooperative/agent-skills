# PUDL Dev Maintainer Guide

This file is for repository maintainers only. It is not part of installed skill
content and should not be referenced from distributed skill docs.

## Scope

Use this guide when updating the pudl skill's test fixtures or regenerating the
offline descriptor sample used by `dev/skills/pudl/tests/`.

## Test fixtures

Two kinds of fixture back the pudl test suite:

- **FERC metadata** — the `ferc{1,2,6,60}_accounts.json` and
    `ferc{1,2,6,60,714}_schedules.json` indexes, and the JSON Schema
    for each kind (`ferc_accounts.schema.json`, `ferc_schedules.schema.json`), are
    compiled and published by the PUDL repository. The skill reads them from the descriptor cache, and the tests fetch
    them there through the `ferc_metadata` fixture and run the documented jq examples
    against them. `test_ferc_schemas.py` validates every index against its schema. To test against metadata PUDL has not yet published, set
    `PUDL_SKILL_LOCAL_DIR` to a directory that holds the files (for example
    `$PUDL_OUTPUT`); `fetch_descriptor.py` copies them from there.

- **`dev/skills/pudl/assets/pudl_parquet_datapackage_sample.json`** — a small,
    offline stand-in for the live, nightly-refreshed
    `pudl_parquet_datapackage.json` descriptor (~4.4 MB, never checked into the
    repo since it would be stale within a day). It backs the tests for the
    live-descriptor jq examples in `table-and-column-descriptions.md`,
    `units.md` and `source-metadata.md` — docstring/RST parsing, per-resource `sources`
    provenance, and the `unit_registry`.

- **FERC EQR descriptor** — `test_ferceqr_descriptor.py` has no checked-in fixture.
    It downloads `ferceqr/datapackage.json` through `plugins/catalyst-cooperative/skills/pudl/scripts/fetch_descriptor.py`
    into the per-user cache directory (`fetch_descriptor.py --print-dir`; reused for 24 hours) and checks the
    descriptor's shape, the jq snippets, and the column names documented in
    `ferc-eqr.md` against it, plus a few small live Parquet reads.
    Run it with `pixi run pytest dev/skills/pudl/tests/test_ferceqr_descriptor.py`.

## Regenerating the descriptor sample

The sample is extracted verbatim from a real descriptor by
`dev/skills/pudl/scripts/build_metadata_fixture.py` — field values are never
hand-invented, only the set of resources/sources/schema fields is narrowed.
Regenerate it whenever PUDL's upstream schema changes in a way the tests
depend on (a new field, a changed description, a `unit_registry` update):

```bash
pixi run python plugins/catalyst-cooperative/skills/pudl/scripts/fetch_descriptor.py pudl_parquet_datapackage.json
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
    artifact into distributed `plugins/catalyst-cooperative/skills/pudl/` content first.
- **Link check** — `test_skill_links.py` extracts every literal `docs.catalyst.coop` URL from `plugins/catalyst-cooperative/skills/pudl/` and asserts it returns 200.
    URLs with placeholders are skipped.
    It makes live requests, so a failure may mean the docs site moved a page or is temporarily down.
- **Version floors** — `test_data_access.py` asserts DuckDB 2+, the minimum documented in `skills/pudl/references/data-locations-and-setup.md`, and runs the DuckDB `CREATE SECRET` statement read directly from that file.
- **markitdown pin** — the venv fixture installs the version pinned in `references/blank-forms-and-instructions.md` on Python 3.14, the newest version markitdown supports (its dependencies lack wheels for newer releases).
