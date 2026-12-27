"""Tests for the results of an eval and the view of its progress."""

import io
import sys
from pathlib import Path
from typing import Any

import pytest
from inspect_ai.scorer import Score
from rich.console import Console

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import results
import watch
from outcomes import COMPLETE, INCOMPLETE, NO_ANSWER, WRONG, outcome, title

DOTS = {"g": COMPLETE, "y": INCOMPLETE, "r": WRONG, "b": NO_ANSWER}


def make_eval(settings: dict[str, str] | None = None, **cases: str) -> results.Eval:
    """An eval with a letter for each run of each case, such as a="ggr"."""
    made = results.Eval(settings=settings or {"model": "big"})
    for case, letters in cases.items():
        for epoch, letter in enumerate(letters, 1):
            wrong = () if letter == "g" else (f"{case} went wrong",)
            made.runs[case].append(
                results.Run(case, epoch, DOTS[letter], 1000, 10, "Why?", wrong)
            )
    return made


def section(report: str, heading: str) -> str:
    """One part of a report."""
    return report.split(f"### {heading}")[1].split("\n### ")[0]


@pytest.mark.parametrize(
    ("scores", "error", "limit", "expected"),
    [
        ({"case_checks": 1, "rubric": 1}, False, False, COMPLETE),
        ({"case_checks": 1, "rubric": 0.5}, False, False, INCOMPLETE),
        ({"case_checks": 0.5, "rubric": 1}, False, False, WRONG),
        ({"case_checks": 1, "rubric": 0.5, "figures_right": 1}, 0, 0, INCOMPLETE),
        ({"case_checks": 1, "rubric": 0.5, "figures_right": 0}, 0, 0, WRONG),
        ({"case_checks": 1}, False, False, COMPLETE),
        ({"case_checks": 1, "rubric": 1}, False, True, COMPLETE),
        ({"case_checks": 0, "rubric": 0}, False, True, NO_ANSWER),
        ({}, True, False, NO_ANSWER),
    ],
)
def test_only_complete_answers_pass(
    scores: dict[str, float], error: bool, limit: bool, expected: str
):
    assert outcome(scores, error, limit) == expected


def test_only_cases_that_changed_or_failed_are_listed():
    before = make_eval(up="rrr", down="ggg", noise="grr", stuck="yyy", x="ggg", y="ggg")
    after = make_eval(up="ggg", down="rrr", noise="ggr", stuck="yyy", x="ggg", y="ggg")
    lines = section(results.results(before, after), "Cases").strip().splitlines()[2:]
    assert lines == [
        "| `down` | 🟢🟢🟢 | 🔴🔴🔴 | ❌ worse |",
        "| `up` | 🔴🔴🔴 | 🟢🟢🟢 | ✅ better |",
        "| `noise` | 🟢🔴🔴 | 🟢🟢🔴 | ❓ could be chance |",
        "| `stuck` | 🟡🟡🟡 | 🟡🟡🟡 | ❓ same |",
        "| *2 other cases* | all 🟢 | all 🟢 | ❓ same |",
    ]


def test_the_scorecard_counts_only_complete_answers_as_passed():
    before = make_eval(a="rrr", b="yyy", c="rrr", d="ggg")
    after = make_eval(a="ggg", b="ggg", c="ggg", d="ggy")
    card = section(results.results(before, after, ("Old", "New")), "Scorecard")
    assert "| Measure | Old | New | Change | Verdict |" in card
    assert "| 3 of 12 (25%) | 11 of 12 (92%) | +67 points | ✅ better |" in card
    assert "Tokens read per run | 1k | 1k | +0% | ❓ same |" in card
    assert "No answer" not in card


def test_a_small_change_could_be_chance():
    before, after = make_eval(a="ggr", b="ggg"), make_eval(a="ggg", b="ggg")
    assert "No clear difference" in results.results(before, after)


