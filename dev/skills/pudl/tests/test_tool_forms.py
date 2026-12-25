"""The documented ways of running DuckDB and frictionless are consistent and work.

Every shell example in the distributed skills uses the ``uvx`` form for these two
tools, so that each example is complete as written for a user who has neither
installed; the skills say once how to resolve a tool (``PATH`` first, then ``uvx``).
This module checks that no example uses the bare command, and that the ``uvx`` forms
the skills document actually run.

Run:  pixi run pytest dev/skills/pudl/tests/test_tool_forms.py -v
"""

import re
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[4]
SKILL_DOCS = sorted((REPO_ROOT / "plugins/catalyst-cooperative/skills").rglob("*.md"))
SHELL_BLOCK_RE = re.compile(r"```(?:bash|sh|shell|console)\n(.*?)```", re.DOTALL)
BARE_TOOL_RE = re.compile(r"^(?:[A-Za-z_]+=\S+\s+)*(duckdb|frictionless)\s")

DUCKDB_UVX = ["uvx", "--from", "duckdb-cli>=2", "duckdb"]


def _bare_tool_lines() -> list[str]:
    found = []
    for doc in SKILL_DOCS:
        text = doc.read_text(encoding="utf-8")
        for block in SHELL_BLOCK_RE.findall(text):
            for line in block.splitlines():
                if BARE_TOOL_RE.match(line.strip()):
                    found.append(f"{doc.relative_to(REPO_ROOT)}: {line.strip()}")
    return found


def test_shell_examples_use_the_uvx_form_for_duckdb_and_frictionless() -> None:
    assert _bare_tool_lines() == []


def test_documented_duckdb_uvx_form_runs_version_2_or_newer() -> None:
    result = subprocess.run(
        [*DUCKDB_UVX, "--version"], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    match = re.search(r"v?(\d+)\.\d+", result.stdout)
    assert match and int(match.group(1)) >= 2, result.stdout


def test_documented_frictionless_uvx_form_runs() -> None:
    result = subprocess.run(
        ["uvx", "frictionless", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "doc",
    [
        "plugins/catalyst-cooperative/skills/datapackage/SKILL.md",
        "plugins/catalyst-cooperative/skills/pudl/references/data-locations-and-setup.md",
    ],
)
def test_each_skill_states_the_tool_rule_once(doc: str) -> None:
    text = (REPO_ROOT / doc).read_text(encoding="utf-8")
    assert text.count("already on `PATH`") == 1
