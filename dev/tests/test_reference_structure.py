"""Structure checks that keep every skill's references small and reliably discoverable.

An agent only reads a reference if SKILL.md points it there at the right moment, so
every reference must be routed from SKILL.md, and each one must stay short enough to
be worth opening in full.

Run:  pixi run pytest dev/tests/test_reference_structure.py -v
"""

import re
from pathlib import Path

import pytest

SKILLS = ("datapackage", "pudl")
SKILLS_DIR = Path(__file__).parents[2] / "plugins/catalyst-cooperative/skills"
REFERENCES = [
    p
    for skill in SKILLS
    for p in sorted((SKILLS_DIR / skill / "references").glob("*.md"))
]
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


def _skill_links(skill: str) -> set[str]:
    """Return the reference file names that a skill's SKILL.md links to."""
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    return set(re.findall(r"\./references/([\w.-]+\.md)", text))


def _names(skill: str) -> set[str]:
    return {p.name for p in (SKILLS_DIR / skill / "references").glob("*.md")}


@pytest.mark.parametrize("skill", SKILLS)
def test_every_reference_is_linked_from_skill_md(skill: str) -> None:
    """An unlinked reference can never be triggered."""
    unlinked = _names(skill) - _skill_links(skill)
    assert not unlinked, f"not linked from {skill}/SKILL.md: {sorted(unlinked)}"


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_md_links_only_existing_references(skill: str) -> None:
    """SKILL.md links must point at files that exist."""
    missing = _skill_links(skill) - _names(skill)
    assert not missing, (
        f"{skill}/SKILL.md links to missing references: {sorted(missing)}"
    )


@pytest.mark.parametrize(
    "path", REFERENCES, ids=lambda p: f"{p.parent.parent.name}/{p.name}"
)
def test_reference_is_short(path: Path) -> None:
    """Small files give granular progressive disclosure."""
    n = len(path.read_text(encoding="utf-8").splitlines())
    assert n <= MAX_REFERENCE_LINES, f"{path.name} has {n} lines"


@pytest.mark.parametrize(
    "path", REFERENCES, ids=lambda p: f"{p.parent.parent.name}/{p.name}"
)
def test_reference_opens_with_use_this_when(path: Path) -> None:
    """The first heading after the title says when to read the file."""
    if path.name in NO_USE_THIS_WHEN:
        pytest.skip("flat FERC page")
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("# ")
    assert "## Use this when" in lines[:5], path.name


@pytest.mark.parametrize("skill", SKILLS)
def test_skill_md_is_short(skill: str) -> None:
    """SKILL.md is loaded in full on every activation."""
    n = len((SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8").splitlines())
    assert n <= MAX_SKILL_LINES, f"{skill}/SKILL.md has {n} lines"


@pytest.mark.parametrize("skill", SKILLS)
def test_routing_table_comes_before_the_workflow(skill: str) -> None:
    """The reference routing table must be seen before the long workflow."""
    text = (SKILLS_DIR / skill / "SKILL.md").read_text(encoding="utf-8")
    assert text.index("## Which reference to read") < text.index("## Workflow overview")
