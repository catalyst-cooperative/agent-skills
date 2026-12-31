#!/usr/bin/env python3
"""Prototype MCP server for finding, understanding and querying PUDL's data.

It gives an agent nine read-only tools, so that people using a chat app can
work with PUDL without a terminal. Run it for a local client, which starts it
and talks to it over standard input and output::

    pixi run -e mcp pudl-mcp --data <directory of PUDL's Parquet files>

Without ``--data`` it reads PUDL's nightly build from S3. With ``--http`` it
listens on a local port instead. It has no authentication or rate limits, so
don't expose that port to the internet.
"""

import argparse
import os
import re
from datetime import date, datetime
from typing import Annotated, Any, Literal

from catalog import Catalog, Column, Table, flat, tokens, unfinished_year
from database import (
    DESCRIPTOR,
    NIGHTLY,
    Database,
    QueryError,
    identifier,
    read_descriptor,
)
from entities import KINDS, UNITS, Directory, Entity
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware
from ferc import NIGHTLY_URL, FercIndex, raw_files, schedule_name
from guides import GUIDES, citation, locations, read_guide, s3_setup
from mcp.types import TextContent
from pydantic import Field

from docs import Docs

# Also in the query tool's description, as some clients ignore a server's instructions.
ANSWERING = """\
In your answer, give the figures with their units and dates, name the tables they \
came from, say how you worked them out, including the rows you left out or chose \
between, and pass on any warning that could affect the result."""

INSTRUCTIONS = f"""\
PUDL is open data on the US energy system, mostly from EIA, FERC and EPA: power \
plants, generation, fuel, emissions, prices, demand and utility finances. To answer \
a question, find tables with search_pudl, read about them with describe_table, check \
the values in their categories with column_values, then use query. Before joining \
tables, or if a table or a value is confusing, see read_guide. If a question names a \
company, plant or place, get its IDs with find_entity first. {ANSWERING}"""

# The start of a link to PUDL's nightly build or its documentation.
NIGHTLY_LINK = re.compile(
    r"(pudl\.catalyst\.coop/|docs\.catalyst\.coop/pudl/en/)nightly"
)

# Limits on how much one tool call can put in the model's context.
MAX_ROWS = 200
MAX_CELL = 200
MAX_OUTPUT = 20_000
LISTED_VALUES = 20
FULL_DESCRIPTIONS = 60

QUERY = f"""\
Run read-only SQL (DuckDB) on PUDL's tables.

Aggregate in SQL rather than fetching many rows. Annual tables usually date each \
year January 1. The result repeats the warnings for the tables used: check that the \
query respects them before relying on the numbers. {ANSWERING}"""

READ_ONLY = {"readOnlyHint": True, "openWorldHint": False}

Topic = Literal[tuple(GUIDES)]  # type: ignore[valid-type]
EntityKind = Literal[(*KINDS, *UNITS, "code")]  # type: ignore[valid-type]
Form = Literal["1", "2", "6", "60", "714"]

# The most of an account's regulatory text to show.
MAX_DEFINITION = 4_000

TableName = Annotated[
    str, Field(description="Exact table name, such as out_eia__yearly_generators")
]


def bullets(items: list[str]) -> str:
    """A Markdown list."""
    return "\n".join(f"- {item}" for item in items)


def shorten(text: str, limit: int) -> str:
    """The text, cut to a length if need be."""
    return text if len(text) <= limit else text[: limit - 3].rstrip() + "..."


def show(value: Any) -> str:
    """A value as it should appear in a table cell."""
    if value is None:
        return "NULL"
    if isinstance(value, float):
        return f"{value:.10g}"
    if isinstance(value, datetime) and value.time().isoformat() == "00:00:00":
        return value.date().isoformat()
    text = value.isoformat() if isinstance(value, (date, datetime)) else str(value)
    return shorten(text.replace("|", "\\|").replace("\n", " "), MAX_CELL)


def markdown_table(columns: list[str], rows: list[tuple[Any, ...]]) -> tuple[str, int]:
    """The rows as a Markdown table, and how many of them fit."""
    lines = [f"| {' | '.join(columns)} |", f"|{' --- |' * len(columns)}"]
    size = sum(map(len, lines))
    for row in rows:
        line = f"| {' | '.join(map(show, row))} |"
        size += len(line) + 1
        if size > MAX_OUTPUT:
            break
        lines.append(line)
    return "\n".join(lines), len(lines) - 2


