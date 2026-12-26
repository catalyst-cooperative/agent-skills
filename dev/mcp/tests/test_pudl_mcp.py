"""Tests of the prototype MCP server, on small made-up tables."""

import asyncio
import json
import sys
from pathlib import Path
from typing import Any

import duckdb
import pytest
from fastmcp import Client, FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pudl_mcp"))

import catalog
import database
import guides
import server

DESCRIPTION = """Annual time series of net metering by state.


Most-recent data:
  2024

Source:
  EIA Form 861 -- Annual Report

Primary key:
  report_date, state, tech_class


Usage Warnings
^^^^^^^^^^^^^^

* Some years use a different
  definition.

* See `the docs <https://example.com/docs>`__.


Additional Details
^^^^^^^^^^^^^^^^^^

  Joins to :ref:`out_plants`.
"""

DESCRIPTOR = {
    "resources": [
        {
            "name": "core_eia861__yearly_net_metering",
            "path": "core_eia861__yearly_net_metering.parquet",
            "description": DESCRIPTION,
            "schema": {
                "fields": [
                    {"name": "report_date", "type": "date"},
                    {"name": "state", "type": "string", "description": "US state."},
                    {
                        "name": "tech_class",
                        "type": "string",
                        "description": "Type of technology.",
                        "constraints": {"enum": ["pv", "wind", "total"]},
                    },
                    {
                        "name": "capacity_mw",
                        "type": "number",
                        "description": "Installed capacity.",
                        "unit": "MW",
                    },
                ],
                "primaryKey": ["report_date", "state", "tech_class"],
            },
        },
        {
            "name": "core_eia860m__changelog_generators",
            "path": "core_eia860m__changelog_generators.parquet",
            "description": "Changelog table tracking changes in generators.",
            "schema": {"fields": [{"name": "generator_id", "type": "string"}]},
        },
        {
            "name": "out_plants",
            "path": "out_plants.parquet",
            "description": "Coal plants and batteries.",
            "schema": {"fields": [{"name": "plant_id", "type": "integer"}]},
        },
    ]
}


@pytest.fixture(scope="module")
def data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A directory with a descriptor and its tables."""
    path = tmp_path_factory.mktemp("pudl")
    (path / database.DESCRIPTOR).write_text(json.dumps(DESCRIPTOR))
    tables = {
        "core_eia861__yearly_net_metering": (
            "SELECT DATE '2024-01-01' AS report_date, 'CA' AS state, * FROM "
            "(VALUES ('pv', 10.5), ('wind', 2.0), ('total', 12.5)) "
            "t(tech_class, capacity_mw)"
        ),
        "core_eia860m__changelog_generators": "SELECT 'a' AS generator_id",
        "out_plants": "SELECT range AS plant_id FROM range(500)",
    }
    for name, sql in tables.items():
        duckdb.execute(f"COPY ({sql}) TO '{path / name}.parquet'")
    (path.parent / "secret.txt").write_text("private")
    return path


@pytest.fixture(scope="module")
def app(data: Path) -> FastMCP:
    return server.build_server(str(data), timeout=1)


def call(app: FastMCP, tool: str, **arguments: Any) -> tuple[str, bool]:
    """A tool's text, and whether it was an error, through a real client."""

    async def run() -> tuple[str, bool]:
        async with Client(app) as client:
            result = await client.call_tool(tool, arguments, raise_on_error=False)
            return result.content[0].text, result.is_error  # type: ignore[union-attr]

    return asyncio.run(run())


def test_every_tool_is_described_and_read_only(app: FastMCP):
    async def tools() -> list[Any]:
        async with Client(app) as client:
            return list(await client.list_tools())

    found = asyncio.run(tools())
    names = {tool.name for tool in found}
    assert names == {
        "search_pudl",
        "describe_table",
        "column_values",
        "read_guide",
        "query",
    }
    for tool in found:
        assert tool.description
        assert tool.model_dump(by_alias=True)["annotations"]["readOnlyHint"] is True


