#!/usr/bin/env python3
"""Fetch a released PUDL descriptor as an offline eval fixture.

Downloads ``pudl_parquet_datapackage.json`` from a versioned PUDL data release
and records where it came from in ``dev/evals/fixtures/fixtures.yaml``. The file
is stored byte for byte as published, so its SHA-256 can be checked against the
release.

The release is taken from the URL path, not from the descriptor's ``version``
field: some releases record a development version there (for example,
v2026.12.0 says ``2026.11.1.dev38``). This mismatch is a known issue which is
fixed in PR https://github.com/catalyst-cooperative/pudl/pull/5854

Usage:
    pixi run python dev/evals/fetch_pudl_descriptor.py v2026.12.0

Rerun it with a newer release after each versioned PUDL data release, then
point the eval cases at the new path.
"""

import argparse
import datetime
import hashlib
import re
import sys
import urllib.request
from pathlib import Path

import yaml

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MANIFEST = FIXTURES / "fixtures.yaml"
BUCKET = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop"
NAME = "pudl_parquet_datapackage.json"


def load_manifest() -> dict:
    """Read the fixtures manifest, or start an empty one."""
    if MANIFEST.exists():
        return yaml.safe_load(MANIFEST.read_text()) or {}
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("release", help="PUDL data release tag, e.g. v2026.12.0")
    args = parser.parse_args()
    if not re.fullmatch(r"v\d{4}\.\d+\.\d+", args.release):
        parser.error(f"not a versioned release tag: {args.release}")

    url = f"{BUCKET}/{args.release}/{NAME}"
    with urllib.request.urlopen(url, timeout=120) as response:
        body = response.read()

    relative = Path("pudl") / args.release / NAME
    path = FIXTURES / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(body)

    manifest = load_manifest()
    manifest[f"pudl-{args.release}"] = {
        "path": str(relative),
        "url": url,
        "release": args.release,
        "sha256": hashlib.sha256(body).hexdigest(),
        "fetched": datetime.date.today().isoformat(),
    }
    MANIFEST.write_text(
        "# Offline eval fixtures, and where each came from.\n"
        "# Written by dev/evals/fetch_pudl_descriptor.py; do not edit by hand.\n"
        + yaml.safe_dump(manifest, sort_keys=True)
    )
    print(f"wrote {path.relative_to(FIXTURES.parents[2])} ({len(body):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
