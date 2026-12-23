"""Inspect AI task for evaluating the skills with a minimal agent.

Each sample runs Inspect's ``react()`` agent with a ``bash`` tool in an
offline Docker sandbox, either with the skill (``arm="with_skills"``) or
without it (``arm="without_skills"``), so the two arms can be compared.

Cases live in ``dev/skills/<skill>/evals/evals.yaml`` and are validated
against ``dev/evals/eval-cases.schema.json``. Run them with, for example::

    pixi run -e evals inspect eval dev/evals/skill_evals.py -T skill=datapackage

The model comes from ``--model`` or ``INSPECT_EVAL_MODEL``; see
``docs/running-evals.md``.
"""

import json
import logging
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any, Literal

import jsonschema
import yaml
from inspect_ai import Task, task
from inspect_ai.agent import react
from inspect_ai.dataset import MemoryDataset, Sample
from inspect_ai.model import ChatMessage, ChatMessageAssistant
from inspect_ai.scorer import Score, Scorer, Target, mean, scorer
from inspect_ai.solver import TaskState
from inspect_ai.tool import Tool, bash
from inspect_ai.tool import skill as skills_tool
from inspect_ai.util import sandbox

logger = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[2]
SKILLS_DIR = REPO / "plugins" / "catalyst-cooperative" / "skills"
CASES_DIR = REPO / "dev" / "skills"
SANDBOX = Path(__file__).resolve().parent / "sandbox" / "compose-offline.yaml"
SCHEMA = Path(__file__).resolve().parent / "eval-cases.schema.json"

# Our own fields in a case, outside the agentskills.io and NVIDIA formats.
EXTENSIONS = "catalyst-cooperative"

# Where a case's files appear in the sandbox, relative to the agent's home.
DATA_DIR = "data"

# Check types in the schema that the scorers cannot grade yet. The bash tool
# does not report exit statuses, so whether a command succeeded is unknown.
UNSUPPORTED_CHECKS = {"command_succeeded"}

Arm = Literal["with_skills", "without_skills"]


def cases_path(skill_name: str) -> Path:
    """Where a skill's eval cases live."""
    return CASES_DIR / skill_name / "evals" / "evals.yaml"


def validate_cases(document: Any, source: Path | str) -> list[dict[str, Any]]:
    """Check an eval cases document and return its cases.

    Beyond the JSON Schema, case ids must be unique and every check type must
    be one the scorers can grade.
    """
    schema = json.loads(SCHEMA.read_text())
    try:
        jsonschema.validate(document, schema)
    except jsonschema.ValidationError as err:
        where = "/".join(str(part) for part in err.absolute_path) or "top level"
        raise ValueError(f"{source}: {where}: {err.message}") from err
    cases: list[dict[str, Any]] = document["evals"]
    ids = [case["id"] for case in cases]
    if duplicates := sorted({i for i in ids if ids.count(i) > 1}):
        raise ValueError(f"{source}: duplicate case ids {duplicates}")
    for case in cases:
        for check in case.get("checks", []):
            if check["type"] in UNSUPPORTED_CHECKS:
                raise ValueError(
                    f"{source}: case {case['id']}: "
                    f"{check['type']} checks are not supported yet"
                )
    return cases


def load_cases(skill_name: str) -> list[dict[str, Any]]:
    """Read and validate a skill's eval cases."""
    path = cases_path(skill_name)
    document = yaml.safe_load(path.read_text())
    if document.get("skill_name") != skill_name:
        raise ValueError(f"{path}: skill_name is not {skill_name!r}")
    return validate_cases(document, path)


def extensions(case: dict[str, Any]) -> dict[str, Any]:
    """A case's ``catalyst-cooperative`` fields."""
    return case.get(EXTENSIONS, {})


def needs_network(case: dict[str, Any]) -> bool:
    """Whether a case needs network access the sandbox does not have."""
    return extensions(case).get("network", False)


def expected_skill(case: dict[str, Any], skill_name: str) -> str | None:
    """The skill the agent should use for a case, or None for no skill.

    As in NVIDIA SkillEvaluator, an explicit ``expected_skill`` wins; otherwise
    the case's own skill is expected unless ``should_trigger`` is false.
    """
    if "expected_skill" in case:
        return case["expected_skill"]
    return skill_name if case.get("should_trigger", True) else None


def sandbox_files(case: dict[str, Any], evals_dir: Path) -> dict[str, str]:
    """Map sandbox paths to host files for the files a case lists.

    Each entry in ``files`` is relative to the evals directory. A directory
    entry contributes every file under it, keeping their relative paths; a
    file entry is placed directly under ``data/``.
    """
    files: dict[str, str] = {}
    for entry in case.get("files") or []:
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
    evals_dir = cases_path(skill_name).parent
    return Sample(
        id=case["id"],
        input=case["prompt"],
        target=case["expected_output"],
        files=sandbox_files(case, evals_dir),
        metadata={
            "skill": skill_name,
            "expected_skill": expected_skill(case, skill_name),
            "assertions": case.get("assertions", []),
            "checks": case.get("checks", []),
            "references": extensions(case).get("references", []),
        },
    )


