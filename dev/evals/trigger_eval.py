"""Inspect AI task that checks only whether an agent picks the right skill.

Each sample is a single turn. The agent gets the prompt, a shell and every
skill, as in ``skill_evals.py``, and is scored on which skill its first tool
calls invoke. Nothing is executed, so this needs no sandbox and takes a second
or two per sample, which makes it practical to edit a skill's ``description``
and measure the effect. Whether the skill then helps is for ``skill_evals.py``.

The prompts are those of the eval cases, without the notes that
``skill_evals.py`` adds on where PUDL's data is, and those in
``trigger-prompts.yaml``. For example::

    pixi run -e evals eval-triggers --run-config dev/evals/models/local-16gb.yaml
"""

import sys
from pathlib import Path
from typing import Any

import yaml
from inspect_ai import Task, task
from inspect_ai.agent import AgentPrompt
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.scorer import Metric, Score, Scorer, Target, grouped, mean, scorer
from inspect_ai.solver import TaskState, generate, system_message, use_tools
from inspect_ai.tool import Tool, bash, tool
from inspect_ai.tool import skill as skills_tool

sys.path.insert(0, str(Path(__file__).resolve().parent))

import skill_evals

SKILLS = ("datapackage", "pudl")
PROMPTS = Path(__file__).resolve().parent / "trigger-prompts.yaml"

# Enough for a model to think and then call a tool. One that thinks for longer
# than this without calling any counts as not having used a skill.
MAX_TOKENS = 4096


def trigger_samples(holdout: skill_evals.Holdout = "skip") -> list[Sample]:
    """The prompts, with the skills that are right for each.

    ``pudl`` builds on ``datapackage``, so for a PUDL case that asks about a
    ``datapackage.json``, either is a good choice.
    """
    rows: list[dict[str, Any]] = []
    for name in SKILLS:
        for case in skill_evals.load_cases(name):
            wanted = skill_evals.expected_skill(case, name)
            right = [wanted] if wanted else []
            if wanted == "pudl" and "datapackage.json" in case["prompt"]:
                right.append("datapackage")
            held = skill_evals.extensions(case).get("holdout", False)
            rows.append({**case, "right": right, "holdout": held})
    for case in yaml.safe_load(PROMPTS.read_text())["prompts"]:
        right = [case["expected_skill"]] if case["expected_skill"] else []
        rows.append({**case, "right": right, "holdout": case.get("holdout", False)})
    ids = [row["id"] for row in rows]
    if duplicates := sorted({i for i in ids if ids.count(i) > 1}):
        raise ValueError(f"duplicate prompt ids {duplicates}")
    return [
        Sample(
            id=row["id"],
            input=row["prompt"],
            target=row["right"] or "no skill",
            metadata={
                "right": row["right"],
                "expected": row["right"][0] if row["right"] else "no skill",
            },
        )
        for row in rows
        if holdout == "include" or row["holdout"] == (holdout == "only")
    ]


@tool
def submit() -> Tool:
    """The tool that ends a ``react()`` agent's work, which its prompt names."""

    async def execute(answer: str) -> str:
        """Submit an answer for evaluation.

        Args:
            answer: Submitted answer
        """
        return answer

    return execute


def by_expected() -> Metric:
    """The mean score for each skill, and for prompts that need none."""
    return grouped(mean(), "expected", all=False)


def skills_chosen(state: TaskState) -> tuple[list[str], list[str]]:
    """The skills the agent called properly, and those it called as tools.

    Some small models choose a skill but call a tool with the skill's name, which
    does not exist, instead of the skill tool.
    """
    calls = list(skill_evals.tool_calls(state.messages))
    proper = [str(args.get("command")) for name, args in calls if name == "skill"]
    return proper, [name for name, _ in calls if name in SKILLS]


@scorer(metrics=[mean(), by_expected()])
def right_skill() -> Scorer:
    """1 if the agent chose a right skill, or none when none is right.

    This is what a description affects, so it counts a skill called as if it were
    a tool. ``skill_call_failed`` counts those mistakes.
    """

    async def score(state: TaskState, target: Target) -> Score:
        proper, as_tools = skills_chosen(state)
        chosen = proper + as_tools
        right = state.metadata["right"]
        ok = bool(set(right) & set(chosen)) if right else not chosen
        return Score(value=1 if ok else 0, answer=", ".join(chosen) or "no skill")

    return score


@scorer(metrics=[mean()])
def skill_call_failed() -> Scorer:
    """1 if the agent called a skill only as if it were a tool, else 0."""

    async def score(state: TaskState, target: Target) -> Score:
        proper, as_tools = skills_chosen(state)
        return Score(value=1 if as_tools and not proper else 0)

    return score


@task
def trigger_eval(holdout: skill_evals.Holdout = "skip") -> Task:
    """Check which skill an agent picks for each prompt, on its first turn.

    Args:
        holdout: Whether to ``skip`` the prompts set aside to check that a
            better description carries over to new ones, ``include`` them, or
            run ``only`` them.
    """
    if holdout not in ("skip", "include", "only"):
        raise ValueError(f"holdout must be skip, include or only, not {holdout!r}")
    prompt = AgentPrompt()
    system = f"{prompt.assistant_prompt}\n{prompt.submit_prompt}"
    skills = skills_tool([skill_evals.SKILLS_DIR / name for name in SKILLS])
    return Task(
        dataset=MemoryDataset(trigger_samples(holdout), name="triggers"),
        solver=[
            system_message(system.format(submit="submit")),
            use_tools(bash(), skills, submit()),
            generate(tool_calls="none", max_tokens=MAX_TOKENS),
        ],
        scorer=[right_skill(), skill_call_failed()],
        fail_on_error=False,
        metadata={"holdout": holdout},
    )
