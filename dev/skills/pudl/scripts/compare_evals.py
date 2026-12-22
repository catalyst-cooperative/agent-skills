"""Print a markdown comparison table of the runs that ``run_eval.py`` saved.

Usage::

    python dev/skills/pudl/scripts/compare_evals.py /tmp/evalbed/results

Rows are grouped by harness, model, thinking level and arm, with one row per run.
Reasoning tokens are part of the output count; they are blank where a harness does
not report them.
"""

import argparse
import json
from pathlib import Path

COLUMNS = (
    "harness",
    "model",
    "thinking",
    "arm",
    "eval",
    "run",
    "skills read",
    "references read",
    "web pages",
    "turns",
    "max parallel",
    "total tokens",
    "output tokens",
    "reasoning tokens",
    "model s",
    "wall s",
    "errors",
)


def row(summary: dict) -> list[str]:
    """One table row for a run summary."""
    tokens = summary["tokens"]
    return [
        summary["harness"],
        summary["model"],
        summary["thinking"],
        summary["arm"],
        summary["eval"],
        str(summary["run"]),
        ", ".join(summary["skills_read"]) or "-",
        ", ".join(summary["references_read"]) or "-",
        str(len(summary["web_urls"])),
        str(summary["num_turns"]),
        str(summary["max_parallel_tool_calls"]),
        f"{tokens['total']:,}",
        f"{tokens['output']:,}",
        "" if tokens["reasoning"] is None else f"{tokens['reasoning']:,}",
        str(summary["model_time_s"]),
        str(summary["wall_s"]),
        "; ".join(summary["errors"])[:80] or "-",
    ]


def table(results_dir: Path) -> str:
    """Markdown table of every ``summary.json`` under ``results_dir``."""
    summaries = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(results_dir.glob("*/summary.json"))
    ]
    summaries.sort(
        key=lambda s: (s["harness"], s["model"], s["eval"], s["arm"], s["run"])
    )
    lines = [
        "| " + " | ".join(COLUMNS) + " |",
        "| " + " | ".join("---" for _ in COLUMNS) + " |",
    ]
    lines += ["| " + " | ".join(row(s)) + " |" for s in summaries]
    return "\n".join(lines)


def main() -> None:
    """Print the comparison table for the results directory given on the command line."""
    parser = argparse.ArgumentParser(
        description="Print a markdown table of the runs that run_eval.py saved."
    )
    parser.add_argument(
        "results_dir", type=Path, help="directory of run_eval.py results"
    )
    args = parser.parse_args()
    print(table(args.results_dir))


if __name__ == "__main__":
    main()
