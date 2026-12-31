"""Tests for the jq examples and claims in references/ferc-schedules.md.

Runs each documented query against the real, shipped ``fercN_schedules.json`` files and
checks that the form table and field descriptions in the reference are still true.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc_schedules.py -v
"""

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    FERC1_SCHEDULES,
    FERC2_SCHEDULES,
    FERC6_SCHEDULES,
    FERC60_SCHEDULES,
    FERC714_SCHEDULES,
    KNOWN_ACCOUNT,
    KNOWN_FERC1_SCHEDULE,
    KNOWN_FERC2_SCHEDULE,
    SKILL_ASSETS,
)

pytestmark = pytest.mark.usefixtures("ferc_metadata")

REFERENCE = SKILL_ASSETS.parent / "references" / "ferc-schedules.md"

SCHEDULE_FILES = {
    "1": FERC1_SCHEDULES,
    "2": FERC2_SCHEDULES,
    "6": FERC6_SCHEDULES,
    "60": FERC60_SCHEDULES,
    "714": FERC714_SCHEDULES,
}
FIELDS = {
    "schedule",
    "page",
    "title",
    "description",
    "final_report_year",
    "pudl_tables",
    "derived_pudl_tables",
    "xbrl_tables",
    "dbf_tables",
    "ferc_accounts",
    "other_form_accounts",
}


