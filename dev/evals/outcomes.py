"""How one run of an eval case went, and its cost, for the results and live view.

A run passes only if its answer is complete. The colors and their meanings are
the same everywhere, so that they can be read at a glance.
"""

from collections.abc import Mapping
from typing import Any

from inspect_ai.log import read_eval_log_sample

COMPLETE, INCOMPLETE, WRONG, NO_ANSWER = "🟢", "🟡", "🔴", "⚫"
MEANINGS = {
    COMPLETE: "complete: right, and covers everything the judge looks for",
    INCOMPLETE: "right, but leaves something out",
    WRONG: "wrong",
    NO_ANSWER: "no answer, because of an error or a limit",
}
NAMES = {
    COMPLETE: "complete",
    INCOMPLETE: "incomplete",
    WRONG: "wrong",
    NO_ANSWER: "no answer",
}


def outcome(scores: Mapping[str, float], error: bool, limit: bool) -> str:
    """The color for a run, from its scores and whether something ended it early.

    A run without a rubric score counts as complete if it passes its checks,
    because grading with a model can be turned off. An answer is wrong if it fails
    a check, or if the judge says that one of its computed figures is wrong.
    """
    right = scores.get("case_checks", 0) >= 1 and scores.get("figures_right", 1) >= 1
    if right and scores.get("rubric", 1) >= 1 and not error:
        return COMPLETE
    if error or limit:
        return NO_ANSWER
    return INCOMPLETE if right else WRONG


def title(metadata: Mapping[str, Any] | None) -> str:
    """The title an eval was given with ``--metadata title=...``, if any."""
    given = (metadata or {}).get("title", "")
    # Inspect reads a title with a colon in it as YAML for a dictionary.
    if isinstance(given, Mapping):
        return ", ".join(f"{key}: {value}" for key, value in given.items())
    return str(given)


def costs(log: str, case: str | int, epoch: int, model: str) -> tuple[float, float]:
    """What OpenRouter charged for a run, in dollars: the model's part, and the judge's.

    Inspect keeps OpenRouter's reply, which has the cost, for only some of a run's
    calls. The others are estimated from their tokens, at the rate of those that
    were kept. Other providers, such as a local server, don't report a cost, and
    count as free.
    """
    sample = read_eval_log_sample(
        log, case, epoch, exclude_fields={"messages", "store", "attachments"}
    )
    charged, priced, work = (dict.fromkeys((True, False), 0.0) for _ in range(3))
    for event in sample.events:
        if event.event != "model" or not (used := event.output.usage):
            continue
        tested = event.model == model
        # Providers charge about six times as much for output as for input, and
        # a tenth for input that they have cached.
        size = used.input_tokens + 6 * used.output_tokens
        size += (used.input_tokens_cache_read or 0) / 10
        work[tested] += size
        usage = ((event.call.response if event.call else None) or {}).get("usage")
        if isinstance(usage, dict) and isinstance(usage.get("cost"), int | float):
            charged[tested] += usage["cost"]
            priced[tested] += size
    tested, judge = (
        charged[k] * work[k] / priced[k] if priced[k] else 0.0 for k in (True, False)
    )
    return tested, judge


def dollars(value: float) -> str:
    """An amount of money, to the nearest cent if it is at least one."""
    return f"${value:.2f}" if value >= 0.01 or not value else f"${value:.2g}"
