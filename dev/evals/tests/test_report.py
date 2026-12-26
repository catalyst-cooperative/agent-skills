"""Tests for the report that compares models across logs."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import report

GROUPS = {
    ("pudl", "a"): {"kind": "compute", "topics": ["coal", "prices"]},
    ("pudl", "b"): {"kind": "explain", "topics": ["coal"]},
}


def result(case: str, column: str, value: float, *traps: str) -> report.Result:
    """One sample's score on a pudl case."""
    return report.Result("pudl", case, column, value, traps)


def rows(table: str) -> dict[str, list[str]]:
    """A Markdown table's cells, by the first one in each row."""
    lines = [[c.strip() for c in line.split("|")[1:-1]] for line in table.splitlines()]
    return {line[0]: line[1:] for line in lines}


def test_case_rows_show_separation_and_traps():
    results = [
        result("a", "big", 1),
        result("a", "small", 0.5, "naive"),
        result("a", "small", 0, "naive"),
        result("b", "big", 1),
    ]
    table = rows(report.table(results, "case", GROUPS))
    assert table["case"] == ["big", "small", "separation", "traps stated"]
    assert table["a"] == ["1.00 (100% of 1)", "0.25 (0% of 2)", "0.75", "naive x2"]
    assert table["b"] == ["1.00 (100% of 1)", "", "saturated", ""]


def test_a_case_nobody_passes_is_unsolved():
    assert report.separation([[0.5, 0], [0.9]]) == "unsolved"


def test_a_case_counts_toward_each_of_its_topics():
    results = [result("a", "big", 1), result("b", "big", 0)]
    table = rows(report.table(results, "topics", GROUPS))
    assert table["coal"] == ["0.50 (50% of 2)"]
    assert table["prices"] == ["1.00 (100% of 1)"]


def test_samples_that_ended_in_an_error_are_not_scored():
    failed = report.Result("pudl", "a", "big", None)
    table = rows(report.table([failed, result("a", "big", 1)], "case", GROUPS))
    assert table["a"][0] == "1.00 (100% of 1)"


def test_cases_since_removed_are_still_reported():
    table = rows(report.table([result("gone", "big", 1)], "kind", GROUPS))
    assert table["(unknown case)"] == ["1.00 (100% of 1)"]