def test_descriptions_are_split_into_parts():
    table = catalog.read_table(DESCRIPTOR["resources"][0])
    assert table.summary == "Annual time series of net metering by state."
    assert (table.latest, table.source) == ("2024", "EIA Form 861 -- Annual Report")
    assert table.warnings == (
        "Some years use a different definition.",
        "See the docs (https://example.com/docs).",
    )
    assert table.details == "Joins to out_plants."


@pytest.mark.parametrize("text", ["EIA-861", "EIA Form 861", "eia861", "EIA 861"])
def test_form_names_match_however_they_are_written(text: str):
    assert catalog.tokens(text) == ["eia861"]


@pytest.mark.parametrize(
    ("query", "first"),
    [
        ("net metering in EIA-861", "core_eia861"),
        ("battery", "out_plants"),
        ("generators whose plans were delayed", "core_eia860m__changelog"),
    ],
)
def test_search_finds_tables_by_topic(app: FastMCP, query: str, first: str):
    text, _ = call(app, "search_pudl", query=query)
    assert text.split("\n- ")[1].startswith(first)


@pytest.mark.parametrize("topic", guides.GUIDES)
def test_guides_come_from_the_skill(app: FastMCP, topic: str):
    text, failed = call(app, "read_guide", topic=topic)
    assert not failed and text.startswith("#")
    assert "```bash" not in text and "](." not in text
    assert text.count("```") % 2 == 0


def test_search_says_when_nothing_matches(app: FastMCP):
    assert call(app, "search_pudl", query="zebra")[0].startswith("No tables match")


def test_describe_table_gives_size_warnings_and_columns(app: FastMCP):
    text, _ = call(app, "describe_table", table="core_eia861__yearly_net_metering")
    assert "3 rows, report_date from 2024-01-01 to 2024-01-01" in text
    assert "Some years use a different definition." in text
    assert "capacity_mw (number, MW): Installed capacity." in text


def test_describe_table_can_show_some_columns(app: FastMCP):
    text, _ = call(
        app,
        "describe_table",
        table="core_eia861__yearly_net_metering",
        columns_about="technology",
    )
    assert "Columns (1 of 4)" in text


def test_an_unknown_table_or_column_suggests_others(app: FastMCP):
    text, failed = call(app, "describe_table", table="net_metering")
    assert failed and "core_eia861__yearly_net_metering" in text
    text, failed = call(app, "column_values", table="out_plants", column="id")
    assert failed and "plant_id" in text


def test_column_values_counts_rows(app: FastMCP):
    text, _ = call(
        app,
        "column_values",
        table="core_eia861__yearly_net_metering",
        column="tech_class",
        where="capacity_mw > 5",
    )
    assert "2 rows, 2 distinct values, 0 NULL" in text
    assert "| total | 1 |" in text


def test_query_repeats_the_warnings_for_its_tables(app: FastMCP):
    sql = "SELECT sum(capacity_mw) AS mw FROM core_eia861__yearly_net_metering"
    text, _ = call(app, "query", sql=sql)
    assert "| 25.0 |" in text
    assert "Rows where tech_class is 'total' already include" in text


def test_query_limits_rows_and_says_so(app: FastMCP):
    text, _ = call(app, "query", sql="SELECT * FROM out_plants", max_rows=7)
    assert "7 rows shown; there are more" in text


@pytest.mark.parametrize(
    "sql",
    [
        "DROP VIEW out_plants",
        "SELECT 1; SELECT 2",
        "SET threads = 1",
        "COPY (SELECT 1) TO '{data}/new.csv'",
        "SELECT * FROM read_text('{data}/../secret.txt')",
        "SELECT * FROM read_text('/etc/hosts')",
        "SELECT * FROM 'https://example.com/data.csv'",
        "ATTACH '/tmp/other.duckdb'",
    ],
)
def test_query_refuses_anything_but_reading_the_tables(
    app: FastMCP, data: Path, sql: str
):
    _, failed = call(app, "query", sql=sql.format(data=data))
    assert failed
    assert not (data / "new.csv").exists()


def test_a_slow_query_is_stopped(app: FastMCP):
    sql = "SELECT count(*) FROM range(10000000) a, range(10000000) b WHERE a <> b"
    text, failed = call(app, "query", sql=sql)
    assert failed and "stopped after 1 seconds" in text
