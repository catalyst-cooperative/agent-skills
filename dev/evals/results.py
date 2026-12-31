#!/usr/bin/env python3
"""Show the results of an eval, and what changed since an earlier one.

This always prints the same report, as Markdown: what was tested, a conclusion,
a scorecard, the cases that changed or did not always pass, and what was wrong
with the answers that failed::

    pixi run -e evals eval-results logs/new
    pixi run -e evals eval-results logs/new --before logs/old \\
        --title "Do the new tools help?" --names "Five tools" "Nine tools"

A change counts as better or worse only if chance alone would give one as large
less than 5% of the time. For the scorecard, that comes from shuffling each
case's runs between the two evals. For one case, it assumes that a run is as
likely to pass as to fail, when chance matters most. So with three runs of a
case, only going from none passing to all of them, or back, is a clear change.
"""

import argparse
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from math import comb
from pathlib import Path
from statistics import mean
from typing import Any

from inspect_ai.log import EvalLog, read_eval_log, read_eval_log_sample_summaries
from outcomes import (
    COMPLETE,
    INCOMPLETE,
    MEANINGS,
    NO_ANSWER,
    WRONG,
    costs,
    dollars,
    outcome,
)
from outcomes import title as eval_title
from report import log_files

BETTER, WORSE, UNCLEAR = "✅ better", "❌ worse", "❓ could be chance"
SAME = "❓ same"
CHANCE = 0.05
SHUFFLES = 4000
ARMS = {
    "with_skills": "the skills",
    "without_skills": "no skills",
    "mcp": "the MCP server",
}


@dataclass(frozen=True)
class Run:
    """One run of a case."""

    case: str
    epoch: int
    outcome: str
    tokens: float
    seconds: float
    # What was asked and expected, to notice a case that has changed.
    question: str
    problems: tuple[str, ...] = ()
    graded: bool = True
    # In dollars, for the model being tested and for the judge.
    cost: float = 0
    judge_cost: float = 0


@dataclass
class Eval:
    """Every run in some logs, by case, and the settings they share."""

    runs: dict[str, list[Run]] = field(default_factory=lambda: defaultdict(list))
    settings: dict[str, str] = field(default_factory=dict)
    title: str = ""
    unfinished: int = 0

    def every(self) -> list[Run]:
        """All of the runs."""
        return [run for runs in self.runs.values() for run in runs]


def problems(scores: dict[str, Any], error: str | None, limit: str | None) -> list[str]:
    """What the checks and the judge found wrong with an answer."""
    if error:
        return [f"Error: {error.strip().splitlines()[-1]}"]
    found = [f"Stopped at the {limit} limit"] if limit else []
    if rubric := scores.get("rubric"):
        verdicts = (rubric.metadata or {}).get("verdicts")
        if isinstance(verdicts, list):
            found += [v["reason"] for v in verdicts if not v["pass"]]
        elif verdicts:
            found.append(from_explanation(rubric))
    if not found and (checks := scores.get("case_checks")) and checks.value != 1:
        failed = (checks.metadata or {}).get("failed")
        if isinstance(failed, list):
            found += [f"Failed the check {describe_check(check)}" for check in failed]
        elif failed:
            found.append(from_explanation(checks))
    return found


def from_explanation(score: Any) -> str:
    """What failed, from a score's explanation.

    Inspect leaves long details, of more than 1,000 characters, out of the
    summaries that this reads, but keeps the explanation.
    """
    return (score.explanation or "").partition("failed: ")[2].strip("[]'\"")


def describe_check(check: dict[str, Any]) -> str:
    """A check in a few words."""
    if check.get("type") == "answer":
        value = check["value"]
        shown = f"{value:,.6g}" if isinstance(value, float) else value
        return f"that {check['name']} is {shown}"
    detail = check.get("text") or check.get("pattern") or ""
    return f"{check.get('type')} {detail}".strip()


def model_name(model: str) -> str:
    """A model's name and where it ran."""
    place = "OpenRouter" if model.startswith("openrouter/") else "a local server"
    known = model.startswith(("openrouter/", "openai-api/local/"))
    return model.rsplit("/", 1)[-1] + (f" on {place}" if known else "")


def describe_settings(log: EvalLog) -> dict[str, str]:
    """What a log's runs have in common, in words."""
    args = log.eval.task_args
    commit = log.eval.revision.commit if log.eval.revision else "unknown"
    dirty = log.eval.revision and log.eval.revision.dirty
    # The runs' own scores name the judge, if they have been graded.
    judge = "an unknown judge" if args.get("judge", True) else "the checks alone"
    return {
        "model": model_name(log.eval.model),
        "using": ARMS.get(args.get("arm", "with_skills"), str(args.get("arm"))),
        "skill": f"{args.get('skill', 'datapackage')} cases",
        "data": f"{args.get('data', 'local')} data",
        "judge": judge,
        "code": f"commit {commit}" + (" with uncommitted changes" if dirty else ""),
    }


