"""Score eval answers against the keyword checks in ``evals/join-checks.json``.

The checks are crude regular expressions over the final answer, meant for comparing two
versions of the skill on the same runs, not for grading a single answer. Usage::

    python dev/skills/pudl/scripts/grade_joins.py RESULTS_DIR [RESULTS_DIR ...]

Prints, for every (eval, model, arm) cell, how many of the runs passed each check.
"""

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

CHECKS = Path(__file__).resolve().parents[1] / "evals" / "join-checks.json"


def load_checks() -> dict[str, dict[str, str]]:
    """Read the per-eval regular expressions."""
    return json.loads(CHECKS.read_text(encoding="utf-8"))


def score(answer: str, checks: dict[str, str]) -> dict[str, bool]:
    """Return which checks match the answer."""
    return {
        name: bool(re.search(pattern, answer, re.IGNORECASE | re.DOTALL))
        for name, pattern in checks.items()
    }


def main() -> None:
    """Print a pass count per check for each cell of results."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("results", nargs="+", type=Path)
    args = parser.parse_args()
    all_checks = load_checks()
    cells: dict[tuple[str, str, str], list[dict[str, bool]]] = defaultdict(list)
    for root in args.results:
        for path in sorted(root.glob("*/summary.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            eval_id = data["eval"].removeprefix("pudl")
            if eval_id not in all_checks:
                continue
            key = (eval_id, data["model"].split("/")[-1][:10], data["arm"])
            cells[key].append(score(data["answer"], all_checks[eval_id]))
    for key, runs in sorted(cells.items()):
        total = sum(sum(run.values()) for run in runs)
        possible = sum(len(run) for run in runs)
        detail = " ".join(
            f"{name}:{sum(run[name] for run in runs)}/{len(runs)}" for name in runs[0]
        )
        print(f"pudl{key[0]} {key[1]:10} {key[2]:6} {total}/{possible}  {detail}")


if __name__ == "__main__":
    main()
