#!/usr/bin/env python3
"""Download and cache PUDL datapackage descriptors and FERC metadata from the nightly build.

Descriptors, and the compiled FERC schedule and account indexes published beside them
(``ferc1_schedules.json``, ``ferc1_accounts.json``, ...), are updated nightly and are
never bundled with the skill — they would become stale immediately. The indexes are
compiled and published by the PUDL repository, with a JSON Schema for each kind
(``ferc_schedules.schema.json``, ``ferc_accounts.schema.json``) that defines their fields.
This script downloads copies into a per-user cache directory
outside the skill, so it works the same whether the skill is installed read-only,
shared between projects, or developed in a checkout. The directory is
$PUDL_SKILL_CACHE if set, else $XDG_CACHE_HOME/pudl-skill/descriptors, else
~/.cache/pudl-skill/descriptors. Run with --print-dir to see where it is.

A cached file younger than CACHE_TTL_SECONDS is reused as-is, with no network call —
safe to re-run freely (e.g. once per agent turn) without re-downloading every time.
Pass --force to bypass the cache and refetch regardless of age.

Usage:
    python scripts/fetch_descriptor.py                  # everything, cache-aware
    python scripts/fetch_descriptor.py pudl_parquet_datapackage.json  # one file
    python scripts/fetch_descriptor.py --force           # bypass the cache
    python scripts/fetch_descriptor.py --print-dir       # print the cache directory

Only the filenames listed in _DESCRIPTOR_URLS and _METADATA_URLS are accepted; each maps
to a fixed HTTPS URL on the public PUDL S3 bucket, and files are written only inside the
cache directory. Downloads are size-capped and must parse as a JSON object, which for a
FERC index must hold its list of records and for a schema must define that list, before
they replace the cached copy.

For development against unpublished metadata, set $PUDL_SKILL_LOCAL_DIR to a directory
that holds the FERC metadata files (for example a PUDL build's output directory). A
metadata file found there is copied into the cache instead of being downloaded. That
directory is only ever read, and descriptors are never taken from it.
The script reads and writes nothing else.
"""

import argparse
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

_NIGHTLY = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/nightly"
_FERCEQR = "https://s3.us-west-2.amazonaws.com/pudl.catalyst.coop/ferceqr"

# Maps each local cache filename to its full descriptor URL on S3. The core PUDL
# descriptor keeps its filename in the URL, but the FERC EQR directory and each raw
# per-form FERC directory (e.g. nightly/ferc1_xbrl/) publish a same-named
# datapackage.json, so the local cache filename below is a disambiguated
# <form>_<era>_datapackage.json name and the URL points at the actual remote path.
_DESCRIPTOR_URLS: dict[str, str] = {
    "pudl_parquet_datapackage.json": f"{_NIGHTLY}/pudl_parquet_datapackage.json",
    "ferc1_dbf_datapackage.json": f"{_NIGHTLY}/ferc1_dbf/datapackage.json",
    "ferc1_xbrl_datapackage.json": f"{_NIGHTLY}/ferc1_xbrl/datapackage.json",
    "ferc2_dbf_datapackage.json": f"{_NIGHTLY}/ferc2_dbf/datapackage.json",
    "ferc2_xbrl_datapackage.json": f"{_NIGHTLY}/ferc2_xbrl/datapackage.json",
    "ferc6_dbf_datapackage.json": f"{_NIGHTLY}/ferc6_dbf/datapackage.json",
    "ferc6_xbrl_datapackage.json": f"{_NIGHTLY}/ferc6_xbrl/datapackage.json",
    "ferc60_dbf_datapackage.json": f"{_NIGHTLY}/ferc60_dbf/datapackage.json",
    "ferc60_xbrl_datapackage.json": f"{_NIGHTLY}/ferc60_xbrl/datapackage.json",
    "ferc714_xbrl_datapackage.json": f"{_NIGHTLY}/ferc714_xbrl/datapackage.json",
    "ferceqr_datapackage.json": f"{_FERCEQR}/datapackage.json",
}

DESCRIPTORS: list[str] = list(_DESCRIPTOR_URLS)

# The compiled FERC schedule and account indexes sit at the root of the build outputs.
# Forms 1, 2, 6 and 60 have both; Form 714 has no chart of accounts.
_METADATA_URLS: dict[str, str] = {
    f"ferc{form}_{kind}.json": f"{_NIGHTLY}/ferc{form}_{kind}.json"
    for form in ("1", "2", "6", "60", "714")
    for kind in ("schedules", "accounts")
    if (form, kind) != ("714", "accounts")
}
# One JSON Schema per kind of index, shared by every form's file.
_METADATA_URLS |= {
    f"ferc_{kind}.schema.json": f"{_NIGHTLY}/ferc_{kind}.schema.json"
    for kind in ("schedules", "accounts")
}
METADATA: list[str] = list(_METADATA_URLS)

_URLS = {**_DESCRIPTOR_URLS, **_METADATA_URLS}
ALL_FILES: list[str] = list(_URLS)


def default_cache_dir() -> Path:
    """Return the per-user descriptor cache directory (not inside the skill)."""
    override = os.environ.get("PUDL_SKILL_CACHE")
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "pudl-skill" / "descriptors"


CACHE_DIR = default_cache_dir()


def local_metadata_dir() -> Path | None:
    """Return the development directory to copy FERC metadata from, if one is set."""
    override = os.environ.get("PUDL_SKILL_LOCAL_DIR")
    return Path(override).expanduser() if override else None


