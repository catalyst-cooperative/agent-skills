"""Run one skill eval prompt headlessly and record how the agent used the skills.

Two harnesses are supported, ``claude`` (Claude Code) and ``pi`` (the Pi coding agent),
each with or without the ``datapackage`` and ``pudl`` skills:

- ``--skills-dir DIR`` installs the skills from ``DIR`` (the arm "skills"). Leaving it
  out runs the agent with no skills at all (the arm "none").
- Each run gets a fresh scratch directory, outside any repository, so the user's own
  skills, plugins, context files and memory do not leak in.
- On macOS the agent runs under ``sandbox-exec`` with read access to the user's home
  directory and the temp directories removed, except for what the harness itself needs.
  Local checkouts, other skills, session history and memory are invisible to it; web
  access is unchanged. ``--no-sandbox`` turns this off.
- The transcript is saved and reduced to one summary with the same fields for both
  harnesses: which skills and reference files the agent read, web pages it fetched,
  token totals (including reasoning tokens where reported), time, tool-call counts
  (including the most calls made in a single turn), errors, and the final answer.

Usage::

    python dev/skills/pudl/scripts/run_eval.py --harness pi \\
        --model inference.coop/deepseek-flash-green --thinking medium \\
        --skills-dir plugins/catalyst-cooperative/skills --eval-id 3 --run 1 \\
        --out /tmp/evalbed/results

``--thinking`` is Pi's thinking level, or Claude Code's ``--effort`` level.
Pair ``--skills-dir`` with a checkout of an earlier revision (for example one made with
``git archive <rev> plugins/catalyst-cooperative/skills | tar -x -C /tmp/old``) to compare
revisions. ``PUDL_SKILL_LOCAL_DIR`` is passed to the agent only in the skills arm, for
FERC metadata that has not been published yet (``--local-metadata-dir``).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SKILL_NAMES = ("datapackage", "pudl")
CLAUDE_TOOLS = "Bash Read Grep Glob Skill WebFetch Write Edit"
# Pi's web access package makes no model calls of its own in these runs.
PI_ENV = {"PI_WEB_ACCESS_RETRIEVAL_ONLY": "1"}
# Web search is off by default because a search can find these skills on GitHub, which
# would leak them into the arm that is supposed to run without them. Fetching a URL stays on.
PI_NO_SEARCH_CONFIG = {
    "webSearch": {"enabled": False},
    "tools": {"webSearch": {"enabled": False}, "sourceCheck": {"enabled": False}},
}


def load_eval(skill: str, eval_id: int) -> dict:
    """Return the eval with the given id from ``dev/skills/<skill>/evals/evals.json``."""
    path = REPO / "dev" / "skills" / skill / "evals" / "evals.json"
    evals = json.loads(path.read_text(encoding="utf-8"))["evals"]
    return next(e for e in evals if e["id"] == eval_id)


# Paths under the home directory that each harness needs in order to run. Everything else
# under the home directory is hidden from the agent.
HOME_ALLOW = (
    ".local/bin",
    ".local/share/claude",
    ".local/share/pi-node",
    ".claude.json",
    ".claude",
    ".pi",
    ".npm",
    ".cache",
    "Library",
)
# Parts of the allowed directories that hold the user's own skills, plugins and history.
HOME_DENY = (
    ".claude/skills",
    ".claude/plugins",
    ".claude/projects",
    ".claude/history.jsonl",
    ".claude/file-history",
    ".claude/paste-cache",
    ".claude/sessions",
    ".claude/shell-snapshots",
    ".claude/backups",
    ".claude/session-env",
    ".claude/cc-plugin-buddy",
    ".pi/agent/sessions",
    ".pi/agent/skills",
    ".pi/agent/git",
)


def sandbox_profile(bed: Path, home: Path) -> str:
    """macOS sandbox profile that hides local data from the agent.

    Later rules win, so the order is: deny reading file contents under the home and temp
    directories, allow what the harnesses need, then deny the user's own skills and
    history again, and finally allow the scratch bed. Reading file metadata stays allowed
    so path resolution works; directory listings and file contents do not.
    """

    def rules(action: str, paths: tuple[str, ...] | list[Path]) -> list[str]:
        return [f'({action} file-read-data (subpath "{p}"))' for p in paths]

    hidden = [home, Path("/tmp"), Path("/private/tmp"), Path("/Volumes")]
    allow = [home / name for name in HOME_ALLOW] + [REPO / ".pixi" / "envs"]
    deny = [home / name for name in HOME_DENY]
    lines = ["(version 1)", "(allow default)"]
    lines += rules("deny", hidden) + rules("allow", allow) + rules("deny", deny)
    lines += rules("allow", [bed.resolve(), bed])
    return "\n".join(lines)


def stage_bed(
    skills_dir: Path | None, bed: Path, data_dir: Path | None, harness: str
) -> list[Path]:
    """Create the scratch project; return the installed skill directories.

    Claude Code finds skills under ``.claude/skills``. Pi is pointed at each skill
    directory explicitly, so the copies sit in a plain ``skills`` folder.
    """
    if data_dir:
        shutil.copytree(data_dir, bed / "data")
    if skills_dir is None:
        return []
    target = bed / (".claude/skills" if harness == "claude" else "skills")
    target.mkdir(parents=True)
    installed = []
    for name in SKILL_NAMES:
        shutil.copytree(
            skills_dir / name,
            target / name,
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        installed.append(target / name)
    return installed


def reference_names(skills_dir: Path | None) -> set[str]:
    """File names of every reference document in the installed skills."""
    if skills_dir is None:
        return set()
    return {p.name for p in skills_dir.glob("*/references/*.md")}


class Scanner:
    """Collect which references, skills and web pages an agent touched.

    A reference counts as read when its file name appears in a read path or a shell
    command, which also catches ``cd references && cat x.md``.
    """

    def __init__(self, reference_files: set[str]) -> None:
        names = sorted(reference_files)
        self.name_re = (
            re.compile(
                r"(?<![\w.-])(" + "|".join(map(re.escape, names)) + r")(?![\w-])"
            )
            if names
            else None
        )
        self.skill_re = re.compile(
            r"(?:^|[/\\ ])(" + "|".join(SKILL_NAMES) + r")/SKILL\.md"
        )
        self.references: list[str] = []
        self.skills: list[str] = []
        self.web_urls: list[str] = []
        self.tool_calls: dict[str, int] = {}

    @staticmethod
    def _add(items: list[str], value: str) -> None:
        if value not in items:
            items.append(value)

    def tool_call(self, name: str, args: dict) -> None:
        """Record one tool call by name and arguments."""
        self.tool_calls[name] = self.tool_calls.get(name, 0) + 1
        lowered = name.lower()
        if lowered == "skill" and args.get("skill"):
            self._add(self.skills, str(args["skill"]).split(":")[-1])
        if lowered in ("read", "bash"):
            text = str(
                args.get("file_path") or args.get("path") or args.get("command") or ""
            )
            for ref in self.name_re.findall(text) if self.name_re else []:
                self._add(self.references, ref)
            for skill in self.skill_re.findall(text):
                self._add(self.skills, skill)
        if lowered in ("webfetch", "fetch_content", "web_fetch"):
            urls = args.get("url") or args.get("urls") or []
            for url in [urls] if isinstance(urls, str) else urls:
                self._add(self.web_urls, str(url))


def summarize_claude(transcript: list[dict], reference_files: set[str]) -> dict:
    """Reduce a Claude Code stream-json transcript to the common summary."""
    scan = Scanner(reference_files)
    max_parallel = 0
    for msg in transcript:
        if msg.get("type") != "assistant":
            continue
        calls = [
            b for b in msg["message"].get("content", []) if b.get("type") == "tool_use"
        ]
        max_parallel = max(max_parallel, len(calls))
        for block in calls:
            scan.tool_call(block["name"], block["input"])
    result = next((m for m in reversed(transcript) if m.get("type") == "result"), None)
    if result is None:
        empty = {
            "input": 0,
            "cache_write": 0,
            "cache_read": 0,
            "output": 0,
            "reasoning": None,
        }
        return _common(
            scan,
            tokens=empty,
            cost_usd=0.0,
            model_s=0.0,
            turns=0,
            max_parallel=max_parallel,
            errors=["no result message in the transcript"],
            answer="",
            models=[],
        )
    usage = result["modelUsage"]
    tokens = {
        "input": sum(u["inputTokens"] for u in usage.values()),
        "cache_write": sum(u["cacheCreationInputTokens"] for u in usage.values()),
        "cache_read": sum(u["cacheReadInputTokens"] for u in usage.values()),
        "output": sum(u["outputTokens"] for u in usage.values()),
        "reasoning": None,
    }
    return _common(
        scan,
        tokens=tokens,
        cost_usd=result["total_cost_usd"],
        model_s=round(result["duration_ms"] / 1000, 1),
        turns=result["num_turns"],
        max_parallel=max_parallel,
        errors=[result.get("result", "")] if result["is_error"] else [],
        answer=result.get("result", ""),
        models=sorted(usage),
    )


def summarize_pi(events: list[dict], reference_files: set[str]) -> dict:
    """Reduce a Pi ``--mode json`` event stream to the common summary."""
    scan = Scanner(reference_files)
    tokens = {
        "input": 0,
        "cache_write": 0,
        "cache_read": 0,
        "output": 0,
        "reasoning": 0,
    }
    cost = 0.0
    model_ms = turns = max_parallel = 0
    errors: list[str] = []
    answer = ""
    models: set[str] = set()
    visible_skills: list[str] = []
    for event in events:
        kind = event.get("type")
        if kind == "message_start" and event["message"].get("role") == "system":
            section = event["message"].get("sections", {}).get("skills", "")
            visible_skills = re.findall(r"<name>([^<]+)</name>", section)
        elif kind == "tool_execution_start":
            scan.tool_call(event["toolName"], event.get("args") or {})
        elif kind == "turn_end":
            msg = event["message"]
            turns += 1
            usage = msg.get("usage", {})
            tokens["input"] += usage.get("input", 0)
            tokens["output"] += usage.get("output", 0)
            tokens["cache_read"] += usage.get("cacheRead", 0)
            tokens["cache_write"] += usage.get("cacheWrite", 0)
            tokens["reasoning"] += usage.get("reasoning", 0)
            cost += usage.get("cost", {}).get("total", 0)
            model_ms += msg.get("durationMs", 0)
            models.add(f"{msg.get('provider')}/{msg.get('model')}")
            content = msg.get("content", [])
            max_parallel = max(
                max_parallel, sum(1 for b in content if b["type"] == "toolCall")
            )
            if msg.get("stopReason") in ("error", "aborted", "length"):
                errors.append(
                    f"{msg['stopReason']}: {msg.get('errorMessage', '')}".strip(": ")
                )
            text = "".join(b.get("text", "") for b in content if b["type"] == "text")
            if text:
                answer = text
    summary = _common(
        scan,
        tokens=tokens,
        cost_usd=cost,
        model_s=round(model_ms / 1000, 1),
        turns=turns,
        max_parallel=max_parallel,
        errors=errors,
        answer=answer,
        models=sorted(models),
    )
    summary["skills_visible"] = visible_skills
    return summary


def _common(
    scan: Scanner,
    *,
    tokens: dict,
    cost_usd: float,
    model_s: float,
    turns: int,
    max_parallel: int,
    errors: list[str],
    answer: str,
    models: list[str],
) -> dict:
    """Assemble the fields shared by every harness's summary.

    ``total`` adds input, cache writes, cache reads and output. Reasoning tokens are
    already part of the output count, so they are reported but not added again.
    """
    tokens["total"] = sum(
        tokens[k] for k in ("input", "cache_write", "cache_read", "output")
    )
    return {
        "models_used": models,
        "skills_read": scan.skills,
        "references_read": scan.references,
        "web_urls": scan.web_urls,
        "tool_calls": scan.tool_calls,
        "max_parallel_tool_calls": max_parallel,
        "tokens": tokens,
        "cost_usd": cost_usd,
        "model_time_s": model_s,
        "num_turns": turns,
        "errors": errors,
        "is_error": bool(errors),
        "answer": answer,
    }


def claude_command(
    prompt: str, model: str, thinking: str, web_search: bool = False
) -> list[str]:
    """Command line for one headless Claude Code run."""
    tools = CLAUDE_TOOLS + (" WebSearch" if web_search else "")
    return [
        "claude",
        "-p",
        prompt,
        "--output-format",
        "stream-json",
        "--verbose",
        "--setting-sources",
        "project",
        "--no-session-persistence",
        "--permission-mode",
        "dontAsk",
        "--allowedTools",
        tools,
        "--model",
        model,
        "--effort",
        thinking,
        "--max-budget-usd",
        "5",
    ]


def pi_command(
    prompt: str, model: str, thinking: str, skill_dirs: list[Path]
) -> list[str]:
    """Command line for one headless Pi run.

    ``--no-skills`` turns off Pi's own skill discovery so only the skills passed with
    ``--skill`` are visible, and ``--no-context-files`` skips any AGENTS.md or CLAUDE.md.
    """
    cmd = [
        "pi",
        "-p",
        "--mode",
        "json",
        "--no-session",
        "--no-context-files",
        "--no-skills",
        "--thinking",
        thinking,
        "--model",
        model,
    ]
    for skill_dir in skill_dirs:
        cmd += ["--skill", str(skill_dir)]
    return [*cmd, prompt]


def parse_json_lines(text: str) -> list[dict]:
    """Parse the JSON objects in a transcript, skipping any other output lines."""
    events = []
    for line in text.splitlines():
        if line.startswith("{"):
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return events


def harness_version(harness: str) -> str:
    """Version string of the installed harness."""
    out = subprocess.run(
        [harness, "--version"], capture_output=True, text=True, check=False
    )
    return out.stdout.strip().splitlines()[0] if out.stdout.strip() else "unknown"


def slug(text: str) -> str:
    """Make a short file-name-safe label."""
    return re.sub(r"[^A-Za-z0-9.]+", "-", text).strip("-").lower()


def _text(value: str | bytes | None) -> str:
    """Decode the output captured from a process that timed out."""
    if value is None:
        return ""
    return value.decode() if isinstance(value, bytes) else value


def main() -> None:
    """Run the requested eval once and write the transcript and summary."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--harness", choices=("claude", "pi"), default="claude")
    parser.add_argument("--model", help="model alias or provider/id (required for pi)")
    parser.add_argument("--thinking", default="medium")
    parser.add_argument("--skills-dir", type=Path, help="omit for the no-skills arm")
    parser.add_argument("--local-metadata-dir", type=Path)
    parser.add_argument("--skill", default="pudl", help="whose evals.json to read")
    parser.add_argument("--label", help="default: <harness>-<model>-<arm>")
    parser.add_argument("--eval-id", type=int, required=True)
    parser.add_argument("--run", type=int, default=1)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=900)
    parser.add_argument(
        "--no-sandbox",
        action="store_true",
        help="do not hide the home directory and temp directories from the agent",
    )
    parser.add_argument(
        "--web-search",
        action="store_true",
        help="allow web search (off by default; it can find the published skills)",
    )
    args = parser.parse_args()

    model = args.model or ("sonnet" if args.harness == "claude" else None)
    if model is None:
        parser.error("--model is required for pi")
    arm = "skills" if args.skills_dir else "none"
    skills_dir = args.skills_dir.resolve() if args.skills_dir else None
    label = args.label or f"{args.harness}-{slug(model)}-{arm}"
    out = args.out / f"{label}-{args.skill}{args.eval_id}-run{args.run}"
    out.mkdir(parents=True, exist_ok=True)

    case = load_eval(args.skill, args.eval_id)
    data_dir = REPO / case["data_dir"] if "data_dir" in case else None
    env = dict(os.environ)
    if skills_dir and args.local_metadata_dir:
        env["PUDL_SKILL_LOCAL_DIR"] = str(args.local_metadata_dir.resolve())
    else:
        env.pop("PUDL_SKILL_LOCAL_DIR", None)
    with tempfile.TemporaryDirectory(prefix="pudl-eval-") as tmp:
        bed = Path(tmp)
        installed = stage_bed(skills_dir, bed, data_dir, args.harness)
        if args.harness == "pi":
            env |= PI_ENV | {"PI_WEB_ACCESS_CACHE_ROOT": str(bed / ".web-cache")}
            if not args.web_search:
                config = bed / ".xdg" / "pi" / "web-search.json"
                config.parent.mkdir(parents=True)
                config.write_text(json.dumps(PI_NO_SEARCH_CONFIG), encoding="utf-8")
                env["XDG_CONFIG_HOME"] = str(bed / ".xdg")
            command = pi_command(case["prompt"], model, args.thinking, installed)
        else:
            # Claude Code keeps scratch files under /tmp by default, which the sandbox hides.
            (bed / ".claude-tmp").mkdir()
            env["CLAUDE_CODE_TMPDIR"] = str(bed / ".claude-tmp")
            command = claude_command(
                case["prompt"], model, args.thinking, args.web_search
            )
        if not args.no_sandbox:
            profile = sandbox_profile(bed, Path.home())
            command = ["sandbox-exec", "-p", profile, *command]
        start = time.monotonic()
        timed_out = False
        try:
            proc = subprocess.run(
                command,
                cwd=bed,
                env=env,
                capture_output=True,
                text=True,
                stdin=subprocess.DEVNULL,
                timeout=args.timeout,
                check=False,
            )
            stdout, stderr = proc.stdout, proc.stderr
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            stdout, stderr = _text(exc.stdout), _text(exc.stderr)
        wall = time.monotonic() - start
    (out / "transcript.jsonl").write_text(stdout, encoding="utf-8")
    (out / "stderr.txt").write_text(stderr, encoding="utf-8")
    events = parse_json_lines(stdout)
    names = reference_names(skills_dir)
    summarize = summarize_pi if args.harness == "pi" else summarize_claude
    summary = summarize(events, names)
    if timed_out:
        summary["errors"].append(f"timed out after {args.timeout}s")
        summary["is_error"] = True
    summary |= {
        "harness": args.harness,
        "harness_version": harness_version(args.harness),
        "model": model,
        "thinking": args.thinking,
        "arm": arm,
        "eval": f"{args.skill}{args.eval_id}",
        "run": args.run,
        "wall_s": round(wall, 1),
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "answer"}, indent=2))


if __name__ == "__main__":
    main()
