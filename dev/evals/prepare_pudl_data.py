#!/usr/bin/env python3
"""Put PUDL's Parquet tables where the eval cases marked ``data: true`` look.

Those cases ask questions that can only be answered from PUDL's data. They run
offline, with the tables mounted read-only, so that they are fast, don't depend
on the network, and give every agent the same data.

The tables are those of the PUDL release named in ``release.py``. Copy them from a
directory that has them already, or download them; any that the directory lacks
are downloaded. Together they take about 12 GB, most of it in
a few hourly tables; copying on a file system that can clone files takes no
extra space. Tables that are already there are kept unless ``--force`` is given.

Usage:
    pixi run -e evals prepare-pudl-data
    pixi run -e evals prepare-pudl-data --from-dir <directory>
"""

import argparse
import json
import shutil
import subprocess
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from release import DESCRIPTOR, RELEASE, check_release

BUCKET = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop"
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
    parser.add_argument(
        "--from-dir", type=Path, help=f"a directory with the files of {RELEASE}"
    )
    parser.add_argument("--force", action="store_true", help="replace existing files")
    args = parser.parse_args()

    def fetch(name: str) -> None:
        dest = DEST / name
        if dest.exists() and not args.force:
            return
        # The indexes are newer than this release, so take the current ones.
        release = "nightly" if name in FERC_INDEXES else RELEASE
        if args.from_dir and (args.from_dir / name).exists():
            copy(args.from_dir / name, dest)
        else:
            download(f"{BUCKET}/{release}/{name}", dest)

    if args.from_dir:
        check_release(args.from_dir)
    DEST.mkdir(parents=True, exist_ok=True)
    fetch(DESCRIPTOR)
    resources = json.loads((DEST / DESCRIPTOR).read_text())["resources"]
    names = [f"{resource['name']}.parquet" for resource in resources] + FERC_INDEXES
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, names))
    check_release(DEST)
    print(f"{len(list(DEST.iterdir()))} files in {DEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
