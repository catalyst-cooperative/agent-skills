"""Tests for the Inspect eval task that need no model, API key, or Docker."""

import asyncio
import hashlib
import multiprocessing
import re
import sys
from multiprocessing.sharedctypes import Synchronized
from pathlib import Path

import pytest
import yaml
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
        metadata={
            "skill": "datapackage",
            "expected_skill": "datapackage",
            "references": [],
            "checks": [],
            **metadata,
        },
    )
    task_state.output = ModelOutput.from_content("mockllm/model", answer)
    return task_state


def run_scorer(scorer: Scorer, task_state: TaskState, target: Target) -> Score:
    """Run a scorer outside an eval and return its score."""
    score = asyncio.run(scorer(task_state, target))
    assert score is not None
    return score


SKILLS = sorted(
    p.parent.parent.name for p in skill_evals.CASES_DIR.glob("*/evals/evals.yaml")
)
FIXTURES = skill_evals.REPO / "dev" / "evals" / "fixtures"

# A minimal valid cases document, for the schema tests to break.
VALID = {
    "skill_name": "datapackage",
    "evals": [{"id": "hello", "prompt": "Hi", "expected_output": "Hello"}],
}


def test_every_skill_has_cases():
    assert SKILLS == ["datapackage", "pudl"]


# A long answer that most patterns do not match, to expose catastrophic
# backtracking: a few table names, then plenty of ordinary prose.
LONG_ANSWER = "out_eia__yearly_generators and core_eia860__scd_generators. " * 4 + (
    "The table describes generators, with dates, capacity and notes. " * 400
)


def search_long_answer(patterns: list[str], current: Synchronized) -> None:
    """Search the long answer for each pattern, recording which is running."""
    for index, pattern in enumerate(patterns):
        current.value = index
        re.search(pattern, LONG_ANSWER)


@pytest.mark.parametrize("skill", SKILLS)
def test_output_patterns_are_fast(skill: str):
    """No output_matches pattern takes long on a long, mostly unmatched answer.

    Nested lazy repeats such as (?:name.*?){10} can take hours to fail on a
    long answer; an atomic group, (?>...), avoids that. The patterns run in a
    separate process, so a slow one is stopped rather than hanging the tests.
    """
    patterns = [
        check["pattern"]
        for case in skill_evals.load_cases(skill)
        for check in case.get("checks", [])
        if check["type"] == "output_matches"
    ]
    current = multiprocessing.Value("i", -1)
    process = multiprocessing.Process(
        target=search_long_answer, args=(patterns, current)
    )
    process.start()
    process.join(timeout=10)
    if process.is_alive():
        process.terminate()
        pytest.fail(
            f"{skill} pattern still running after 10 s: {patterns[current.value]}"
        )
    assert process.exitcode == 0


@pytest.mark.parametrize("skill", SKILLS)
def test_offline_cases_are_runnable(skill: str):
    """Every offline case has its fixtures and at least one check to score."""
    for case in skill_evals.load_cases(skill):
        if skill_evals.needs_network(case):
            continue
        sample = skill_evals.case_to_sample(case, skill)
        assert all(Path(path).is_file() for path in (sample.files or {}).values())
        assert case.get("checks"), f"case {case['id']} has no checks"


def test_fixture_manifest_matches_fixtures():
    """Each fixture in fixtures.yaml is present with the recorded hash."""
    manifest = yaml.safe_load((FIXTURES / "fixtures.yaml").read_text())
    assert manifest
    for name, entry in manifest.items():
        data = (FIXTURES / entry["path"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], name
        assert f"/{entry['release']}/" in entry["url"], name


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ({"prompt": "Hi", "expected_output": "Hello"}, "'id' is a required"),
        (
            {"id": "hello", "prompt": "Hi", "expected_output": "Hello", "notes": "x"},
            "notes",
        ),
        ({"id": 1, "prompt": "Hi", "expected_output": "Hello"}, "evals/0/id"),
        ({"id": "1", "prompt": "Hi", "expected_output": "Hello"}, "evals/0/id"),
        (
            {"id": "has space", "prompt": "Hi", "expected_output": "Hello"},
            "evals/0/id",
        ),
        (
            {
                "id": "hello",
                "prompt": "Hi",
                "expected_output": "Hello",
                "checks": [{"type": "output_matches", "text": "Hello"}],
            },
            "evals/0/checks/0",
        ),
        (
            {
                "id": "hello",
                "prompt": "Hi",
                "expected_output": "Hello",
                "catalyst-cooperative": {"offline": True},
            },
            "offline",
        ),
    ],
)
def test_schema_rejects_bad_cases(case: dict, message: str):
    document = {"skill_name": "datapackage", "evals": [case]}
    with pytest.raises(ValueError, match=message):
        skill_evals.validate_cases(document, "test")


def test_schema_accepts_minimal_cases():
    assert skill_evals.validate_cases(VALID, "test") == VALID["evals"]


def test_duplicate_ids_are_rejected():
    case = VALID["evals"][0]
    document = {**VALID, "evals": [case, case]}
    with pytest.raises(ValueError, match="duplicate case ids"):
        skill_evals.validate_cases(document, "test")


