"""Search and describe PUDL's tables, from their Data Package descriptor."""

import json
import math
import re
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

# Text that belongs in PUDL's own metadata, kept in one place while we try it out.
PROPOSED = json.loads(
    (Path(__file__).parent / "proposed_metadata.json").read_text(encoding="utf-8")
)

# How much a word counts toward a table's search score, by where it appears.
WEIGHTS = {
    "name": 4.0,
    "summary": 4.0,
    "use": 4.0,
    "columns": 2.0,
    "keywords": 1.0,
    "text": 1.0,
}

# The column to report a table's date coverage from: the first of these it has.
TIME_COLUMNS = (
    "report_date",
    "datetime_utc",
    "operating_datetime_utc",
    "report_year",
    "report_quarter",
)

# Words too common in questions and descriptions to say anything about a table.
STOP_WORDS = frozenset(
    [
        "a",
        "about",
        "all",
        "an",
        "and",
        "are",
        "as",
        "at",
        "by",
        "do",
        "does",
        "for",
        "from",
        "has",
        "have",
        "how",
        "i",
        "in",
        "is",
        "it",
        "many",
        "me",
        "much",
        "my",
        "of",
        "on",
        "or",
        "per",
        "that",
        "the",
        "their",
        "there",
        "this",
        "to",
        "us",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "with",
        "data",
        "pudl",
        "table",
    ]
)


def tokens(text: str) -> list[str]:
    """The searchable words in a text, with plurals and form names made uniform."""
    text = text.lower().replace("_", " ")
    # "EIA-923", "EIA Form 923" and "eia923" are all the same source.
    text = re.sub(r"\b(eia|ferc)[\s-]*(?:form[\s-]*)?(?:no\.?\s*)?(\d+)", r"\1\2", text)
    words = re.findall(r"[a-z0-9]+", text)
    return [singular(word) for word in words if word not in STOP_WORDS]


def singular(word: str) -> str:
    """A crude singular, enough to match "batteries" with "battery"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


@dataclass(frozen=True)
class Column:
    """One column of a table."""

    name: str
    type: str
    description: str
    unit: str | None = None
    values: tuple[str, ...] = ()
    # The table that explains the column's codes, if it has them.
    codes: str | None = None

    @property
    def total_values(self) -> list[str]:
        """The allowed values that look like totals of the others."""
        return [v for v in self.values if re.match(r"(?i)(sub)?total(_|\b)", v)]


@dataclass(frozen=True)
class Table:
    """One PUDL table, with its description split into parts."""

    name: str
    path: str
    summary: str
    columns: tuple[Column, ...]
    primary_key: tuple[str, ...] = ()
    links: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    latest: str = ""
    processing: str = ""
    source: str = ""
    grain: str = ""
    details: str = ""
    warnings: tuple[str, ...] = ()
    size: int | None = None
    sources: tuple[str, ...] = ()

    @property
    def kind(self) -> str:
        """The type of table, from its name, such as ``yearly`` or ``changelog``."""
        return table_kind(self.name)

    @property
    def use(self) -> str:
        """What this type of table is good for."""
        return PROPOSED["table_types"].get(self.kind, "")

    @property
    def time_column(self) -> str | None:
        """The column that says when each row is from."""
        names = {column.name for column in self.columns}
        return next((name for name in TIME_COLUMNS if name in names), None)

    @property
    def key_columns(self) -> list[Column]:
        """The primary key, and the column for the period if the key has none."""
        names: set[str | None] = {*self.primary_key}
        if not names.intersection(TIME_COLUMNS):
            names.add(self.time_column)
        return [column for column in self.columns if column.name in names]

    def column(self, name: str) -> Column | None:
        """The column with this name, if there is one."""
        return next((c for c in self.columns if c.name == name), None)

    def explain(self, warning: str) -> str:
        """A warning, or proposed text that says more about this table's case."""
        if "redacted" in warning and self.column("fuel_cost_per_mmbtu"):
            return PROPOSED["redacted_prices"][self.name.partition("_")[0]]
        return warning

    def cautions(self) -> list[str]:
        """What to know before using the rows: PUDL's warnings, and proposed ones."""
        totals = [
            PROPOSED["total_rows"].format(
                column=c.name, values=" or ".join(map(repr, c.total_values))
            )
            for c in self.columns
            if c.total_values
        ]
        found = [*map(self.explain, self.warnings), *totals]
        for plant in ("plant_id_eia", "plant_id_epa"):
            ids = [
                c.name
                for c in self.columns
                if PROPOSED["component_ids"].get(c.name) == plant
            ]
            if ids and self.column(plant):
                columns = " or ".join(ids)
                found.append(
                    PROPOSED["component_rows"].format(columns=columns, plant=plant)
                )
        status = self.column("operational_status")
        # In the table of gas storage, this column has other values.
        if status and not status.values and self.column("capacity_mw"):
            found.append(PROPOSED["generator_status"])
        if self.kind == "changelog" and self.column("valid_until_date"):
            found.append(PROPOSED["changelog_rows"])
        if monthly := PROPOSED["monthly_columns"].get(self.name):
            columns = ", ".join(monthly)
            found.append(PROPOSED["mixed_periods"].format(columns=columns))
        return found


