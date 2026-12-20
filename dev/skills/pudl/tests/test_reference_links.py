"""Tests that relative links between the pudl skill's markdown files resolve.

Checks every ``./`` and ``../`` link in ``SKILL.md`` and ``references/*.md`` for an
existing target file and, when the link has a ``#fragment``, a matching heading there.

Run:  pixi run pytest dev/skills/pudl/tests/test_reference_links.py -v
"""

import re
from pathlib import Path

import pytest

from .conftest import SKILL_ASSETS

SKILL_DIR = SKILL_ASSETS.parent
MARKDOWN = [SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))]
LINK = re.compile(r"\]\((\.{1,2}/[^)\s#]+)(?:#([^)\s]+))?\)")


def slug(heading: str) -> str:
    """Return the GitHub-style anchor for a heading."""
    text = re.sub(r"[`*_]", "", heading.strip().lower())
    text = re.sub(r"[^\w\s-]", "", text)
    return re.sub(r"\s", "-", text)


def anchors(path: Path) -> set[str]:
    """Return the heading anchors of a markdown file, ignoring fenced code."""
    found, fenced = set(), False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            fenced = not fenced
        elif not fenced and (match := re.match(r"#{1,6}\s+(.*)", line)):
            found.add(slug(match.group(1)))
    return found


@pytest.mark.parametrize("path", MARKDOWN, ids=lambda p: p.name)
def test_relative_links_resolve(path: Path) -> None:
    """Each relative link names an existing file, and its fragment a heading."""
    for target, fragment in LINK.findall(path.read_text(encoding="utf-8")):
        resolved = (path.parent / target).resolve()
        assert resolved.exists(), f"{path.name}: broken link {target}"
        if fragment and resolved.suffix == ".md":
            assert fragment in anchors(resolved), (
                f"{path.name}: no heading for #{fragment} in {target}"
            )
