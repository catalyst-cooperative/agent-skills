#!/usr/bin/env python3
"""Prototype MCP server for finding, understanding and querying PUDL's data.

It gives an agent five read-only tools, so that people using a chat app can
work with PUDL without a terminal. Run it for a local client, which starts it
and talks to it over standard input and output::

    pixi run -e mcp pudl-mcp --data <directory of PUDL's Parquet files>

Without ``--data`` it reads PUDL's nightly build from S3. With ``--http`` it
listens on a local port instead. It has no authentication or rate limits, so
don't expose that port to the internet.
"""

import argparse
import os
from datetime import date, datetime
from typing import Annotated, Any, Literal

from catalog import Catalog, Column, Table, tokens
from database import NIGHTLY, Database, QueryError, identifier, read_descriptor
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from guides import GUIDES, read_guide
from pydantic import Field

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
tables, or if a table or a value is confusing, see read_guide. {ANSWERING}"""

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
    return line


def build_server(source: str = NIGHTLY, **limits: Any) -> FastMCP:
    """The server, for the tables in a local directory or under an S3 prefix."""
    catalog = Catalog.from_json(read_descriptor(source))
    database = Database(source, catalog, **limits)
    server = FastMCP("PUDL", instructions=INSTRUCTIONS)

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
            Field(description="Only show columns matching these words"),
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
        columns = list(entry.columns)
        if columns_about:
            from_words = set(columns_about.replace(",", " ").split())
            columns = [c for c in columns if c.name in from_words] or (
                catalog.matching_columns(table, set(tokens(columns_about)))
            )
        # Full descriptions of a very wide table would fill the context.
        limit = 1000 if len(columns) <= FULL_DESCRIPTIONS else 100
        key = ", ".join(entry.primary_key)
        parts = [
            f"# {table}\n\n{entry.summary} {entry.use}".strip(),
            f"Size: {coverage}",
            f"Source: {entry.source}" if entry.source else "",
            f"One row per: {key}" if key else f"Rows: {entry.grain}",
            f"Details: {entry.details}" if entry.details else "",
            f"## Warnings\n\n{bullets(entry.cautions())}" if entry.cautions() else "",
            f"## Links to other tables\n\n{bullets(list(entry.links))}"
            if entry.links and not columns_about
            else "",
            f"## Columns ({len(columns)} of {len(entry.columns)})\n\n"
            + bullets([describe_column(c, limit) for c in columns]),
        ]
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
            if cautions := used.cautions():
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
        default=os.environ.get("PUDL_MCP_DATA", NIGHTLY),
        help="directory or S3 prefix holding PUDL's Parquet files and their "
        "descriptor (default: $PUDL_MCP_DATA, or else the nightly build)",
    )
    parser.add_argument(
        "--http", action="store_true", help="serve http://127.0.0.1:<port>/mcp"
    )
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = build_server(args.data)
    if args.http:
        server.run(transport="http", host="127.0.0.1", port=args.port)
    else:
        server.run(show_banner=False)


if __name__ == "__main__":
    main()