def unfinished_year(table: Table, last: str | None, today: date) -> list[str]:
    """What to know about the latest year, if the table's data stops partway.

    ``last`` is the table's last date. Annual tables have only one per year, so it
    says nothing about how much of the year they cover.
    """
    found = re.match(r"(\d{4})-(\d\d)(?:-(\d\d))?", last or "")
    period = PROPOSED["periods"].get(table.name) or PROPOSED["periods"].get(table.kind)
    if not found or period not in ("monthly", "hourly"):
        return []
    year, month, day = found.groups()
    # Some monthly tables already have rows, with no values, for the whole year.
    ahead = period == "monthly" and f"{year}-{month}" >= f"{today:%Y-%m}"
    # The last hours of a year in UTC fall on the next January 1st.
    if not ahead and month == "12" and (period == "monthly" or day == "31"):
        return []
    if period == "hourly" and (month, day) == ("01", "01"):
        return []
    # A month's date is its first day, which would seem to leave the month out.
    through = f"{year}-{month}" if period == "monthly" else found.group()
    text = PROPOSED["empty_months" if ahead else "partial_year"]
    notes = [text.format(year=year, last=through)]
    if "eia923__" in table.name and table.column("data_maturity"):
        notes.append(PROPOSED["annual_filers"])
    return notes


def table_kind(name: str) -> str:
    """The type of table, from its name, such as ``yearly`` or ``changelog``."""
    return name.partition("__")[2].partition("_")[0]


def describe_field(field: dict[str, Any], table: str) -> str:
    """A column's description, with any proposed text for it."""
    name, description = field["name"], flat(field.get("description", ""))
    if name == "report_date":
        periods = PROPOSED["periods"]
        period = periods.get(table) or periods.get(table_kind(table))
        return PROPOSED["report_date"].get(period, description)
    proposed = PROPOSED["columns"].get(name, "")
    if not proposed and (plant := PROPOSED["component_ids"].get(name)):
        proposed = PROPOSED["component_id"].format(plant=plant)
    # The proposed text goes first, as a long description may be cut short.
    return f"{proposed} {description}".strip()


def flat(text: str) -> str:
    """The text on one line, without reStructuredText's markup for links."""
    text = re.sub(r":\w+:`~?([^`]+)`", r"\1", text)
    text = re.sub(r"`([^`<]+?)\s*<([^>]+)>`__?", r"\1 (\2)", text)
    return re.sub(r"\s+", " ", text).strip()


def split_description(text: str) -> dict[str, Any]:
    """The parts of a PUDL table description, which all follow one layout."""
    main, _, details = text.partition("Additional Details\n")
    main, _, warnings = main.partition("Usage Warnings\n")
    parts = {
        label: flat(body)
        for label, body in re.findall(
            r"(?ms)^(Most-recent data|Processing|Source|Primary key):\n(.*?)(?=^\S|\Z)",
            main,
        )
    }
    return {
        "summary": flat(main.strip().split("\n\n")[0]),
        "latest": parts.get("Most-recent data", ""),
        "processing": parts.get("Processing", ""),
        "source": parts.get("Source", ""),
        "grain": parts.get("Primary key", ""),
        "details": flat(details.lstrip("^\n")),
        "warnings": tuple(
            flat(item) for item in re.split(r"(?m)^\* ", warnings)[1:] if item.strip()
        ),
    }


