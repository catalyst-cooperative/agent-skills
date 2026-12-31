"""Consistency checks on the published fercN_schedules.json files (Forms 1, 2, 6, 60, 714).

The PUDL repository compiles and tests these files; these checks cover what the skill
relies on when it queries them: the structure the recipes assume, informative text,
accounts that resolve in the right chart, and table names that exist in the published
descriptors (when those are cached; see fetch_descriptor.CACHE_DIR).

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc_schedules_integrity.py -v
"""

import json
import re
from typing import Any

import pytest

from .conftest import FERC_METADATA_DIR, fetch_descriptor

pytestmark = pytest.mark.usefixtures("ferc_metadata")

FORMS = ["1", "2", "6", "60", "714"]
CHART_FORMS = ["1", "2", "6", "60"]
TABLE_FIELDS = ("pudl_tables", "derived_pudl_tables", "xbrl_tables", "dbf_tables")
KEYS = {
    "schedule",
    "page",
    "title",
    "description",
    "final_report_year",
    *TABLE_FIELDS,
    "ferc_accounts",
    "other_form_accounts",
}
ACCOUNT_RE = re.compile(r"^\d{2,3}(\.\d+)?$")
CACHE = fetch_descriptor.CACHE_DIR
# Charts a form's schedules may cite besides its own.
CITABLE = {"1": {"2"}, "2": {"1"}, "6": set(), "60": {"1", "2"}, "714": set()}


def load(form: str) -> list[dict[str, Any]]:
    """Load a published schedules file."""
    path = FERC_METADATA_DIR / f"ferc{form}_schedules.json"
    return json.loads(path.read_text())["schedules"]


def by_page(form: str) -> dict[str, dict[str, Any]]:
    """Map page to schedule for the schedules on the current form."""
    return {e["page"]: e for e in load(form) if e["final_report_year"] is None}


def accounts(form: str) -> set[str]:
    """Return the account numbers in a form's published chart of accounts."""
    path = FERC_METADATA_DIR / f"ferc{form}_accounts.json"
    return {r["account"] for r in json.loads(path.read_text())["accounts"]}


def resource_names(name: str) -> set[str] | None:
    """Return resource names from a cached datapackage, or None if not cached."""
    path = CACHE / name
    if not path.exists():
        return None
    return {r["name"] for r in json.loads(path.read_text())["resources"]}


@pytest.mark.parametrize("form", FORMS)
def test_schedule_entries_have_expected_structure(form: str) -> None:
    """Every entry has the documented keys (PUDL may add others) and typed values."""
    entries = load(form)
    assert entries
    for e in entries:
        assert set(e) >= KEYS, e.get("schedule")
        assert e["schedule"] is None or e["schedule"].strip()
        assert e["final_report_year"] is None or isinstance(e["final_report_year"], int)
        assert e["title"].strip(), f"ferc{form} {e['schedule']}: empty title"
        for field in TABLE_FIELDS:
            assert e[field] == sorted(set(e[field]))
        for a in e["ferc_accounts"]:
            assert ACCOUNT_RE.match(a) or "-" in a, (
                f"ferc{form} {e['schedule']}: bad account {a!r}"
            )


@pytest.mark.parametrize("form", FORMS)
def test_schedules_are_unique(form: str) -> None:
    """A page has one current schedule, and may also have a dropped one."""
    keys = [(e["page"], e["final_report_year"]) for e in load(form)]
    assert len(keys) == len(set(keys))


@pytest.mark.parametrize("form", FORMS)
def test_descriptions_are_informative(form: str) -> None:
    """A description must say more than the title does."""
    for e in load(form):
        desc = e["description"].strip()
        assert desc, f"ferc{form} {e['schedule']}: empty description"
        assert desc.lower() != e["title"].lower()
        assert len(desc) >= 40, f"ferc{form} {e['schedule']}: description too short"


@pytest.mark.parametrize("form", FORMS)
def test_xbrl_tables_exist_in_cached_datapackage(form: str) -> None:
    """XBRL table names come from the XBRL datapackage."""
    names = resource_names(f"ferc{form}_xbrl_datapackage.json")
    if names is None:
        pytest.skip("cached XBRL datapackage not available")
    for e in load(form):
        for t in e["xbrl_tables"]:
            assert t in names, f"ferc{form} {e['schedule']}: unknown XBRL table {t}"


@pytest.mark.parametrize("form", ["1", "2", "6", "60"])
def test_dbf_tables_exist_in_cached_datapackage(form: str) -> None:
    """DBF table names come from the DBF datapackage."""
    names = resource_names(f"ferc{form}_dbf_datapackage.json")
    if names is None:
        pytest.skip("cached DBF datapackage not available")
    for e in load(form):
        for t in e["dbf_tables"]:
            assert t in names, f"ferc{form} {e['schedule']}: unknown DBF table {t}"


@pytest.mark.parametrize("form", FORMS)
def test_pudl_tables_exist_in_cached_descriptor(form: str) -> None:
    """PUDL table names come from the PUDL Parquet descriptor."""
    names = resource_names("pudl_parquet_datapackage.json")
    if names is None:
        pytest.skip("cached PUDL descriptor not available")
    for e in load(form):
        for t in e["pudl_tables"] + e["derived_pudl_tables"]:
            assert t in names, f"ferc{form} {e['schedule']}: unknown PUDL table {t}"


def test_form714_has_no_dbf_tables_and_links_pudl_tables() -> None:
    """Form 714 is XBRL-only in this index; PUDL tables derive from its schedules."""
    entries = {e["schedule"]: e for e in load("714")}
    assert all(not e["dbf_tables"] for e in entries.values())
    assert (
        "core_ferc714__respondent_id" in entries["Part I - Schedule 1"]["pudl_tables"]
    )
    demand = entries["Part III - Schedule 2"]["pudl_tables"]
    assert "core_ferc714__hourly_planning_area_demand" in demand


@pytest.mark.parametrize("form", CHART_FORMS)
def test_accounts_resolve_in_the_right_chart(form: str) -> None:
    """ferc_accounts are in the form's own chart; other_form_accounts in a citable one."""
    own = accounts(form)
    for e in load(form):
        for a in e["ferc_accounts"]:
            assert a in own, f"ferc{form} {e['schedule']}: {a} not in Form {form} chart"
        for other, listed in e["other_form_accounts"].items():
            assert other in CITABLE[form], f"ferc{form} cites Form {other}'s chart"
            for a in listed:
                assert a in accounts(other), (
                    f"ferc{form} {e['schedule']}: {a} not in Form {other} chart"
                )


def test_form714_cites_no_accounts() -> None:
    """Form 714 has no chart of accounts, so no schedule cites one."""
    assert all(
        not e["ferc_accounts"] and not e["other_form_accounts"] for e in load("714")
    )


def test_form60_schedules_map_to_pages() -> None:
    """Schedule I, the comparative balance sheet, is page 101."""
    entries = by_page("60")
    assert entries["101"]["schedule"] == "I"
    assert {"1", "2", "101", "301", "303", "307", "308"} <= set(entries)
    assert entries["101"]["xbrl_tables"] == ["comparative_balance_sheet_001_instant"]
    assert entries["101"]["dbf_tables"] == ["f60_i_comp_bal"]
    assert {"457", "457.1"} <= set(entries["307"]["ferc_accounts"])
