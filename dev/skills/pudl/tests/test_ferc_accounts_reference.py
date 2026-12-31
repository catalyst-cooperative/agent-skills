"""Tests for the shared reference references/ferc-accounts-general.md.

Checks that its form-to-regulation table agrees with the shipped assets and with
``fetch_ferc_account.py``, that each form page it lists exists, and that its generic
queries work, so the one place that explains the eCFR recipes stays true.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc_accounts_reference.py -v
"""

import importlib.util
import json
import re
import subprocess

import pytest

from .conftest import FERC2_ACCOUNTS, SKILL_ASSETS, SKILL_SCRIPTS, fetch_descriptor

pytestmark = pytest.mark.usefixtures("ferc_metadata")

REFERENCE = SKILL_ASSETS.parent / "references" / "ferc-accounts-general.md"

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
    text = (REFERENCE.parent / "ferc-ecfr.md").read_text(encoding="utf-8")
    forms = re.findall(r"fetch_ferc_account\.py (\d+) ", text)
    assert forms
    assert set(forms) <= set(fetch.PARTS)


def test_every_form_row_links_its_page() -> None:
    """Each form's row links an existing page; Form 714 links one but has no account file."""
    rows = table_rows()
    for form in [*fetch.PARTS, "714"]:
        page = f"ferc{form}-accounts.md"
        assert (REFERENCE.parent / page).exists()
        assert f"./{page}" in rows[form][4]
    assert "./ferc714-accounts.md" in rows["714"][3]
    assert "ferc714_accounts.json" not in fetch_descriptor.METADATA


def test_ecfr_recipes_live_in_their_own_page() -> None:
    """The shared accounts page links the eCFR page, which holds the script recipes."""
    ecfr = REFERENCE.parent / "ferc-ecfr.md"
    assert "./ferc-ecfr.md" in REFERENCE.read_text(encoding="utf-8")
    assert "fetch_ferc_account.py" in ecfr.read_text(encoding="utf-8")
    assert "fetch_ferc_account.py" not in REFERENCE.read_text(encoding="utf-8").replace(
        "`scripts/fetch_ferc_account.py`", ""
    )


def test_generic_queries_list_sub_accounts_and_search_titles() -> None:
    """The documented parent and keyword queries return what the reference claims."""

    def run(expr: str) -> list[dict]:
        out = subprocess.run(
            ["jq", "-c", expr, str(FERC2_ACCOUNTS)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        return [json.loads(line) for line in out.splitlines() if line]

    subs = run('.accounts[] | select(.parent == "117") | {account, description}')
    assert {s["account"] for s in subs} >= {"117.1", "117.4"}
    hits = run(
        '[.accounts[] | select((.description // "") | test("regulatory"; "i"))]'
        " | .[] | {account, description}"
    )
    assert hits
