#!/usr/bin/env python3
"""Print the full eCFR text of one FERC account without loading a whole CFR part.

Each FERC form that PUDL covers has its own chart of accounts, defined in a different
part of 18 C.F.R.:

    Form 1  (electric)           Part 101
    Form 2  (natural gas)        Part 201
    Form 6  (oil pipelines)      Part 352
    Form 60 (service companies)  Part 367

The compact account listings are the ``fercN_accounts.json`` files that
``fetch_descriptor.py`` caches.
Use this script when you need the regulatory definition of a single account.
Form 60 accounts are fetched as a single eCFR section.
A parent that the CFR defines only through its sub-accounts (``117`` for ``117.1`` to
``117.4``) prints its sub-accounts' text.
Parts 101, 201 and 352 have no per-account sections, so the part is downloaded and only
the text under the requested account's heading is printed.
Use ``--date`` for an earlier edition; the eCFR has these parts from 2017-01-03.

Usage:
    python fetch_ferc_account.py 1 182.3
    python fetch_ferc_account.py 60 930.2
    python fetch_ferc_account.py 6 19-5 --date 2026-01-02

Requires network access to www.ecfr.gov, and for Form 60 the cached
``ferc60_accounts.json``, which this script downloads through ``fetch_descriptor.py`` if
it is not already cached.
Only the Python standard library is used.
"""

import argparse
import gzip
import html
import json
import re
import sys
import urllib.error
import urllib.request

import fetch_descriptor

API = "https://www.ecfr.gov/api/versioner/v1"
PARTS = {"1": "101", "2": "201", "6": "352", "60": "367"}
ACCOUNTS_FILE = "ferc60_accounts.json"
# The eCFR has no text of Parts 101, 201, 352 or 367 for any earlier date.
FIRST_DATE = "2017-01-03"


def http_get(url: str) -> bytes:
    """GET a URL, requesting gzip because the eCFR API requires compression."""
    req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=180) as resp:
        body = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            body = gzip.decompress(body)
    return body


def latest_ecfr_date() -> str:
    """Return the most recent date for which eCFR title 18 text is available."""
    titles = json.loads(http_get(f"{API}/titles.json"))["titles"]
    return next(t["up_to_date_as_of"] for t in titles if t["number"] == 18)


def fetch_xml(date: str, part: str, section: str | None = None) -> str:
    """Download eCFR XML for a whole part or a single section of title 18.

    Exits with an explanation if the eCFR has no such text on that date.
    """
    url = f"{API}/full/{date}/title-18.xml?part={part}"
    if section:
        url += f"&section={section}"
    try:
        return http_get(url).decode("utf-8")
    except urllib.error.HTTPError as err:
        if err.code != 404:
            raise
        where = f"Part {part}" + (f", section {section}" if section else "")
        sys.exit(
            f"The eCFR has no text for 18 CFR {where} on {date}. The charts of "
            f"accounts are available from {FIRST_DATE} to {latest_ecfr_date()}."
        )


def to_text(fragment: str) -> str:
    """Convert an XML fragment to plain text, keeping paragraph breaks."""
    fragment = re.sub(r"</(P|FP[^>]*|HD\d|NOTE|CITA|TR)>", "\n", fragment)
    fragment = re.sub(r"<[^>]+>", "", fragment)
    lines = [" ".join(line.split()) for line in html.unescape(fragment).splitlines()]
    return "\n".join(line for line in lines if line)


def section_text(xml: str, start: int, through_lists: bool = False) -> str:
    """Return the text from the heading at offset ``start`` to the next heading.

    An ``<EXTRACT>`` block may start the next chart, so it ends the text too, unless
    ``through_lists`` is set to keep the lists of sub-accounts such blocks also hold.
    """
    stop = r"<HD5>|<DIV\d" if through_lists else r"<HD5>|<EXTRACT|<DIV\d"
    end = re.compile(stop).search(xml, start + 5)
    return to_text(xml[start : end.start() if end else len(xml)])


def account_text(xml: str, account: str) -> str:
    """Return the text under the heading for ``account`` in a Part 101/201/352 XML.

    A parent account that the CFR defines only through its sub-accounts (``117`` for
    ``117.1``-``117.4``) has no heading of its own; the text of its sub-accounts is
    returned instead, after a line saying so.
    """
    # Headings look like "<HD5>182.3 Other regulatory assets.</HD5>" or, in Part 352,
    # "<HD5>117, 167, 186.1 Asset retirement costs.</HD5>" where accounts share one text.
    number = r"\d+(?:[-.]\d+)?"

    def find_heading(acct: str) -> re.Match[str] | None:
        return re.search(
            rf"<HD5>\s*(?:{number},\s*)*{re.escape(acct)}(?:,\s*{number})*\s", xml
        )

    match = find_heading(account)
    if match is not None:
        return section_text(xml, match.start())
    children = re.compile(r"<HD5>\s*" + re.escape(account) + r"[.-]\d+\s")
    starts = [m.start() for m in children.finditer(xml)]
    if not starts:
        # "351.1 Well structures" is only a line in the text of account 351.
        parent = re.split(r"[.-]", account)[0]
        match = find_heading(parent) if parent != account else None
        text = section_text(xml, match.start(), through_lists=True) if match else ""
        if re.search(rf"^{re.escape(account)}\s", text, re.MULTILINE):
            return f"Account {account} is described under account {parent}:\n\n{text}"
        sys.exit(f"The CFR part has no text for account {account}.")
    texts = [section_text(xml, start) for start in starts]
    return (
        f"Account {account} has no heading of its own; its sub-accounts:\n\n"
        + "\n\n".join(texts)
    )


def load_form60_accounts() -> list[dict]:
    """Return the Form 60 account records, fetching them into the cache if needed."""
    fetch_descriptor.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        fetch_descriptor.fetch_one(ACCOUNTS_FILE)
    except RuntimeError as err:
        sys.exit(str(err))
    path = fetch_descriptor.CACHE_DIR / ACCOUNTS_FILE
    return json.loads(path.read_text(encoding="utf-8"))["accounts"]


def form60_sections(account: str, records: list[dict]) -> list[str]:
    """Look up the eCFR section(s) for a Form 60 account in its account records.

    An implied parent (``407``) has no section of its own; its sub-accounts' sections
    are returned.
    """
    for rec in records:
        if rec["account"] == account and not rec["implied"]:
            return [rec["cfr_cite"].removeprefix("18 CFR ")]
    children = [
        r["cfr_cite"].removeprefix("18 CFR ") for r in records if r["parent"] == account
    ]
    if not children:
        sys.exit(f"Account {account} is not in {ACCOUNTS_FILE}.")
    return children


def main() -> None:
    """Fetch and print one account's definition."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("form", choices=sorted(PARTS), help="FERC form number")
    ap.add_argument("account", help="Account number, e.g. 182.3 or 19-5")
    ap.add_argument("--date", help="eCFR date (YYYY-MM-DD); default is the latest")
    args = ap.parse_args()
    date = args.date or latest_ecfr_date()
    part = PARTS[args.form]
    if args.form == "60":
        for section in form60_sections(args.account, load_form60_accounts()):
            print(to_text(fetch_xml(date, part, section)))
    else:
        print(account_text(fetch_xml(date, part), args.account))


if __name__ == "__main__":
    main()
