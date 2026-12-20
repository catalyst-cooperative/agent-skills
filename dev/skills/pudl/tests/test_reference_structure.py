"""Structure checks that keep the pudl references small and reliably discoverable.

An agent only reads a reference if SKILL.md points it there at the right moment, so
every reference must be routed from SKILL.md, and each one must stay short enough to
be worth opening in full.

Run:  pixi run pytest dev/skills/pudl/tests/test_reference_structure.py -v
"""

import re
from pathlib import Path

import pytest

SKILL_DIR = Path(__file__).parents[4] / "skills" / "pudl"
REFERENCES = sorted((SKILL_DIR / "references").glob("*.md"))
MAX_REFERENCE_LINES = 200
MAX_SKILL_LINES = 300

# The per-form FERC chart-of-accounts pages are listed together below the routing
# table rather than in it, and the FERC pages are intentionally short and flat.
NO_USE_THIS_WHEN = {
    "ferc-accounts-general.md",
    "ferc-ecfr.md",
    "ferc-schedules.md",
    "ferc1-accounts.md",
    "ferc2-accounts.md",
    "ferc6-accounts.md",
    "ferc60-accounts.md",
    "ferc714-accounts.md",
}


def _skill_links() -> set[str]:
    """Return the reference file names that SKILL.md links to."""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    return set(re.findall(r"\./references/([\w.-]+\.md)", text))


def test_every_reference_is_linked_from_skill_md() -> None:
    """An unlinked reference can never be triggered."""
    unlinked = {p.name for p in REFERENCES} - _skill_links()
    assert not unlinked, f"not linked from SKILL.md: {sorted(unlinked)}"


def test_skill_md_links_only_existing_references() -> None:
    """SKILL.md links must point at files that exist."""
    missing = _skill_links() - {p.name for p in REFERENCES}
    assert not missing, f"SKILL.md links to missing references: {sorted(missing)}"


@pytest.mark.parametrize("path", REFERENCES, ids=lambda p: p.name)
def test_reference_is_short(path: Path) -> None:
    """Small files give granular progressive disclosure."""
    n = len(path.read_text(encoding="utf-8").splitlines())
    assert n <= MAX_REFERENCE_LINES, f"{path.name} has {n} lines"


@pytest.mark.parametrize("path", REFERENCES, ids=lambda p: p.name)
def test_reference_opens_with_use_this_when(path: Path) -> None:
    """The first heading after the title says when to read the file."""
    if path.name in NO_USE_THIS_WHEN:
        pytest.skip("flat FERC page")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("# ")
    assert "## Use this when" in lines[:5], path.name


def test_skill_md_is_short() -> None:
    """SKILL.md is loaded in full on every activation."""
    n = len((SKILL_DIR / "SKILL.md").read_text(encoding="utf-8").splitlines())
    assert n <= MAX_SKILL_LINES, f"SKILL.md has {n} lines"


def test_routing_table_comes_before_the_workflow() -> None:
    """The reference routing table must be seen before the long workflow."""
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert text.index("## Which reference to read") < text.index("## Workflow overview")