def describe_column(column: Column, limit: int) -> str:
    """One line about a column."""
    unit = f", {column.unit}" if column.unit else ""
    line = f"{column.name} ({column.type}{unit}): {shorten(column.description, limit)}"
    # Many descriptions already list the allowed values.
    if column.values and not all(v in line for v in column.values):
        listed = ", ".join(column.values[:LISTED_VALUES])
        more = len(column.values) - LISTED_VALUES
        line += f" Values: {listed}" + (f" and {more} more" if more > 0 else "")
    if column.codes:
        line += f" Join to {column.codes} for what each code means."
    return line


def describe_entity(entity: Entity, made_by_pudl: frozenset[str]) -> str:
    """One line about an entity, with the IDs that only PUDL uses set apart."""
    name, *others = entity.names or ("(no name)",)
    about = ", ".join(part for part in (entity.state, entity.note) if part)
    official, own = [
        "; ".join(
            f"{key} = {', '.join(values)}"
            for key, values in entity.ids.items()
            if (key in made_by_pudl) is internal
        )
        for internal in (False, True)
    ]
    ids = ". ".join(filter(None, [official, own and f"PUDL's own numbers: {own}"]))
    also = f" Also called: {'; '.join(others[:6])}." if others else ""
    return f"{name}{f' ({about})' if about else ''}: {ids}.{also}"


def license_line(entry: dict[str, Any]) -> str:
    """A license's title, name and address."""
    return f"{entry['title']} ({entry['name']}), {entry['path']}"


class PinnedLinks(Middleware):
    """Make every link to PUDL's nightly build one to a release instead."""

    def __init__(self, release: str) -> None:
        """Link to this release."""
        self.release = release

    async def on_call_tool(self, context: Any, call_next: Any) -> Any:
        """Change the links in a tool's result."""
        result = await call_next(context)
        for block in result.content:
            if isinstance(block, TextContent):
                block.text = NIGHTLY_LINK.sub(rf"\g<1>{self.release}", block.text)
        return result


