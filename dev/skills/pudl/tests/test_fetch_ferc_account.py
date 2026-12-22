"""Tests for plugins/catalyst-cooperative/skills/pudl/scripts/fetch_ferc_account.py.

The text-extraction helpers are tested offline against small XML fragments shaped like
the eCFR output.
The last two tests call the live eCFR API, like the other live tests in this suite.

Run:  pixi run pytest dev/skills/pudl/tests/test_fetch_ferc_account.py -v
"""

import importlib.util
import urllib.error
from email.message import Message

import pytest

from .conftest import SKILL_SCRIPTS

spec = importlib.util.spec_from_file_location(
    "fetch_ferc_account", SKILL_SCRIPTS / "fetch_ferc_account.py"
)
assert spec and spec.loader
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)

PART_XML = """<DIV5>
<P>Intro text.</P>
<HD5>10-5 Special deposits.
</HD5>
<P>Deposits of cash.</P>
<HD5>102, 152 Right of way.
</HD5></P>
<P>The cost of rights of way.</P>
<NOTE><P>Note: keep records.</P></NOTE>
<HD5>103, 153 Line pipe.
</HD5>
<P>Pipe.</P>
</DIV5>"""

# Shared headings can list dotted accounts, and some sub-accounts are only list items.
LISTED_XML = """<DIV5>
<HD5>117, 167, 186.1 Asset retirement costs.
</HD5>
<P>Retirement costs.</P>
<HD5>351 Structures and improvements.
</HD5>
<P>This account shall be subdivided as follows:</P>
<EXTRACT>
<FP-1>351.1 Well structures.
</FP-1>
</EXTRACT>
<HD5>352 Wells.
</HD5>
</DIV5>"""


def test_account_text_stops_at_next_heading() -> None:
    text = fetch.account_text(PART_XML, "10-5")
    assert text.splitlines()[0] == "10-5 Special deposits."
    assert "Deposits of cash." in text
    assert "Right of way" not in text


def test_account_text_finds_shared_heading_in_any_position() -> None:
    for account in ("102", "152"):
        text = fetch.account_text(PART_XML, account)
        assert "102, 152 Right of way." in text
        assert "keep records" in text
        assert "Line pipe" not in text


def test_parent_without_heading_prints_its_sub_accounts() -> None:
    xml = """<DIV5>
<HD5>117.1 Gas stored-base gas.
</HD5>
<P>Base gas.</P>
<HD5>117.2 System balancing gas.
</HD5>
<P>Balancing gas.</P>
<HD5>118 Other.
</HD5>
</DIV5>"""
    text = fetch.account_text(xml, "117")
    assert "no heading of its own" in text
    assert "Base gas." in text and "Balancing gas." in text
    assert "Other." not in text


def test_account_text_finds_shared_heading_with_a_dotted_account() -> None:
    for account in ("117", "167", "186.1"):
        assert "Retirement costs." in fetch.account_text(LISTED_XML, account)


def test_sub_account_without_heading_prints_its_parent() -> None:
    text = fetch.account_text(LISTED_XML, "351.1")
    assert text.startswith("Account 351.1 is described under account 351:")
    assert "351.1 Well structures." in text
    assert "352 Wells" not in text


def test_sub_account_its_parent_does_not_mention_is_unknown() -> None:
    with pytest.raises(SystemExit):
        fetch.account_text(LISTED_XML, "351.9")


def test_account_text_exits_for_unknown_account() -> None:
    with pytest.raises(SystemExit):
        fetch.account_text(PART_XML, "999")


def test_to_text_unescapes_and_drops_tags() -> None:
    assert fetch.to_text("<P>a &amp; <I>b</I></P><P>c</P>") == "a & b\nc"


@pytest.mark.parametrize(
    ("code", "error"), [(404, SystemExit), (500, urllib.error.HTTPError)]
)
def test_only_missing_text_is_explained(
    monkeypatch: pytest.MonkeyPatch, code: int, error: type[BaseException]
) -> None:
    def fail(url: str) -> bytes:
        raise urllib.error.HTTPError(url, code, "error", Message(), None)

    monkeypatch.setattr(fetch, "http_get", fail)
    monkeypatch.setattr(fetch, "latest_ecfr_date", lambda: "2026-12-28")
    with pytest.raises(error) as excinfo:
        fetch.fetch_xml("2016-12-31", "101")
    if code == 404:
        message = str(excinfo.value)
        assert "Part 101 on 2016-12-31" in message
        assert "from 2017-01-03 to 2026-12-28" in message


def test_live_earliest_date_has_every_chart() -> None:
    for part, section in (("352", None), ("367", "367.9302")):
        assert fetch.fetch_xml(fetch.FIRST_DATE, part, section)


def test_live_earlier_edition_has_a_since_dropped_account() -> None:
    old = fetch.account_text(fetch.fetch_xml("2023-01-01", "101"), "351")
    assert "Energy Storage Equipment" in old


def test_live_form6_account() -> None:
    xml = fetch.fetch_xml(fetch.latest_ecfr_date(), "352")
    assert "rights of way" in fetch.account_text(xml, "152").lower()


def test_live_form60_section() -> None:
    xml = fetch.fetch_xml(fetch.latest_ecfr_date(), "367", "367.9302")
    assert "Miscellaneous general expenses" in fetch.to_text(xml)


def test_live_implied_parent_prints_sub_accounts() -> None:
    xml = fetch.fetch_xml(fetch.latest_ecfr_date(), "201")
    text = fetch.account_text(xml, "117")
    assert "117.1" in text and "117.4" in text


def test_live_eqr_section_35_10b() -> None:
    """The EQR filing requirement documented in ferc-eqr.md is reachable this way."""
    xml = fetch.fetch_xml(fetch.latest_ecfr_date(), "35", "35.10b")
    text = fetch.to_text(xml)
    assert "Electric Quarterly Report" in text
    assert "de minimis" in text


FORM60 = [
    {
        "account": "930.2",
        "implied": False,
        "parent": None,
        "cfr_cite": "18 CFR 367.9302",
    },
    {"account": "407", "implied": True, "parent": None, "cfr_cite": "18 CFR 367.4073"},
    {
        "account": "407.3",
        "implied": False,
        "parent": "407",
        "cfr_cite": "18 CFR 367.4073",
    },
    {
        "account": "407.4",
        "implied": False,
        "parent": "407",
        "cfr_cite": "18 CFR 367.4074",
    },
]


def test_form60_account_maps_to_its_section() -> None:
    assert fetch.form60_sections("930.2", FORM60) == ["367.9302"]


def test_form60_implied_parent_maps_to_its_sub_accounts_sections() -> None:
    assert fetch.form60_sections("407", FORM60) == ["367.4073", "367.4074"]


def test_form60_unknown_account_exits() -> None:
    with pytest.raises(SystemExit):
        fetch.form60_sections("999", FORM60)
