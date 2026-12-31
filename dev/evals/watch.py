#!/usr/bin/env python3
"""Show the progress of running evals, updated as each answer is graded.

Leave this open in a terminal. It finds any eval running on this computer,
whichever directory it was started from, and waits for the next one when it
finishes. Press Ctrl-C to stop watching, which does not stop the eval::

    pixi run -e evals eval-watch

It needs nothing from the eval, but says why an answer failed only if the eval
writes each run to its log at once, with ``--log-buffer 1``. The ``eval`` and
``eval-models`` tasks do.
"""

import argparse
import json
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Any

from inspect_ai.log import read_eval_log, read_eval_log_sample_summaries
from outcomes import COMPLETE, NAMES, costs, dollars, outcome, title
from results import model_name, problems
from rich.console import Console, Group
from rich.live import Live
from rich.progress_bar import ProgressBar
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

POLL_SECONDS = 4
RECENT = 8
# What Inspect says that a run is doing, in plainer words.
ACTIVITIES = {"model": "thinking", "tool": "using a tool"}


def ask(*command: str) -> dict[str, Any]:
    """Inspect's own account of the evals that are running."""
    reply = subprocess.run(
        ["inspect", "ctl", *command, "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    try:
        return json.loads(reply.stdout) or {}
    except json.JSONDecodeError:
        return {}


def clock(seconds: float) -> str:
    """A length of time, such as 3m 05s."""
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes}m {rest:02}s" if minutes else f"{rest}s"


def color(sample: dict[str, Any]) -> str:
    """The outcome of a finished run."""
    ended_early = sample["status"] in ("error", "cancelled")
    scores = {k: v for k, v in sample["scores"].items() if isinstance(v, int | float)}
    return outcome(scores, ended_early, bool(sample.get("limit")))


def time_left(task: dict[str, Any], samples: list[dict[str, Any]], now: float) -> str:
    """A rough guess at the time left, once a few runs have finished."""
    finished = [s["total_time"] for s in samples if s["completed_at"]]
    running = [s for s in samples if s["status"] == "running"]
    if len(finished) < 3 or not running:
        return ""
    typical = sum(finished) / len(finished)
    waiting = task["samples"]["total"] - len(finished) - len(running)
    part_done = sum(min(now - s["started_at"], typical) for s in running)
    work = typical * (waiting + len(running)) - part_done
    left = work / len(running)
    return f", about {clock(left)} left" if left > POLL_SECONDS else ", nearly done"


def reasons(log: str) -> dict[tuple[str, int], str]:
    """Why each run that is already in the log failed, by case and run."""
    try:
        summaries = read_eval_log_sample_summaries(log)
    except OSError, ValueError, KeyError:
        return {}  # The eval may be writing it at this moment.
    return {
        (str(s.id), s.epoch): " ".join(problems(s.scores or {}, s.error, s.limit))
        for s in summaries
    }


def log_title(log: str) -> str:
    """The question that an eval answers, if it was given one."""
    try:
        metadata = read_eval_log(log, header_only=True).eval.metadata
    except OSError, ValueError, KeyError:
        return ""
    return title(metadata)


def show(
    task: dict[str, Any],
    samples: list[dict[str, Any]],
    why: dict[tuple[str, int], str],
    heading: str,
    now: float,
    spent: float = 0,
) -> Group:
    """One eval's progress."""
    done = sorted(
        (s for s in samples if s["completed_at"]), key=lambda s: -s["completed_at"]
    )
    running = sorted(
        (s for s in samples if s["status"] == "running"), key=lambda s: s["started_at"]
    )
    total = task["samples"]["total"]
    ended = task["completed_at"]
    elapsed = clock((ended or now) - task["started_at"])
    counts = Counter(map(color, done))
    timing = f"finished in {elapsed}" if ended else f"{elapsed} so far"
    if not ended:
        timing += time_left(task, samples, now)

    bar = Table.grid(padding=(0, 2))
    bar.add_row(
        ProgressBar(total=total, completed=len(done), width=30),
        Text(f"{len(done)} of {total} runs", style="bold"),
        Text(timing, style="dim"),
    )
    tally = "   ".join(f"{dot} {counts[dot]} {name}" for dot, name in NAMES.items())
    parts: list[Any] = [
        Text.assemble(
            ("🧪 " + (heading or task["task"]), "bold"),
            (f"   {model_name(task['model'])}", "cyan"),
        ),
        bar,
        Text(f"\n{tally}   📖 {task['total_tokens'] / 1e6:.1f}M tokens"),
        *([Text(money(spent, len(done), total))] if spent else []),
    ]
    # Set widths, so that a long reason is cut short and not the other columns.
    rows = Table.grid(padding=(0, 2), expand=True)
    rows.add_column(width=2)
    # At least as wide as the headings, which are in the same column.
    rows.add_column(width=max([14, *(len(s["sample_id"]) for s in samples)]))
    rows.add_column(width=6)
    rows.add_column(width=7, justify="right")
    rows.add_column(width=12, justify="right")
    rows.add_column(ratio=1, style="dim", overflow="ellipsis", no_wrap=True)

    def add(sample: dict[str, Any], dot: str, seconds: float, note: str) -> None:
        rows.add_row(
            dot,
            sample["sample_id"],
            f"run {sample['epoch']}",
            clock(seconds),
            f"{sample['total_tokens'] / 1000:,.0f}k tokens",
            note,
        )

    if running:
        rows.add_row("", Text("Running now", style="bold"))
        for sample in running:
            doing = (sample["activity"] or {}).get("type", "")
            note = ACTIVITIES.get(doing, doing)
            add(sample, "⏳", now - sample["started_at"], note)
    if done:
        # The ones that failed stay in view, as they are the ones to look into.
        failed = [s for s in done if color(s) != COMPLETE]
        for label, chosen in (
            ("Just finished", done[:RECENT]),
            ("Did not pass", failed[: 2 * RECENT]),
        ):
            if chosen:
                rows.add_row("", Text(f"\n{label}", style="bold"))
            for sample in chosen:
                key = (str(sample["sample_id"]), sample["epoch"])
                add(sample, color(sample), sample["total_time"], why.get(key, ""))
    return Group(*parts, Text(""), rows, Rule(style="dim"))


def money(spent: float, done: int, total: int) -> str:
    """What the finished runs cost, and what all of them would at that rate."""
    if done < total:
        return (
            f"💵 {dollars(spent)} so far, about {dollars(spent / done * total)} in all"
        )
    return f"💵 {dollars(spent)} in all"


class Watcher:
    """The evals seen since this started, and how each was doing."""

    def __init__(self) -> None:
        """Start with nothing seen."""
        self.tasks: dict[str, dict[str, Any]] = {}
        self.samples: dict[str, list[dict[str, Any]]] = {}
        self.titles: dict[str, str] = {}
        self.why: dict[str, dict[tuple[str, int], str]] = {}
        # Each run's cost, including the judge, which takes a moment to add up.
        self.spent: dict[str, dict[tuple[str, int], float]] = {}

    def poll(self) -> None:
        """Ask how the running evals are doing."""
        running = {t["task_id"]: t for t in ask("task", "list").get("tasks", [])}
        if new := running.keys() - self.tasks.keys():
            # Make room for the new ones, but keep any that are still running.
            for old in self.tasks.keys() - running.keys():
                del self.tasks[old]
            for key in new:
                self.titles[key] = log_title(running[key]["log_location"])
        for key in self.tasks.keys() - running.keys():
            self.finish(key)
        self.tasks |= running
        for key, task in running.items():
            listed = ask("sample", "list", key, "--all").get("samples")
            self.samples[key] = listed or self.samples.get(key, [])
            self.why[key] = reasons(task["log_location"])
            self.add_costs(key)

    def finish(self, key: str) -> None:
        """Read how an eval ended from its log, as it no longer answers."""
        task = self.tasks[key]
        if task["completed_at"]:
            return
        folder = str(Path(task["log_location"]).parent)
        for ended in ask("task", "list", "--log-dir", folder).get("tasks", []):
            if ended["task_id"] == key:
                self.tasks[key] = task | {
                    k: ended[k] for k in ("completed_at", "total_tokens", "samples")
                }
        self.tasks[key]["completed_at"] = self.tasks[key]["completed_at"] or time.time()
        listed = ask("sample", "list", key, "--all", "--log-dir", folder)
        self.samples[key] = listed.get("samples") or self.samples.get(key, [])
        self.why[key] = reasons(task["log_location"])
        self.add_costs(key)

    def add_costs(self, key: str) -> None:
        """Add up what the runs that are newly in the log cost."""
        task, known = self.tasks[key], self.spent.setdefault(key, {})
        for case, epoch in self.why[key].keys() - known.keys():
            try:
                parts = costs(task["log_location"], case, epoch, task["model"])
            except OSError, ValueError, KeyError, IndexError:
                continue  # Try again at the next poll.
            known[case, epoch] = sum(parts)

    def view(self) -> Group:
        """Every eval's progress, as it is now."""
        if not self.tasks:
            return Group(Text("🧪 Waiting for an eval to start...", style="dim"))
        now = time.time()
        return Group(
            *(
                show(
                    task,
                    self.samples.get(key, []),
                    self.why.get(key, {}),
                    self.titles.get(key, ""),
                    now,
                    sum(self.spent.get(key, {}).values()),
                )
                for key, task in self.tasks.items()
            )
        )


def main() -> None:
    """Keep the terminal up to date until interrupted."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--once", action="store_true", help="print the progress once, then stop"
    )
    args = parser.parse_args()
    watcher = Watcher()
    if args.once:
        watcher.poll()
        Console().print(watcher.view())
        return
    try:
        with Live(watcher.view(), screen=True, auto_refresh=False) as live:
            while True:
                watcher.poll()
                # Between polls, only the times change.
                for _ in range(POLL_SECONDS):
                    live.update(watcher.view(), refresh=True)
                    time.sleep(1)
    except KeyboardInterrupt:
        Console().print(watcher.view())


if __name__ == "__main__":
    main()
