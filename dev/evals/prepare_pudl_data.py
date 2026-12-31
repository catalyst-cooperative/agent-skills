#!/usr/bin/env python3
"""Put PUDL's Parquet tables where the eval cases marked ``data: true`` look.

Those cases ask questions that can only be answered from PUDL's data. They run
offline, with the tables mounted read-only, so that they are fast, don't depend
on the network, and give every agent the same data.

Copy the tables from a local PUDL build, such as ``$PUDL_OUTPUT/parquet``, or
download them from a PUDL release. Together they take about 12 GB, most of it in
a few hourly tables; copying on a file system that can clone files takes no
extra space. Tables that are already there are kept unless ``--force`` is given.

Usage:
    pixi run -e evals prepare-pudl-data --from-dir $PUDL_OUTPUT/parquet
    pixi run -e evals prepare-pudl-data --release v2026.12.0
"""

import argparse
import json
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BUCKET = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop"
DESCRIPTOR = "pudl_parquet_datapackage.json"
# What FERC's schedules and accounts are, and the schemas that define their fields,
# which PUDL publishes beside its tables.
FERC_INDEXES = [
    f"ferc{form}_{index}.json"
    for form in (1, 2, 6, 60)
    for index in ("schedules", "accounts")
] + ["ferc_schedules.schema.json", "ferc_accounts.schema.json"]
DEST = Path(__file__).resolve().parent / "data" / "pudl"


def copy(source: Path, dest: Path) -> None:
    """Copy a file, sharing its blocks if the file system can."""
    clone = ["-c"] if sys.platform == "darwin" else ["--reflink=auto"]
    part = dest.with_suffix(".part")
    if subprocess.run(
        ["/bin/cp", *clone, str(source), str(part)], check=False, capture_output=True
    ).returncode:
        shutil.copyfile(source, part)
    part.replace(dest)


def download(url: str, dest: Path) -> None:
    """Download a file, leaving nothing at ``dest`` if it fails."""
    part = dest.with_suffix(".part")
    with urllib.request.urlopen(url) as response, part.open("wb") as out:
        shutil.copyfileobj(response, out)
    part.replace(dest)


def main() -> int:
    """Parse the command line and fetch the tables."""
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--from-dir", type=Path, help="a directory of PUDL's tables")
    source.add_argument("--release", help="a release to download, such as v2026.12.0")
    parser.add_argument("--force", action="store_true", help="replace existing files")
    args = parser.parse_args()

    def fetch(name: str) -> None:
        dest = DEST / name
        if dest.exists() and not args.force:
            return
        if args.release:
            try:
                download(f"{BUCKET}/{args.release}/{name}", dest)
            except urllib.error.HTTPError as err:
                # Not every release has the indexes.
                if err.code != 404 or name not in FERC_INDEXES:
                    raise
                print(f"{args.release} has no {name}; leaving it out")
            return
        # A local build names its descriptor differently, and keeps the FERC
        # indexes one level up.
        places = [args.from_dir / name, args.from_dir.parent / name]
        if name == DESCRIPTOR:
            places.append(args.from_dir / "datapackage.json")
        copy(next(path for path in places if path.exists()), dest)

    DEST.mkdir(parents=True, exist_ok=True)
    fetch(DESCRIPTOR)
    resources = json.loads((DEST / DESCRIPTOR).read_text())["resources"]
    names = [f"{resource['name']}.parquet" for resource in resources] + FERC_INDEXES
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, names))
    print(f"{len(list(DEST.iterdir()))} files in {DEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