def read_eval(paths: Sequence[Path]) -> Eval:
    """The runs in some logs, or in directories of them."""
    result = Eval()
    settings: dict[str, dict[str, None]] = defaultdict(dict)
    for file in log_files(paths):
        header = read_eval_log(str(file), header_only=True)
        result.title = eval_title(header.eval.metadata) or result.title
        result.unfinished += header.status != "success"
        described = describe_settings(header)
        for sample in read_eval_log_sample_summaries(str(file)):
            scores = sample.scores or {}
            usage = (sample.model_usage or {}).get(header.eval.model)
            read = usage and usage.input_tokens + (usage.input_tokens_cache_read or 0)
            values = {
                name: float(scores[name].value)  # type: ignore[arg-type]
                for name in ("case_checks", "rubric", "figures_right")
                if name in scores
            }
            rubric = scores.get("rubric")
            if judge := (rubric.metadata or {}).get("grader") if rubric else None:
                described["judge"] = judge.rsplit("/", 1)[-1]
            cost, judge_cost = costs(
                str(file), sample.id, sample.epoch, header.eval.model
            )
            criteria = (sample.metadata or {}).get("assertions") or []
            run = Run(
                case=str(sample.id),
                epoch=sample.epoch,
                outcome=outcome(values, bool(sample.error), bool(sample.limit)),
                tokens=read or 0,
                seconds=sample.working_time or 0,
                question=f"{sample.input}\n{sample.target}\n{criteria}",
                problems=tuple(problems(scores, sample.error, sample.limit)),
                graded="rubric" in values,
                cost=cost,
                judge_cost=judge_cost,
            )
            result.runs[run.case].append(run)
        for name, value in described.items():
            settings[name][value] = None
    result.settings = {name: " and ".join(values) for name, values in settings.items()}
    return result


def by_chance(pairs: Sequence[tuple[list[float], list[float]]], seed: int = 0) -> float:
    """How often shuffling each case's runs gives as large a change overall."""

    def change(groups: Sequence[tuple[list[float], list[float]]]) -> float:
        return sum(mean(after) - mean(before) for before, after in groups)

    actual = abs(change(pairs))
    chooser = random.Random(seed)
    as_large = 1
    for _ in range(SHUFFLES):
        shuffled = []
        for before, after in pairs:
            pool = [*before, *after]
            chooser.shuffle(pool)
            shuffled.append((pool[: len(before)], pool[len(before) :]))
        as_large += abs(change(shuffled)) >= actual - 1e-9
    return as_large / (SHUFFLES + 1)


def case_verdict(before: list[Run], after: list[Run]) -> str:
    """Whether a case's share of runs that pass clearly changed."""
    n, m = len(before), len(after)
    old, new = (sum(r.outcome == COMPLETE for r in runs) for runs in (before, after))
    change = new / m - old / n
    if not change:
        same = dots(before) == dots(after)
        return SAME if same else UNCLEAR
    chance = sum(
        comb(n, i) * comb(m, j) / 2 ** (n + m)
        for i in range(n + 1)
        for j in range(m + 1)
        if abs(j / m - i / n) >= abs(change) - 1e-9
    )
    if chance > CHANCE:
        return UNCLEAR
    return BETTER if change > 0 else WORSE


def dots(runs: list[Run]) -> str:
    """A dot for each run, the best first."""
    order = list(MEANINGS)
    return "".join(sorted((run.outcome for run in runs), key=order.index))


