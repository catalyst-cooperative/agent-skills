"""Tests for references/ferc-cross-referencing.md.

Covers the jq patterns for joining ferc1/ferc2_schedules.json against ferc1_accounts.json.

Run:  pixi run pytest dev/skills/pudl/tests/test_cross_reference.py -v
"""

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import pytest

from .conftest import (
    FERC1_ACCOUNTS,
    FERC1_SCHEDULES,
    FERC2_ACCOUNTS,
    FERC2_SCHEDULES,
    FERC_METADATA_DIR,
    KNOWN_ACCOUNT,
    SKILL_ASSETS,
)

pytestmark = pytest.mark.usefixtures("ferc_metadata")


def run_shell(command: str) -> str:
    """Run a documented shell one-liner (may include a pipeline) and return stdout."""
    result = subprocess.run(
        command, shell=True, capture_output=True, text=True, cwd=Path.cwd(), check=False
    )
    assert result.returncode == 0, (
        f"Command exited {result.returncode}\ncommand: {command}\nstderr: {result.stderr}"
    )
    return result.stdout


def jq(expr: str, path: Path) -> Any:
    result = subprocess.run(
        ["jq", "-c", expr, str(path)], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, (
        f"jq exited {result.returncode}\nstderr: {result.stderr}"
    )
    lines = [ln for ln in result.stdout.strip().splitlines() if ln]
    if len(lines) == 1:
        return json.loads(lines[0])
    return [json.loads(ln) for ln in lines]


def test_find_ferc1_schedules_by_account() -> None:
    """Find all Form 1 schedules that reference a specific account number."""
    result = jq(
        f'[.schedules[] | select(.ferc_accounts[] == "{KNOWN_ACCOUNT}")] | .[] | {{schedule, title}}',
        FERC1_SCHEDULES,
    )
    assert result, f"Expected at least one FERC1 schedule referencing {KNOWN_ACCOUNT}"


def test_find_ferc2_schedules_by_account() -> None:
    """Find all Form 2 schedules that reference a specific account number."""
    result = jq(
        '[.schedules[] | select(.ferc_accounts[] == "489.2")] | .[] | {schedule, title}',
        FERC2_SCHEDULES,
    )
    assert result, "Expected at least one FERC2 schedule referencing account 489.2"


def test_account_definitions_for_schedule(tmp_path: Path) -> None:
    """Get all account definitions for a specific Form 1 schedule, via xargs join."""
    sched = "232"
    accounts_path = FERC1_ACCOUNTS
    schedules_path = FERC1_SCHEDULES
    command = (
        f"jq --arg s '{sched}' '.schedules[] | select(.schedule == $s) | .ferc_accounts[]' "
        f"'{schedules_path}' | "
        f"xargs -I{{}} jq -c --arg a {{}} '.accounts[] | select(.account == $a)' '{accounts_path}'"
    )
    stdout = run_shell(command)
    lines = [ln for ln in stdout.strip().splitlines() if ln]
    assert lines, f"Expected account definitions for FERC1 schedule {sched}"
    accounts = [json.loads(ln) for ln in lines]
    for account in accounts:
        assert account["account"]
        assert account["description"]


def test_slurpfile_index_join_for_ferc1_topic() -> None:
    """--slurpfile + INDEX() join: resolve account descriptions for a topical keyword search."""
    command = (
        f"jq -c --slurpfile accounts '{FERC1_ACCOUNTS}' '\n"
        "  ($accounts[0].accounts | INDEX(.account)) as $acct_lookup\n"
        "  | .schedules[]\n"
        '  | select(.description | test("regulatory asset"; "i"))\n'
        "  | .schedule as $sched | .title as $title | .pudl_tables as $tables\n"
        "  | .ferc_accounts[]\n"
        "  | {schedule: $sched, title: $title, pudl_tables: $tables,\n"
        "     account: ., account_description: $acct_lookup[.].description}\n"
        f"' '{FERC1_SCHEDULES}'"
    )
    stdout = run_shell(command)
    lines = [ln for ln in stdout.strip().splitlines() if ln]
    assert lines, "Expected at least one row for the 'regulatory asset' topic search"
    rows = [json.loads(ln) for ln in lines]
    for row in rows:
        assert row["schedule"]
        assert row["account"]
        assert row["account_description"], (
            f"account {row['account']} on schedule {row['schedule']} "
            "did not resolve to a description via the INDEX() lookup"
        )


def test_ferc2_topic_search_needs_no_join() -> None:
    """Single-file Form 2 topic search (no account join required)."""
    result = jq(
        '[.schedules[] | select(.description | test("storage"; "i"))] | .[] | {schedule, title, xbrl_tables}',
        FERC2_SCHEDULES,
    )
    assert result, "Expected at least one Form 2 schedule matching 'storage'"


def test_find_schedules_citing_an_account_or_its_sub_accounts() -> None:
    """split(".")[0] matches 164 and its sub-accounts 164.1-164.3."""
    result = jq(
        '[.schedules[] | select(any(.ferc_accounts[]; split(".")[0] == "164"))] | .[] | {schedule, title}',
        FERC2_SCHEDULES,
    )
    assert result, "Expected a Form 2 schedule citing 164 or a sub-account"
    rows = result if isinstance(result, list) else [result]
    assert "220" in {r["schedule"] for r in rows}


def test_resolve_other_form_accounts_with_the_other_forms_chart() -> None:
    """Form 1 schedule 110's gas accounts resolve through the Form 2 chart."""
    command = (
        f"jq -c --slurpfile gas '{FERC2_ACCOUNTS}' '\n"
        "  ($gas[0].accounts | INDEX(.account)) as $lookup\n"
        '  | .schedules[] | select(.schedule == "110") | .other_form_accounts["2"][]\n'
        "  | {account: ., description: $lookup[.].description}\n"
        f"' '{FERC1_SCHEDULES}'"
    )
    rows = [json.loads(ln) for ln in run_shell(command).strip().splitlines() if ln]
    assert rows, "Expected gas accounts on Form 1 schedule 110"
    by_account = {r["account"]: r["description"] for r in rows}
    assert by_account["164.1"]
    # 117 is an implied parent: it resolves, with a null description.
    assert "117" in by_account and by_account["117"] is None


SKILL_MD = SKILL_ASSETS.parent / "references" / "ferc-cross-referencing.md"


def _documented_reverse_lookup(form: str, account: str) -> str:
    """The reverse-lookup command, with FORM and ACCT set for this call."""
    match = re.search(
        r"```bash\n(FORM=1 ACCT=426\.4 .*?)\n```",
        SKILL_MD.read_text(encoding="utf-8"),
        re.DOTALL,
    )
    assert match, (
        "no documented account reverse-lookup recipe found in ferc-cross-referencing.md"
    )
    return match.group(1).replace("FORM=1 ACCT=426.4", f"FORM={form} ACCT={account}", 1)


def _reverse_lookup(form: str, account: str) -> list[dict[str, Any]]:
    result = subprocess.run(
        _documented_reverse_lookup(form, account),
        shell=True,
        capture_output=True,
        text=True,
        cwd=SKILL_ASSETS.parent,
        env={**os.environ, "CACHE": str(FERC_METADATA_DIR)},
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return [json.loads(ln) for ln in result.stdout.splitlines() if ln]


def test_reverse_lookup_finds_pudl_xbrl_and_dbf_tables_for_an_account() -> None:
    """Account 426.4 resolves to the Form 1 income statement and its three table kinds."""
    rows = _reverse_lookup("1", "426.4")
    sched114 = [r for r in rows if r["form"] == "1" and r["schedule"] == "114"]
    assert sched114
    assert sched114[0]["pudl_tables"]
    assert sched114[0]["xbrl_tables"]
    assert sched114[0]["dbf_tables"]


def test_reverse_lookup_reports_raw_only_schedules() -> None:
    """930.2 reaches schedule 335, which has raw tables but no integrated table."""
    rows = _reverse_lookup("1", "930.2")
    sched335 = [r for r in rows if r["schedule"] == "335"]
    assert sched335
    assert sched335[0]["pudl_tables"] == []
    assert sched335[0]["xbrl_tables"]


def test_reverse_lookup_matches_a_parent_account_and_sub_accounts() -> None:
    """A schedule citing 426 covers 426.4, and 426 finds schedules citing 426.x."""
    assert {r["schedule"] for r in _reverse_lookup("1", "426.4")} == {
        r["schedule"] for r in _reverse_lookup("1", "426")
    }


def test_reverse_lookup_includes_other_forms_citing_the_account() -> None:
    """Form 1 schedule 110 cites Form 2 gas accounts; a Form 2 lookup finds it."""
    rows = _reverse_lookup("2", "117.1")
    assert {"1", "2"} <= {r["form"] for r in rows}


def test_reverse_lookup_of_an_unknown_account_is_empty() -> None:
    assert _reverse_lookup("1", "999.99") == []
