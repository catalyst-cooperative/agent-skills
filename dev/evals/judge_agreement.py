#!/usr/bin/env python3
"""Compare LLM judges with the deterministic checks in eval logs.

For every sample scored by ``case_checks`` and at least one judge, print the
checks' score and each judge's. A log has one judge, ``rubric``, from a run
with ``-T judge=true``; re-scoring it with ``inspect score --action append``
adds another as ``rubric1``, and so on. Each judge is labeled with its grader
model.

A sample passes a score only when it is 1 (every check passed, or every
assertion met). For each judge, count the samples it and the checks both
pass, both fail, or disagree on, and, with several judges, how often the
judges agree with each other.

Disagreement is a pointer to samples worth reading, not proof that either
score is wrong: checks and assertions usually test different things. See
"Checking the judge" in docs/running-evals.md.
"""

import argparse
from collections.abc import Sequence
from itertools import combinations
from pathlib import Path

from inspect_ai.log import read_eval_log

# (sample id, epoch, case_checks score, {judge name: score})
Row = tuple[str, int, float, dict[str, float]]


def is_judge(score_name: str) -> bool:
    """Whether a score is a judge's: ``rubric``, ``rubric1``, ``rubric2``..."""
    return score_name == "rubric" or (
        score_name.startswith("rubric") and score_name[6:].isdigit()
    )


def read_rows(path: Path, graders: dict[str, str]) -> list[Row]:
    """The scores of each sample with checks and a judge, noting each grader."""
    rows = []
    for sample in read_eval_log(str(path)).samples or []:
        scores = sample.scores or {}
        judges = {name: score for name, score in scores.items() if is_judge(name)}
        if "case_checks" not in scores or not judges:
            continue
        for name, score in judges.items():
            graders.setdefault(name, str((score.metadata or {}).get("grader", name)))
        rows.append(
            (
                str(sample.id),
                sample.epoch,
                scores["case_checks"].as_float(),
                {name: score.as_float() for name, score in judges.items()},
            )
        )
    return rows


def agreement(first: Sequence[float], second: Sequence[float]) -> dict[str, int]:
    """How often two sets of scores agree on which samples pass (score 1)."""
    pairs = list(zip(first, second, strict=True))
    return {
        "both pass": sum(a == 1 and b == 1 for a, b in pairs),
        "neither passes": sum(a < 1 and b < 1 for a, b in pairs),
        "only the first passes": sum(a == 1 and b < 1 for a, b in pairs),
        "only the second passes": sum(a < 1 and b == 1 for a, b in pairs),
    }


def main() -> None:
    """Print each sample's scores and how often the judges and checks agree."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("logs", nargs="+", type=Path, help="Inspect .eval logs")
    args = parser.parse_args()

    graders: dict[str, str] = {}
    rows = [row for path in args.logs for row in read_rows(path, graders)]
    judges = sorted(graders, key=lambda name: (len(name), name))
    # Compare judges only on samples that every judge scored.
    rows = [row for row in rows if all(name in row[3] for name in judges)]
    if not rows:
        parser.error("no samples scored by case_checks and every judge")

    for i, name in enumerate(judges, start=1):
        print(f"judge {i} ({name}): {graders[name]}")
    print()
    header = "".join(f" {f'judge {i}':>8}" for i in range(1, len(judges) + 1))
    print(f"{'sample':40} {'epoch':>5} {'checks':>6}{header}")
    for sample_id, epoch, checks, scores in rows:
        passes = {checks == 1} | {scores[name] == 1 for name in judges}
        flag = "  <- disagree" if len(passes) > 1 else ""
        cells = "".join(f" {scores[name]:8.2f}" for name in judges)
        print(f"{sample_id:40} {epoch:5} {checks:6.2f}{cells}{flag}")

    checks = [row[2] for row in rows]
    print()
    for i, name in enumerate(judges, start=1):
        counts = agreement(checks, [row[3][name] for row in rows])
        agree = counts["both pass"] + counts["neither passes"]
        print(f"checks and judge {i}: agree on {agree} of {len(rows)}")
        print(
            f"  both pass: {counts['both pass']}, "
            f"neither passes: {counts['neither passes']}, "
            f"only the checks pass: {counts['only the first passes']}, "
            f"only the judge passes: {counts['only the second passes']}"
        )
    for (i, first), (j, second) in combinations(enumerate(judges, start=1), 2):
        counts = agreement(
            [row[3][first] for row in rows], [row[3][second] for row in rows]
        )
        agree = counts["both pass"] + counts["neither passes"]
        print(f"judges {i} and {j}: agree on {agree} of {len(rows)}")


if __name__ == "__main__":
    main()
