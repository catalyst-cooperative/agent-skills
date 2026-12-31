"""Tests for the jq examples in the Form 2, 6, and 60 account references.

Runs each documented query against the shipped ``fercN_accounts.json`` and checks it
returns what the reference claims.
The Form 1 examples are in test_ferc1_accounts.py.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc_accounts_forms.py -v
"""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from .conftest import FERC2_ACCOUNTS, FERC6_ACCOUNTS, FERC60_ACCOUNTS

pytestmark = pytest.mark.usefixtures("ferc_metadata")

COMMON_FIELDS = {
    "account",
    "description",
    "chart",
    "section",
    "group",
    "operation_type",
    "placement_inferred",
    "reserved",
    "parent",
    "implied",
    "cfr_cite",
}


def jq(expr: str, path: Path) -> Any:
    """Run a jq expression and return the parsed output (list if multi-line)."""
    result = subprocess.run(
        ["jq", "-c", expr, str(path)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, (
        f"jq exited {result.returncode}\nexpression: {expr!r}\nstderr: {result.stderr}"
    )
    lines = [ln for ln in result.stdout.strip().splitlines() if ln]
    if len(lines) == 1:
        return json.loads(lines[0])
    return [json.loads(ln) for ln in lines]


def test_ferc2_lookup_specific_account() -> None:
    """Look up Form 2 account 489.2."""
    account = jq('.accounts[] | select(.account == "489.2")', FERC2_ACCOUNTS)
    assert account["chart"] == "operating_revenue"
    assert account["cfr_cite"] == "18 CFR Part 201"


def test_ferc2_underground_storage_plant() -> None:
    """The documented group filter returns underground storage plant accounts."""
    accounts = jq(
        '[.accounts[] | select(.chart == "gas_plant" and .group == "Underground Storage Plant")]'
        " | .[] | {account, description}",
        FERC2_ACCOUNTS,
    )
    assert accounts
    assert all(a["account"].startswith("35") for a in accounts)


def test_ferc2_transmission_operation_expenses() -> None:
    """The documented O&M section and operation_type filter returns accounts."""
    accounts = jq(
        '[.accounts[] | select(.chart == "om_expenses" and .section == "3. Transmission Expenses"'
        ' and .operation_type == "Operation")] | .[] | {account, description}',
        FERC2_ACCOUNTS,
    )
    assert accounts
    assert all(
        a["account"].startswith("85") or a["account"].startswith("86") for a in accounts
    )


def test_ferc2_charts_and_fields() -> None:
    """The documented chart values and the flag fields are in the file."""
    records = jq(".accounts", FERC2_ACCOUNTS)
    assert {r["chart"] for r in records} == {
        "balance_sheet",
        "gas_plant",
        "income",
        "retained_earnings",
        "operating_revenue",
        "om_expenses",
    }
    for r in records:
        assert set(r) >= COMMON_FIELDS | {"major_only", "nonmajor_only"}


def test_ferc6_lookup_hyphenated_account() -> None:
    """Form 6 sub-accounts use a hyphen, as documented."""
    account = jq('.accounts[] | select(.account == "19-5")', FERC6_ACCOUNTS)
    assert account["chart"] == "balance_sheet"
    assert "10-5" in jq("[.accounts[].account]", FERC6_ACCOUNTS)


def test_ferc6_current_liabilities() -> None:
    """The documented group filter returns the current liability accounts."""
    accounts = jq(
        '[.accounts[] | select(.chart == "balance_sheet" and .group == "Current Liabilities")]'
        " | .[] | {account, description}",
        FERC6_ACCOUNTS,
    )
    assert accounts
    assert all(50 <= float(a["account"].replace("-", ".")) < 60 for a in accounts)


def test_ferc6_property_accounts_share_titles() -> None:
    """Gathering, trunk, and general series carry the same title (101, 151, 171)."""
    by_account = {a["account"]: a for a in jq(".accounts", FERC6_ACCOUNTS)}
    assert {by_account[n]["description"] for n in ("101", "151", "171")} == {"Land"}
    pipe = jq(
        '[.accounts[] | select(.chart == "carrier_property" and (.description | test("pipe"; "i")))]'
        " | .[] | {account, description}",
        FERC6_ACCOUNTS,
    )
    assert pipe


def test_ferc6_charts_and_fields() -> None:
    """The documented chart values are in the file and there are no Major/Nonmajor flags."""
    records = jq(".accounts", FERC6_ACCOUNTS)
    assert {r["chart"] for r in records} == {
        "balance_sheet",
        "carrier_property",
        "operating_revenue",
        "operating_expenses",
        "income",
        "retained_income",
    }
    for r in records:
        assert set(r) >= COMMON_FIELDS


def test_ferc60_lookup_and_section_cite() -> None:
    """cfr_cite points at the eCFR section for the account."""
    account = jq('.accounts[] | select(.account == "930.2")', FERC60_ACCOUNTS)
    assert account["cfr_cite"] == "18 CFR 367.9302"


def test_ferc60_current_and_accrued_liabilities() -> None:
    """The documented group filter returns Form 60 current liability accounts."""
    accounts = jq(
        '[.accounts[] | select(.chart == "balance_sheet" and .group == "Current and Accrued Liabilities")]'
        " | .[] | {account, description}",
        FERC60_ACCOUNTS,
    )
    assert accounts
    assert all(231 <= float(a["account"]) < 250 for a in accounts)


def test_ferc60_range_only_accounts() -> None:
    """Exactly the two O&M range sections are range records, as documented."""
    ranges = jq(
        '[.accounts[] | select(.account | test("-"))] | .[] | {account, description, cfr_cite}',
        FERC60_ACCOUNTS,
    )
    assert {r["account"] for r in ranges} == {"500-598", "800-894"}


def test_ferc60_ranges_point_at_other_charts() -> None:
    """The two range records say which form's accounts they use."""
    uses = {
        r["account"]: r["uses_form"]
        for r in jq(".accounts", FERC60_ACCOUNTS)
        if r["uses_form"]
    }
    assert uses == {"500-598": "1", "800-894": "2"}


def test_ferc6_hyphen_sub_accounts_have_parents() -> None:
    """Form 6 treats 19-5 as a sub-account of 19."""
    records = {r["account"]: r for r in jq(".accounts", FERC6_ACCOUNTS)}
    assert records["19-5"]["parent"] == "19"
    assert "19" in records
    assert not any(r["implied"] for r in records.values())


def test_ferc2_implied_parent_117() -> None:
    """117 is an implied parent of 117.1-117.4 in the Form 2 chart."""
    parent = jq('.accounts[] | select(.account == "117")', FERC2_ACCOUNTS)
    assert parent["implied"] is True and parent["description"] is None
    subs = jq('[.accounts[] | select(.parent == "117")] | .[].account', FERC2_ACCOUNTS)
    assert subs == ["117.1", "117.2", "117.3", "117.4"]


def test_ferc60_charts_and_fields() -> None:
    """The documented chart values are in the file, and section is always null."""
    records = jq(".accounts", FERC60_ACCOUNTS)
    assert {r["chart"] for r in records} == {
        "balance_sheet",
        "service_company_property",
        "income",
        "retained_earnings",
        "operating_revenue",
        "om_expenses",
    }
    for r in records:
        assert set(r) >= COMMON_FIELDS | {"uses_form"}
        assert r["section"] is None
