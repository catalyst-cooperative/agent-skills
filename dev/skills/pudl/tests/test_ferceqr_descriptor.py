"""Tests for the FERC EQR descriptor patterns documented in references/data-access.md.

The full EQR descriptor (~120 KB) is not checked into the repo. It is downloaded
through the skill's own fetch_descriptor.py into its per-user cache directory
(fetch_descriptor.CACHE_DIR), and reused for up to a day, so repeated runs make no network call for it.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferceqr_descriptor.py -v
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import duckdb
import pytest

from .conftest import SKILL_ASSETS, fetch_docs, skip_if_docs_blocked

sys.path.insert(0, str(SKILL_ASSETS.parent / "scripts"))

import fetch_descriptor

DESCRIPTOR_NAME = "ferceqr_datapackage.json"
EQR_BASE_URL = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/ferceqr"
EQR_TABLES = {
    "core_ferceqr__contracts",
    "core_ferceqr__quarterly_identity",
    "core_ferceqr__quarterly_index_pub",
    "core_ferceqr__transactions",
}
TRANSACTIONS = "core_ferceqr__transactions"
# Smallest EQR table: a few KB per quarter, so a live read is cheap.
SMALL_TABLE = "core_ferceqr__quarterly_index_pub"


@pytest.fixture(scope="module")
def descriptor_path() -> Path:
    """Path to the EQR descriptor, fetched into the skill's cache if stale."""
    fetch_descriptor.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    fetch_descriptor.fetch_one(DESCRIPTOR_NAME)
    return fetch_descriptor.CACHE_DIR / DESCRIPTOR_NAME


@pytest.fixture(scope="module")
def descriptor(descriptor_path: Path) -> dict[str, Any]:
    return json.loads(descriptor_path.read_text(encoding="utf-8"))


def resource(descriptor: dict[str, Any], name: str) -> dict[str, Any]:
    return next(r for r in descriptor["resources"] if r["name"] == name)