def test_a_report_says_what_differs_and_what_could_mislead():
    before = make_eval({"model": "big", "using": "the skills"}, a="g", gone="g")
    after = make_eval({"model": "big", "using": "the MCP server"}, a="r")
    after.runs["a"] = [results.Run("a", 1, WRONG, 1, 1, "How?", ("Off by 2",), False)]
    report = results.results(before, after, ("Skills", "Server"), "Is it better?")
    assert report.startswith("## 🧪 Is it better?")
    assert "- **Testing:** Server (the MCP server)" in report
    assert "- **Compared with:** Skills (the skills)" in report
    assert "- **Same for both:** big, 1 case × 1 run" in report
    assert "question or grading changed between the evals: `a`" in report
    assert "1 run of this eval lacks a grade" in report
    assert "Left out 1 case that only the earlier eval has" in report
    assert "| `a` | 🔴 1 | Off by 2 |" in report


def test_costs_are_shown_only_for_a_hosted_model():
    after = make_eval(a="g")
    assert "💵" not in results.results(None, after)
    run = results.Run("a", 1, COMPLETE, 1, 1, "", (), True, 0.002, 0.0005)
    after.runs["a"] = [run] * 10
    report = results.results(None, after)
    assert "| 💵 Cost per run, without the judge | 0.20¢ |" in report
    assert "- **Spent:** $0.03, of which $0.005 was for the judge" in report


def test_reasons_too_long_for_the_summary_come_from_the_explanation():
    removed = {"verdicts": "Key removed from summary (> 1k)"}
    explanation = "4 of 5 met; failed: ['Says why (It does not say why)']"
    score = Score(value=0.8, explanation=explanation, metadata=removed)
    assert results.problems({"rubric": score}, None, None) == [
        "Says why (It does not say why)"
    ]


def test_one_eval_can_be_reported_alone():
    report = results.results(None, make_eval(a="gg", b="gb"))
    assert "**3 of 4 (75%) runs passed.**" in report
    assert "| Case | Result |" in report and "Verdict" not in report
    assert "| `b` | 🟢⚫ |" in report


def test_evals_with_no_case_in_common_are_refused():
    with pytest.raises(ValueError, match="no cases"):
        results.results(make_eval(a="g"), make_eval(b="g"))


def sample(case: str, status: str, **fields: Any) -> dict[str, Any]:
    """A run as ``inspect ctl sample list`` describes it."""
    done = status != "running"
    return {
        "sample_id": case,
        "epoch": 1,
        "status": status,
        "started_at": 100.0,
        "completed_at": 130.0 if done else None,
        "total_time": 30.0,
        "total_tokens": 12_000,
        "scores": {},
        "limit": None,
        "activity": None if done else {"type": "tool"},
    } | fields


def test_progress_shows_what_is_running_and_what_failed():
    task = {
        "task": "skill_eval",
        "model": "openrouter/qwen/qwen4-35b-a3b",
        "started_at": 100.0,
        "completed_at": None,
        "total_tokens": 48_000,
        "samples": {"total": 6},
    }
    good = {"case_checks": 1.0, "tool_call_count": 9, "rubric": 1.0}
    samples = [
        sample("good", "completed", scores=good),
        sample("poor", "completed", scores=good | {"rubric": 0.5}),
        sample("broken", "error"),
        sample("slow", "running"),
    ]
    console = Console(width=140, file=io.StringIO())
    why = {("poor", 1): "Left out the units" + " and more" * 50}
    console.print(watch.show(task, samples, why, "Does it work?", 140.0, 0.12))
    text = console.file.getvalue()  # type: ignore[attr-defined]
    assert "Does it work?   qwen4-35b-a3b on OpenRouter" in text
    assert "3 of 6 runs" in text and "40s so far, about 1m 00s left" in text
    assert "🟢 1 complete   🟡 1 incomplete   🔴 0 wrong   ⚫ 1 no answer" in text
    assert "using a tool" in text
    assert "💵 $0.12 so far, about $0.24 in all" in text
    failed = text.split("Did not pass")[1]
    assert "Left out the units" in failed and "broken" in failed
    assert "good" not in failed
    assert all(len(line) <= 140 for line in text.splitlines())


def test_a_title_can_have_a_colon():
    assert title({"title": {"Baseline": "Qwen4"}}) == "Baseline: Qwen4"
    assert title({"title": "Is it better?"}) == "Is it better?"
    assert title(None) == ""
