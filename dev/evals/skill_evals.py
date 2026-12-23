"""Inspect AI task for evaluating the skills with a minimal agent.

Each sample runs Inspect's ``react()`` agent with a ``bash`` tool in an
offline Docker sandbox, either with the skill (``arm="with_skills"``) or
without it (``arm="without_skills"``), so the two arms can be compared.

Run it with, for example::

    pixi run -e evals inspect eval dev/evals/skill_evals.py -T skill=datapackage

The model comes from ``--model`` or ``INSPECT_EVAL_MODEL``; see
``docs/running-evals.md``.
"""

import json
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Literal

from inspect_ai import Task, task
from inspect_ai.agent import react
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.model import ChatMessage, ChatMessageAssistant
from inspect_ai.scorer import Score, Scorer, Target, mean, scorer
from inspect_ai.solver import TaskState
from inspect_ai.tool import Tool, bash
from inspect_ai.tool import skill as skills_tool

REPO = Path(__file__).resolve().parents[2]
SKILLS_DIR = REPO / "plugins" / "catalyst-cooperative" / "skills"
CASES_DIR = REPO / "dev" / "skills"
SANDBOX = Path(__file__).resolve().parent / "sandbox" / "compose.yaml"

# Where a case's files appear in the sandbox, relative to the agent's home.
DATA_DIR = "data"

# Cases that can run offline today. The rest need fixtures or network access
# they do not have yet; the case format is being redesigned in #96.
DEFAULT_CASES: dict[str, list[int]] = {"datapackage": [10]}

Arm = Literal["with_skills", "without_skills"]


def load_cases(skill_name: str) -> list[dict[str, Any]]:
    """Read a skill's eval cases from ``dev/skills/<skill>/evals/evals.json``."""
    path = CASES_DIR / skill_name / "evals" / "evals.json"
    return json.loads(path.read_text())["evals"]


def sandbox_files(case: dict[str, Any], evals_dir: Path) -> dict[str, str]:
    """Map sandbox paths to host files for the files a case lists.

    Each entry in ``files`` is relative to the evals directory. A directory
    entry contributes every file under it, keeping their relative paths; a
    file entry is placed directly under ``data/``.
    """
    files: dict[str, str] = {}
    for entry in case.get("files", []):
        source = (evals_dir / entry).resolve()
        if source.is_dir():
            for path in sorted(p for p in source.rglob("*") if p.is_file()):
                files[f"{DATA_DIR}/{path.relative_to(source)}"] = str(path)
        elif source.is_file():
            files[f"{DATA_DIR}/{source.name}"] = str(source)
        else:
            raise FileNotFoundError(f"case {case['id']}: no such fixture {source}")
    return files


def case_to_sample(case: dict[str, Any], skill_name: str) -> Sample:
    """Turn one eval case into an Inspect sample."""
    evals_dir = CASES_DIR / skill_name / "evals"
    return Sample(
        id=case["id"],
        input=case["prompt"],
        target=case.get("checks", []),
        files=sandbox_files(case, evals_dir),
        metadata={
            "skill": skill_name,
            "expected_output": case.get("expected_output", ""),
            "assertions": case.get("assertions", []),
            "references": case.get("references", []),
        },
    )


def tool_calls(messages: Sequence[ChatMessage]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield the name and arguments of every tool call the agent made."""
    for message in messages:
        if isinstance(message, ChatMessageAssistant):
            for call in message.tool_calls or []:
                yield call.function, call.arguments


def references_read(messages: Sequence[ChatMessage]) -> set[str]:
    """Names of the files under a ``references/`` directory the agent read."""
    pattern = re.compile(r"references/([\w.-]+\.md)")
    read: set[str] = set()
    for name, args in tool_calls(messages):
        if name == "bash":
            read.update(pattern.findall(str(args.get("command", ""))))
    return read


@scorer(metrics=[mean()])
def skill_invoked() -> Scorer:
    """1 if the agent invoked the sample's skill, else 0."""

    async def score(state: TaskState, target: Target) -> Score:
        wanted = state.metadata["skill"]
        invoked = [
            args.get("command")
            for name, args in tool_calls(state.messages)
            if name == "skill"
        ]
        return Score(
            value=1 if wanted in invoked else 0,
            explanation=f"skills invoked: {invoked or 'none'}",
        )

    return score


@scorer(metrics=[mean()])
def expected_references() -> Scorer:
    """Fraction of the case's expected reference files the agent read."""

    async def score(state: TaskState, target: Target) -> Score:
        expected = set(state.metadata["references"])
        read = references_read(state.messages)
        value = len(expected & read) / len(expected) if expected else 1.0
        return Score(
            value=value,
            explanation=f"expected {sorted(expected)}, read {sorted(read)}",
            metadata={"read": sorted(read)},
        )

    return score


@scorer(metrics=[mean()])
def answer_checks() -> Scorer:
    """Fraction of the case's ``checks`` regexes that match the final answer."""

    async def score(state: TaskState, target: Target) -> Score:
        answer = state.output.completion
        checks = list(target)
        passed = [c for c in checks if re.search(c, answer)]
        return Score(
            value=len(passed) / len(checks) if checks else 0.0,
            answer=answer,
            explanation=f"matched {passed} of {checks}",
        )

    return score


@scorer(metrics=[mean()])
def tool_call_count() -> Scorer:
    """Number of tool calls the agent made (lower is cheaper)."""

    async def score(state: TaskState, target: Target) -> Score:
        names = [name for name, _ in tool_calls(state.messages)]
        return Score(value=len(names), metadata={"tools": names})

    return score


def agent_tools(skill_name: str, arm: Arm) -> list[Tool]:
    """The agent's tools: a shell, plus the skill in the ``with_skills`` arm."""
    if arm == "with_skills":
        return [bash(timeout=180), skills_tool([SKILLS_DIR / skill_name])]
    if arm == "without_skills":
        return [bash(timeout=180)]
    raise ValueError(f"arm must be with_skills or without_skills, not {arm!r}")


@task
def skill_eval(
    skill: str = "datapackage",
    arm: Arm = "with_skills",
    cases: str | None = None,
) -> Task:
    """Evaluate one skill on its cases, with or without the skill installed.

    Args:
        skill: Name of the skill under ``plugins/catalyst-cooperative/skills/``.
        arm: ``with_skills`` gives the agent the skill; ``without_skills``
            does not, as a baseline.
        cases: Comma-separated case ids to run. Defaults to the cases that
            run offline today.
    """
    ids = [int(i) for i in cases.split(",")] if cases else DEFAULT_CASES.get(skill, [])
    samples = [
        case_to_sample(case, skill) for case in load_cases(skill) if case["id"] in ids
    ]
    return Task(
        dataset=MemoryDataset(samples, name=f"{skill}-{arm}"),
        solver=react(tools=agent_tools(skill, arm)),
        scorer=[
            skill_invoked(),
            expected_references(),
            answer_checks(),
            tool_call_count(),
        ],
        sandbox=("docker", str(SANDBOX)),
        message_limit=60,
        time_limit=900,
        metadata={"skill": skill, "arm": arm},
    )