def read_table(resource: dict[str, Any], sources: dict[str, Any]) -> Table:
    """A table, from its resource in the descriptor."""
    # Some descriptors give a table's sources by title only.
    names = {source["title"]: name for name, source in sources.items()}
    schema = resource["schema"]
    codes = {
        key["fields"][0]: key["reference"]["resource"]
        for key in schema.get("foreignKeys") or []
        if len(key["fields"]) == 1 and "__codes_" in key["reference"]["resource"]
    }
    columns = tuple(
        Column(
            name=f["name"],
            type=f["type"],
            description=describe_field(f, resource["name"]),
            unit=f.get("unit"),
            values=tuple(str(v) for v in f.get("constraints", {}).get("enum", [])),
            codes=codes.get(f["name"]),
        )
        for f in schema["fields"]
    )
    links = tuple(
        f"{', '.join(key['fields'])} -> {key['reference']['resource']}"
        for key in schema.get("foreignKeys") or []
    )
    return Table(
        name=resource["name"],
        path=resource["path"],
        columns=columns,
        primary_key=tuple(schema.get("primaryKey") or []),
        links=links,
        keywords=tuple(resource.get("keywords") or []),
        size=resource.get("bytes"),
        sources=tuple(
            name
            for s in resource.get("sources") or []
            if (name := s.get("name") or names.get(s.get("title")))
        ),
        **split_description(resource.get("description", "")),
    )


@dataclass
class Catalog:
    """Every table in a descriptor, with an index for searching them."""

    tables: dict[str, Table]
    # The package's own details, and those of each source by its short name.
    package: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    index: dict[str, Counter[str]] = field(default_factory=dict)
    rarity: dict[str, float] = field(default_factory=dict)

    @classmethod
    def from_json(cls, text: str) -> Catalog:
        """Read a descriptor and index its tables."""
        package = json.loads(text)
        sources = {s["name"]: s for s in package.get("sources") or [] if "name" in s}
        tables = [read_table(r, sources) for r in package.pop("resources")]
        catalog = cls({table.name: table for table in tables}, package, sources)
        catalog.index = {t.name: weigh(t) for t in tables}
        seen = Counter(word for words in catalog.index.values() for word in words)
        catalog.rarity = {
            word: math.log(1 + len(tables) / count) for word, count in seen.items()
        }
        return catalog

    def search(self, query: str, limit: int) -> list[tuple[Table, list[Column]]]:
        """The tables that best match a query, each with its matching columns."""
        wanted = set(tokens(query))
        scores: dict[str, float] = {}
        for name, words in self.index.items():
            score = sum(
                self.rarity[word] * words[word] / (words[word] + 4)
                for word in wanted
                if word in words
            )
            if score:
                scores[name] = score * preference(name)
        best = sorted(scores, key=lambda name: (-scores[name], name))[:limit]
        return [(self.tables[n], self.matching_columns(n, wanted)) for n in best]

    def matching_columns(self, table: str, wanted: set[str]) -> list[Column]:
        """A table's columns that match any wanted word, best first."""

        def score(column: Column) -> float:
            name, text = set(tokens(column.name)), set(tokens(column.description))
            return sum(
                self.rarity.get(w, 0) * (2 * (w in name) + (w in text)) for w in wanted
            )

        ranked = sorted(self.tables[table].columns, key=score, reverse=True)
        return [column for column in ranked if score(column) > 0]

    def similar(self, name: str) -> list[str]:
        """Names of tables like one that doesn't exist."""
        return [table.name for table, _ in self.search(name, 5)]

    def made_by_pudl(self) -> frozenset[str]:
        """The columns whose descriptions start by saying PUDL assigned the IDs."""
        return frozenset(
            column.name
            for table in self.tables.values()
            for column in table.columns
            if re.match(r"[^.]*\b(PUDL-assigned|assigned PUDL)\b", column.description)
        )

    def tables_in(self, sql: str) -> Iterator[Table]:
        """The tables a query names, each once."""
        for word in dict.fromkeys(re.findall(r"\w+", sql)):
            if word in self.tables:
                yield self.tables[word]


def preference(name: str) -> float:
    """How far to favor a table by its tier: ``out_`` tables are easiest to use."""
    return 1.15 if name.startswith("out_") else 0.8 if name.startswith("_") else 1.0


def weigh(table: Table) -> Counter[str]:
    """How strongly each word is tied to a table."""
    places: dict[str, Iterable[str]] = {
        "name": [table.name],
        "summary": [table.summary],
        "use": [table.use],
        "columns": [c.name for c in table.columns],
        "keywords": table.keywords,
        "text": [table.details, table.source, *(c.description for c in table.columns)],
    }
    words: Counter[str] = Counter()
    for place, texts in places.items():
        for word in {word for text in texts for word in tokens(text)}:
            words[word] += WEIGHTS[place]  # type: ignore[assignment]
    return words
