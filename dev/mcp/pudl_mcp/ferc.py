"""Look up FERC's accounts and schedules in the indexes that PUDL publishes."""

import json
import re
import sys
import urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from catalog import tokens
from database import REGION
from guides import SKILL

FORMS = ("1", "2", "6", "60", "714")
NIGHTLY_URL = f"https://s3.{REGION}.amazonaws.com/pudl.catalyst.coop/nightly"
CACHE = Path.home() / ".cache" / "pudl-skill" / "descriptors"
# A word in more accounts or schedules than this, such as "expenses", says too
# little to be the only word that matches.
COMMON = 10


def read_index(name: str, source: str) -> dict[str, Any]:
    """An index from beside the tables, else PUDL's nightly build, else the cache."""
    beside = Path(source) / name
    if not source.startswith("s3://") and beside.exists():
        return json.loads(beside.read_text(encoding="utf-8"))
    try:
        with urllib.request.urlopen(f"{NIGHTLY_URL}/{name}", timeout=30) as reply:
            return json.loads(reply.read())
    except OSError:
        if (CACHE / name).exists():
            return json.loads((CACHE / name).read_text(encoding="utf-8"))
        raise


def schedule_name(schedule: dict[str, Any]) -> str:
    """What to call a schedule, whose page FERC may have reused."""
    name, page = schedule["schedule"], schedule["page"]
    parts = []
    if name:
        # Form 714's names have the word already: "Part II - Schedule 1".
        parts.append(name if "Schedule" in name else f"Schedule {name}")
        if page and page != name:
            parts[0] += f" (page {page})"
    elif page:
        parts.append(f"Page {page}")
    label = ", ".join([*parts, schedule["title"]])
    if last_year := schedule["final_report_year"]:
        label += f" (dropped after {last_year})"
    return label


def raw_files(form: str, schedule: dict[str, Any]) -> list[str]:
    """Links to the raw data for a schedule, newest format first."""
    return [
        f"{NIGHTLY_URL}/ferc{form}_{era}/{table}.parquet"
        for era in ("xbrl", "dbf")
        for table in schedule[f"{era}_tables"]
    ]


@dataclass
class FercIndex:
    """The accounts and schedules of each form, read when first needed."""

    source: str
    today: date | None = None
    _read: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    _regulations: dict[str, str] = field(default_factory=dict)

    def records(self, form: str, what: str) -> list[dict[str, Any]]:
        """A form's ``accounts`` or ``schedules``; Form 714 has no accounts."""
        if form == "714" and what == "accounts":
            return []
        name = f"ferc{form}_{what}.json"
        if name not in self._read:
            self._read[name] = read_index(name, self.source)[what]
        return self._read[name]

    def search(
        self, query: str, form: str, what: str, limit: int, partial: bool = False
    ) -> tuple[list[dict[str, Any]], int]:
        """The best matches for a number or topic, and how many there were.

        A match has at least half of the query's words, or if ``partial``, any
        word that few others have.
        """
        key = what.removesuffix("s")
        records = self.records(form, what)
        # Form 60 names its schedules with roman numerals.
        numbers = re.findall(r"\d[\w.-]*|\b[IVXL]+\b", query)
        other = "schedule" if key == "account" else "account"
        noise = {"account", "schedule", "page", "ferc", "form", f"ferc{form}", form}
        wanted = set(tokens(query)) - noise
        if numbers and not wanted - set(tokens(" ".join(numbers))):
            if other in query.lower():
                return [], 0
            sought = {number.lower() for number in numbers}
            exact = [
                r
                for r in records
                if sought & {(r.get(name) or "").lower() for name in (key, "page")}
            ]
            return exact[:limit], len(exact)
        found = []
        for record in records:
            about = record.get("description") or ""
            if record.get("reserved"):
                continue
            title = set(tokens(record.get("title") or about))
            text = title | set(tokens(f"{about} {record.get('group') or ''}"))
            found.append((wanted & text, wanted & title, record))
        common = Counter(word for hits, _, _ in found for word in hits)
        scored = []
        for hits, in_title, record in found:
            if partial:
                rare = [1 / common[word] for word in hits if common[word] <= COMMON]
                if rare:
                    scored.append((sum(rare), record))
            elif hits and len(hits) >= len(wanted) / 2:
                scored.append((len(hits) + len(in_title) / 2, record))
        scored.sort(key=lambda pair: -pair[0])
        return [record for _, record in scored[:limit]], len(scored)

    def definition(self, form: str, account: str) -> str | None:
        """What the regulations say an account is for, from the eCFR."""
        # The skill has a script that finds one account's text in a whole part.
        scripts = str(SKILL / "scripts")
        if scripts not in sys.path:
            sys.path.append(scripts)
        import fetch_ferc_account as ecfr

        try:
            day = str(self.today or ecfr.latest_ecfr_date())
            part = ecfr.PARTS[form]
            if form == "60":
                sections = ecfr.form60_sections(account, self.records("60", "accounts"))
                return "\n\n".join(
                    ecfr.to_text(ecfr.fetch_xml(day, part, s)) for s in sections
                )
            if form not in self._regulations:
                self._regulations[form] = ecfr.fetch_xml(day, part)
            return ecfr.account_text(self._regulations[form], account)
        except OSError, SystemExit:
            return None

    def citing(self, form: str, account: str) -> list[dict[str, Any]]:
        """The schedules that use an account, with any that FERC has dropped last."""
        schedules = [
            s for s in self.records(form, "schedules") if account in s["ferc_accounts"]
        ]
        return sorted(schedules, key=lambda s: s["final_report_year"] is not None)
