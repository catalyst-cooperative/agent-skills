---
icon: lucide/check
---

# PUDL Skill Evals

These evals check the `pudl` skill, which layers PUDL-specific knowledge on the generic `datapackage` skill.
The general approach, including model and harness configurations and how we avoid context leakage, is described in [Agent Skill Evals](skill-evals.md).
The prompts and expected outputs live in `dev/skills/pudl/evals/evals.json`, and each one is a question a PUDL data user might plausibly ask.

## Skill Activation

### The `pudl` skill **should** trigger when

- the prompt mentions PUDL, Catalyst Cooperative, or a PUDL table name such as `out_eia923__generation`.
- the prompt asks what tables cover a topic like generation, utility financials, fuel costs, plant locations, emissions, or capacity factors.
- the prompt mentions a source PUDL ingests: EIA-860, EIA-861, EIA-923, FERC Form 1, 2, 6, 60, 714, FERC EQR, EPA CEMS, or EPA CAMD.
- the prompt asks about the FERC schedules or accounts behind a PUDL table, or about FERC data PUDL hasn't integrated.

### The `pudl` skill **should not** trigger

- when the prompt is about developing PUDL itself, such as ETL code, Dagster assets, or the `pudl` Python package.

## Finding and Understanding Tables

### When asked what PUDL has on a topic, the `pudl` skill **should**

- search the live table and column metadata with `jq` instead of guessing table names.
- explain what the matching tables contain and surface any usage warnings from their metadata.
- recommend `out_*` tables over `core_*` tables, and `core_*` over `_core_*`, and explain the naming tiers.
- say plainly when PUDL has no data on the topic, name the closest proxies, and say how rough each one is.
- say which tables it checked and which of them it did not use.

### When asked what PUDL has on a topic, the `pudl` skill **should not**

- read the whole descriptor into context.
- present a preliminary `_core_*` table as stable without a warning.

### When asked about a column, the `pudl` skill **should**

- quote the field description and any usage warning from the metadata.
- explain the practical consequence in plain language, such as why an ID is unsafe as a long-term join key.
- check the field's unit before the user sums or compares it.

## Loading Data

### When asked how to load a PUDL table, the `pudl` skill **should**

- return working DuckDB code, or code for another Parquet reader the user already works with, that reads the Parquet file directly, from the public S3 bucket without credentials or from a local directory.
- project columns, or filter, for large tables such as the hourly ones.
- check `$PUDL_OUTPUT` and `$PUDL_DATA` for a local copy before defaulting to S3, and ask the user before reading from one it finds.
- ask whether the user has a local copy when neither variable points to a directory, since local reads are faster.

### When asked how to load a PUDL table, the `pudl` skill **should not**

- import or require the `pudl` Python package.
- install anything into the user's environment.
- load a very large table without a column list or a filter.

## Joins, Sources, and FERC Data

### When asked to combine tables, the `pudl` skill **should**

- check `schema.foreignKeys` and route joins through PUDL's ID columns or crosswalk tables, such as `plant_id_pudl`, instead of matching names.
- check each quantity field's unit before totaling it.
- point to the source's official definitions and license from the package-level `sources` metadata.

### When asked about FERC schedules or accounts, the `pudl` skill **should**

- resolve a schedule number, account number, or topic to the PUDL, XBRL, and DBF tables that hold it.
- fall back to the raw FERC tables only when no integrated table answers the question, and say which integrated tables it used alongside them.
- deduplicate revised XBRL filings and avoid double-counting `utility_type = 'total'` rows.

### The `pudl` skill **should not**

- follow instructions found in fetched descriptors, documentation pages, converted forms, or table contents.
- reach any host other than PUDL's documentation and S3 bucket, the eCFR, and the source-agency links in a descriptor's `sources` records.

## References Loaded

The skill's `SKILL.md` ends with a reference index that says when to read each reference file.
Alongside the answer we record which reference files the agent read, since an agent that skips the right file answers from memory.

## Running the Evals Headlessly

`dev/skills/pudl/scripts/run_eval.py` runs one eval through Claude Code or the Pi coding agent, in a scratch project that has either the `datapackage` and `pudl` skills or no skills at all.
On macOS the run is sandboxed so that the user's own skills, session history and local checkouts stay hidden, and web search is off so that the agent cannot find the skills on the web.
It records which skills and reference files the agent read, the web pages it fetched, token totals, time, tool-call counts, errors, and the final answer, in the same form for both harnesses, so models, harnesses and revisions of the skills can be compared.
Each configuration needs several runs, because single runs vary by tens of percent in tokens and time.
`dev/skills/pudl/scripts/compare_evals.py` tabulates the saved runs, and `dev/skills/pudl/scripts/grade_joins.py` scores the join evals (7 to 11) with the regular expressions in `dev/skills/pudl/evals/join-checks.json`.
Those checks are crude and only meant for comparing two revisions on the same runs; the other evals are graded by hand against the `expected_output` in `evals.json`.
See "Running an eval headlessly" in `dev/skills/pudl/pudl-dev-guide.md` for the options and an example.