def table(heading: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """A Markdown table."""
    cells = [[c.replace("|", "\\|").replace("\n", " ") for c in row] for row in rows]
    lines = [heading, ["---"] * len(heading), *cells]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def share(runs: list[Run], kind: str) -> str:
    """How many runs had an outcome."""
    count = sum(run.outcome == kind for run in runs)
    return f"{count} of {len(runs)} ({count / len(runs):.0%})"


def count(number: int, thing: str) -> str:
    """A number of things."""
    return f"{number} {thing}{'s' * (number != 1)}"


def thousands(value: float) -> str:
    """A number of tokens."""
    return f"{value / 1000:,.0f}k"


def cents(value: float) -> str:
    """An amount in dollars, as cents."""
    return f"{value * 100:.2f}¢"


def seconds(value: float) -> str:
    """A length of time."""
    return f"{value:,.0f} s"


AVERAGES: list[tuple[str, Callable[[Run], float], Callable[[float], str]]] = [
    ("📖 Tokens read per run", lambda run: run.tokens, thousands),
    ("⏱️ Time per run", lambda run: run.seconds, seconds),
    ("💵 Cost per run, without the judge", lambda run: run.cost, cents),
]


def scorecard(before: Eval | None, after: Eval, names: Sequence[str]) -> str:
    """The overall measures, with the change in each and whether it is clear."""
    new = after.every()
    old = before.every() if before else []
    labels = {
        COMPLETE: "**Passed: complete answers**",
        INCOMPLETE: "Right, but incomplete",
        WRONG: "Wrong",
        NO_ANSWER: "No answer",
    }
    rows = []
    for kind, label in labels.items():
        if kind == NO_ANSWER and all(r.outcome != kind for r in [*old, *new]):
            continue
        row = [f"{kind} {label}", share(new, kind)]
        if before:
            change = sum(r.outcome == kind for r in new) / len(new)
            change -= sum(r.outcome == kind for r in old) / len(old)
            points = f"{change * 100:+.0f} points" if change else "none"
            row = [row[0], share(old, kind), row[1], points]
            row.append(overall_verdict(before, after) if kind == COMPLETE else "")
        rows.append(row)
    for label, measure, show in AVERAGES:
        if show is cents and not any(run.cost for run in [*old, *new]):
            continue  # A local model.
        row = [label, show(mean(map(measure, new)))]
        if before:
            was, now = mean(map(measure, old)), mean(map(measure, new))
            change = f"{(now - was) / was:+.0%}" if was else ""
            row = [label, show(was), show(now), change]
            row.append(verdict(before, after, measure, more_is_better=False))
        rows.append(row)
    heading = ["Measure", names[-1]]
    if before:
        heading = ["Measure", names[0], names[1], "Change", "Verdict"]
    return table(heading, rows)


def verdict(
    before: Eval, after: Eval, measure: Callable[[Run], float], more_is_better: bool
) -> str:
    """Whether a measure clearly changed over all of the cases."""
    pairs = [
        (list(map(measure, before.runs[c])), list(map(measure, after.runs[c])))
        for c in after.runs
    ]
    change = sum(mean(new) - mean(old) for old, new in pairs)
    if not change:
        return SAME
    if by_chance(pairs) > CHANCE:
        return UNCLEAR
    return BETTER if (change > 0) is more_is_better else WORSE


def overall_verdict(before: Eval, after: Eval) -> str:
    """Whether clearly more or fewer answers passed."""
    return verdict(before, after, lambda run: run.outcome == COMPLETE, True)


def cases_table(before: Eval | None, after: Eval, names: Sequence[str]) -> str:
    """The cases that changed or did not always pass, and how many others."""
    rows, passed = [], 0
    for case, runs in after.runs.items():
        old = before.runs[case] if before else []
        if all(run.outcome == COMPLETE for run in [*old, *runs]):
            passed += 1
            continue
        row = [f"`{case}`", dots(runs)]
        if before:
            row = [row[0], dots(old), row[1], case_verdict(old, runs)]
        rows.append(row)
    if before:
        order = [WORSE, BETTER, UNCLEAR, SAME]
        rows.sort(key=lambda row: order.index(row[-1]))
    else:
        rows.sort(key=lambda row: row[1].count(COMPLETE))
    if passed:
        other = "other " if rows else ""
        label = f"*{count(passed, f'{other}case')}*"
        every = f"all {COMPLETE}"
        rows.append([label, every, every, SAME] if before else [label, every])
    heading = ["Case", names[-1]]
    if before:
        heading = ["Case", names[0], names[1], "Change"]
    return table(heading, rows)


def failures_table(after: Eval) -> str:
    """What was wrong with each answer that did not pass."""
    rows = [
        [
            f"`{case}`",
            f"{run.outcome} {run.epoch}",
            " ".join(run.problems) or "Not recorded",
        ]
        for case, runs in after.runs.items()
        for run in sorted(runs, key=lambda run: run.epoch)
        if run.outcome != COMPLETE
    ]
    return table(["Case", "Run", "What was wrong"], rows) if rows else ""


def conclusion(before: Eval | None, after: Eval) -> str:
    """The result in a sentence."""
    new = share(after.every(), COMPLETE)
    if not before:
        return f"**{new} runs passed.**"
    old = share(before.every(), COMPLETE)
    found = overall_verdict(before, after)
    said = {
        BETTER: "✅ **Better:** clearly more answers passed",
        WORSE: "❌ **Worse:** clearly fewer answers passed",
        UNCLEAR: "❓ **No clear difference:** the change in answers that passed could be chance",
        SAME: "❓ **No difference:** just as many answers passed",
    }[found]
    return f"{said}, {new}, against {old} before."


def header(
    before: Eval | None, after: Eval, names: Sequence[str], title: str | None
) -> str:
    """What was tested, what it is compared with, and what the colors mean."""
    runs = sorted({len(runs) for runs in after.runs.values()})
    each = "–".join(map(str, runs))
    size = f"{count(len(after.runs), 'case')} × {each} run{'s' * (runs != [1])}"
    settings = dict(after.settings)
    lines = [f"## 🧪 {title or after.title or 'Eval results'}", ""]
    if before:
        differ = [k for k, v in settings.items() if before.settings.get(k) != v]
        for label, name, side in (
            ("Testing", names[1], after),
            ("Compared with", names[0], before),
        ):
            detail = ", ".join(side.settings.get(k, "unknown") for k in differ)
            lines.append(f"- **{label}:** {name}" + (f" ({detail})" if detail else ""))
        for key in differ:
            settings.pop(key)
        label = "Same for both"
    else:
        label = "Tested"
    judge = settings.pop("judge", None)
    shared = [*settings.values(), size, *([f"judged by {judge}"] if judge else [])]
    lines.append(f"- **{label}:** {', '.join(shared)}")
    spent = sum(run.cost for run in after.every())
    judging = sum(run.judge_cost for run in after.every())
    if spent or judging:
        lines.append(
            f"- **Spent{f' on {names[1]}' if before else ''}:** "
            f"{dollars(spent + judging)}, of which {dollars(judging)} was for the judge"
        )
    lines.append("")
    lines += [f"{dot} {meaning}  " for dot, meaning in MEANINGS.items()]
    return "\n".join(lines).rstrip()


def warnings(before: Eval | None, after: Eval) -> list[str]:
    """Anything that makes the results less reliable."""
    found = []
    for name, side in (("the earlier eval", before), ("this eval", after)):
        if side and side.unfinished:
            found.append(f"{count(side.unfinished, 'log')} of {name} did not finish.")
        if side and (missing := sum(not run.graded for run in side.every())):
            found.append(
                f"{count(missing, 'run')} of {name} lack{'s' * (missing == 1)} a grade "
                "from the judge, so passing the automatic checks counts as complete."
            )
    if before:
        changed = [
            case
            for case, runs in after.runs.items()
            if {r.question for r in runs} != {r.question for r in before.runs[case]}
        ]
        if changed:
            listed = ", ".join(f"`{case}`" for case in changed)
            found.append(
                f"The question or grading changed between the evals: {listed}."
            )
    return found


def results(
    before: Eval | None,
    after: Eval,
    names: Sequence[str] = ("Before", "After"),
    title: str | None = None,
) -> str:
    """The whole report."""
    left_out: Counter[str] = Counter()
    if before:
        # Compare only the cases that both have.
        both = [case for case in after.runs if case in before.runs]
        left_out["this eval"] = len(after.runs) - len(both)
        left_out["the earlier eval"] = len(before.runs) - len(both)
        before = Eval(
            {c: before.runs[c] for c in both}, before.settings, "", before.unfinished
        )
        after = Eval(
            {c: after.runs[c] for c in both},
            after.settings,
            after.title,
            after.unfinished,
        )
    elif names == ("Before", "After"):
        names = ("", "Result")
    if not after.runs:
        raise ValueError("no cases to show, or none in both evals")
    notes = warnings(before, after)
    notes += [
        f"Left out {count(n, 'case')} that only {k} has."
        for k, n in left_out.items()
        if n
    ]
    parts = [
        header(before, after, names, title),
        conclusion(before, after),
        *(["\n".join(f"- ⚠️ {note}" for note in notes)] if notes else []),
        f"### Scorecard\n\n{scorecard(before, after, names)}",
        f"### Cases\n\n{cases_table(before, after, names)}",
    ]
    if failed := failures_table(after):
        which = f": {names[-1]}" if before else ""
        parts.append(f"### What went wrong{which}\n\n{failed}")
    return "\n\n".join(parts)


def main() -> None:
    """Print the report for the logs on the command line."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "logs", nargs="+", type=Path, help="logs to report, or directories of them"
    )
    parser.add_argument(
        "--before", nargs="+", type=Path, help="earlier logs to compare them with"
    )
    parser.add_argument(
        "--names",
        nargs=2,
        default=("Before", "After"),
        metavar=("BEFORE", "AFTER"),
        help="what to call the two evals, such as 'Five tools' 'Nine tools'",
    )
    parser.add_argument("--title", help="the question that the eval answers")
    args = parser.parse_args()
    before = read_eval(args.before) if args.before else None
    try:
        print(results(before, read_eval(args.logs), tuple(args.names), args.title))
    except ValueError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