def tool_calls(messages: Sequence[ChatMessage]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Yield the name and arguments of every tool call the agent made."""
    for message in messages:
        if isinstance(message, ChatMessageAssistant):
            for call in message.tool_calls or []:
                yield call.function, call.arguments


def reference_files_read(messages: Sequence[ChatMessage]) -> set[str]:
    """Names of the files under a ``references/`` directory the agent read."""
    pattern = re.compile(r"references/([\w.-]+\.md)")
    read: set[str] = set()
    for name, args in tool_calls(messages):
        if name == "bash":
            read.update(pattern.findall(str(args.get("command", ""))))
    return read


@scorer(metrics=[mean()])
def skill_invoked() -> Scorer:
    """1 if the agent's skill use was right for the case, else 0.

    For a case that expects a skill, the agent must invoke it. For a negative
    case (``should_trigger: false``), it must invoke no skill at all.
    """

    async def score(state: TaskState, target: Target) -> Score:
        wanted = state.metadata["expected_skill"]
        invoked = [
            args.get("command")
            for name, args in tool_calls(state.messages)
            if name == "skill"
        ]
        right = not invoked if wanted is None else wanted in invoked
        return Score(
            value=1 if right else 0,
            explanation=f"expected {wanted or 'no skill'}, invoked {invoked or 'none'}",
        )

    return score


@scorer(metrics=[mean()])
def references_read() -> Scorer:
    """How many of the skill's reference files the agent read: a diagnostic.

    Not a measure of quality: a correct answer that needed no reference file
    is as good as one that read several. It helps explain results, and, with
    the references a case exercises, shows whether a reference file earns its
    place. Reads are found in shell commands, so harnesses that deliver skill
    files another way (chat apps, MCP servers) do not show up.
    """

    async def score(state: TaskState, target: Target) -> Score:
        exercised = sorted(state.metadata["references"])
        read = sorted(reference_files_read(state.messages))
        of_exercised = [name for name in exercised if name in read]
        return Score(
            value=len(read),
            explanation=(
                f"read {read or 'none'}; the case exercises {exercised or 'none'}, "
                f"of which {len(of_exercised)} read"
            ),
            metadata={
                "read": read,
                "exercised": exercised,
                "exercised_read": of_exercised,
            },
        )

    return score


def bash_commands(messages: Sequence[ChatMessage]) -> list[str]:
    """Every shell command the agent ran."""
    return [
        str(args.get("command", ""))
        for name, args in tool_calls(messages)
        if name == "bash"
    ]


async def check_passes(check: dict[str, Any], state: TaskState) -> bool:
    """Whether one of a case's deterministic checks passes."""
    answer = state.output.completion
    match check["type"]:
        case "output_matches":
            return re.search(check["pattern"], answer) is not None
        case "output_contains":
            return check["text"] in answer
        case "script_invoked":
            return any(check["script"] in cmd for cmd in bash_commands(state.messages))
        case "file_exists":
            result = await sandbox().exec(["test", "-e", check["path"]])
            return result.success
    raise ValueError(f"unsupported check type {check['type']!r}")


@scorer(metrics=[mean()])
def case_checks() -> Scorer:
    """Fraction of the case's deterministic ``checks`` that pass."""

    async def score(state: TaskState, target: Target) -> Score:
        checks = state.metadata["checks"]
        results = [await check_passes(check, state) for check in checks]
        failed = [c for c, ok in zip(checks, results, strict=True) if not ok]
        return Score(
            value=sum(results) / len(checks) if checks else 0.0,
            answer=state.output.completion,
            explanation=f"{sum(results)} of {len(checks)} passed; failed: {failed}",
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
    cases: str | Sequence[str] | None = None,
) -> Task:
    """Evaluate one skill on its cases, with or without the skill installed.

    Args:
        skill: Name of the skill under ``plugins/catalyst-cooperative/skills/``.
        arm: ``with_skills`` gives the agent the skill; ``without_skills``
            does not, as a baseline.
        cases: Case ids to run, as a list or a comma-separated string.
            Defaults to every case that does not need network access.
    """
    all_cases = load_cases(skill)
    if cases:
        by_id = {case["id"]: case for case in all_cases}
        # The inspect CLI splits -T cases=a,b into a list; Python callers may
        # pass a comma-separated string.
        parts = cases.split(",") if isinstance(cases, str) else cases
        ids = [i.strip() for i in parts]
        if unknown := [i for i in ids if i not in by_id]:
            raise ValueError(f"no {skill} cases with ids {unknown}")
        selected = [by_id[i] for i in ids]
        if online := [case["id"] for case in selected if needs_network(case)]:
            raise ValueError(f"cases {online} need network access the sandbox lacks")
    else:
        selected = [case for case in all_cases if not needs_network(case)]
        skipped = len(all_cases) - len(selected)
        if skipped:
            logger.info(f"Skipping {skipped} {skill} cases that need network access.")
    samples = [case_to_sample(case, skill) for case in selected]
    return Task(
        dataset=MemoryDataset(samples, name=f"{skill}-{arm}"),
        solver=react(tools=agent_tools(skill, arm)),
        scorer=[
            skill_invoked(),
            references_read(),
            case_checks(),
            tool_call_count(),
        ],
        sandbox=("docker", str(SANDBOX)),
        message_limit=60,
        time_limit=900,
        metadata={"skill": skill, "arm": arm},
    )
