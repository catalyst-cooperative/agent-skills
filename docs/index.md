---
icon: lucide/book-open
---

# Clanker Skills

This repository contains shareable [agent skills](https://agentskills.io) developed by [Catalyst Cooperative](https://catalyst.coop), packaged as one [Agent Plugin](https://agent-plugins.org), `catalyst-cooperative`.
Skills selectively provide context to coding agents, giving them specialized knowledge and workflows.
This repository is aimed at the PUDL maintainers who are developing these skills for use by the public.
To install one of the skills below on your system, use [`npx skills`](https://www.npmjs.com/package/skills).
For example:

```bash
npx skills add catalyst-cooperative/agent-skills --skill <skill-name>
```

See [Installing the Skills](installing-skills.md) for instructions for Claude, ChatGPT, Gemini, coding agents like Codex and OpenCode, and open-weight models.

Many other agent skills can be found on [skills.sh](https://skills.sh/)

## Available skills

### datapackage

Explore and query any dataset described by a [Frictionless Data Package](https://datapackage.org/) descriptor (`datapackage.json`).
Covers schema inspection, validation, metadata querying with `jq`, and reading data from CSV, Parquet, DuckDB, and SQLite backends.

Useful for any agent working with tabular datasets that follow the Frictionless spec — not just PUDL.
See [Using the Datapackage Skill](datapackage-skill.md) for installation instructions and example prompts.

### pudl

Guides your agent through [PUDL](https://github.com/catalyst-cooperative/pudl) metadata for interactive exploration.
Can be used to query and load the referenced data into dataframes in a Jupyter or Marimo note.
Covers discovering which tables exist, understanding column meanings and caveats, and loading data from S3 or a local PUDL download.
It also knows the FERC schedules and charts of accounts, the raw FERC data PUDL hasn't integrated yet, and the FERC EQR.
For human-readable PUDL data documentation, see the [PUDL Data Documentation](https://docs.catalyst.coop/pudl/en/latest/data/index.html).

Aimed at energy analysts and data users who want to work with PUDL open data products.
See [Using the PUDL Skill](pudl-skill.md) for installation instructions and example prompts.

## Installing skills for development

A number of repository level skills intended for use in development in this repo are specified in `skills-lock.json`.
They can be installed into `.agents/skills/` using:

```bash
pixi run install-skills
```

Agent harnesses that support the skills spec (Claude Code, Gemini CLI, etc.) will pick them up automatically from that directory.
Claude should pick them up from the symlink at `.claude/skills` which points at `.agents/skills`.

## Agent sandbox

The repository includes a containerized development sandbox that lets coding agents run with full, unrestricted access — safely isolated from your host system.
See the [Agent Sandbox](agent-sandbox.md) page for setup instructions.
