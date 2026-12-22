"""Tests that only the intended files are distributed to users.

Users get this repository's skills three ways: a plugin marketplace install, a clone via
`npx skills`, and GitHub's "Download ZIP". Development files (tests, evals, docs, tooling)
must not ride along: they bloat the install, and eval fixtures could leak expected answers
into an agent's context.

- Plugin installs copy only each marketplace entry's `source` directory, so that
  directory must be `skills/`, never the repository root.
- Each skill directory may hold only the standard skill parts and no stray files.
- `.gitattributes` marks every other top-level path `export-ignore`, which trims the
  ZIP download and `git archive` output.

Run:  pixi run test-distribution
"""

import json
import re
import subprocess
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).parents[2]
SKILLS = REPO / "skills"
MARKETPLACE = REPO / ".claude-plugin" / "marketplace.json"

# Top-level paths that belong in a ZIP download. Everything else must be export-ignored.
DISTRIBUTED = {".claude-plugin", "LICENSE", "README.md", "CHANGELOG.md", "skills"}
# Parts a skill directory may contain (the Agent Skills layout).
SKILL_PARTS = {"SKILL.md", "assets", "references", "scripts"}
FORBIDDEN_SUFFIXES = (".pyc", ".log", ".bak", ".orig", ".swp")
FORBIDDEN_NAMES = {".DS_Store", "__pycache__"}
SKILLS_SIZE_BUDGET_BYTES = 3_000_000


def _git(*args: str) -> list[str]:
    result = subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True, check=True
    )
    return [line for line in result.stdout.splitlines() if line]


def _shippable_files(root: str) -> list[str]:
    """Tracked files plus untracked files that git doesn't ignore (what a commit would add)."""
    tracked = _git("ls-files", "--", root)
    untracked = _git("ls-files", "--others", "--exclude-standard", "--", root)
    return sorted(set(tracked) | set(untracked))


def _skill_dirs() -> list[Path]:
    return sorted(p for p in SKILLS.iterdir() if p.is_dir())


def test_skill_directories_contain_only_standard_parts() -> None:
    for path in _shippable_files("skills"):
        parts = Path(path).parts
        assert len(parts) >= 3, f"unexpected file directly under skills/: {path}"
        assert parts[2] in SKILL_PARTS, f"{path}: not a standard skill part"
        assert not set(parts) & FORBIDDEN_NAMES, f"{path}: stray file"
        assert not path.endswith(FORBIDDEN_SUFFIXES), f"{path}: stray file"


def test_each_skill_has_a_skill_md_whose_name_matches_its_folder() -> None:
    for skill in _skill_dirs():
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        match = re.search(r"^name:\s*(\S+)\s*$", text, re.MULTILINE)
        assert match, f"{skill.name}: no name in SKILL.md frontmatter"
        assert match.group(1) == skill.name


def test_skills_stay_within_the_size_budget() -> None:
    total = sum((REPO / p).stat().st_size for p in _shippable_files("skills"))
    assert total < SKILLS_SIZE_BUDGET_BYTES, (
        f"skills/ ships {total:,} bytes; the budget is {SKILLS_SIZE_BUDGET_BYTES:,}. "
        "Move large or generated data out of skills/ or raise the budget deliberately."
    )


def test_marketplace_plugins_install_only_the_skills_directory() -> None:
    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    assert marketplace["plugins"]
    for plugin in marketplace["plugins"]:
        source = plugin["source"]
        assert isinstance(source, str)
        assert (REPO / source).resolve() == SKILLS.resolve(), (
            f"{plugin['name']}: source {source!r} would copy more than skills/ "
            "into every install"
        )
        for skill_path in plugin["skills"]:
            skill_dir = (REPO / source / skill_path).resolve()
            assert (skill_dir / "SKILL.md").is_file(), f"{plugin['name']}: {skill_path}"


def test_pudl_plugin_bundles_the_skills_pudl_requires() -> None:
    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    bundles = {
        p["name"]: {Path(s).name for s in p["skills"]} for p in marketplace["plugins"]
    }
    assert {"pudl", "datapackage"} <= bundles["pudl-data"]


@pytest.mark.parametrize(
    "top_level", sorted({p.split("/")[0] for p in _git("ls-files")} - DISTRIBUTED)
)
def test_non_distributed_top_level_paths_are_export_ignored(top_level: str) -> None:
    attr = _git("check-attr", "export-ignore", "--", top_level)[0]
    assert attr.endswith(": set"), (
        f"{top_level} is not in DISTRIBUTED and not export-ignored in .gitattributes; "
        "add it to one or the other"
    )


@pytest.mark.parametrize("top_level", sorted(DISTRIBUTED))
def test_distributed_top_level_paths_are_not_export_ignored(top_level: str) -> None:
    attr = _git("check-attr", "export-ignore", "--", top_level)[0]
    assert not attr.endswith(": set"), f"{top_level} is distributed but export-ignored"


def test_zip_download_contains_only_distributed_paths() -> None:
    result = subprocess.run(
        ["git", "archive", "--worktree-attributes", "--format=tar", "HEAD"],
        cwd=REPO,
        capture_output=True,
        check=True,
    )
    listing = subprocess.run(
        ["tar", "-t"], input=result.stdout, capture_output=True, check=True
    ).stdout.decode()
    top_levels = {line.split("/")[0] for line in listing.splitlines() if line}
    assert top_levels <= DISTRIBUTED, (
        f"unexpected in ZIP download: {top_levels - DISTRIBUTED}"
    )


def test_chat_app_zips_have_one_skill_folder_at_the_root(tmp_path: Path) -> None:
    subprocess.run(
        [str(REPO / "dev/scripts/build-skill-zips.sh"), str(tmp_path), "HEAD"],
        cwd=REPO,
        check=True,
        capture_output=True,
    )
    skills = sorted(p.name for p in SKILLS.iterdir() if p.is_dir())
    for skill in skills:
        with zipfile.ZipFile(tmp_path / f"{skill}.zip") as zf:
            names = zf.namelist()
        assert {n.split("/")[0] for n in names} == {skill}
        assert names.count(f"{skill}/SKILL.md") == 1
        assert not [n for n in names if any(x.startswith(".") for x in n.split("/"))]
    assert (tmp_path / "SHA256SUMS.txt").read_text().count(".zip") == len(skills)


@pytest.mark.parametrize(
    "skill", sorted(p.name for p in SKILLS.iterdir() if p.is_dir())
)
def test_skill_frontmatter_follows_agent_skills_spec(skill: str) -> None:
    import yaml

    text = (SKILLS / skill / "SKILL.md").read_text(encoding="utf-8")
    frontmatter = yaml.safe_load(text.split("---")[1])
    metadata = frontmatter["metadata"]
    assert isinstance(metadata, dict), "metadata must be a map, not a list"
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in metadata.items())
    assert len(frontmatter["description"]) <= 1024
    assert len(frontmatter["compatibility"]) <= 500
