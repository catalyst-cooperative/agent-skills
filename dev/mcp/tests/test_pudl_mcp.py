"""Tests of the prototype MCP server, on small made-up tables."""

import asyncio
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

import duckdb
import pytest
from fastmcp import Client, FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pudl_mcp"))

import catalog
import database
import entities
import ferc
import guides
import server

import docs

DESCRIPTION = """Annual time series of net metering by state.


Most-recent data:
  2024

Processing:
  Data has been cleaned
  but not normalized.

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
    "licenses": [{"name": "CC-BY-4.0", "title": "CC By 4.0", "path": "https://cc.org"}],
    "sources": [
        {
            "name": "eia861",
            "title": "EIA Form 861",
            "path": "https://eia.gov/861",
            "description": "Sales and more.",
            "documentation": f"{docs.BASE}data_sources/eia861.html",
            "license_raw": {"name": "pd", "title": "Public", "path": "https://pd.gov"},
        }
    ],
    "resources": [
        {
            "name": "core_eia861__yearly_net_metering",
            "path": "core_eia861__yearly_net_metering.parquet",
            "description": DESCRIPTION,
            "sources": [{"title": "EIA Form 861"}],
            "bytes": 2_500_000,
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
            "name": "core_eia923__entity_coalmine",
            "path": "core_eia923__entity_coalmine.parquet",
            "schema": {
                "fields": [
                    {"name": name, "type": "string"}
                    for name in (
                        "mine_id_pudl",
                        "mine_name",
                        "state",
                        "mine_id_msha",
                        "county_id_fips",
                    )
                ]
            },
        },
        {
            "name": "out_plants",
            "path": "out_plants.parquet",
            "description": "Coal plants and batteries.",
            "schema": {"fields": [{"name": "plant_id", "type": "integer"}]},
        },
    ],
}

TODAY = date(2026, 12, 15)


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
        "core_eia923__entity_coalmine": (
            "SELECT * FROM (VALUES (1, 'Black Thunder', 'WY', 4800977, '56005'), "
            "(2, 'Black Butte & Leucite Hills', 'WY', 4801180, '56037'), "
            "(3, 'Thunder Ridge', 'KY', 77, NULL)) "
            "t(mine_id_pudl, mine_name, state, mine_id_msha, county_id_fips)"
        ),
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
        "find_entity",
        "lookup_ferc",
        "read_source_docs",
        "get_data_access",
        "query",
    }
    for tool in found:
        assert tool.description
        assert tool.model_dump(by_alias=True)["annotations"]["readOnlyHint"] is True


def test_ids_that_repeat_between_plants_say_so_first():
    fields = [
        {"name": "generator_id", "type": "string", "description": "Usually numeric."},
        {"name": "state", "type": "string", "description": "US state."},
    ]
    resource = {"name": "a", "path": "a.parquet", "schema": {"fields": fields}}
    generator, state = catalog.read_table(resource, {}).columns
    assert generator.description.startswith("Only unique within a plant")
    assert generator.description.endswith("plant_id_eia. Usually numeric.")
    assert state.description == "US state."


def cautions(name: str, *columns: dict[str, Any]) -> str:
    """The warnings for a made-up table."""
    fields = [{"type": "string", **column} for column in columns]
    resource = {"name": name, "path": "a.parquet", "schema": {"fields": fields}}
    return " ".join(catalog.read_table(resource, {}).cautions())


def test_a_column_of_codes_names_the_table_that_explains_them():
    link = {
        "fields": ["data_maturity"],
        "reference": {"resource": "core_pudl__codes_data_maturities"},
    }
    fields = [{"name": n, "type": "string"} for n in ("data_maturity", "state")]
    schema = {"fields": fields, "foreignKeys": [link]}
    resource = {"name": "a", "path": "a.parquet", "schema": schema}
    coded, plain = catalog.read_table(resource, {}).columns
    assert "core_pudl__codes_data_maturities" in server.describe_column(coded, 100)
    assert "Join" not in server.describe_column(plain, 100)


def test_tables_say_which_ids_need_the_plants_id_too():
    plant, unit = {"name": "plant_id_eia"}, {"name": "generator_id"}
    found = cautions("out_eia__yearly_generators", plant, unit, {"name": "boiler_id"})
    assert "generator_id or boiler_id is only unique within a plant" in found
    assert "join on plant_id_eia as well" in found
    assert not cautions("out_eia__yearly_plants", plant)
    # There is nothing to join on without the plant's own ID.
    assert not cautions("a__b", unit)


@pytest.mark.parametrize(
    ("table", "column", "expected"),
    [
        ("core_eia923__fuel_receipts_costs", "fuel_cost_per_mmbtu", "representative"),
        ("out_eia923__yearly_fuel_receipts_costs", "fuel_cost_per_mmbtu", "filled in"),
        ("core_eia861__yearly_operational_data_misc", "sales_mwh", "been redacted"),
    ],
)
def test_redacted_prices_are_explained(table: str, column: str, expected: str):
    resource = {
        "name": table,
        "path": "a.parquet",
        "description": "Fuel.\n\nUsage Warnings\n^^^\n\n* Some values have been redacted.",
        "schema": {"fields": [{"name": column, "type": "number"}]},
    }
    (found,) = catalog.read_table(resource, {}).cautions()
    assert expected in found


def test_tables_with_generators_that_are_not_running_say_so():
    status, capacity = {"name": "operational_status"}, {"name": "capacity_mw"}
    assert "'existing'" in cautions("out_eia__yearly_generators", status, capacity)
    # Gas storage has a column of the same name, with other values.
    active = {**status, "constraints": {"enum": ["active", "inactive"]}}
    assert not cautions("core_eia191__monthly_gas_storage", active, capacity)
    assert not cautions("out_eia860__yearly_emissions_control_equipment", status)


def test_a_changelog_says_how_to_see_everything_on_a_date():
    until = {"name": "valid_until_date"}
    found = cautions("core_eia860m__changelog_generators", until)
    assert "report_date <= the date and valid_until_date > the date" in found
    assert not cautions("core_sec10k__changelog_company_name", {"name": "company_name"})
    assert not cautions("out_eia__yearly_generators", until)


@pytest.mark.parametrize(
    ("table", "expected"),
    [
        ("out_eia__yearly_generators", "The year that"),
        ("core_eia860__scd_generators", "The year that"),
        ("out_eia__monthly_generators", "The month that"),
        ("out_eia923__generation", "The month that"),
        # Its rows are monthly, whatever its name says.
        ("_core_eia923__yearly_fuel_stocks", "The month that"),
        ("core_eia860m__changelog_generators", "Date reported."),
    ],
)
def test_report_date_says_what_period_it_stands_for(table: str, expected: str):
    field = {"name": "report_date", "description": "Date reported."}
    assert catalog.describe_field(field, table).startswith(expected)


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (["plant_id", "report_date"], ["plant_id", "report_date"]),
        (["plant_id", "datetime_utc"], ["plant_id", "datetime_utc"]),
        (["record_id"], ["record_id", "report_date"]),
        ([], ["report_date"]),
    ],
)
def test_key_columns_have_one_date_at_most(key: list[str], expected: list[str]):
    names = ["record_id", "plant_id", "datetime_utc", "report_date", "retirement_date"]
    fields = [{"name": name, "type": "string"} for name in names]
    schema = {"fields": fields, "primaryKey": key}
    resource = {"name": "out_plants", "path": "a.parquet", "schema": schema}
    columns = catalog.read_table(resource, {}).key_columns
    assert [column.name for column in columns] == expected


@pytest.mark.parametrize(
    ("table", "last", "through"),
    [
        ("out_eia923__monthly_generation", "2026-08-01", "2026-08,"),
        ("out_eia923__monthly_generation", "2025-12-01", None),
        ("core_epacems__hourly_emissions", "2026-10-01 08:00:00", "2026-10-01,"),
        ("core_epacems__hourly_emissions", "2025-12-31 23:00:00", None),
        # The last hours of 2025 in the western US, in UTC.
        ("core_epacems__hourly_emissions", "2026-01-01 07:00:00", None),
        # An annual table's dates don't say how much of the year they cover.
        ("out_eia__yearly_generators", "2026-01-01", None),
        ("out_eia923__monthly_generation", None, None),
    ],
)
def test_a_year_that_is_not_over_is_pointed_out(
    table: str, last: str | None, through: str | None
):
    resource = {"name": table, "path": "a.parquet", "schema": {"fields": []}}
    found = catalog.unfinished_year(catalog.read_table(resource, {}), last, TODAY)
    assert bool(found) is bool(through)
    assert not through or f"only runs through {through}" in found[0]


def test_eia_923_says_that_annual_filers_are_missing():
    resource = {
        "name": "out_eia923__monthly_generation",
        "path": "a.parquet",
        "schema": {"fields": [{"name": "data_maturity", "type": "string"}]},
    }
    _, filers = catalog.unfinished_year(
        catalog.read_table(resource, {}), "2026-08-01", TODAY
    )
    assert "once a year" in filers


def test_rows_for_months_to_come_are_empty():
    resource = {
        "name": "out_eia923__monthly_generation",
        "path": "a.parquet",
        "schema": {"fields": []},
    }
    table = catalog.read_table(resource, {})
    (note,) = catalog.unfinished_year(table, "2026-12-01", TODAY)
    assert "those are empty" in note
    assert not catalog.unfinished_year(table, "2025-12-01", TODAY)


def test_a_table_of_mixed_periods_lists_its_monthly_columns():
    found = cautions("out_eia__monthly_generators", {"name": "report_date"})
    assert "Only these columns are monthly: capacity_factor, " in found
    assert not cautions("out_eia923__monthly_generation", {"name": "report_date"})


def test_descriptions_are_split_into_parts():
    table = catalog.read_table(DESCRIPTOR["resources"][0], {})
    assert table.summary == "Annual time series of net metering by state."
    assert (table.latest, table.source) == ("2024", "EIA Form 861 -- Annual Report")
    assert table.processing == "Data has been cleaned but not normalized."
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
    # The columns that identify a row are always there.
    assert "Columns (3 of 4)" in text
    assert "report_date (date): The year that" in text and "capacity_mw" not in text
    text, _ = call(
        app,
        "describe_table",
        table="core_eia861__yearly_net_metering",
        columns_about="zebra",
    )
    assert "Columns (3 of 4)" in text and "No columns match 'zebra'" in text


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


def test_find_entity_gives_every_id_for_a_name(app: FastMCP):
    text, _ = call(app, "find_entity", name="black thunder")
    assert "Black Thunder (WY): mine_id_pudl = 1; mine_id_msha = 4800977;" in text
    assert "Thunder Ridge" not in text


def test_find_entity_finds_a_name_from_an_id(app: FastMCP):
    assert "Black Butte" in call(app, "find_entity", name="4801180")[0]


def test_find_entity_says_when_a_match_is_only_partial(app: FastMCP):
    text, _ = call(app, "find_entity", name="Blck Thunder")
    assert text.startswith("Nothing matches 'Blck Thunder' in full.")
    assert "Black Thunder" in text
    assert "is called anything like" in call(app, "find_entity", name="Zorblatt")[0]


def test_find_entity_can_be_limited_to_a_state(app: FastMCP):
    text, _ = call(app, "find_entity", name="thunder", state="KY")
    assert "Thunder Ridge" in text and "Black Thunder" not in text


@pytest.mark.parametrize(
    ("query", "name", "matches"),
    [
        ("PG&E", "Pacific Gas & Electric Co", True),
        ("PG&E", "Portland General Electric", False),
        ("TVA", "Tennessee Valley Authority", True),
        ("Duke Energy", "Duke Energy Carolinas, LLC", True),
        ("Duke Energy", "Duquesne Light Co", False),
        ("tri state", "Tri-State G & T Assn, Inc", True),
    ],
)
def test_names_match_as_people_write_them(query: str, name: str, matches: bool):
    entity = entities.Entity("utility", (name,), {})
    assert bool(entities.score(query, entity)) is matches


def directory_of(*found: entities.Entity) -> entities.Directory:
    """A directory that already holds these utilities, so it reads no tables."""
    none: Any = None
    return entities.Directory(none, none, {"utility": list(found)})


def test_matches_that_still_report_come_first():
    names = {"Duke Energy Lee": 0, "Duke Energy Progress - (NC)": 4, "Duke Energy": 0}
    directory = directory_of(
        *(entities.Entity("utility", (n,), {}, active=a) for n, a in names.items())
    )
    best, count = directory.find("Duke Energy", ["utility"], None, 2).matches["utility"]
    assert [e.names[0] for e in best] == ["Duke Energy", "Duke Energy Progress - (NC)"]
    assert count == 3


def test_a_utility_is_found_in_the_states_it_sells_in():
    note = "Cincinnati, retail sales in KY to 2025"
    entity = entities.Entity("utility", ("Duke Energy Kentucky",), {}, "OH", note)
    directory = directory_of(entity)
    for state, found in {"OH": True, "ky": True, "IN": False}.items():
        assert bool(directory.find("Duke", ["utility"], state, 5).matches) is found


def test_numbers_that_only_pudl_uses_are_set_apart():
    entity = entities.Entity(
        "utility",
        ("Georgia Power Co",),
        {"utility_id_ferc1": ("295",), "company_id_ferc": ("C001553",)},
    )
    assert server.describe_entity(entity, frozenset(["utility_id_ferc1"])) == (
        "Georgia Power Co: company_id_ferc = C001553. "
        "PUDL's own numbers: utility_id_ferc1 = 295."
    )


@pytest.fixture(scope="module")
def real() -> entities.Directory:
    """A directory of the real PUDL data that the evals use."""
    path = Path(__file__).parents[2] / "evals/data/pudl" / database.DESCRIPTOR
    if not path.exists():
        pytest.skip("needs PUDL's descriptor; see pixi run -e evals prepare-pudl-data")
    known = catalog.Catalog.from_json(path.read_text())
    return entities.Directory(database.Database(str(path.parent), known), known)


def test_a_utility_has_every_agencys_ids(real: entities.Directory):
    [utility] = real.find("7140", ["utility"], "GA", 1).matches["utility"][0]
    assert utility.ids["utility_id_eia"] == ("7140",)
    assert utility.ids["company_id_ferc"] == ("C001553",)
    assert utility.ids["central_index_key"] == ("0000041091",)
    own = real.catalog.made_by_pudl()
    assert {"utility_id_ferc1", "utility_id_pudl", "respondent_id_ferc714"} <= own
    assert not own & {"utility_id_eia", "company_id_ferc", "respondent_id_ferc714_xbrl"}


def test_find_entity_uses_only_tables_and_columns_that_exist(real: entities.Directory):
    directory = real
    assert directory.kinds() == list(entities.KINDS)
    for kind in entities.KINDS:
        assert directory.load(kind, "georgia power")
    for kind in entities.UNITS:
        assert directory.units(kind, ["703"])[1]


def test_the_ids_of_plants_parts_are_columns_beside_their_plants(
    real: entities.Directory,
):
    tables = [{c.name for c in t.columns} for t in real.catalog.tables.values()]
    for component, plant in catalog.PROPOSED["component_ids"].items():
        assert any({component, plant} <= columns for columns in tables), component


def test_the_columns_listed_as_monthly_are_the_ones_that_are(
    real: entities.Directory,
):
    for name, monthly in catalog.PROPOSED["monthly_columns"].items():
        table = real.catalog.tables[name]
        keys = [key for key in table.primary_key if key != "report_date"]
        others = [c.name for c in table.columns if c.name not in table.primary_key]
        path = Path(real.database.source) / table.path
        varied = duckdb.execute(
            f"SELECT {', '.join(f'bool_or({c} > 1)' for c in others)} FROM ("
            f"SELECT {', '.join(f'count(DISTINCT {c}) AS {c}' for c in others)} "
            f"FROM '{path}' WHERE year(report_date) = 2024 GROUP BY {', '.join(keys)})"
        ).fetchall()[0]
        found = {c for c, more in zip(others, varied, strict=True) if more}
        assert found == set(monthly)


ACCOUNTS = [
    {
        "account": "571",
        "description": "Maintenance of overhead lines",
        "chart": "income",
        "section": "Transmission",
        "group": None,
        "cfr_cite": "18 CFR Part 101",
    },
    {"account": "350", "description": None, "chart": "x", "reserved": True},
]
SCHEDULES = [
    {
        "schedule": "320",
        "page": "320",
        "title": "Operating Expenses",
        "description": None,
        "final_report_year": None,
        "pudl_tables": ["out_plants", "not_published"],
        "derived_pudl_tables": [],
        "ferc_accounts": ["571"],
    }
]
SERVICE_SCHEDULES = [
    {
        "schedule": "XVII",
        "page": page,
        "title": title,
        "description": None,
        "final_report_year": year,
        "pudl_tables": [],
        "derived_pudl_tables": ["out_plants"],
        "ferc_accounts": [],
    }
    for page, title, year in [("305", "Departments", 2007), ("307", "Billing", None)]
]
GAS_SCHEDULES = [
    {
        "schedule": "317",
        "page": "317",
        "final_report_year": None,
        "derived_pudl_tables": [],
        "title": "Gas Operation And Maintenance Expenses",
        "description": None,
        "pudl_tables": [],
        "xbrl_tables": ["gas_operation_and_maintenance_expense_317_duration"],
        "dbf_tables": ["f2_317_gas_op_maint"],
        "ferc_accounts": [],
    }
]


@pytest.fixture
def ferc_index(data: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """FERC indexes beside the tables, and no calls to the eCFR."""
    for form, accounts, schedules in [
        ("1", ACCOUNTS, SCHEDULES),
        ("2", [], GAS_SCHEDULES),
        ("60", [], SERVICE_SCHEDULES),
    ]:
        for what, records in [("accounts", accounts), ("schedules", schedules)]:
            index = {"metadata": {"form": form}, what: records}
            (data / f"ferc{form}_{what}.json").write_text(json.dumps(index))
    monkeypatch.setattr(ferc.FercIndex, "definition", lambda *_: "Includes labor.")


@pytest.mark.usefixtures("ferc_index")
def test_lookup_ferc_goes_from_an_account_to_its_tables(app: FastMCP):
    text, _ = call(app, "lookup_ferc", query="account 571")
    assert "571: Maintenance of overhead lines (Transmission)" in text
    assert "Includes labor." in text
    assert "Schedule 320, Operating Expenses" in text
    assert "Tables: out_plants." in text


@pytest.mark.usefixtures("ferc_index")
def test_lookup_ferc_links_to_raw_data_that_has_no_table(app: FastMCP):
    text, _ = call(app, "lookup_ferc", query="schedule 317", form="2")
    assert "/nightly/ferc2_xbrl/gas_operation_and_maintenance_expense_317" in text


@pytest.mark.usefixtures("ferc_index")
def test_lookup_ferc_finds_a_schedule_by_its_name_or_page(app: FastMCP):
    named, _ = call(app, "lookup_ferc", query="Schedule XVII", form="60")
    assert "Schedule XVII (page 305), Departments (dropped after 2007)" in named
    assert "Schedule XVII (page 307), Billing:" in named
    assert "Tables: out_plants." in named
    page, _ = call(app, "lookup_ferc", query="page 307", form="60")
    assert "Billing" in page and "Departments" not in page


@pytest.mark.usefixtures("ferc_index")
def test_lookup_ferc_searches_by_topic(app: FastMCP):
    assert "571" in call(app, "lookup_ferc", query="overhead line maintenance")[0]
    assert "No Form 1" in call(app, "lookup_ferc", query="zebra")[0]
    partial, _ = call(app, "lookup_ferc", query="overhead costs of rural poles")
    assert partial.startswith("Nothing in Form 1 matches most of") and "571" in partial
    schedule, _ = call(app, "lookup_ferc", query="schedule 320")
    assert "Operating Expenses" in schedule and "Accounts" not in schedule


PAGE = """# EIA Form 861

