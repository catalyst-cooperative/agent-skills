"""Tests for the shared reference references/ferc-accounts-and-ecfr.md.

Checks that its form-to-regulation table agrees with the shipped assets and with
``fetch_ferc_account.py``, so the one place that explains the eCFR recipes stays true.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc_accounts_reference.py -v
"""

import importlib.util
import re

from .conftest import SKILL_ASSETS, SKILL_SCRIPTS

REFERENCE = SKILL_ASSETS.parent / "references" / "ferc-accounts-and-ecfr.md"

spec = importlib.util.spec_from_file_location(
    "fetch_ferc_account", SKILL_SCRIPTS / "fetch_ferc_account.py"
)
assert spec and spec.loader
fetch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch)


def table_rows() -> dict[str, list[str]]:
    """Return the form table keyed by form number."""
    rows = {}
    for line in REFERENCE.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) >= 6 and cells[0].isdigit():
            rows[cells[0]] = cells
    return rows


def test_table_covers_every_form_with_an_account_file() -> None:
    rows = table_rows()
    assert set(rows) == set(fetch.PARTS) | {"714"}


def test_table_parts_match_fetch_script() -> None:
    for form, part in fetch.PARTS.items():
        assert f"Part {part}" in table_rows()[form][2]


def test_linked_files_exist() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    links = re.findall(r"\]\((\.\./assets/[^)]+|\./[^)#]+)\)", text)
    assert links
    for link in links:
        assert (REFERENCE.parent / link).exists(), f"broken link: {link}"


def test_documented_script_invocations_use_valid_forms() -> None:
    text = REFERENCE.read_text(encoding="utf-8")
    forms = re.findall(r"fetch_ferc_account\.py (\d+) ", text)
    assert forms
    assert set(forms) <= set(fetch.PARTS)