# S3 latency is occasionally spiky (observed multi-second time-to-first-byte, and
# rare full stalls). These descriptors are at most a few MB; a real transfer that's
# still stuck at zero bytes after a few seconds is stalled, not slow, so the timeout
# is kept short and attempts retried, rather than waiting out a long timeout once.
REQUEST_TIMEOUT_SECONDS = 15
MAX_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = 2

# Descriptors are refreshed nightly upstream, so a cached copy is treated as fresh
# for up to a day — long enough that repeated calls within a session (or across a
# few) reuse the local file instead of re-downloading, short enough to stay close to
# upstream's own refresh cadence.
CACHE_TTL_SECONDS = 24 * 60 * 60

# Upper bound on a single descriptor download. The largest descriptors are a few MB.
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024


def check_content(filename: str, data: bytes) -> None:
    """Raise an error unless ``data`` is a JSON object that suits ``filename``.

    A FERC index must have its list of records under ``schedules`` or ``accounts``, and
    a schema must define that property.
    """
    content = json.loads(data)
    if not isinstance(content, dict):
        raise TypeError(f"{filename} is not a JSON object")
    if filename in _METADATA_URLS:
        records = filename.split(".")[0].split("_")[1]
        if filename.endswith(".schema.json"):
            properties = content.get("properties")
            if not isinstance(properties, dict) or records not in properties:
                raise ValueError(f"{filename} does not define {records}")
        elif not isinstance(content.get(records), list):
            raise ValueError(f"{filename} has no list of {records}")


def fetch_one(filename: str, force: bool = False) -> tuple[str, int, str, bool]:
    """Fetch one descriptor or FERC metadata file, retrying transient failures.

    Returns (filename, bytes, sha256, was_cached). If a cached copy exists and is
    younger than CACHE_TTL_SECONDS, it's reused with no network call unless
    force=True. A metadata file present in $PUDL_SKILL_LOCAL_DIR is copied from there
    instead, every time, so edits to the local copy show up immediately.
    """
    if filename not in _URLS:
        raise ValueError(
            f"Unknown file {filename!r}; choose from: {', '.join(ALL_FILES)}"
        )
    out = CACHE_DIR / filename
    local_dir = local_metadata_dir()
    if local_dir is not None and filename in _METADATA_URLS:
        source = local_dir / filename
        if source.exists():
            data = source.read_bytes()
            if len(data) > MAX_DOWNLOAD_BYTES:
                raise RuntimeError(f"{source} exceeds {MAX_DOWNLOAD_BYTES:,} bytes")
            try:
                check_content(filename, data)
            except (TypeError, ValueError) as err:
                raise RuntimeError(f"{source}: {err}") from err
            tmp = out.with_name(out.name + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, out)
            return filename, len(data), hashlib.sha256(data).hexdigest()[:12], False
    if not force and out.exists():
        age_seconds = time.time() - out.stat().st_mtime
        if age_seconds < CACHE_TTL_SECONDS:
            data = out.read_bytes()
            digest = hashlib.sha256(data).hexdigest()[:12]
            return filename, len(data), digest, True

    url = _URLS[filename]

    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as resp:
                data = resp.read(MAX_DOWNLOAD_BYTES + 1)
            if len(data) > MAX_DOWNLOAD_BYTES:
                raise ValueError(f"{url} exceeds {MAX_DOWNLOAD_BYTES:,} bytes")
            check_content(filename, data)
            tmp = out.with_name(out.name + ".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, out)
            digest = hashlib.sha256(data).hexdigest()[:12]
            return filename, len(data), digest, False
        except (
            urllib.error.URLError,
            TimeoutError,
            OSError,
            ValueError,
            TypeError,
        ) as exc:
            last_error = exc
            if attempt < MAX_ATTEMPTS:
                time.sleep(RETRY_BACKOFF_SECONDS * attempt)

    raise RuntimeError(
        f"Failed to fetch {url} after {MAX_ATTEMPTS} attempts: {last_error}"
    ) from last_error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "files",
        nargs="*",
        metavar="FILENAME",
        help="Filename(s) to fetch, from: "
        + ", ".join(ALL_FILES)
        + ". Defaults to all.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass the cache and refetch even if a fresh copy already exists.",
    )
    parser.add_argument(
        "--print-dir",
        action="store_true",
        help="Print the cache directory and exit without fetching anything.",
    )
    args = parser.parse_args()
    # Checked here rather than with choices=, which before Python 3.12 also rejects
    # the empty list that means "all files".
    unknown = [name for name in args.files if name not in ALL_FILES]
    if unknown:
        parser.error(f"unknown file: {', '.join(unknown)}")
    if args.print_dir:
        print(CACHE_DIR)
        return
    targets = args.files or ALL_FILES
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    # Fetch concurrently: these are independent files on the same host, so a slow
    # or stalled request for one no longer blocks the rest — total wall time tracks
    # the slowest single file instead of the sum of all of them.
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=len(targets)) as pool:
        future_to_name = {
            pool.submit(fetch_one, name, args.force): name for name in targets
        }
        for future in as_completed(future_to_name):
            name = future_to_name[future]
            try:
                filename, size, digest, was_cached = future.result()
                status = "cached" if was_cached else "fetched"
                print(
                    f"{filename}  ({status}, {size:,} bytes, sha256:{digest})",
                    flush=True,
                )
            except RuntimeError as exc:
                print(f"FAILED: {exc}", flush=True)
                failures.append(name)

    if failures:
        print(
            f"Done, with {len(failures)} failure(s): {', '.join(failures)}", flush=True
        )
        raise SystemExit(1)
    print("Done.", flush=True)


if __name__ == "__main__":
    main()
