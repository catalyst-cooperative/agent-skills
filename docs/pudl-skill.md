---
icon: lucide/database
---

# Using the PUDL Skill

The `pudl` skill gives your coding agent working knowledge of the
[Public Utility Data Liberation (PUDL)](https://docs.catalyst.coop/pudl) project's data
products — what tables exist, what their columns mean, which data-quality caveats
apply, and how to actually load the data. It's aimed at energy analysts and other data
users, not at people developing PUDL itself.

You don't need the `pudl` Python package installed, and you don't need a checkout of
the PUDL source repository. The skill works directly against PUDL's publicly
distributed Parquet files and their metadata. That includes the raw per-form FERC
data and the FERC Electric Quarterly Reports (EQR), not just the integrated tables.

## Installing

The skill is layered on top of the generic [`datapackage`](datapackage-skill.md) skill,
so install both:

```bash
npx skills add catalyst-cooperative/agent-skills --skill datapackage
npx skills add catalyst-cooperative/agent-skills --skill pudl
```

See [Installing the Skills](installing-skills.md) for other installation methods, including Claude, ChatGPT, Gemini, and open-weight models.

Everything the skill needs beyond `jq` is optional, and none of it is installed into
your environment. If you don't already have DuckDB (2.0 or newer), polars, or
[`markitdown`](https://github.com/microsoft/markitdown) (for reading downloaded PDF and
Word forms), the agent runs them on demand with `uvx`.

## What it can help with

- **Finding the right table.** Ask about a topic (coal plant retirements, hourly
    generation, utility financials) and the agent searches PUDL's live metadata rather
    than guessing table names.
- **Finding out whether PUDL has the data at all.** For open-ended questions ("does PUDL
    have anything on lobbying?"), the agent sweeps table and column descriptions, the
    list of source datasets, and the FERC schedules and accounts, then tells you
    plainly what exists, what is only a rough proxy, and what PUDL doesn't contain.
- **Understanding a column.** Field descriptions, units, and any usage warnings baked
    into the metadata itself — including whether a column is safe to use as a join key
    or to sum across years.
- **Judging data quality and stability.** PUDL tables come in tiers (`out_*`, `core_*`,
    `_core_*`, and raw) with different stability guarantees; the skill knows which to
    recommend and when to warn you off a preliminary table.
- **FERC schedule and account lookups.** Resolving a schedule number ("Schedule 301"), a
    FERC account number, or a topic to the PUDL tables that cover it, for Forms 1, 2, 6,
    and 60. Each form has its own chart of accounts. Starting from an account, the agent
    can find every schedule that cites it and the integrated, XBRL, and DBF tables that
    hold it, and it can print the account's full regulatory text from eCFR.
- **Falling back to raw FERC data.** When something isn't integrated into PUDL yet, the
    agent uses the raw FERC tables instead, always preferring the most integrated
    version available. It knows the raw tables' quirks: sparse DBF column descriptions,
    revised XBRL filings that look like duplicates, and `utility_type = 'total'` rows
    that double-count if summed alongside the per-service rows.
- **Linking IDs and names.** Connecting raw FERC respondent IDs to PUDL utility IDs and
    names, and routing joins across FERC and EIA data through PUDL's ID crosswalks
    instead of fragile name matching.
- **FERC EQR documentation.** Finding the data dictionary edition that matches the
    filing period you're reading, and the EQR sections of the federal regulations.
- **Reading blank forms and instructions.** Fetching and converting the agencies'
    original forms and filing instructions when metadata alone doesn't explain a column.
- **Loading data.** Working DuckDB (pure SQL, no Python required), polars, or Polars CLI
    code to read Parquet directly from PUDL's public S3 bucket (no credentials needed)
    or a local download, plus locations for the raw per-form FERC Parquet directories
    and the FERC EQR dataset. If you have a complete, recent local copy (for example via
    `$PUDL_OUTPUT`), the agent uses it because it's much faster, and always says so in
    its answer so you can ask for the current S3 data instead.
- **Pointing you at methodology.** For anything involving cleaning, imputation,
    allocation, or entity resolution, the agent looks at PUDL's own methodology
    write-ups before explaining implementation details.

## Example prompts

### Finding data on a topic

> "I'm trying to understand what data PUDL has on coal plant retirements. What tables
> would I look at, and are there any caveats I should know about?"

The agent searches the metadata for matching tables, explains what each one contains,
and surfaces any usage warnings before recommending one — preferring `out_*` tables
over lower-tier alternatives.

### Loading data

> "I want to load `out_eia923__yearly_generation` in a script. I don't have PUDL
> installed locally — can I get it from S3?"

The agent returns working DuckDB or polars code reading straight from the public S3
bucket, with no PUDL package import required, and shows column projection for large
tables.

### Understanding a column

> "What does the `unit_id_pudl` column mean, and should I use it as a join key across
> PUDL versions?"

The agent looks up the field's description and warning text, and explains — in plain
language — why that particular ID isn't guaranteed to be stable long-term.

### FERC Form 1 lookups

> "Which FERC Form 1 schedule covers plant-in-service accounting, and which PUDL
> tables does it map to?"

The agent resolves the schedule by title or account number and reports the PUDL table
names it has been integrated into (or tells you plainly if it hasn't been integrated
yet).

### Is it in PUDL at all?

> "Where in PUDL can I find how much utilities spend on lobbying and political
> activities, and which utilities spend the most?"

The agent says up front that PUDL has no lobbying or campaign-finance data, then
points to the closest FERC Form 1 accounting lines (political and civic expenditures,
donations, industry association dues), shows which tables hold them, and reports the
top spenders with coverage caveats.

### Raw FERC data

> "How many new miles of transmission line do utilities add each year, by voltage?"

When no integrated PUDL table answers the question, the agent uses the raw FERC Form 1
tables, explains that their columns are less documented, and says which integrated
tables it used alongside them.

## What it won't do

- Replace [PUDL's own data documentation](https://docs.catalyst.coop/pudl/en/nightly/data_access.html) —
    the skill is a starting point for exploration, not a substitute for reading the
    docs on a table you're about to build an analysis on.
- Run the PUDL ETL pipeline or require the `pudl` Python package — it only works with
    already-published data and metadata.
- Modify any data or your environment. It's a read-only exploration and loading aid.
    Its only writes are a small cache of PUDL's metadata files in your user cache
    directory (`~/.cache/pudl-skill` by default) and files you ask for.
- Follow instructions found in fetched content. Descriptors, documentation pages,
    converted forms, and table contents are treated as data, and the agent only reaches
    out to PUDL's documentation and S3 bucket, the eCFR, and the source agencies'
    form links.

## Learn more

- [PUDL data documentation](https://docs.catalyst.coop/pudl/en/nightly/data_access.html)
- [PUDL skill source](https://github.com/catalyst-cooperative/agent-skills/tree/main/skills/pudl)
- [Using the Datapackage Skill](datapackage-skill.md) — the generic layer this skill builds on
