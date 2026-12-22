"""Check that relative links between the distributed skill files resolve.

Every relative Markdown link in ``plugins/catalyst-cooperative/skills/`` must point at
a file that exists, and a link with a ``#fragment`` must name a heading in the target
file. Fragments are
compared with the anchors GitHub generates from headings, which is also how agents
and readers navigate the raw files. Links inside fenced code blocks are ignored, and
so are ``#`` comment lines in those blocks, which are not headings. Needs no network.

Run:  pixi run pytest dev/tests/test_internal_links.py -v
"""

import re
from pathlib import Path

import pytest

SKILLS_DIR = Path(__file__).parents[2] / "plugins" / "catalyst-cooperative" / "skills"
MARKDOWN_FILES = sorted(SKILLS_DIR.glob("*/**/*.md"))

FENCE_RE = re.compile(r"^\s*(```|~~~)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
EXTERNAL_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)


def prose_lines(path: Path) -> list[str]:
    """The lines of a Markdown file outside fenced code blocks."""
    lines, in_fence = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if not in_fence:
            lines.append(line)
    return lines


def github_anchor(heading: str) -> str:
    """The anchor GitHub generates for a heading's text."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading)  # keep link text only
    text = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    """Every anchor a file's headings produce, with GitHub's suffixes for repeats."""
    seen: dict[str, int] = {}
    result = set()
    for line in prose_lines(path):
        match = HEADING_RE.match(line)
        if not match:
            continue
        anchor = github_anchor(match.group(2))
        count = seen.get(anchor, 0)
        seen[anchor] = count + 1
        result.add(anchor if count == 0 else f"{anchor}-{count}")
    return result


def broken_links(path: Path) -> list[str]:
    """Describe each relative link in a file that does not resolve."""
    problems = []
    for line in prose_lines(path):
        for target in LINK_RE.findall(line):
            if EXTERNAL_RE.match(target):
                continue
            file_part, _, fragment = target.partition("#")
            linked = (path.parent / file_part).resolve() if file_part else path
            if not linked.exists():
                problems.append(f"{target}: no such file")
            elif (
                fragment and linked.suffix == ".md" and fragment not in anchors(linked)
            ):
                problems.append(f"{target}: no heading with anchor #{fragment}")
    return problems


def test_skill_markdown_files_found() -> None:
    assert MARKDOWN_FILES, f"no Markdown files under {SKILLS_DIR}; is the path stale?"


def test_github_anchor_matches_github() -> None:
    assert (
        github_anchor(
            "Source provenance: package-level `sources`, referenced by resources"
        )
        == "source-provenance-package-level-sources-referenced-by-resources"
    )
    assert github_anchor("Raw input archives (Zenodo)") == "raw-input-archives-zenodo"
    assert (
        github_anchor("Getting the tools without changing the user's environment")
        == "getting-the-tools-without-changing-the-users-environment"
    )


@pytest.mark.parametrize(
    "path", MARKDOWN_FILES, ids=lambda p: str(p.relative_to(SKILLS_DIR))
)
def test_relative_links_resolve(path: Path) -> None:
    assert broken_links(path) == []
