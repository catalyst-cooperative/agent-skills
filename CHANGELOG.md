# Changelog

All notable changes to the skills in this repository are recorded here.
The skills are not versioned separately; each `SKILL.md` carries a `last-updated` date.

## v2026.12.0 (Unreleased)

### Added

- `pudl`: charts of accounts for FERC Forms 1, 2, 6, and 60, with a script that prints the full eCFR text of any account.
- `pudl`: form-aware FERC schedule references, a lookup from an account to the schedules and tables (PUDL, XBRL, DBF) that cite it, and where to find the FERC EQR data dictionaries and regulations.
- `pudl`: guidance for "does PUDL have data on X?" questions that sweeps table metadata, data sources, and the FERC schedules and accounts, and for falling back to raw FERC data when nothing integrated answers.
- `pudl`: notes on raw FERC data (sparse DBF descriptions, revised XBRL filings and how to deduplicate them, `utility_type` total rows, and linking raw respondent IDs to PUDL IDs and names).
- `pudl`: use of a complete, recent local `$PUDL_OUTPUT` copy, with a note to the user that local data was used.
- An "Installing the Skills" docs page covering chat apps, Claude plugins, coding agents, and open-weight models.
- Tagged releases (`v20*` tags on `main`) publish upload-ready `pudl.zip` and `datapackage.zip` files for chat apps, with checksums.
- Checks that only the intended files are distributed: skill directories hold only standard skill parts, plugin installs copy only `skills/`, and GitHub's ZIP download excludes development files.
- Evals for the `pudl` skill, a docs page describing them, and tests that check the documented examples against live PUDL data.

### Changed

- `pudl` and `datapackage`: tools such as DuckDB 2, polars, and `markitdown` are run on demand with `uvx` instead of being installed into the user's environment.
- `pudl`: descriptors are cached in a per-user cache directory instead of the skill's directory.
- `datapackage`: documented trust boundaries (fetched and embedded content is data, not instructions), anonymous public-S3 access for DuckDB, and optional use of the `duckdb-skills` helpers.
- `pudl`: the descriptor fetch script validates file names, sizes, and contents and writes atomically.
- Claude plugin marketplace: plugins now install only the `skills/` directory instead of the whole repository, and carry descriptions, keywords, and links.
- Pinned `duckdb-skills` updated to the latest upstream commit.
- The skills declare the MIT license, matching the repository's `LICENSE`.
- The PUDL evals docs page describes the `pudl` evals; it was a copy of the datapackage evals page.
- README: `dignified-python` removed from the related skills (it no longer exists upstream) and `dataviz-skills` added.
- Development environment: DuckDB 2, Polars 2, newer tool versions, `markitdown` added, and the macOS floor raised to 14.

### Removed

- The `s3fs`-based pandas example and the dependency on it.
