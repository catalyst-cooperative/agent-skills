"""Tests for the Inspect eval task that need no model, API key, or Docker."""

import asyncio
import sys
from pathlib import Path

import pytest
from inspect_ai.model import (
    ChatMessageAssistant,
    ChatMessageUser,
    ModelName,
    ModelOutput,
)
from inspect_ai.scorer import Score, Scorer, Target
from inspect_ai.solver import TaskState
from inspect_ai.tool import ToolCall, ToolDef, bash

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import skill_evals


def assistant(*calls: tuple[str, dict]) -> ChatMessageAssistant:
    """An assistant message making the given tool calls."""
    return ChatMessageAssistant(
        content="",
        tool_calls=[
            ToolCall(id=str(i), function=name, arguments=args)
            for i, (name, args) in enumerate(calls)
        ],
    )


def state(messages: list, answer: str = "", **metadata) -> TaskState:
    """A finished sample's state, as the scorers see it."""
    task_state = TaskState(
        model=ModelName("mockllm/model"),
        sample_id=1,
        epoch=1,
        input="question",
        messages=[ChatMessageUser(content="question"), *messages],
        metadata={"skill": "datapackage", "references": [], **metadata},
    )
    task_state.output = ModelOutput.from_content("mockllm/model", answer)
    return task_state


def run_scorer(scorer: Scorer, task_state: TaskState, target: Target) -> Score:
    """Run a scorer outside an eval and return its score."""
    score = asyncio.run(scorer(task_state, target))
    assert score is not None
    return score


@pytest.mark.parametrize("skill", sorted(skill_evals.DEFAULT_CASES))
def test_default_cases_exist_and_have_fixtures(skill: str):
    """Every default case exists, and all its fixture files are present."""
    cases = {case["id"]: case for case in skill_evals.load_cases(skill)}
    for case_id in skill_evals.DEFAULT_CASES[skill]:
        sample = skill_evals.case_to_sample(cases[case_id], skill)
        assert sample.files, f"case {case_id} provides no files"
        assert all(Path(path).is_file() for path in sample.files.values())


def test_directory_fixture_keeps_relative_paths():
    """A directory fixture lands under data/ with its file names intact."""
    case = {"id": 10, "files": ["../assets/examples/v2/parquet/"]}
    evals_dir = skill_evals.CASES_DIR / "datapackage" / "evals"
    files = skill_evals.sandbox_files(case, evals_dir)
    assert "data/datapackage.json" in files
    assert "data/stations.parquet" in files


def test_missing_fixture_is_an_error():
    """A case naming a fixture that does not exist fails loudly."""
    case = {"id": 99, "files": ["no-such-file.json"]}
    with pytest.raises(FileNotFoundError, match="case 99"):
        skill_evals.sandbox_files(case, skill_evals.CASES_DIR)


@pytest.mark.parametrize(
    ("arm", "tools"),
    [("with_skills", ["bash", "skill"]), ("without_skills", ["bash"])],
)
def test_only_the_with_skills_arm_gets_the_skill(arm: str, tools: list[str]):
    names = [ToolDef(tool).name for tool in skill_evals.agent_tools("datapackage", arm)]  # type: ignore[arg-type]
    assert names == tools


def test_task_builds_offline_with_default_cases():
    task = skill_evals.skill_eval(skill="datapackage", arm="without_skills")
    assert [sample.id for sample in task.dataset] == [10]
    assert task.metadata == {"skill": "datapackage", "arm": "without_skills"}


def test_unknown_arm_is_rejected():
    with pytest.raises(ValueError, match="arm must be"):
        skill_evals.skill_eval(arm="sometimes")  # type: ignore[arg-type]


def test_bash_tool_argument_name():
    """The scorers read the shell command from the bash tool's own argument."""
    assert "command" in ToolDef(bash()).parameters.properties


def test_references_read_from_bash_commands():
    messages = [
        assistant(
            (
                "bash",
                {"command": "cat skills/datapackage/references/metadata-querying.md"},
            )
        ),
        assistant(
            ("bash", {"command": "jq '.resources[].name' data/datapackage.json"})
        ),
    ]
    assert skill_evals.references_read(messages) == {"metadata-querying.md"}


def test_skill_invoked_scores_the_right_skill():
    score = skill_evals.skill_invoked()
    used = state([assistant(("skill", {"command": "datapackage"}))])
    other = state([assistant(("skill", {"command": "pudl"}))])
    assert run_scorer(score, used, Target([])).value == 1
    assert run_scorer(score, other, Target([])).value == 0


def test_expected_references_is_a_fraction():
    score = skill_evals.expected_references()
    messages = [assistant(("bash", {"command": "cat references/metadata-querying.md"}))]
    one_of_two = state(
        messages, references=["metadata-querying.md", "storage-backends.md"]
    )
    assert run_scorer(score, one_of_two, Target([])).value == 0.5


def test_answer_checks_counts_matching_patterns():
    score = skill_evals.answer_checks()
    answer = "Readings before 2010 used an older calibration."
    checks = Target(["2010", "(?i)calibrat", "null"])
    result = run_scorer(score, state([], answer), checks)
    assert result.value == pytest.approx(2 / 3)


def test_tool_call_count():
    score = skill_evals.tool_call_count()
    messages = [
        assistant(("bash", {"command": "ls"}), ("skill", {"command": "datapackage"}))
    ]
    assert run_scorer(score, state(messages), Target([])).value == 2
