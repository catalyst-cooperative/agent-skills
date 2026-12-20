"""Run one pudl skill eval prompt headlessly and record how the agent used the skill.

Each run gets a fresh scratch directory with only the ``datapackage`` and ``pudl`` skills
installed under ``.claude/skills`` (copied from a ``skills/`` directory of your choice)
and only project-level settings, so the user's own skills, plugins and memory do not
leak in. The stream-json transcript is saved and summarized: which reference files were
read, token totals, wall-clock time, tool-call counts, and the final answer.

Usage::

    python dev/skills/pudl/scripts/run_eval.py --skills-dir skills --label after \
        --eval-id 3 --run 1 --out /tmp/evalbed/results

Pair ``--skills-dir`` with a checkout of an earlier revision (for example one made with
``git archive <rev> skills | tar -x -C /tmp/old``) to compare revisions.
"""

import argparse
import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
ALLOWED_TOOLS = "Bash Read Grep Glob Skill WebFetch Write Edit"


def load_eval(skill: str, eval_id: int) -> dict:
    """Return the eval with the given id from ``dev/skills/<skill>/evals/evals.json``."""
    path = REPO / "dev" / "skills" / skill / "evals" / "evals.json"
    evals = json.loads(path.read_text(encoding="utf-8"))["evals"]
    return next(e for e in evals if e["id"] == eval_id)


def stage_bed(skills_dir: Path, bed: Path, data_dir: Path | None) -> None:
    """Install the datapackage and pudl skills, and any fixture data, into a scratch project."""
    if data_dir:
        shutil.copytree(data_dir, bed / "data")
    target = bed / ".claude" / "skills"
    target.mkdir(parents=True)
    for name in ("datapackage", "pudl"):
        shutil.copytree(
            skills_dir / name,
            target / name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )


def summarize(transcript: list[dict], reference_names: set[str]) -> dict:
    """Extract references read, token usage, timing and the final answer.

    A reference counts as read when its file name appears in a Read path or a Bash
    command, which also catches ``cd references && cat x.md``.
    """
    name_re = re.compile(
        r"(?<![\w.-])("
        + "|".join(re.escape(n) for n in sorted(reference_names))
        + r")(?![\w-])"
    )
    reads: list[str] = []
    tool_calls: dict[str, int] = {}
    for msg in transcript:
        if msg.get("type") != "assistant":
            continue
        for block in msg["message"].get("content", []):
            if block.get("type") != "tool_use":
                continue
            name, args = block["name"], block["input"]
            tool_calls[name] = tool_calls.get(name, 0) + 1
            text = args.get("file_path") or args.get("command") or ""
            if name in ("Read", "Bash"):
                for ref in name_re.findall(text):
                    if ref not in reads:
                        reads.append(ref)
    result = next(m for m in reversed(transcript) if m.get("type") == "result")
    usage = result["modelUsage"]
    tokens = {
        "input": sum(u["inputTokens"] for u in usage.values()),
        "cache_creation": sum(u["cacheCreationInputTokens"] for u in usage.values()),
        "cache_read": sum(u["cacheReadInputTokens"] for u in usage.values()),
        "output": sum(u["outputTokens"] for u in usage.values()),
    }
    tokens["total"] = sum(tokens.values())
    return {
        "references_read": reads,
        "tool_calls": tool_calls,
        "tokens": tokens,
        "cost_usd": result["total_cost_usd"],
        "duration_s": round(result["duration_ms"] / 1000, 1),
        "num_turns": result["num_turns"],
        "is_error": result["is_error"],
        "answer": result.get("result", ""),
    }


def main() -> None:
    """Run the requested eval once and write the transcript and summary."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--skills-dir", type=Path, required=True)
    parser.add_argument("--skill", default="pudl", help="whose evals.json to read")
    parser.add_argument("--label", required=True)
    parser.add_argument("--eval-id", type=int, required=True)
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=900)
    args = parser.parse_args()

    out = args.out / f"{args.label}-{args.skill}{args.eval_id}-run{args.run}"
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="pudl-eval-") as tmp:
        bed = Path(tmp)
        case = load_eval(args.skill, args.eval_id)
        data_dir = REPO / case["data_dir"] if "data_dir" in case else None
        stage_bed(args.skills_dir.resolve(), bed, data_dir)
        start = time.monotonic()
        proc = subprocess.run(
            [
                "claude",
                "-p",
                case["prompt"],
                "--output-format",
                "stream-json",
                "--verbose",
                "--setting-sources",
                "project",
                "--no-session-persistence",
                "--permission-mode",
                "dontAsk",
                "--allowedTools",
                ALLOWED_TOOLS,
                "--max-budget-usd",
                "5",
            ],
            cwd=bed,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            timeout=args.timeout,
            check=False,
        )
        wall = time.monotonic() - start
    (out / "transcript.jsonl").write_text(proc.stdout, encoding="utf-8")
    transcript = [json.loads(line) for line in proc.stdout.splitlines() if line]
    names = {p.name for p in args.skills_dir.glob("*/references/*.md")}
    summary = summarize(transcript, names) | {"wall_s": round(wall, 1)}
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(
        json.dumps({k: v for k, v in summary.items() if k != "answer"}, indent=2),
    )


if __name__ == "__main__":
    main()