def test_unsupported_checks_are_rejected():
    check = {"type": "command_succeeded", "script": "scripts/x.py"}
    document = {**VALID, "evals": [{**VALID["evals"][0], "checks": [check]}]}
    with pytest.raises(ValueError, match="not supported yet"):
        skill_evals.validate_cases(document, "test")


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({}, "datapackage"),
        ({"should_trigger": True}, "datapackage"),
        ({"should_trigger": False}, None),
        ({"expected_skill": "pudl"}, "pudl"),
        ({"should_trigger": False, "expected_skill": None}, None),
    ],
)
def test_expected_skill(fields: dict, expected: str | None):
    assert skill_evals.expected_skill(fields, "datapackage") == expected


def test_directory_fixture_keeps_relative_paths():
    """A directory fixture lands under data/ with its file names intact."""
    case = {"id": "example-usage-warnings", "files": ["../assets/examples/v2/parquet/"]}
    evals_dir = skill_evals.CASES_DIR / "datapackage" / "evals"
    files = skill_evals.sandbox_files(case, evals_dir)
    assert "data/datapackage.json" in files
    assert "data/stations.parquet" in files


def test_missing_fixture_is_an_error():
    """A case naming a fixture that does not exist fails loudly."""
    case = {"id": "missing-fixture", "files": ["no-such-file.json"]}
    with pytest.raises(FileNotFoundError, match="case missing-fixture"):
        skill_evals.sandbox_files(case, skill_evals.CASES_DIR)


@pytest.mark.parametrize(
    ("arm", "tools"),
    [("with_skills", ["bash", "skill"]), ("without_skills", ["bash"])],
)
def test_only_the_with_skills_arm_gets_the_skill(arm: str, tools: list[str]):
    names = [ToolDef(tool).name for tool in skill_evals.agent_tools("datapackage", arm)]  # type: ignore[arg-type]
    assert names == tools


def test_task_skips_network_cases_by_default():
    task = skill_evals.skill_eval(skill="datapackage", arm="without_skills")
    ids = [sample.id for sample in task.dataset]
    assert "example-usage-warnings" in ids
    assert "remote-descriptor-prices" not in ids
    assert task.metadata == {"skill": "datapackage", "arm": "without_skills"}


@pytest.mark.parametrize(
    "cases",
    [
        "example-usage-warnings, no-trigger-r-package",
        # How the inspect CLI passes -T cases=a,b.
        ["example-usage-warnings", "no-trigger-r-package"],
    ],
)
def test_task_selects_cases_by_id(cases: str | list[str]):
    task = skill_evals.skill_eval(skill="datapackage", cases=cases)
    assert [sample.id for sample in task.dataset] == [
        "example-usage-warnings",
        "no-trigger-r-package",
    ]


@pytest.mark.parametrize(
    ("cases", "message"),
    [("row-counts", "need network access"), ("no-such-case", "no datapackage")],
)
def test_task_rejects_unrunnable_cases(cases: str, message: str):
    with pytest.raises(ValueError, match=message):
        skill_evals.skill_eval(skill="datapackage", cases=cases)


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
    assert skill_evals.reference_files_read(messages) == {"metadata-querying.md"}


def test_skill_invoked_scores_the_right_skill():
    score = skill_evals.skill_invoked()
    used = state([assistant(("skill", {"command": "datapackage"}))])
    other = state([assistant(("skill", {"command": "pudl"}))])
    assert run_scorer(score, used, Target([])).value == 1
    assert run_scorer(score, other, Target([])).value == 0


def test_skill_invoked_rewards_restraint_on_negative_cases():
    score = skill_evals.skill_invoked()
    used = state(
        [assistant(("skill", {"command": "datapackage"}))], expected_skill=None
    )
    unused = state([assistant(("bash", {"command": "ls"}))], expected_skill=None)
    assert run_scorer(score, used, Target([])).value == 0
    assert run_scorer(score, unused, Target([])).value == 1


def test_references_read_counts_reads_and_notes_exercised_ones():
    """The score counts the reference files read, listed in a case or not."""
    score = skill_evals.references_read()
    messages = [
        assistant(("bash", {"command": "cat references/metadata-querying.md"})),
        assistant(("bash", {"command": "head references/frictionless-validate.md"})),
    ]
    exercised = ["metadata-querying.md", "storage-backends.md"]
    result = run_scorer(score, state(messages, references=exercised), Target([]))
    assert result.value == 2
    assert result.metadata == {
        "read": ["frictionless-validate.md", "metadata-querying.md"],
        "exercised": exercised,
        "exercised_read": ["metadata-querying.md"],
    }


def test_references_read_is_zero_when_none_are_read():
    score = skill_evals.references_read()
    messages = [assistant(("bash", {"command": "ls"}))]
    assert run_scorer(score, state(messages), Target([])).value == 0


def test_case_checks_is_the_fraction_passed():
    score = skill_evals.case_checks()
    answer = "Readings before 2010 used an older calibration."
    checks = [
        {"type": "output_matches", "pattern": "20[01]0"},
        {"type": "output_contains", "text": "calibration"},
        {"type": "output_contains", "text": "Calibration"},
        {"type": "script_invoked", "script": "scripts/fetch_descriptor.py"},
    ]
    messages = [
        assistant(
            ("bash", {"command": "python skills/pudl/scripts/fetch_descriptor.py"})
        )
    ]
    result = run_scorer(score, state(messages, answer, checks=checks), Target([]))
    assert result.value == pytest.approx(3 / 4)


def test_tool_call_count():
    score = skill_evals.tool_call_count()
    messages = [
        assistant(("bash", {"command": "ls"}), ("skill", {"command": "datapackage"}))
    ]
    assert run_scorer(score, state(messages), Target([])).value == 2