def build_server(
    source: str = NIGHTLY,
    release: str = "nightly",
    today: date | None = None,
    **limits: Any,
) -> FastMCP:
    """The server, for the tables in a local directory or under an S3 prefix.

    ``release`` is which version of PUDL to link to and read documentation from.
    ``today`` replaces the current date in SQL, to repeat work as of that day.
    """
    catalog = Catalog.from_json(read_descriptor(source))
    database = Database(source, catalog, today=today, **limits)
    directory = Directory(database, catalog)
    ferc = FercIndex(source, today)
    docs = Docs(catalog, release)
    made_by_pudl = catalog.made_by_pudl()
    server = FastMCP("PUDL", instructions=INSTRUCTIONS)
    if release != "nightly":
        server.add_middleware(PinnedLinks(release))

    def find(name: str) -> Table:
        table = catalog.tables.get(name)
        if table is None:
            raise ToolError(
                f"There is no table named {name}. Similar tables: "
                f"{', '.join(catalog.similar(name)) or 'none'}."
            )
        return table

    def find_column(table: Table, name: str) -> Column:
        column = table.column(name)
        if column is None:
            names = ", ".join(c.name for c in table.columns)
            raise ToolError(f"{table.name} has no column {name}. It has: {names}.")
        return column

    def run(sql: str, max_rows: int = MAX_ROWS) -> Any:
        try:
            return database.run(sql, max_rows)
        except QueryError as error:
            raise ToolError(str(error)) from error

    @server.tool(annotations=READ_ONLY, output_schema=None)
    def search_pudl(
        query: Annotated[
            str,
            Field(
                description="Words for the topic, data source or measure, such as "
                "'EIA-861 net metering capacity by state'"
            ),
        ],
        limit: Annotated[int, Field(ge=1, le=25)] = 8,
    ) -> str:
        """Find PUDL tables about a topic, with the columns that match it.

        PUDL covers the US energy system: power plants, generators, generation,
        fuel, emissions, electricity sales and prices, demand, reliability, and
        utility finances. If nothing fits, try other words. A price or a rate may
        have no column of its own, so also search for the amounts it is made of.
        """
        found = catalog.search(query, limit)
        if not found:
            return "No tables match. Try other or fewer words."
        entries = []
        for table, columns in found:
            names = ", ".join(column.name for column in columns[:8])
            entries.append(
                f"{table.name}: {table.summary}"
                + (f" {table.use}" if table.use else "")
                + (f" Latest data: {table.latest}." if table.latest else "")
                + (f" Matching columns: {names}." if names else "")
            )
        return (
            f"{len(found)} of {len(catalog.tables)} tables, best match first. Names "
            "starting with out_ are the easiest to use; core_ tables are normalized; "
            f"_core_ tables are not fully cleaned.\n\n{bullets(entries)}"
        )

    @server.tool(annotations=READ_ONLY, output_schema=None)
    def describe_table(
        table: TableName,
        columns_about: Annotated[
            str | None,
            Field(
                description="Only show columns matching these words, and those that "
                "identify a row"
            ),
        ] = None,
    ) -> str:
        """Explain a table before using it.

        Gives what each row is, the dates covered, usage warnings, links to other
        tables, and every column's meaning, unit and allowed values.
        """
        entry = find(table)
        try:
            rows, first, last = database.coverage(entry)
        except QueryError as error:
            raise ToolError(str(error)) from error
        coverage = f"{rows:,} rows"
        if first and last:
            coverage += f", {entry.time_column} from {first} to {last}"
        cautions = [
            *unfinished_year(entry, last, today or date.today()),
            *entry.cautions(),
        ]
        columns = matches = list(entry.columns)
        if columns_about:
            from_words = set(columns_about.replace(",", " ").split())
            matches = [c for c in columns if c.name in from_words] or (
                catalog.matching_columns(table, set(tokens(columns_about)))
            )
            # Any analysis needs to know what a row is, and the period it covers.
            keys = entry.key_columns
            columns = [*keys, *(c for c in matches if c not in keys)]
        # Full descriptions of a very wide table would fill the context.
        limit = 1000 if len(columns) <= FULL_DESCRIPTIONS else 100
        key = ", ".join(entry.primary_key)
        parts = [
            f"# {table}\n\n{entry.summary} {entry.use}".strip(),
            f"Size: {coverage}",
            f"Source: {entry.source}" if entry.source else "",
            f"Processing: {entry.processing}" if entry.processing else "",
            f"One row per: {key}" if key else f"Rows: {entry.grain}",
            f"Details: {entry.details}" if entry.details else "",
            f"## Warnings\n\n{bullets(cautions)}" if cautions else "",
            f"## Links to other tables\n\n{bullets(list(entry.links))}"
            if entry.links and not columns_about
            else "",
            f"## Columns ({len(columns)} of {len(entry.columns)})\n\n"
            + bullets([describe_column(c, limit) for c in columns]),
        ]
        if columns_about and not matches:
            parts.append(f"No columns match {columns_about!r}.")
        if limit < 1000:
            parts.append("Long descriptions are cut short; use columns_about for more.")
        return "\n\n".join(part for part in parts if part)

    @server.tool(annotations=READ_ONLY, output_schema=None)
    def column_values(
        table: TableName,
        column: Annotated[str, Field(description="Exact column name")],
        where: Annotated[
            str | None,
            Field(
                description="Optional SQL condition, such as "
                "\"state = 'CA' AND report_date = '2024-01-01'\""
            ),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=100)] = 30,
    ) -> str:
        """List the values in a column with how many rows have each.

        Use it before filtering or adding up rows: it shows how categories and
        names are really spelled, and rows that total or overlap the others.
        """
        entry = find(table)
        found = find_column(entry, column)
        condition = f" WHERE {where}" if where else ""
        name, relation = identifier(column), identifier(table)
        summary = run(
            f"SELECT count(*), count(DISTINCT {name}), count(*) - count({name}), "
            f"min({name}), max({name}) FROM {relation}{condition}"
        ).rows[0]
        rows = run(
            f"SELECT {name}, count(*) AS rows FROM {relation}{condition} "
            f"GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT {limit}",
            limit,
        ).rows
        listing, _ = markdown_table([column, "rows"], rows)
        return (
            f"{describe_column(found, 1000)}\n\n{summary[0]:,} rows, {summary[1]:,} "
            f"distinct values, {summary[2]:,} NULL, from {show(summary[3])} to "
            f"{show(summary[4])}. Most common first:\n\n{listing}"
        )

    @server.tool(name="read_guide", annotations=READ_ONLY, output_schema=None)
    def guide(topic: Topic) -> str:
        """Read a short guide to using PUDL's data well.

        Read "joining tables" before joining tables, above all from different
        agencies, and "ferc form 1 total rows" before adding up FERC Form 1 data.
        The others explain table names, what the usage warnings mean, how PUDL's
        methods work, and what to do about a value that looks wrong.
        """
        return read_guide(topic)

    @server.tool(annotations=READ_ONLY, output_schema=None)
    def find_entity(
        name: Annotated[
            str,
            Field(description="A name, abbreviation, code or ID, such as 'Bowen'"),
        ],
        kind: Annotated[
            EntityKind | None,
            Field(description="Only look for this kind of thing"),
        ] = None,
        state: Annotated[
            str | None, Field(description="Only in this state, such as GA")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> str:
        """Find the IDs and codes for something by name, or the name for an ID.

        Covers utilities, plants, balancing authorities, grid operators, NERC
        regions, states, counties, FERC and SEC companies, co-ops, gas
        distributors, coal mines and more, and "code" for the meaning of codes.
        For generators, boilers, emissions_unit, emissions_control or
        cooling_system, give the plant's name or EIA ID and that kind.

        Similar names are often different companies, and one company can have
        several IDs. Pick from the matches by state, kind and what they report,
        tell the user which you picked, and then filter or join tables on IDs, not
        names. "PUDL's own numbers" only link PUDL's tables: no agency uses them.
        """
        try:
            if kind == "code":
                return list_codes(name, limit)
            if kind in UNITS:
                return list_units(name, kind, state, limit)
            kinds = [kind] if kind else [
                k for k in directory.kinds() if not KINDS[k].on_request
            ]  # fmt: skip
            found = directory.find(name, kinds, state, limit)
        except QueryError as error:
            raise ToolError(str(error)) from error
        if not found.matches:
            return f"Nothing in PUDL's tables is called anything like {name!r}."
        parts = []
        if not found.exact:
            parts.append(
                f"Nothing matches {name!r} in full. These share part of the name, and "
                "may be something else entirely:"
            )
        for key, (entities, count) in found.matches.items():
            more = (
                f" (first {len(entities)} of {count}; for the others, give a state, "
                "a fuller name or a higher limit)"
                if count > len(entities)
                else ""
            )
            parts.append(
                f"## {key}: {KINDS[key].label}{more}\n\n"
                f"{bullets([describe(e) for e in entities])}\n\n"
                f"From: {', '.join(KINDS[key].tables)}"
            )
        text = "\n\n".join(parts)
        if len(text) > MAX_OUTPUT:
            text = text[:MAX_OUTPUT] + "\n\n(Cut short; give a kind or state.)"
        return text

    def describe(entity: Entity) -> str:
        """One line about an entity."""
        return describe_entity(entity, made_by_pudl)

    def list_codes(name: str, limit: int) -> str:
        """The codes that match, then the columns that allow this value."""
        codes = directory.codes(name)
        columns = [
            f"{table.name}.{column.name}"
            for table in catalog.tables.values()
            for column in table.columns
            if name.lower() in {value.lower() for value in column.values}
        ]
        parts = []
        if codes:
            shown = [f"{c}: {shorten(m, 300)} ({t})" for c, m, t in codes[:limit]]
            parts.append(f"{len(codes)} matching codes:\n\n{bullets(shown)}")
        if columns:
            parts.append(
                f"{name!r} is an allowed value of {len(columns)} columns, such as "
                f"{', '.join(columns[:limit])}."
            )
        return "\n\n".join(parts) or f"No code or meaning matches {name!r}."

    def list_units(name: str, kind: str, state: str | None, limit: int) -> str:
        """The generators, boilers or equipment at the plants that match."""
        found = directory.plants(name, state, limit)
        plants, count = found.matches.get("plant", ([], 0))
        plants = [plant for plant in plants if "plant_id_eia" in plant.ids]
        if not plants:
            return f"No plant with an EIA ID matches {name!r}."
        if count > 1 and len(plants) > 3 or not found.exact:
            listed = bullets([describe(plant) for plant in plants])
            return f"Several plants could be {name!r}. Give one's EIA ID:\n\n{listed}"
        ids = [i for plant in plants for i in plant.ids["plant_id_eia"]]
        columns, rows = directory.units(kind, ids)
        if not rows:
            return f"{UNITS[kind][0]} lists no {kind} at {', '.join(ids)}."
        listed = bullets([describe(plant) for plant in plants])
        table, _ = markdown_table(columns, rows)
        return (
            f"{listed}\n\n{table}\n\nFrom {UNITS[kind][0]}, most recent report of "
            "each. These IDs are only unique together with plant_id_eia."
        )

    def raw_ferc_files(form: str, schedule: dict[str, Any]) -> str:
        """Where to download a schedule that PUDL has only in raw form."""
        links = ", ".join(raw_files(form, schedule)) or "no file listed"
        return f"none cleaned, but PUDL publishes FERC's raw data ({links})"

    @server.tool(annotations=READ_ONLY, output_schema=None)
    def lookup_ferc(
        query: Annotated[
            str,
            Field(description="An account or schedule number, or words for a topic"),
        ],
        form: Annotated[
            Form,
            Field(
                description="1: electric utilities, 2: gas pipelines, 6: oil "
                "pipelines, 60: service companies, 714: balancing authorities"
            ),
        ] = "1",
    ) -> str:
        """Look up FERC accounts and schedules, and the PUDL tables with their data.

        Use it for utilities' finances and operating costs. FERC data is organized
        by schedule (a page of the form) and account (a line item), and a line item
        is usually a row in a table, so search_pudl may not find it. An account
        number also gives its definition in the regulations.
        """
        try:
            accounts, n_accounts = ferc.search(query, form, "accounts", 10)
            schedules, _ = ferc.search(query, form, "schedules", 6)
            if partial := not accounts and not schedules:
                accounts, n_accounts = ferc.search(query, form, "accounts", 10, True)
                schedules, _ = ferc.search(query, form, "schedules", 6, True)
        except OSError as error:
            raise ToolError(
                f"PUDL's index of FERC Form {form} failed: {error}"
            ) from error
        parts = []
        if partial and (accounts or schedules):
            parts.append(
                f"Nothing in Form {form} matches most of {query!r}. These share a word "
                "with it, and may be about something else:"
            )
        if accounts:
            lines = [
                f"{a['account']}: {a['description']} ({a.get('section') or a['chart']}"
                + (f", {a['group']}" if a.get("group") else "")
                + ")"
                for a in accounts
            ]
            parts.append(f"## Accounts ({n_accounts})\n\n{bullets(lines)}")
        if len(accounts) == 1 and re.search(r"\d", query):
            account = accounts[0]["account"]
            if text := ferc.definition(form, account):
                parts.append(
                    f"## What account {account} is for ({accounts[0]['cfr_cite']})\n\n"
                    f"{shorten(text, MAX_DEFINITION)}"
                )
            schedules += [s for s in ferc.citing(form, account) if s not in schedules][
                :6
            ]
        if schedules:
            lines = []
            for s in schedules:
                tables = [
                    t
                    for t in s["pudl_tables"] + s["derived_pudl_tables"]
                    if t in catalog.tables
                ]
                where = ", ".join(tables) or raw_ferc_files(form, s)
                lines.append(
                    f"{schedule_name(s)}: "
                    f"{shorten(s['description'] or '', 400)} Tables: {where}."
                )
            parts.append(f"## Schedules\n\n{bullets(lines)}")
        return "\n\n".join(parts) or (
            f"No Form {form} account or schedule matches {query!r}. Try other words, or "
            "another form."
        )

    @server.tool(annotations=READ_ONLY, output_schema=None)
    def read_source_docs(
        page: Annotated[
            str,
            Field(description="A source such as eia860 or ferc1, or a page's name"),
        ],
        section: Annotated[
            str | None, Field(description="All or part of a heading on the page")
        ] = None,
    ) -> str:
        """Read PUDL's documentation about a data source or how PUDL works.

        Says who has to report to a source, what it covers, its known problems, and
        how PUDL cleans, matches or fills in data. Without a section it gives the
        page's outline; then ask for the section you need. Give the user the link.
        """
        pages = docs.pages()
        key = page.lower().replace("-", "").replace(" ", "")
        key = next((name for name in pages if name.replace("_", "") in key), key)
        entry = catalog.sources.get(key)
        if key not in pages:
            if entry:
                return (
                    f"PUDL has no page about {key}. {entry['title']}: "
                    f"{flat(entry['description'])} Its own site: {entry['path']}"
                )
            raise ToolError(f"There is no page {page!r}. Pages: {', '.join(pages)}.")
        try:
            if section:
                text = docs.section(key, section)
                if text:
                    return f"From {pages[key]}\n\n{text}"
            outline = [
                f"{'  ' * (level - 1)}- {heading}"
                for level, heading, _ in docs.sections(key)
            ]
        except OSError as error:
            raise ToolError(f"{pages[key]} could not be read: {error}") from error
        about = f"\n\n{entry['title']}: {flat(entry['description'])}" if entry else ""
        agency = f"\n\nThe agency's own page: {entry['path']}" if entry else ""
        missing = f"No section matches {section!r}. " if section else ""
        return f"{missing}Sections of {pages[key]}:{about}{agency}\n\n" + "\n".join(
            outline
        )

    @server.tool(annotations=READ_ONLY, output_schema=None)
    def get_data_access(
        table: Annotated[
            str | None, Field(description="Exact table name, to get its own links")
        ] = None,
    ) -> str:
        """Tell a user how to download, load, license and cite PUDL's data.

        Use it whenever someone wants a file, a link or code to run themselves, or
        asks about the license. Never guess these addresses.
        """
        licenses = [
            license_line(entry) for entry in catalog.package.get("licenses", [])
        ]
        parts = []
        if table:
            entry = find(table)
            file = f"{NIGHTLY_URL}/{entry.path}"
            size = f" ({entry.size / 1e6:,.1f} MB)" if entry.size else ""
            parts.append(
                f"# {table}\n\n- Download{size}: {file}\n- On S3: {NIGHTLY}/{entry.path}"
                "\n\nThe files are public, and need no account or credentials."
                f'\n\n```python\nimport pandas as pd\n\ndf = pd.read_parquet("{file}")'
                "\n```\n\nTo read only some of a large table, use DuckDB 2 or newer:"
                f"\n\n```sql\n{s3_setup()}\n\nSELECT * FROM "
                f"read_parquet('{NIGHTLY}/{entry.path}') LIMIT 100;\n```"
            )
            raw = [
                f"{s['title']}: {license_line(s['license_raw'])}. Source: {s['path']}"
                for name in entry.sources
                if (s := catalog.sources[name]).get("license_raw")
            ]
            if raw:
                parts.append(
                    f"## Original sources and their licenses\n\n{bullets(raw)}"
                )
        parts += [
            f"## Where the files are\n\n{locations()}",
            f"Every table's metadata: {NIGHTLY_URL}/{DESCRIPTOR}",
            f"## License\n\nPUDL's data: {'; '.join(licenses)}",
            f"## Citation\n\n{citation()}",
        ]
        return "\n\n".join(parts)

    @server.tool(annotations=READ_ONLY, output_schema=None, description=QUERY)
    def query(
        sql: Annotated[
            str,
            Field(
                description="One DuckDB SELECT statement, using table names directly, "
                "such as SELECT * FROM out_eia__yearly_generators LIMIT 5"
            ),
        ],
        max_rows: Annotated[int, Field(ge=1, le=MAX_ROWS)] = 50,
    ) -> str:
        result = run(sql, max_rows)
        table, shown = markdown_table(result.columns, result.rows)
        cut = result.more or shown < len(result.rows)
        note = " shown; there are more" if cut else ""
        parts = [
            table,
            f"{shown} rows{note}, {result.seconds:.1f} s",
        ]
        for used in catalog.tables_in(sql):
            try:
                last = database.coverage(used)[2]
            except QueryError:
                # The answer matters more than a warning about it.
                last = None
            if cautions := [
                *unfinished_year(used, last, today or date.today()),
                *used.cautions(),
            ]:
                parts.append(f"Warnings for {used.name}:\n{bullets(cautions)}")
        return "\n\n".join(parts)

    return server


def main() -> None:
    """Read the command line and run the server."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--data",
        default=os.environ.get("PUDL_MCP_DATA"),
        help="directory or S3 prefix holding PUDL's Parquet files and their "
        "descriptor (default: $PUDL_MCP_DATA, or else the release, on S3)",
    )
    parser.add_argument(
        "--release",
        default="nightly",
        help="PUDL release to link to and read documentation from (default: nightly)",
    )
    parser.add_argument(
        "--today",
        type=date.fromisoformat,
        help="date to use as the current one in SQL, to repeat work as of that day",
    )
    parser.add_argument(
        "--http", action="store_true", help="serve http://127.0.0.1:<port>/mcp"
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    source = args.data or NIGHTLY_LINK.sub(rf"\g<1>{args.release}", NIGHTLY)
    server = build_server(source, args.release, args.today)
    if args.http:
        server.run(transport="http", host="127.0.0.1", port=args.port)
    else:
        server.run(show_banner=False)


if __name__ == "__main__":
    main()