def jq_lines(expr: str, path: Path) -> list[str]:
    result = subprocess.run(
        ["jq", "-r", expr, str(path)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, f"jq failed: {result.stderr}"
    return result.stdout.strip().splitlines()


# ---------------------------------------------------------------------------
# Descriptor shape
# ---------------------------------------------------------------------------


def test_descriptor_is_a_full_datapackage(descriptor: dict[str, Any]) -> None:
    """The EQR descriptor carries the same package-level metadata as the PUDL one."""
    assert descriptor["name"] == "ferceqr"
    assert descriptor["$schema"].startswith("https://datapackage.org/profiles/")
    for key in ("version", "created", "id", "licenses", "sources", "unit_registry"):
        assert key in descriptor, f"descriptor is missing {key!r}"
    assert descriptor["unit_registry"]["definitions"]
    assert [s["name"] for s in descriptor["sources"]] == ["ferceqr"]


def test_documented_tables_match_descriptor(descriptor: dict[str, Any]) -> None:
    assert {r["name"] for r in descriptor["resources"]} == EQR_TABLES


def test_resources_are_multipart_with_per_file_sizes_and_hashes(
    descriptor: dict[str, Any],
) -> None:
    """`path` is the first quarter, `extrapaths` the rest, and `parts` covers all."""
    for res in descriptor["resources"]:
        assert res["scheme"] == "multipart"
        assert res["format"] == "parquet"
        all_paths = [res["path"], *res["extrapaths"]]
        assert [p["path"] for p in res["parts"]] == all_paths
        assert res["bytes"] == sum(p["bytes"] for p in res["parts"])
        for part in res["parts"]:
            assert part["hash"].startswith("sha256:")
            assert part["path"].startswith(f"{res['name']}/")


def test_every_table_has_year_quarter_matching_file_names(
    descriptor: dict[str, Any],
) -> None:
    for res in descriptor["resources"]:
        fields = {f["name"]: f for f in res["schema"]["fields"]}
        assert "year_quarter" in fields
        assert all(
            p["path"].endswith(".parquet") and "q" in Path(p["path"]).stem
            for p in res["parts"]
        )


def test_table_descriptions_carry_most_recent_data_and_warnings(
    descriptor: dict[str, Any],
) -> None:
    for res in descriptor["resources"]:
        assert "Most-recent data:" in res["description"]
        assert "Usage Warnings" in res["description"]


def test_documented_size_claims(descriptor: dict[str, Any]) -> None:
    """The size warning in data-access.md: transactions ~114 GB, ~3.5 GB/quarter."""
    transactions = resource(descriptor, TRANSACTIONS)
    assert 100e9 < transactions["bytes"] < 130e9
    recent = [p["bytes"] for p in transactions["parts"][-4:]]
    assert all(2.5e9 < b < 4.5e9 for b in recent)
    assert resource(descriptor, "core_ferceqr__contracts")["bytes"] < 1e9
    assert resource(descriptor, SMALL_TABLE)["bytes"] < 1e6


# ---------------------------------------------------------------------------
# Column names used in the documented query examples
# ---------------------------------------------------------------------------


def test_columns_used_in_documented_examples_exist(descriptor: dict[str, Any]) -> None:
    names = {f["name"] for f in resource(descriptor, TRANSACTIONS)["schema"]["fields"]}
    documented = {
        "year_quarter",
        "seller_company_name",
        "customer_company_name",
        "transaction_quantity",
    }
    assert documented <= names, f"missing columns: {documented - names}"


# ---------------------------------------------------------------------------
# jq snippets from data-access.md
# ---------------------------------------------------------------------------


def test_jq_most_recent_quarter_and_size_per_table(descriptor_path: Path) -> None:
    rows = jq_lines(
        ".resources[] | [.name, .parts[-1].path, .bytes] | @tsv", descriptor_path
    )
    assert {row.split("\t")[0] for row in rows} == EQR_TABLES
    for row in rows:
        name, last_path, size = row.split("\t")
        assert last_path.startswith(f"{name}/") and int(size) > 0


def test_jq_transactions_quarters_for_one_year(descriptor_path: Path) -> None:
    rows = jq_lines(
        '.resources[] | select(.name == "core_ferceqr__transactions")'
        ' | .parts[] | select(.path | test("/2024q")) | [.path, .bytes] | @tsv',
        descriptor_path,
    )
    assert [r.split("\t")[0] for r in rows] == [
        f"core_ferceqr__transactions/2024q{q}.parquet" for q in (1, 2, 3, 4)
    ]


# ---------------------------------------------------------------------------
# Live reads, using the documented anonymous-S3 DuckDB pattern
# ---------------------------------------------------------------------------


def _anonymous_duckdb() -> duckdb.DuckDBPyConnection:
    """A connection with the anonymous path-style secret the reference doc gives."""
    con = duckdb.connect()
    con.execute(
        "CREATE OR REPLACE SECRET pudl_public (TYPE s3, PROVIDER config, "
        "KEY_ID '', SECRET '', REGION 'us-west-2', URL_STYLE 'path')"
    )
    return con


def test_descriptor_part_paths_resolve_relative_to_descriptor(
    descriptor: dict[str, Any],
) -> None:
    """A part path joined onto the descriptor's directory reads as a real Parquet file."""
    part = resource(descriptor, SMALL_TABLE)["parts"][0]["path"]
    rows = (
        _anonymous_duckdb()
        .execute(
            "SELECT count(*), list(DISTINCT year_quarter) FROM "
            f"read_parquet('s3://pudl.catalyst.coop/ferceqr/{part}')"
        )
        .fetchone()
    )
    assert rows is not None and rows[0] > 0
    assert set(rows[1]) == {Path(part).stem}


def test_documented_columns_are_in_the_parquet_schema(
    descriptor: dict[str, Any],
) -> None:
    """The big table's real Parquet schema (footer only) has the documented columns."""
    latest = resource(descriptor, TRANSACTIONS)["parts"][-1]["path"]
    described = (
        _anonymous_duckdb()
        .execute(
            f"DESCRIBE SELECT * FROM read_parquet('s3://pudl.catalyst.coop/ferceqr/{latest}')"
        )
        .fetchall()
    )
    names = {row[0] for row in described}
    for column in (
        "year_quarter",
        "seller_company_name",
        "customer_company_name",
        "transaction_quantity",
    ):
        assert column in names


def test_year_glob_with_year_quarter_filter(descriptor: dict[str, Any]) -> None:
    """The documented `2023q*` glob plus a `year_quarter` filter, on a small table."""
    rows = (
        _anonymous_duckdb()
        .execute(
            "SELECT count(*), list(DISTINCT year_quarter) FROM read_parquet("
            f"'s3://pudl.catalyst.coop/ferceqr/{SMALL_TABLE}/2023q*.parquet') "
            "WHERE year_quarter = '2023q1'"
        )
        .fetchone()
    )
    assert rows is not None and rows[0] > 0
    assert set(rows[1]) == {"2023q1"}


# ---------------------------------------------------------------------------
# Distributed docs stay on the current descriptor location
# ---------------------------------------------------------------------------


def test_skill_docs_use_current_descriptor_url() -> None:
    skill_dir = SKILL_ASSETS.parent
    docs = [skill_dir / "SKILL.md", *(skill_dir / "references").glob("*.md")]
    for doc in docs:
        assert "ferceqr_parquet_datapackage" not in doc.read_text(encoding="utf-8"), doc
    data_access = (skill_dir / "references" / "data-access.md").read_text(
        encoding="utf-8"
    )
    assert f"{EQR_BASE_URL}/datapackage.json" in data_access


# ---------------------------------------------------------------------------
# EQR documentation recipe: descriptor -> source page -> data dictionaries
# ---------------------------------------------------------------------------


def test_documented_jq_finds_the_source_page(descriptor_path: Path) -> None:
    """`.sources[0].documentation + ".md"` yields the EQR source page's markdown URL."""
    (page,) = jq_lines('.sources[0].documentation + ".md"', descriptor_path)
    assert page.startswith("https://docs.catalyst.coop/pudl/")
    assert page.endswith("/data_sources/ferceqr.html.md")


def test_source_page_lists_data_dictionary_downloads(descriptor_path: Path) -> None:
    """The page the recipe points at has dated data dictionary PDFs under _downloads/."""
    (page,) = jq_lines('.sources[0].documentation + ".md"', descriptor_path)
    with skip_if_docs_blocked():
        text = fetch_docs(page).text
    assert "Download additional documentation" in text
    assert "Data Dictionary" in text and "_downloads/" in text
