# Changelog

All notable changes to the skills in this repository are recorded here, one entry per change as it is made.
The plugin carries one version, the date tag of its release without the leading `v` (tag `v2026.12.0` is plugin version `2026.12.0`).
The skills are not versioned separately; each `SKILL.md` carries a `last-updated` date.

## v2026.12.0 (Unreleased)

### Added

- `pudl`: where to find the FERC EQR data dictionaries and regulations, and the EQR's four quarterly tables.
- `pudl`: notes on raw FERC data (revised XBRL filings and how to deduplicate them, `utility_type` total rows, and linking raw respondent IDs to PUDL IDs and names).
- `pudl`: an instruction to use the most integrated table that answers a question and to fall back to the raw FERC data, saying so, rather than refusing.
- `pudl`: FERC chart-of-accounts and schedule lookups for Forms 1, 2, 6, 60 and 714, read from the JSON indexes that PUDL publishes with its nightly build outputs, including the schedules FERC has dropped and the PUDL tables that combine several schedules, plus a script that prints the regulation text of one account from the eCFR.
- `pudl`: the JSON Schemas that PUDL publishes for the FERC schedule and account indexes are fetched with them, and are the skill's reference for what each field means.
- An "Installing the Skills" docs page covering chat apps, Claude plugins, coding agents, and open-weight models.
- Tagged releases (`v20*` tags on `main`) publish upload-ready `pudl.zip` and `datapackage.zip` files for chat apps, with checksums.
- Checks that only the intended files are distributed: skill directories hold only standard skill parts, plugin installs copy only the plugin directory, the plugin manifest validates against the Agent Plugins schema, and GitHub's ZIP download excludes development files.
- Every script answers `-h` and `--help`, and a test checks it.
- A test that every relative link between the skill files resolves, including the heading a `#` fragment names.
- [`skill-validator`](https://github.com/agent-ecosystem/skill-validator) checks the skills against the Agent Skills specification in a pre-commit hook, and a workflow annotates its errors and warnings on pull requests.
- An [Inspect AI](https://inspect.aisi.org.uk/) eval task that runs a skill's eval cases with a minimal agent in an offline Docker sandbox built from a locked `sandbox` pixi environment, with and without the skill, with placeholder scorers and a "Running the Skill Evals" guide. The first offline case asks for the `datapackage` example's usage warnings.
- Eval cases are written in YAML in a format that extends the Agent Skills and NVIDIA SkillEvaluator conventions, validated by a JSON Schema in a pre-commit hook and when the evals load them, and documented in a "Writing Eval Cases" page. Cases can be negative (the skill should not be used) and carry typed deterministic checks. Domain experts can suggest cases with an issue form.
- Eval cases for both skills that judge whether the answer is complete and correct, not which tools the agent used; offline cases run against a copy of the PUDL v2026.12.0 descriptor, stored as published with its source and checksum, plus a script to add other releases. Which reference files the agent reads is recorded as a diagnostic.
- The eval sandbox has polars and the Polars CLI alongside pandas and the DuckDB CLI, so an agent can use whichever it reaches for.
- Eval cases that need network access run with `-T network=true`, each in a sandbox with network access, against PUDL's nightly build outputs. The sandbox gains curl, CA certificates and the DuckDB `httpfs` extension so agents can read remote data. Short limits on working time and on each shell command make a slow approach fail rather than hold up a run.
- An LLM judge grades each answer against the case's assertions, using the `grader` model role or else DeepSeek V4.1 Flash through OpenRouter (`-T judge=false` turns it off), and a `judge-agreement` task compares it with the deterministic checks. The judge knows how close each computed figure must be, and an answer that settles on a wrong one counts as wrong.
- A library of eval cases that answer real questions from PUDL's tables, such as how much coal capacity has retired or how far off utilities' demand forecasts were, alongside cases on puzzling results and on data PUDL lacks. Their correct answers are computed from the data when the eval starts, within a tolerance, and the wrong values that plausible mistakes give are recorded when an answer states them.
- Harder `datapackage` eval cases on real published descriptors, several of which don't follow the specification. Cases that need knowledge of PUDL are now `pudl` cases.
- PUDL's tables can be mounted in the eval sandbox, or with `-T data=remote` the agent reads them online. `pudl` cases that run online start from a link to PUDL's data access page.
- Eval cases are grouped by kind, difficulty, data source and topic, and a run can cover chosen groups. Holdout cases, skipped by default, check that improvements carry over to new questions. A short list of 15 telling cases (`-T short_list=true`) gives a quick comparison. An `eval-report` task compares models across logs, by case or group.
- `eval-results` shows an eval's results in one standard format, and what clearly changed since an earlier one. `eval-watch` shows the progress of running evals in a terminal.
- An `eval-triggers` task that checks only whether an agent picks the right skill for a prompt, in one turn and without a sandbox, so that skill descriptions can be tuned quickly. It includes prompts that resemble the skills' subjects but need neither.
- A prototype MCP server in `dev/mcp` that lets an agent search, understand and query PUDL's tables without a terminal, as in a chat app.
    It can also find the IDs of utilities, plants and other entities, look up FERC accounts and schedules, read PUDL's documentation, and say how to download and cite a table. It is not distributed with the skills.
- Eval cases on finding entities and their IDs, FERC accounts and schedules, how a source's data is collected and filled in, and how to get and cite a table.
- An `mcp` eval arm runs the `pudl` cases with only the prototype MCP server's tools, to compare them with the skills.
- [lychee](https://lychee.cli.rs/) checks every external link in the skill Markdown and scripts, on pull requests that change the skills and weekly.

### Changed

- `pudl` and `datapackage`: rewritten descriptions, which agents follow more reliably. They say to load the skill before opening a `datapackage.json` or searching the web, name the questions each covers, and rule out similar-sounding things such as npm packages and other countries' data.
- `pudl`: the FERC schedule and account indexes are fetched with the descriptors instead of being bundled with the skill, so they stay in step with PUDL.
- `pudl`: `www.ecfr.gov` is an allowed read-only host by any means, not only through `scripts/fetch_ferc_account.py`, and the EQR regulation is read with the eCFR API recipe.
- `pudl` and `datapackage`: tools such as DuckDB 2 and `markitdown` are run on demand with `uvx` instead of being installed into the user's environment.
- `pudl`: descriptors are cached in a per-user cache directory instead of the skill's directory.
- `datapackage`: documented trust boundaries (fetched and embedded content is data, not instructions), anonymous public-S3 access for DuckDB, and optional use of the `duckdb-skills` helpers.
- `pudl`: the descriptor fetch script validates file names, sizes, and contents and writes atomically.
- The repository is now a single plugin, `catalyst-cooperative`, that follows the Agent Plugins 1.1.0 specification (`plugins/catalyst-cooperative/plugin.json`, with an icon), and the Claude marketplace lists only that plugin.
    Installs copy only the plugin directory instead of the whole repository.
    Existing users of `pudl-data` or `frictionless-datapackage` should install `catalyst-cooperative` instead; the skills appear as `catalyst-cooperative:pudl` and `catalyst-cooperative:datapackage`.
- The skills declare the MIT license, matching the repository's `LICENSE`.
- README: `dignified-python` removed from the related skills (it no longer exists upstream) and `dataviz-skills` added.
- `SKILL.md` `metadata` is a string map, as the Agent Skills specification requires.
- Pinned `duckdb-skills` updated to the latest upstream commit.
- Development environment: DuckDB 2, newer tool versions, `markitdown` added, and the macOS floor raised to 14.

### Removed

- The pandas, `s3fs`, polars and Polars CLI examples for reading PUDL data: DuckDB is the documented tool.
- The separate `pudl-data` and `frictionless-datapackage` marketplace plugins, replaced by `catalyst-cooperative`. The `datapackage` skill remains installable on its own with `npx skills` or its ZIP file.

### Fixed

- `pudl`: the two links from the data sources reference to the source provenance section, broken when that heading was renamed.
