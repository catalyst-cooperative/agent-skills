"""Every script in the repository prints usage information for ``-h`` and ``--help``.

Agents and maintainers discover how to call a script by asking it, so a script that
ignores ``--help`` and runs (or fails on an unexpected argument) is a defect.
The check covers the distributed scripts under ``plugins/catalyst-cooperative/skills/*/scripts/`` and the
development scripts under ``dev/skills/*/scripts/`` and ``dev/scripts/``.

Run:  pixi run pytest dev/skills/pudl/tests/test_scripts_help.py -v
"""

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).parents[4]
SCRIPTS = sorted(
    path
    for pattern in (
        "plugins/catalyst-cooperative/skills/*/scripts/*",
        "dev/skills/*/scripts/*",
        "dev/scripts/*",
    )
    for path in REPO_ROOT.glob(pattern)
    if path.suffix in {".py", ".sh"}
)


def test_scripts_are_found() -> None:
    assert SCRIPTS, "no scripts found; is the glob stale?"


@pytest.mark.parametrize("flag", ["-h", "--help"])
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_script_prints_usage(script: Path, flag: str, tmp_path: Path) -> None:
    command = (
        [sys.executable, str(script)] if script.suffix == ".py" else ["sh", str(script)]
    )
    result = subprocess.run(
        [*command, flag],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "usage" in result.stdout.lower()
    # Nothing was created in the scratch directory: --help must not run the script.
    assert not any(tmp_path.iterdir())
