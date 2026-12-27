"""The PUDL release that the evals use, and the day they pretend it is.

PUDL's data changes with every build, and "this year" changes meaning with every
year, so both are fixed here. The cases' prompts, answers and criteria are written
for this release and day. To move to a newer release, change both, add its
descriptor to the fixtures, and review the cases that name a year or a release.
"""

import json
from datetime import date
from pathlib import Path

RELEASE = "v2026.12.0"
# Soon after the release, so that it is the latest one.
TODAY = date(2026, 12, 15)

# What the agent is told, in its system prompt, as chat apps do.
DATE_NOTE = f"Today is {TODAY:%A, %B} {TODAY.day}, {TODAY.year}."

DESCRIPTOR = "pudl_parquet_datapackage.json"
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "pudl" / RELEASE / DESCRIPTOR


def check_release(directory: Path) -> None:
    """Raise an error unless a directory has the descriptor of this release."""
    path = directory / DESCRIPTOR
    if not path.exists():
        raise FileNotFoundError(
            f"PUDL's tables are not in {directory}; get them with "
            "pixi run -e evals prepare-pudl-data"
        )
    found, wanted = (json.loads(p.read_text())["git_sha"] for p in (path, FIXTURE))
    if found != wanted:
        raise ValueError(
            f"the tables in {directory} are not from PUDL {RELEASE}; replace them "
            "with pixi run -e evals prepare-pudl-data --force"
        )
