"""Tests for the Form 1 account examples in references/ferc1-accounts.md.

The generic lookup, range, parent and keyword queries from
references/ferc-accounts-general.md are tested here against Form 1 and in
test_ferc_accounts_reference.py against Form 2.

Runs each documented query against the real, shipped ferc1_accounts.json
and checks it returns what the reference claims. A failing test names the jq
expression that broke so an agent can find and fix the stale example.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc1_accounts.py -v
"""

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from .conftest import FERC1_ACCOUNTS, KNOWN_ACCOUNT

pytestmark = pytest.mark.usefixtures("ferc_metadata")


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


def test_lookup_specific_account() -> None:
    """Look up a specific account by number."""
    account = jq(f'.[] | select(.account == "{KNOWN_ACCOUNT}")', FERC1_ACCOUNTS)
    assert account["account"] == KNOWN_ACCOUNT
    assert isinstance(account["description"], str) and account["description"]


def test_find_accounts_in_numeric_range() -> None:
    """Numeric-range test('^18[0-9]') matches only 18x-prefixed accounts."""
    accounts = jq(
        '[.[] | select(.account | test("^18[0-9]"))] | .[] | {account, description}',
        FERC1_ACCOUNTS,
    )
    assert accounts, "Expected at least one account in the 180-189 range"
    for account in accounts:
        assert account["account"].startswith("18"), (
            f"Account {account['account']} does not start with '18'"
        )


def test_om_transmission_expense_accounts() -> None:
    """chart == 'om_expenses' and section == '2. Transmission Expenses' filters correctly."""
    accounts = jq(
        '[.[] | select(.chart == "om_expenses" and .section == "2. Transmission Expenses")] |'
        " .[] | {account, description, operation_type}",
        FERC1_ACCOUNTS,
    )
    assert accounts, "Expected at least one O&M transmission expense account"
    for account in accounts:
        assert isinstance(account["account"], str)


def test_major_only_accounts() -> None:
    """select(.major_only) returns only accounts flagged major_only == true."""
    all_accounts = jq(".", FERC1_ACCOUNTS)
    expected = {a["account"] for a in all_accounts if a["major_only"]}
    result = jq("[.[] | select(.major_only)] | .[].account", FERC1_ACCOUNTS)
    assert set(result) == expected
    assert expected, "Expected at least one major_only account"


def test_shape_of_the_data() -> None:
    """Every record has the documented fields, with the documented types."""
    accounts = jq(".", FERC1_ACCOUNTS)
    assert accounts, "ferc1_accounts.json should not be empty"
    expected_fields = {
        "account",
        "description",
        "chart",
        "section",
        "group",
        "operation_type",
        "major_only",
        "nonmajor_only",
        "reserved",
        "parent",
        "implied",
        "cfr_cite",
    }
    for account in accounts:
        assert set(account.keys()) == expected_fields, (
            f"Account {account.get('account')} has unexpected field set: {set(account.keys())}"
        )
        assert isinstance(account["major_only"], bool)
        assert isinstance(account["nonmajor_only"], bool)
        assert isinstance(account["reserved"], bool)


def test_accounts_are_unique() -> None:
    """INDEX(.account) in the documented join needs one record per account."""
    numbers = [a["account"] for a in jq(".", FERC1_ACCOUNTS)]
    assert len(numbers) == len(set(numbers))


def test_chart_values() -> None:
    """The chart values listed in the reference are the ones in the file."""
    charts = set(jq("[.[].chart] | unique | .[]", FERC1_ACCOUNTS))
    assert charts == {
        "balance_sheet",
        "electric_plant",
        "income",
        "retained_earnings",
        "operating_revenue",
        "om_expenses",
    }


def test_sub_accounts_have_parents_in_the_file() -> None:
    """Every dotted sub-account names a parent record, listed or implied."""
    records = jq(".", FERC1_ACCOUNTS)
    numbers = {a["account"] for a in records}
    for rec in records:
        if "." in rec["account"]:
            assert rec["parent"] == rec["account"].split(".")[0]
            assert rec["parent"] in numbers
        else:
            assert rec["parent"] is None


def test_implied_parents_have_no_description() -> None:
    """An implied parent has a null description and at least one sub-account."""
    records = jq(".", FERC1_ACCOUNTS)
    implied = [a for a in records if a["implied"]]
    assert implied
    for rec in implied:
        assert rec["description"] is None
        assert any(r["parent"] == rec["account"] for r in records)


def test_list_sub_accounts_of_a_parent() -> None:
    """select(.parent == "120") lists the sub-accounts documented in SKILL.md."""
    subs = jq('[.[] | select(.parent == "120")] | .[].account', FERC1_ACCOUNTS)
    assert subs
    assert all(a.startswith("120.") for a in subs)


def test_search_titles_tolerates_implied_parents() -> None:
    """(.description // "") | test(...) searches titles without erroring on null."""
    accounts = jq(
        '[.[] | select((.description // "") | test("regulatory"; "i"))] |'
        " .[] | {account, description}",
        FERC1_ACCOUNTS,
    )
    assert any(a["account"] == KNOWN_ACCOUNT for a in accounts)
