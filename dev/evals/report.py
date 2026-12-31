#!/usr/bin/env python3
"""Compare models across Inspect logs, by case or by group of cases.

Inspect's own metrics cover one log, and can group samples only by a field with
a single value. This reads any number of logs and prints Markdown tables with a
column for each model and arm, and a row for each case, or for each value of
one of the cases' grouping fields::

    pixi run -e evals eval-report logs/some-run --by sources

Each cell shows the mean score and the share of samples with a perfect score.
Rows for cases also say how well the case separates the models: ``saturated``
if every sample of every model was perfect, ``unsolved`` if none was, and
otherwise the distance between the best and the worst model's means. A case
that stays saturated or unsolved tells us nothing about a change to a skill.
"""

import argparse
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

import yaml
from inspect_ai.log import read_eval_log, read_eval_log_sample_summaries

CASES_DIR = Path(__file__).resolve().parents[2] / "dev" / "skills"
FIELDS = ("case", "kind", "difficulty", "sources", "topics")
LOG_SUFFIX = ".eval"


@dataclass(frozen=True)
class Result:
    """One sample's score, or None for its value if an error ended it."""

    skill: str
    case: str
    column: str
    value: float | None
    traps: tuple[str, ...] = ()


# What each arm adds to the model's name in a column heading.
ARM_LABELS = {"with_skills": "", "without_skills": ", no skill", "mcp": ", MCP"}


def log_files(paths: Iterable[Path]) -> list[Path]:
    """The logs in ``paths``, which may be files or directories to search."""
    found: set[Path] = set()
    for path in paths:
        found.update(path.rglob(f"*{LOG_SUFFIX}") if path.is_dir() else [path])
    return sorted(found)


def read_results(files: Iterable[Path], score: str) -> Iterator[Result]:
    """Every sample's ``score`` in the logs."""
    for file in files:
        header = read_eval_log(str(file), header_only=True)
        # A provider's part of a model name is noise in a column heading.
        model = header.eval.model.rsplit("/", 1)[-1]
        arm = header.eval.task_args.get("arm", "with_skills")
        skill = header.eval.task_args.get("skill", "datapackage")
        column = model + ARM_LABELS.get(arm, f", {arm}")
        for sample in read_eval_log_sample_summaries(str(file)):
            result = (sample.scores or {}).get(score)
            if result is None and not sample.error:
                continue
            if sample.error or result is None:
                yield Result(skill, str(sample.id), column, None)
                continue
            traps = (result.metadata or {}).get("traps") or ()
            yield Result(
                skill=skill,
                case=str(sample.id),
                column=column,
                value=float(result.value),  # type: ignore[arg-type]
                traps=tuple(traps) if isinstance(traps, list) else (),
            )


def load_groups() -> dict[tuple[str, str], dict[str, Any]]:
    """Each case's grouping fields as they are now, by skill and case id.

    They come from the case files rather than the logs, so that old logs can be
    grouped too.
    """
    groups = {}
    for path in sorted(CASES_DIR.glob("*/evals/evals.yaml")):
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
        for case in document["evals"]:
            fields = case.get("catalyst-cooperative", {})
            groups[document["skill_name"], case["id"]] = fields
    return groups


def rows_for(
    result: Result, by: str, groups: dict[tuple[str, str], dict[str, Any]]
) -> list[str]:
    """The rows of the table that a result counts toward."""
    if by == "case":
        return [result.case]
    value = groups.get((result.skill, result.case), {}).get(by, "(unknown case)")
    return [value] if isinstance(value, str) else list(value)


def cell(values: list[float]) -> str:
    """A mean score, the share of perfect ones and how many there are."""
    if not values:
        return ""
    perfect = sum(v >= 1 for v in values) / len(values)
    return f"{mean(values):.2f} ({perfect:.0%} of {len(values)})"


def separation(columns: Iterable[list[float]]) -> str:
    """How well a case tells the models apart."""
    scored = [values for values in columns if values]
    every = [value for values in scored for value in values]
    if all(value >= 1 for value in every):
        return "saturated"
    if not any(value >= 1 for value in every):
        return "unsolved"
    means = [mean(values) for values in scored]
    return f"{max(means) - min(means):.2f}"


def table(
    results: Iterable[Result], by: str, groups: dict[tuple[str, str], dict[str, Any]]
) -> str:
    """A Markdown table of scores, with a row per case or group."""
    scores: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    traps: dict[str, list[str]] = defaultdict(list)
    columns: dict[str, None] = {}
    for result in results:
        columns.setdefault(result.column)
        if result.value is None:
            continue
        for row in rows_for(result, by, groups):
            scores[row][result.column].append(result.value)
            traps[row].extend(result.traps)
    heading = [by, *columns]
    if by == "case":
        heading += ["separation", "traps stated"]
    lines = [heading, ["---"] * len(heading)]
    for row in sorted(scores):
        line = [row, *(cell(scores[row][column]) for column in columns)]
        if by == "case":
            counts = {name: traps[row].count(name) for name in sorted(set(traps[row]))}
            line.append(separation(scores[row].values()))
            line.append(", ".join(f"{name} x{n}" for name, n in counts.items()))
        lines.append(line)
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def main() -> None:
    """Print a table for each skill in the logs."""
    parser = argparse.ArgumentParser(
        description="Compare models across Inspect logs, as Markdown tables."
    )
    parser.add_argument(
        "logs", nargs="+", type=Path, help="logs, or directories to search for them"
    )
    parser.add_argument(
        "--by", choices=FIELDS, default="case", help="what each row is (default: case)"
    )
    parser.add_argument(
        "--score", default="case_checks", help="scorer to report (default: case_checks)"
    )
    args = parser.parse_args()
    files = log_files(args.logs)
    results = list(read_results(files, args.score))
    if not results:
        parser.error(f"no {args.score} scores in {len(files)} logs")
    groups = load_groups()
    for skill in sorted({r.skill for r in results}):
        chosen = [r for r in results if r.skill == skill]
        print(f"## {skill}: {args.score} by {args.by}\n")
        print(table(chosen, args.by, groups) + "\n")
        failed = Counter(r.column for r in chosen if r.value is None)
        for column, count in failed.items():
            print(f"Left out {count} samples of {column} that ended in an error.\n")


if __name__ == "__main__":
    main()
