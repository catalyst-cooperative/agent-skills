"""Tests for the JSON Schemas of the FERC schedule and account indexes.

The references send agents to the schemas for what each field means, so these check that
every published index follows its schema, that every field has a description, and that
the queries and example records in the references agree with the schemas.

Run:  pixi run pytest dev/skills/pudl/tests/test_ferc_schemas.py -v
"""

import json
import re
import subprocess
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from .conftest import FERC_METADATA_DIR, SKILL_ASSETS, fetch_descriptor

pytestmark = pytest.mark.usefixtures("ferc_metadata")

REFERENCES = SKILL_ASSETS.parent / "references"
INDEXES = [n for n in fetch_descriptor.METADATA if not n.endswith(".schema.json")]
# Kind of index: the name of its record in the schema, and the page that documents it.
KINDS = {
    "accounts": ("Account", "ferc-accounts-general.md"),
    "schedules": ("Schedule", "ferc-schedules.md"),
}


def load(name: str) -> dict[str, Any]:
    """Load a published index or schema."""
    return json.loads((FERC_METADATA_DIR / name).read_text(encoding="utf-8"))


def record_schema(kind: str) -> dict[str, Any]:
    """Return the part of a kind's schema that defines one record."""
    return load(f"ferc_{kind}.schema.json")["$defs"][KINDS[kind][0]]


def example_record(kind: str) -> dict[str, Any]:
    """Return the example record in a kind's reference page."""
    text = (REFERENCES / KINDS[kind][1]).read_text(encoding="utf-8")
    blocks = re.findall(r"```json\n(.*?)```", text, re.DOTALL)
    assert len(blocks) == 1
    return json.loads(blocks[0])


@pytest.mark.parametrize("name", INDEXES)
def test_index_follows_its_schema(name: str) -> None:
    """Every published index is valid against the schema for its kind."""
    kind = name.removesuffix(".json").split("_")[1]
    schema = load(f"ferc_{kind}.schema.json")
    Draft202012Validator.check_schema(schema)
    errors = [
        f"{error.json_path}: {error.message}"
        for error in Draft202012Validator(schema).iter_errors(load(name))
    ]
    assert not errors, errors[:5]


@pytest.mark.parametrize("kind", KINDS)
def test_documented_schema_queries(kind: str) -> None:
    """The jq queries in the reference describe every field, and define one."""
    text = (REFERENCES / KINDS[kind][1]).read_text(encoding="utf-8")
    queries = re.findall(
        rf"^jq '(.+)' \$CACHE/ferc_{kind}\.schema\.json$", text, re.MULTILINE
    )
    assert len(queries) == 2
    described, definition = (
        json.loads(
            subprocess.run(
                ["jq", query, str(FERC_METADATA_DIR / f"ferc_{kind}.schema.json")],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        for query in queries
    )
    assert set(described) == set(record_schema(kind)["properties"])
    assert all(described.values())
    assert definition["description"]


def test_example_account_is_valid() -> None:
    """The example account record follows the schema."""
    Draft202012Validator(record_schema("accounts")).validate(example_record("accounts"))


def test_example_schedule_has_every_field() -> None:
    """The example schedule, whose lists are abridged, has exactly the schema's fields."""
    fields = set(record_schema("schedules")["properties"])
    assert set(example_record("schedules")) == fields
