"""Tests for the trigger eval that need no model or API key."""

import sys
from pathlib import Path

import pytest
from inspect_ai import eval as inspect_eval
from inspect_ai.model import ModelOutput, get_model

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import trigger_eval


def right(sample) -> list[str]:
    """The skills that are right for a sample."""
    return sample.metadata["right"]


def test_prompts_are_split_into_tuning_and_holdout_sets():
    """Each set has prompts for both skills and prompts that need neither."""
    tuning = trigger_eval.trigger_samples()
    holdout = trigger_eval.trigger_samples("only")
    assert not {s.id for s in tuning} & {s.id for s in holdout}
    assert len(trigger_eval.trigger_samples("include")) == len(tuning) + len(holdout)
    for samples in (tuning, holdout):
        firsts = [right(s)[0] if right(s) else None for s in samples]
        assert all(firsts.count(want) >= 3 for want in ("pudl", "datapackage", None))


def test_either_skill_is_right_for_a_pudl_descriptor():
    """The pudl skill builds on datapackage, so a PUDL descriptor suits both."""
    by_id = {s.id: s for s in trigger_eval.trigger_samples()}
    assert right(by_id["hourly-tables-pandas"]) == ["pudl", "datapackage"]
    assert right(by_id["ercot-peak-hour"]) == ["pudl"]
    assert right(by_id["no-trigger-r-package"]) == []


@pytest.mark.parametrize(
    "invoked, prompt, value",
    [
        ("pudl", "gas-plant-owners", 1),
        ("datapackage", "gas-plant-owners", 0),
        (None, "gas-plant-owners", 0),
        ("pudl", "unit-conversion", 0),
        (None, "unit-conversion", 1),
    ],
)
def test_scores_the_first_turn(
    invoked: str | None, prompt: str, value: int, tmp_path: Path
):
    """The right skill scores 1, and so does using none when none is right."""
    if invoked:
        output = ModelOutput.for_tool_call("mock", "skill", {"command": invoked})
    else:
        output = ModelOutput.for_tool_call("mock", "bash", {"command": "ls"})
    [log] = inspect_eval(
        trigger_eval.trigger_eval(),
        model=get_model("mockllm/model", custom_outputs=[output]),
        sample_id=prompt,
        log_dir=str(tmp_path),
        display="none",
    )
    assert log.samples and log.samples[0].scores
    assert log.samples[0].scores["right_skill"].value == value


def test_a_skill_called_as_a_tool_is_chosen_but_fails(tmp_path: Path):
    """Choosing a skill and calling it properly are scored separately."""
    output = ModelOutput.for_tool_call("mock", "pudl", {"command": "explore"})
    [log] = inspect_eval(
        trigger_eval.trigger_eval(),
        model=get_model("mockllm/model", custom_outputs=[output]),
        sample_id="gas-plant-owners",
        log_dir=str(tmp_path),
        display="none",
    )
    assert log.samples and log.samples[0].scores
    scores = log.samples[0].scores
    assert scores["right_skill"].value == 1
    assert scores["skill_call_failed"].value == 1