## Background

### Who submits this data?

All [utilities](eia860.html.md).

## Notable Irregularities

Some gaps.
"""


@pytest.fixture
def page(monkeypatch: pytest.MonkeyPatch) -> None:
    """A documentation page, without the network."""

    def read(self: docs.Docs, name: str) -> list[tuple[int, str, str]]:
        return docs.split(PAGE)

    monkeypatch.setattr(docs.Docs, "sections", read)


@pytest.mark.usefixtures("page")
def test_read_source_docs_gives_an_outline_then_a_section(app: FastMCP):
    outline, _ = call(app, "read_source_docs", page="EIA-861")
    assert "- Who submits this data?" in outline and "All utilities" not in outline
    text, _ = call(app, "read_source_docs", page="eia861", section="background")
    assert "All utilities." in text and "Some gaps." not in text
    assert f"{docs.BASE}data_sources/eia861.html" in text


def test_an_unknown_page_lists_the_others(app: FastMCP):
    text, failed = call(app, "read_source_docs", page="nonsense")
    assert failed and "eia861" in text and "entity_resolution" in text


def test_a_fixed_release_and_date_replace_the_current_ones(data: Path):
    fixed = server.build_server(str(data), "v2026.12.0", date(2026, 12, 15))
    name = "core_eia861__yearly_net_metering"
    text, _ = call(fixed, "get_data_access", table=name)
    assert f"pudl.catalyst.coop/v2026.12.0/{name}.parquet" in text
    assert "pudl.catalyst.coop/nightly" not in text
    sql = "SELECT current_date, today(), now()::DATE, current_timestamp::DATE"
    text, _ = call(fixed, "query", sql=sql)
    assert "| 2026-12-15 | 2026-12-15 | 2026-12-15 | 2026-12-15 |" in text


def test_get_data_access_gives_links_licenses_and_citation(app: FastMCP):
    name = "core_eia861__yearly_net_metering"
    text, _ = call(app, "get_data_access", table=name)
    assert f"Download (2.5 MB): {ferc.NIGHTLY_URL}/{name}.parquet" in text
    assert "CREATE OR REPLACE SECRET" in text
    assert "EIA Form 861: Public (pd), https://pd.gov" in text
    assert "CC By 4.0 (CC-BY-4.0)" in text
    assert "doi.org/10.5281/zenodo.3653158" in text
