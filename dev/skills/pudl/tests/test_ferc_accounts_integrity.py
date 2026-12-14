"""Integrity checks between each form's schedules and the charts of accounts.

Each form has its own chart of accounts, and a schedule's account references are
classified when the schedules are compiled:

- ``ferc_accounts`` must resolve in the form's own ``fercN_accounts.json``: a listed
  account, an implied parent, or (Form 60) a range record such as ``500-598``.
- ``other_form_accounts[M]`` must resolve in ``fercM_accounts.json`` for a chart the
  form can cite (Forms 1 and 2 cite each other, Form 60 cites Forms 1 and 2).

References that no chart confirms are left out of the schedules and recorded in
``dev/skills/pudl/assets/ferc_unconfirmed_accounts.json``.
``PENDING`` is the reviewed list of those; each needs a person to decide whether the
form's text or the CFR is the odd one out, so they are not fixed automatically.
The test fails if a new one appears or a listed one disappears, so the list shrinks as
entries are fixed by hand.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc_accounts_integrity.py -v
"""

import json
from pathlib import Path

import pytest

from .conftest import (
    DEV_ASSETS,
    FERC1_ACCOUNTS,
    FERC1_SCHEDULES,
    FERC2_ACCOUNTS,
    FERC2_SCHEDULES,
    FERC6_ACCOUNTS,
    FERC6_SCHEDULES,
    FERC60_ACCOUNTS,
    FERC60_SCHEDULES,
)

FORMS = {
    "1": (FERC1_SCHEDULES, FERC1_ACCOUNTS),
    "2": (FERC2_SCHEDULES, FERC2_ACCOUNTS),
    "6": (FERC6_SCHEDULES, FERC6_ACCOUNTS),
    "60": (FERC60_SCHEDULES, FERC60_ACCOUNTS),
}
CHARTS = {form: accounts for form, (_, accounts) in FORMS.items()}

# Charts a form may cite besides its own.
CITES = {"1": {"2"}, "2": {"1"}, "6": set(), "60": {"1", "2"}}

# References no chart confirms, by form, with the schedules that cite them.
# Pending manual review.
PENDING: dict[str, dict[str, list[str]]] = {
    # Page 336 labels amortization of underground storage land "Account 402.2";
    # the CFR number for that account is 404.2.
    "2": {"402.2": ["336"]},
    # Form 60's income statement line is numbered 409.4; the CFR numbers income taxes
    # on extraordinary items 409.3.
    "60": {"409.4": ["301"]},
}


def load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("form", sorted(FORMS))
def test_own_accounts_resolve_in_own_chart(form: str) -> None:
    """Every ``ferc_accounts`` entry is in the form's own chart (listed or implied)."""
    chart = {r["account"] for r in load(CHARTS[form])}
    missing = {
        (s["schedule"], a)
        for s in load(FORMS[form][0])
        for a in s["ferc_accounts"]
        if a not in chart
    }
    assert not missing, (
        f"Form {form} schedule accounts not in its chart: {sorted(missing)}"
    )


@pytest.mark.parametrize("form", sorted(FORMS))
def test_other_form_accounts_resolve_in_the_named_chart(form: str) -> None:
    """Every ``other_form_accounts`` entry is in a chart the form can cite."""
    charts = {g: {r["account"] for r in load(CHARTS[g])} for g in FORMS}
    missing = []
    for sched in load(FORMS[form][0]):
        for other, accounts in sched["other_form_accounts"].items():
            assert other in CITES[form], (
                f"Form {form} schedule {sched['schedule']} cites Form {other}"
            )
            missing += [
                (sched["schedule"], other, a)
                for a in accounts
                if a not in charts[other]
            ]
    assert not missing, f"Form {form} cross-form accounts not in that chart: {missing}"


@pytest.mark.parametrize("form", sorted(FORMS))
def test_account_lists_are_unique(form: str) -> None:
    for sched in load(FORMS[form][0]):
        lists = [sched["ferc_accounts"], *sched["other_form_accounts"].values()]
        for accounts in lists:
            assert len(accounts) == len(set(accounts)), sched["schedule"]


def test_unconfirmed_references_match_the_reviewed_list() -> None:
    """The compiler's unconfirmed references are exactly the reviewed-pending ones."""
    recorded = load(DEV_ASSETS / "ferc_unconfirmed_accounts.json")
    actual = {form: refs for form, refs in recorded.items() if refs}
    assert actual == PENDING


def test_ranges_are_not_enumerated() -> None:
    """A range cites the accounts its chart has, not every number in between.

    Form 2 schedules 299 and 300 cite ``Accounts 480-495``; the chart has no 486.
    """
    for sched in load(FERC2_SCHEDULES):
        assert "486" not in sched["ferc_accounts"], sched["schedule"]


def test_form60_ranges_resolve_to_the_chart_they_use() -> None:
    """Schedule 303's 500-598 and 800-894 members are filed under Forms 1 and 2."""
    sched = next(s for s in load(FERC60_SCHEDULES) if s["schedule"] == "303")
    other = sched["other_form_accounts"]
    assert "560" in other["1"] or "500" in other["1"]
    assert any(a.startswith("85") for a in other["2"])


@pytest.mark.parametrize("form", sorted(FORMS))
def test_accounts_are_unique_and_cited(form: str) -> None:
    """One record per account, each with an eCFR citation for 18 CFR."""
    records = load(CHARTS[form])
    numbers = [r["account"] for r in records]
    assert len(numbers) == len(set(numbers))
    assert records
    assert all(r["cfr_cite"].startswith("18 CFR ") for r in records)
    assert all(r["description"] or r["implied"] for r in records)


@pytest.mark.parametrize("form", sorted(FORMS))
def test_excluded_accounts_have_reasons_and_stay_out(form: str) -> None:
    """``exclude_accounts`` in the schedule text files carry a reason and are honoured."""
    text_path = DEV_ASSETS / "ferc_schedule_text" / f"ferc{form}.json"
    if not text_path.exists():
        pytest.skip(f"no schedule text file for Form {form}")
    text = load(text_path)
    schedules = {s["schedule"]: s for s in load(FORMS[form][0])}
    for schedule, entry in text.items():
        for account, reason in entry.get("exclude_accounts", {}).items():
            assert isinstance(reason, str) and reason.strip(), (
                f"Form {form} schedule {schedule} excludes {account} without a reason"
            )
            assert account not in schedules[schedule]["ferc_accounts"]
            for accounts in schedules[schedule]["other_form_accounts"].values():
                assert account not in accounts
