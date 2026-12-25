"""Tests for the model configs and their runner that need no model or API key."""

import sys
from pathlib import Path

import pytest
import yaml
from inspect_ai._cli.eval import parse_run_config

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import run_models

LOCAL = run_models.model_names("local-*")
JUDGE = "openrouter-deepseek-flash"


def load(name: str) -> dict:
    """The contents of a model config."""
    return yaml.safe_load((run_models.MODELS_DIR / f"{name}.yaml").read_text())


@pytest.mark.parametrize("name", run_models.model_names())
def test_config_is_a_valid_run_config(name: str, monkeypatch: pytest.MonkeyPatch):
    """Inspect accepts the file, and it sets the model to evaluate."""
    # Inspect creates the judge's client as it reads the file, but never calls it.
    monkeypatch.setenv("OPENROUTER_API_KEY", "unused")
    assert parse_run_config(str(run_models.MODELS_DIR / f"{name}.yaml"))["model"]


@pytest.mark.parametrize("name", LOCAL)
def test_local_config_describes_its_tier(name: str):
    """The metadata, which Inspect logs, says what ran and what it needs."""
    config = load(name)
    metadata = config["metadata"]
    assert name == f"local-{metadata['memory_gb']}gb"
    # A local server lists a model under its repository's name.
    assert config["model"] == f"openai-api/local/{metadata['weights'].split('/')[1]}"
    # The system, and the model's context, need the rest of the memory. About
    # 60% is a rule of thumb rather than a hard limit, so allow a little more.
    assert metadata["weights_gb"] <= 0.65 * metadata["memory_gb"]


def test_local_tiers_run_smallest_first():
    """The default order is by memory, not by name."""
    sizes = [load(name)["metadata"]["memory_gb"] for name in LOCAL]
    assert sizes == sorted(sizes)


def test_commands_cover_every_model_skill_and_arm():
    """Extra options go to every run, and the judge is left to the eval task."""
    commands = run_models.commands(
        LOCAL, run_models.SKILLS, run_models.ARMS, Path("logs"), extra=["--epochs", "5"]
    )
    assert len({tuple(c) for c in commands}) == len(LOCAL) * 4
    assert all(c[-2:] == ["--epochs", "5"] for c in commands)
    assert not any("--model-role" in c for c in commands)


def test_judge_keeps_its_provider_settings():
    """The judge is routed as its own config says."""
    [command] = run_models.commands(
        ["local-8gb"], ["pudl"], ["with_skills"], Path(), JUDGE
    )
    role = command[command.index("--model-role") + 1]
    grader = yaml.safe_load(role.removeprefix("grader="))
    model = load(JUDGE)["model"]
    assert grader == {"model": model["model"], "extra_body": model["args"]}


@pytest.mark.parametrize("name", LOCAL)
def test_local_model_can_judge(name: str):
    """A config that names its model without arguments works as a judge too."""
    [command] = run_models.commands(
        ["local-8gb"], ["pudl"], ["with_skills"], Path(), name
    )
    role = command[command.index("--model-role") + 1]
    grader = yaml.safe_load(role.removeprefix("grader="))
    assert grader["model"] == load(name)["model"]


def test_failed_run_does_not_stop_the_others(monkeypatch: pytest.MonkeyPatch):
    """Every run is tried, and the exit status reports the failure."""
    codes = [1, 0]

    class Result:
        def __init__(self, *_args, **_kwargs):
            self.returncode = codes.pop(0)

    monkeypatch.setattr(run_models.subprocess, "run", Result)
    monkeypatch.setattr(sys, "argv", ["run_models.py", "local-8gb", "--skill", "pudl"])
    assert run_models.main() == 1
    assert not codes
