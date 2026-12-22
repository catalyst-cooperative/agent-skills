"""Tests for the eval runner's staging, command lines and transcript summaries.

The transcripts here are small hand-built examples of the two harnesses' output
formats, so these tests need neither a harness nor network access.

Run:  pixi run pytest dev/skills/pudl/tests/test_run_eval.py -v
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import compare_evals
import run_eval

REFS = {"usage-warnings.md", "joining-tables.md"}
SKILLS = Path(__file__).parents[4] / "plugins" / "catalyst-cooperative" / "skills"


def _pi_turn(
    content: list[dict], usage: dict, stop: str = "stop", **extra: object
) -> dict:
    message = {
        "role": "assistant",
        "content": content,
        "provider": "omlx",
        "model": "m",
        "usage": {"cost": {"total": 0}, **usage},
        "stopReason": stop,
        "durationMs": 1500,
    } | extra
    return {"type": "turn_end", "message": message}


def _pi_events() -> list[dict]:
    system = {
        "type": "message_start",
        "message": {
            "role": "system",
            "sections": {
                "skills": "<skills><skill><name>pudl</name></skill>"
                "<skill><name>datapackage</name></skill></skills>"
            },
        },
    }
    return [
        system,
        {
            "type": "tool_execution_start",
            "toolName": "read",
            "args": {"path": "/bed/skills/pudl/SKILL.md"},
        },
        {
            "type": "tool_execution_start",
            "toolName": "bash",
            "args": {
                "command": "cd /bed/skills/pudl/references && cat usage-warnings.md"
            },
        },
        {
            "type": "tool_execution_start",
            "toolName": "fetch_content",
            "args": {"url": "https://docs.catalyst.coop/pudl/"},
        },
        _pi_turn(
            [{"type": "thinking"}, {"type": "toolCall"}, {"type": "toolCall"}],
            {
                "input": 100,
                "output": 50,
                "cacheRead": 10,
                "cacheWrite": 5,
                "reasoning": 30,
            },
            "toolUse",
        ),
        _pi_turn(
            [{"type": "text", "text": "The ID is not static."}],
            {
                "input": 20,
                "output": 10,
                "cacheRead": 200,
                "cacheWrite": 0,
                "reasoning": 4,
            },
        ),
    ]


def test_parse_json_lines_skips_other_output() -> None:
    text = 'warning\n{"type": "a"}\n{broken\n{"type": "b"}\n'
    assert [e["type"] for e in run_eval.parse_json_lines(text)] == ["a", "b"]


def test_pi_summary_collects_skills_references_and_pages() -> None:
    summary = run_eval.summarize_pi(_pi_events(), REFS)
    assert summary["skills_read"] == ["pudl"]
    assert summary["references_read"] == ["usage-warnings.md"]
    assert summary["web_urls"] == ["https://docs.catalyst.coop/pudl/"]
    assert summary["skills_visible"] == ["pudl", "datapackage"]
    assert summary["tool_calls"] == {"read": 1, "bash": 1, "fetch_content": 1}
    assert summary["answer"] == "The ID is not static."


def test_pi_summary_totals_tokens_without_double_counting_reasoning() -> None:
    summary = run_eval.summarize_pi(_pi_events(), REFS)
    tokens = summary["tokens"]
    assert tokens == {
        "input": 120,
        "cache_write": 5,
        "cache_read": 210,
        "output": 60,
        "reasoning": 34,
        "total": 395,
    }
    assert summary["num_turns"] == 2
    assert summary["max_parallel_tool_calls"] == 2
    assert summary["model_time_s"] == 3.0
    assert summary["is_error"] is False


def test_pi_summary_reports_an_error_stop() -> None:
    events = [
        _pi_turn(
            [],
            {"input": 0, "output": 0},
            "error",
            errorMessage="401: bad key",
        )
    ]
    summary = run_eval.summarize_pi(events, set())
    assert summary["is_error"] is True
    assert summary["errors"] == ["error: 401: bad key"]


def test_claude_summary_finds_skill_and_reference_reads() -> None:
    def tool(name: str, args: dict) -> dict:
        return {
            "type": "assistant",
            "message": {"content": [{"type": "tool_use", "name": name, "input": args}]},
        }

    result = {
        "type": "result",
        "is_error": False,
        "result": "answer",
        "total_cost_usd": 0.1,
        "duration_ms": 4000,
        "num_turns": 3,
        "modelUsage": {
            "claude-x": {
                "inputTokens": 10,
                "outputTokens": 20,
                "cacheReadInputTokens": 30,
                "cacheCreationInputTokens": 40,
            }
        },
    }
    transcript = [
        tool("Skill", {"skill": "pudl"}),
        tool(
            "Read", {"file_path": "/b/.claude/skills/pudl/references/joining-tables.md"}
        ),
        tool("WebFetch", {"url": "https://example.org/x"}),
        result,
    ]
    summary = run_eval.summarize_claude(transcript, REFS)
    assert summary["skills_read"] == ["pudl"]
    assert summary["references_read"] == ["joining-tables.md"]
    assert summary["web_urls"] == ["https://example.org/x"]
    assert summary["tokens"]["total"] == 100
    assert summary["tokens"]["reasoning"] is None
    assert summary["models_used"] == ["claude-x"]


def test_claude_summary_survives_a_transcript_without_a_result() -> None:
    summary = run_eval.summarize_claude([], REFS)
    assert summary["is_error"] is True
    assert summary["tokens"]["total"] == 0


def test_pi_command_isolates_skills_and_sets_thinking() -> None:
    cmd = run_eval.pi_command("hello", "p/m", "medium", [Path("/b/skills/pudl")])
    assert cmd[-1] == "hello"
    for flag in ("--no-skills", "--no-context-files", "--no-session"):
        assert flag in cmd
    assert cmd[cmd.index("--thinking") + 1] == "medium"
    assert cmd[cmd.index("--model") + 1] == "p/m"
    assert cmd[cmd.index("--skill") + 1] == "/b/skills/pudl"


def test_pi_command_without_skills_adds_none() -> None:
    assert "--skill" not in run_eval.pi_command("hi", "p/m", "medium", [])


def test_claude_command_sets_effort_model_and_web_tools() -> None:
    cmd = run_eval.claude_command("hello", "sonnet", "medium")
    assert cmd[cmd.index("--effort") + 1] == "medium"
    assert cmd[cmd.index("--model") + 1] == "sonnet"
    tools = cmd[cmd.index("--allowedTools") + 1].split()
    assert "WebFetch" in tools
    assert "WebSearch" not in tools


def test_claude_command_can_allow_web_search() -> None:
    cmd = run_eval.claude_command("hello", "sonnet", "medium", web_search=True)
    assert "WebSearch" in cmd[cmd.index("--allowedTools") + 1].split()


def test_pi_search_is_disabled_but_fetching_is_not() -> None:
    config = run_eval.PI_NO_SEARCH_CONFIG
    assert config["webSearch"] == {"enabled": False}
    assert set(config["tools"]) == {"webSearch", "sourceCheck"}


def test_stage_bed_none_arm_installs_no_skills(tmp_path: Path) -> None:
    for harness in ("claude", "pi"):
        bed = tmp_path / harness
        bed.mkdir()
        assert run_eval.stage_bed(None, bed, None, harness) == []
        assert not (bed / "skills").exists()
        assert not (bed / ".claude").exists()


@pytest.mark.parametrize(
    ("harness", "location"), [("claude", ".claude/skills"), ("pi", "skills")]
)
def test_stage_bed_installs_both_skills(
    tmp_path: Path, harness: str, location: str
) -> None:
    installed = run_eval.stage_bed(SKILLS, tmp_path, None, harness)
    assert [p.name for p in installed] == ["datapackage", "pudl"]
    for skill in installed:
        assert skill.parent == tmp_path / location
        assert (skill / "SKILL.md").is_file()


def test_reference_names_come_from_the_installed_skills() -> None:
    names = run_eval.reference_names(SKILLS)
    assert "data-access.md" in names
    assert run_eval.reference_names(None) == set()


def test_compare_table_has_a_row_per_run(tmp_path: Path) -> None:
    summary = run_eval.summarize_pi(_pi_events(), REFS) | {
        "harness": "pi",
        "model": "p/m",
        "thinking": "medium",
        "arm": "skills",
        "eval": "pudl3",
        "run": 1,
        "wall_s": 9.0,
    }
    run_dir = tmp_path / "run1"
    run_dir.mkdir()
    (run_dir / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    lines = compare_evals.table(tmp_path).splitlines()
    assert len(lines) == 3
    assert "usage-warnings.md" in lines[2]
    assert "395" in lines[2]


def test_sandbox_profile_hides_home_but_allows_bed(tmp_path: Path) -> None:
    profile = run_eval.sandbox_profile(tmp_path, Path("/Users/someone"))
    lines = profile.splitlines()
    deny_home = '(deny file-read-data (subpath "/Users/someone"))'
    allow_bed = f'(allow file-read-data (subpath "{tmp_path}"))'
    assert lines[1] == "(allow default)"
    assert deny_home in lines
    assert allow_bed in lines
    # Later rules win, so the bed must be allowed after the home directory is denied.
    assert lines.index(allow_bed) > lines.index(deny_home)
    assert '(deny file-read-data (subpath "/Users/someone/.claude/skills"))' in lines
