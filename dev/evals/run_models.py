#!/usr/bin/env python3
"""Run the skill evals on several models, one after another.

Each model is an Inspect run config in ``dev/evals/models/``, named without its
``.yaml``. By default, run every local tier (``local-*.yaml``) with and without
both skills. Models run one at a time, so that a local server has only one
loaded and their speeds can be compared.

Options after ``--`` go to every ``inspect eval``, for example::

    pixi run -e evals eval-models local-16gb local-32gb -- -T network=true --epochs 5

Answers are graded by the eval task's default judge, a cheap hosted model,
unless ``--judge`` names another or ``-- -T judge=false`` turns grading off.

Logs go to ``<log-dir>/<model>/``. A run that fails does not stop the others,
but the exit status is then 1. See "Comparing models" in docs/running-evals.md.
"""

import argparse
import shlex
import subprocess
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import yaml

EVALS_DIR = Path(__file__).resolve().parent
MODELS_DIR = EVALS_DIR / "models"
SKILLS = ("datapackage", "pudl")
ARMS = ("with_skills", "without_skills")
# Run only when asked for, as it has no datapackage cases.
EXTRA_ARMS = ("mcp",)


def model_names(pattern: str = "*") -> list[str]:
    """Names of the model configs matching a glob, smallest local tier first."""

    def tier(path: Path) -> tuple[int, str]:
        metadata = yaml.safe_load(path.read_text()).get("metadata", {})
        return metadata.get("memory_gb", 0), path.stem

    return [p.stem for p in sorted(MODELS_DIR.glob(f"{pattern}.yaml"), key=tier)]


def commands(
    models: Sequence[str],
    skills: Sequence[str],
    arms: Sequence[str],
    log_dir: Path,
    judge: str | None = None,
    extra: Sequence[str] = (),
) -> list[list[str]]:
    """The ``inspect eval`` command for each model, skill and arm."""
    options = list(extra)
    if judge:
        # Every model gets the same judge, or their scores can't be compared.
        # Its model is a bare name, or a name with arguments for its provider.
        config = yaml.safe_load((MODELS_DIR / f"{judge}.yaml").read_text())["model"]
        if isinstance(config, str):
            config = {"model": config}
        role = {"model": config["model"], "extra_body": config.get("args", {})}
        flow = yaml.safe_dump(role, default_flow_style=True, width=10_000).strip()
        options = ["-T", "judge=true", "--model-role", f"grader={flow}", *options]
    return [
        [
            *("inspect", "eval", str(EVALS_DIR / "skill_evals.py")),
            *("--run-config", str(MODELS_DIR / f"{model}.yaml")),
            *("-T", f"skill={skill}", "-T", f"arm={arm}"),
            *("--log-dir", str(log_dir / model)),
            # So that eval-watch can say why an answer failed as soon as it does.
            *("--log-buffer", "1"),
            *options,
        ]
        for model in models
        for arm in arms
        for skill in skills
    ]


def main() -> int:
    """Parse the command line and run the evals."""
    argv = sys.argv[1:]
    split = argv.index("--") if "--" in argv else len(argv)
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    known = model_names()
    parser.add_argument(
        "models",
        nargs="*",
        metavar="model",
        help=f"model configs to run (default: every local-*): {', '.join(known)}",
    )
    parser.add_argument("--skill", choices=SKILLS, action="append", dest="skills")
    parser.add_argument(
        "--arm", choices=ARMS + EXTRA_ARMS, action="append", dest="arms"
    )
    parser.add_argument(
        "--judge",
        choices=known,
        help="grade answers with this model, not the default judge",
    )
    parser.add_argument(
        "--log-dir",
        type=Path,
        default=Path("logs") / f"models-{datetime.now():%Y-%m-%dT%H%M}",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the commands without running them"
    )
    args = parser.parse_args(argv[:split])
    if unknown := sorted(set(args.models) - set(known)):
        parser.error(f"no model configs named {unknown}; choose from {known}")

    failed = []
    for command in commands(
        args.models or model_names("local-*"),
        args.skills or SKILLS,
        args.arms or ARMS,
        args.log_dir,
        args.judge,
        argv[split + 1 :],
    ):
        print(shlex.join(command), flush=True)
        if not args.dry_run and subprocess.run(command, check=False).returncode:
            failed.append(command)
    for command in failed:
        print(f"FAILED: {shlex.join(command)}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
