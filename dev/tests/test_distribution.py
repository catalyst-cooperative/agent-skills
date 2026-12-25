"""Tests that only the intended files are distributed to users.

This repository is one Agent Plugins plugin, `plugins/catalyst-cooperative/`, plus a
Claude marketplace file. Users get the skills three ways: a plugin marketplace install, a
clone via `npx skills`, and GitHub's "Download ZIP". Development files (tests, evals,
docs, tooling) must not ride along: they bloat the install, and eval fixtures could leak
expected answers into an agent's context.

- Plugin installs copy only the marketplace entry's `source` directory, so that directory
  must be the plugin root, never the repository root.
- The plugin root holds only the files the Agent Plugins spec defines, and each skill
  directory holds only the standard skill parts and no stray files.
- `plugin.json` validates against the Agent Plugins schema and agrees with the
  marketplace entry.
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
PLUGIN = REPO / "plugins" / "catalyst-cooperative"
SKILLS = PLUGIN / "skills"
PLUGIN_REL = PLUGIN.relative_to(REPO).as_posix()
SKILLS_REL = SKILLS.relative_to(REPO).as_posix()
MANIFEST = PLUGIN / "plugin.json"
MANIFEST_SCHEMA = (
    Path(__file__).parent / "assets" / "agent-plugins-1.1.0-plugin.schema.json"
)
MARKETPLACE = REPO / ".claude-plugin" / "marketplace.json"

# Top-level paths that belong in a ZIP download. Everything else must be export-ignored.
DISTRIBUTED = {".claude-plugin", "LICENSE", "README.md", "CHANGELOG.md", "plugins"}
# Entries the plugin root may contain: the fixed locations of Agent Plugins 1.1.0.
PLUGIN_ROOT_ENTRIES = {"plugin.json", "skills", "assets", "mcp.json", "hooks.json"}
ICON_NAME = re.compile(r"^icon\.[a-z0-9]+$")
# Parts a skill directory may contain (the Agent Skills layout).
SKILL_PARTS = {"SKILL.md", "assets", "references", "scripts"}
FORBIDDEN_SUFFIXES = (".pyc", ".log", ".bak", ".orig", ".swp")
FORBIDDEN_NAMES = {".DS_Store", "__pycache__"}
PLUGIN_SIZE_BUDGET_BYTES = 3_000_000


def _git(*args: str) -> list[str]:
    result = subprocess.run(
        ["git", *args], cwd=REPO, capture_output=True, text=True, check=True
    )
    return [line for line in result.stdout.splitlines() if line]


def _index_tree() -> str:
    """The tree of the staged files, which is what a commit would contain."""
    return _git("write-tree")[0]


def _shippable_files(root: str) -> list[str]:
    """Tracked files plus untracked files that git doesn't ignore (what a commit would add)."""
    tracked = _git("ls-files", "--", root)
    untracked = _git("ls-files", "--others", "--exclude-standard", "--", root)
    return sorted(set(tracked) | set(untracked))


def _skill_dirs() -> list[Path]:
    return sorted(p for p in SKILLS.iterdir() if p.is_dir())


def test_plugin_root_contains_only_agent_plugins_locations() -> None:
    plugin_depth = len(Path(PLUGIN_REL).parts)
    for path in _shippable_files(PLUGIN_REL):
        parts = Path(path).parts
        assert parts[plugin_depth] in PLUGIN_ROOT_ENTRIES, (
            f"{path}: not a plugin location"
        )
        if parts[plugin_depth] == "assets":
            assert len(parts) == plugin_depth + 2 and ICON_NAME.match(parts[-1]), (
                f"{path}: assets/ may hold only icon.<ext>"
            )


def test_skill_directories_contain_only_standard_parts() -> None:
    depth = len(SKILLS.relative_to(REPO).parts)
    for path in _shippable_files(SKILLS_REL):
        parts = Path(path).parts
        assert len(parts) > depth + 1, f"unexpected file directly under skills/: {path}"
        assert parts[depth + 1] in SKILL_PARTS, f"{path}: not a standard skill part"
        assert not set(parts) & FORBIDDEN_NAMES, f"{path}: stray file"
        assert not path.endswith(FORBIDDEN_SUFFIXES), f"{path}: stray file"


def test_each_skill_has_a_skill_md_whose_name_matches_its_folder() -> None:
    for skill in _skill_dirs():
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        match = re.search(r"^name:\s*(\S+)\s*$", text, re.MULTILINE)
        assert match, f"{skill.name}: no name in SKILL.md frontmatter"
        assert match.group(1) == skill.name


def test_plugin_stays_within_the_size_budget() -> None:
    total = sum((REPO / p).stat().st_size for p in _shippable_files(PLUGIN_REL))
    assert total < PLUGIN_SIZE_BUDGET_BYTES, (
        f"the plugin ships {total:,} bytes; the budget is {PLUGIN_SIZE_BUDGET_BYTES:,}. "
        "Move large or generated data out of the plugin or raise the budget deliberately."
    )


def _manifest() -> dict:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _marketplace_entry() -> dict:
    marketplace = json.loads(MARKETPLACE.read_text(encoding="utf-8"))
    assert len(marketplace["plugins"]) == 1, "one plugin per marketplace"
    return marketplace["plugins"][0]


def test_plugin_manifest_validates_against_the_agent_plugins_schema() -> None:
    import jsonschema

    schema = json.loads(MANIFEST_SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(_manifest(), schema)


def test_plugin_manifest_declares_a_calendar_version() -> None:
    assert re.fullmatch(r"20\d\d\.\d{1,2}\.\d+", _manifest()["version"]), (
        "version must follow the v20* tag format without the leading v, e.g. 2026.12.0"
    )


def test_plugin_icon_is_a_square_png() -> None:
    icon = PLUGIN / "assets" / "icon.png"
    data = icon.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = int.from_bytes(data[16:20]), int.from_bytes(data[20:24])
    assert width == height >= 256


def test_marketplace_installs_only_the_plugin_directory() -> None:
    entry = _marketplace_entry()
    source = entry["source"]
    assert isinstance(source, str)
    assert (REPO / source).resolve() == PLUGIN.resolve(), (
        f"source {source!r} must be the plugin root, or installs copy more than the plugin"
    )


def test_marketplace_entry_lets_claude_discover_the_skills() -> None:
    """Claude finds skills/ by convention; a `skills` list would be one more thing to maintain.

    `strict: false` plus a `skills` list also makes `claude plugin validate` report
    "pathsNotRead" for every listed skill.
    """
    entry = _marketplace_entry()
    assert "skills" not in entry
    assert "strict" not in entry


def test_marketplace_entry_agrees_with_the_plugin_manifest() -> None:
    manifest, entry = _manifest(), _marketplace_entry()
    for field in (
        "name",
        "description",
        "homepage",
        "repository",
        "license",
        "keywords",
    ):
        assert entry[field] == manifest[field], f"{field} differs from plugin.json"
    assert "version" not in entry, "version lives only in plugin.json"


def test_plugin_bundles_the_skills_pudl_requires() -> None:
    assert {"pudl", "datapackage"} <= {p.name for p in _skill_dirs()}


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
        ["git", "archive", "--worktree-attributes", "--format=tar", _index_tree()],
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
        [str(REPO / "dev/scripts/build-skill-zips.sh"), str(tmp_path), _index_tree()],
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
