"""Short guides to PUDL, read from the ``pudl`` skill's reference files.

Nothing is written here but which sections make up each guide, so that the
skill stays the only copy of the text.
"""

import re
from pathlib import Path

SKILL = Path(__file__).resolve().parents[3] / "plugins/catalyst-cooperative/skills/pudl"
REFERENCES = SKILL / "references"

# Each guide's topic, the file it comes from, and the headings of its sections.
# Leave out sections about things the server's tools don't do.
GUIDES: dict[str, tuple[str, tuple[str, ...]]] = {
    "table names": (
        "data-quality-and-context.md",
        (
            "Table and asset naming conventions",
            "Layers",
            "Asset types (core layer)",
        ),
    ),
    "usage warnings": (
        "data-quality-and-context.md",
        (
            "Usage warnings — what they mean and why they matter",
            "Unstable IDs",
            "Temporary tables",
            "Not yet harvested / duplicate data",
            "Methodology caveats",
            "How to surface warnings to users",
        ),
    ),
    "ferc form 1 total rows": (
        "data-quality-and-context.md",
        ("FERC Form 1 `utility_type`: `total` rows duplicate the per-service rows",),
    ),
    "joining tables": (
        "metadata-and-querying.md",
        ("Joining PUDL tables: use declared foreign keys, and PUDL's ID crosswalks",),
    ),
    "methodology": (
        "methodology.md",
        (
            "Entity Resolution",
            "Timeseries Imputation",
            "SEC 10-K Ownership Data Extraction",
        ),
    ),
    "suspicious values": ("data-quality-and-context.md", ("When data seems wrong",)),
}


def sections(text: str) -> dict[str, str]:
    """Each section of a Markdown file by its heading, up to the next heading."""
    found: dict[str, list[str]] = {}
    lines: list[str] = []
    fenced = False
    for line in text.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.match(r"#+ (.+)", line)
        if heading:
            lines = found.setdefault(heading[1].strip(), [])
        lines.append(line)
    return {heading: "\n".join(body) for heading, body in found.items()}


def for_tools(text: str) -> str:
    """The text without what only makes sense in a shell or beside its file."""
    text = re.sub(r"(?ms)^```(?:bash|python)\n.*?^```\n?", "", text)
    text = re.sub(r"\[([^\]]+)\]\((?!https?://)[^)]+\)", r"\1", text)
    text = re.sub(r"(?m)^---\n?", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def passage(file: str, pattern: str) -> str:
    """Part of one of the skill's files, given as the first group of a pattern."""
    found = re.search(pattern, (SKILL / file).read_text(encoding="utf-8"))
    if found is None:
        raise ValueError(f"{file} no longer has {pattern}")
    return found[1]


def citation() -> str:
    """How to cite PUDL."""
    quoted = passage("SKILL.md", r"(?ms)\*\*Citation\*\*.*?\n\n((?:\s*>[^\n]*\n)+)")
    return " ".join(re.sub(r"(?m)^\s*> ?", "", quoted).split())


def locations() -> str:
    """Where PUDL's files are, and which copy to use for what."""
    text = (REFERENCES / "data-access.md").read_text(encoding="utf-8")
    return for_tools(sections(text)["Core PUDL outputs"])


def s3_setup() -> str:
    """The DuckDB statement for reading PUDL's public files."""
    return passage(
        "references/data-access.md", r"(?s)```sql\n(CREATE OR REPLACE SECRET.*?\);)"
    )


def read_guide(topic: str) -> str:
    """The guide on a topic, which must be one of ``GUIDES``."""
    file, headings = GUIDES[topic]
    found = sections((REFERENCES / file).read_text(encoding="utf-8"))
    return "\n\n".join(for_tools(found[heading]) for heading in headings)