def jq(expr: str, path: Path) -> Any:
    """Run a jq expression and return the parsed output (list if multi-line)."""
    result = subprocess.run(
        ["jq", "-c", expr, str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"jq exited {result.returncode}\nexpression: {expr!r}\nstderr: {result.stderr}"
    )
    lines = [ln for ln in result.stdout.strip().splitlines() if ln]
    if len(lines) == 1:
        return json.loads(lines[0])
    return [json.loads(ln) for ln in lines]


def as_list(value: Any) -> list:
    """Normalize jq's single-vs-multi line result to a list."""
    return value if isinstance(value, list) else [value]


def table_rows() -> dict[str, list[str]]:
    """Return the reference's form table keyed by form number."""
    rows = {}
    for line in REFERENCE.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 6 and cells[0].isdigit():
            rows[cells[0]] = cells
    return rows


def test_find_schedules_mentioning_topic() -> None:
    """A case-insensitive test() over description finds schedules about a topic."""
    schedules = jq(
        '[.schedules[] | select(.description | test("storage"; "i"))] | .[] | {schedule, title}',
        FERC2_SCHEDULES,
    )
    assert schedules


def test_schedules_linked_to_account() -> None:
    """select(.ferc_accounts[] == ...) resolves the schedules that cite an account."""
    schedules = jq(
        f'[.schedules[] | select(.ferc_accounts[] == "{KNOWN_ACCOUNT}")] | .[] | {{schedule, title}}',
        FERC1_SCHEDULES,
    )
    assert schedules


def test_pudl_table_names_for_schedule() -> None:
    """Get PUDL table names for a specific schedule."""
    tables = as_list(
        jq(
            f'.schedules[] | select(.schedule == "{KNOWN_FERC1_SCHEDULE}") | .pudl_tables[]',
            FERC1_SCHEDULES,
        )
    )
    assert tables
    assert {t.split("_")[0] for t in tables} == {"core", "out"}


def test_xbrl_and_dbf_tables_for_schedule() -> None:
    """The documented {xbrl_tables, dbf_tables} projection returns both arrays."""
    tables = jq(
        f'.schedules[] | select(.schedule == "{KNOWN_FERC2_SCHEDULE}") | {{xbrl_tables, dbf_tables}}',
        FERC2_SCHEDULES,
    )
    assert tables["xbrl_tables"]
    assert tables["dbf_tables"]


def test_look_up_schedule_by_page() -> None:
    """Page 103 of Form 60 is Schedule II."""
    schedule = jq(
        '.schedules[] | select(.page == "103" and .final_report_year == null)'
        " | {schedule, page, title}",
        FERC60_SCHEDULES,
    )
    assert schedule["schedule"] == "II"


def test_reused_numbers_are_the_documented_ones() -> None:
    """The numbers with both a dropped and a current schedule are those in the table."""

    def reused(form: str, field: str) -> set[str]:
        records = jq(".schedules", SCHEDULE_FILES[form])
        dropped = {r[field] for r in records if r["final_report_year"]}
        return (dropped - {None}) & {
            r[field] for r in records if not r["final_report_year"]
        }

    assert reused("1", "page") == {"106", "429"}
    assert reused("60", "page") == {"308"}
    assert reused("60", "schedule") == {"XVII", "XVIII"}


@pytest.mark.parametrize(("form", "count", "year"), [("1", 11, 2001), ("60", 4, 2007)])
def test_dropped_schedules(form: str, count: int, year: int) -> None:
    """The documented counts and years of the dropped schedules match the files."""
    dropped = jq(
        ".schedules[] | select(.final_report_year)"
        " | {page, title, final_report_year, dbf_tables}",
        SCHEDULE_FILES[form],
    )
    assert len(dropped) == count
    assert {d["final_report_year"] for d in dropped} == {year}
    assert all(d["dbf_tables"] for d in dropped)


def test_composite_tables_match_the_index() -> None:
    """The composite table section lists each table's schedules as the index does."""
    combined: dict[str, set[str]] = {}
    for record in jq(".schedules", FERC1_SCHEDULES):
        for table in record["derived_pudl_tables"]:
            combined.setdefault(table, set()).add(record["schedule"])
    text = REFERENCE.read_text(encoding="utf-8")
    documented = dict(
        re.findall(r"^\| `(out_ferc1__\w+)` +\| ([\w, ]+?) +\|", text, re.MULTILINE)
    )
    assert documented
    for table, schedules in documented.items():
        assert set(schedules.split(", ")) == combined[table], table


def test_schedules_with_pudl_tables() -> None:
    """select(.pudl_tables | length > 0) returns only integrated schedules."""
    schedules = as_list(
        jq(
            "[.schedules[] | select(.pudl_tables | length > 0)] | .[] | {schedule, title, pudl_tables}",
            FERC1_SCHEDULES,
        )
    )
    assert schedules
    assert all(s["pudl_tables"] for s in schedules)


@pytest.mark.parametrize("form", SCHEDULE_FILES)
def test_every_record_has_the_documented_fields(form: str) -> None:
    """Every record in every form's file has the documented typed fields."""
    records = jq(".schedules", SCHEDULE_FILES[form])
    assert records
    for record in records:
        assert set(record) >= FIELDS, (form, record.get("schedule"))
        for field in ("pudl_tables", "xbrl_tables", "dbf_tables", "ferc_accounts"):
            assert isinstance(record[field], list)
        assert isinstance(record["other_form_accounts"], dict)


def test_table_lists_every_form_with_its_counts() -> None:
    """The form table's schedule and integrated-schedule counts match the files."""
    rows = table_rows()
    assert set(rows) == set(SCHEDULE_FILES)
    for form, path in SCHEDULE_FILES.items():
        records = jq(".schedules", path)
        cells = rows[form]
        dropped = sum(1 for r in records if r["final_report_year"])
        count = f"{len(records) - dropped}" + (
            f" + {dropped} dropped" if dropped else ""
        )
        assert cells[2] == count, form
        integrated = sum(1 for r in records if r["pudl_tables"])
        pudl_cell = cells[4]
        if integrated:
            assert pudl_cell.startswith(str(integrated)), (form, pudl_cell)
        else:
            assert pudl_cell == "none", (form, pudl_cell)


def test_table_dbf_column_matches_files() -> None:
    """Only Form 714 lacks DBF tables, as the table's raw-directory column says."""
    for form, path in SCHEDULE_FILES.items():
        has_dbf = any(r["dbf_tables"] for r in jq(".schedules", path))
        assert has_dbf == (form != "714"), form
        assert ("_dbf/" in table_rows()[form][5]) == has_dbf, form


def test_other_form_account_claims() -> None:
    """The schedules documented as citing another form's accounts are exactly those."""
    expected = {
        "1": {"110", "114"},
        "2": {"110", "112", "114", "118"},
        "6": set(),
        "60": {"I", "XVI"},
        "714": set(),
    }
    for form, schedules in expected.items():
        found = {
            r["schedule"]
            for r in jq(".schedules", SCHEDULE_FILES[form])
            if r["other_form_accounts"]
        }
        assert found == schedules, form


def test_linked_files_exist() -> None:
    """Every relative link in the reference resolves to a file."""
    text = REFERENCE.read_text(encoding="utf-8")
    links = re.findall(r"\]\((\.\./[^)#]+|\./[^)#]+)", text)
    assert links
    for link in links:
        assert (REFERENCE.parent / link).exists(), f"broken link: {link}"
