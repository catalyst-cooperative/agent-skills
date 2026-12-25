"""Shared fixtures and constants for the pudl skill tests.

Paths point at the compiled FERC schedule and account indexes in the descriptor cache
(the way an agent reads them; ``ferc_metadata`` below puts them there) and at the small
offline descriptor fixture
built by ../scripts/build_metadata_fixture.py (for the live-descriptor
examples in the descriptor-querying references, which would
otherwise require a network fetch).
"""

import sys
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

import pytest
import requests

SKILL_ASSETS = (
    Path(__file__).parent.parent.parent.parent.parent
    / "plugins"
    / "catalyst-cooperative"
    / "skills"
    / "pudl"
    / "assets"
)
DEV_ASSETS = Path(__file__).parent.parent / "assets"

SKILL_SCRIPTS = SKILL_ASSETS.parent / "scripts"

sys.path.insert(0, str(SKILL_SCRIPTS))

import fetch_descriptor

# The FERC indexes are compiled and published by the PUDL repository, so the suite reads
# them from the descriptor cache, where fetch_descriptor.py puts them. Set
# PUDL_SKILL_LOCAL_DIR (for example to $PUDL_OUTPUT) to use unpublished local copies.
FERC_METADATA_DIR = fetch_descriptor.CACHE_DIR
FERC1_ACCOUNTS = FERC_METADATA_DIR / "ferc1_accounts.json"
FERC2_ACCOUNTS = FERC_METADATA_DIR / "ferc2_accounts.json"
FERC6_ACCOUNTS = FERC_METADATA_DIR / "ferc6_accounts.json"
FERC60_ACCOUNTS = FERC_METADATA_DIR / "ferc60_accounts.json"
FERC1_SCHEDULES = FERC_METADATA_DIR / "ferc1_schedules.json"
FERC2_SCHEDULES = FERC_METADATA_DIR / "ferc2_schedules.json"
FERC6_SCHEDULES = FERC_METADATA_DIR / "ferc6_schedules.json"
FERC60_SCHEDULES = FERC_METADATA_DIR / "ferc60_schedules.json"
FERC714_SCHEDULES = FERC_METADATA_DIR / "ferc714_schedules.json"


@pytest.fixture(scope="session")
def ferc_metadata() -> Path:
    """Fetch the published FERC schedule and account indexes into the cache.

    Tests that read them request this through ``pytestmark``. It fails, rather than
    skips, when a file is unavailable, because the skill's recipes depend on them.
    """
    fetch_descriptor.CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for name in fetch_descriptor.METADATA:
        try:
            fetch_descriptor.fetch_one(name)
        except RuntimeError as err:
            pytest.fail(
                f"{name} is not available ({err}). Until PUDL publishes the FERC "
                "metadata, set PUDL_SKILL_LOCAL_DIR to a directory that holds it."
            )
    return FERC_METADATA_DIR


# Small offline stand-in for pudl_parquet_datapackage.json (see build_metadata_fixture.py
# for how it was derived from a live descriptor).
SAMPLE_DESCRIPTOR = DEV_ASSETS / "pudl_parquet_datapackage_sample.json"

# Known-good values, verified against the current asset files, so tests don't
# hardcode brittle guesses about which accounts/schedules exist.
KNOWN_ACCOUNT = "182.3"  # "Other regulatory assets"
KNOWN_ACCOUNT_SCHEDULE = (
    "232"  # FERC1 and FERC2 schedule "Other Regulatory Assets", both reference 182.3
)
KNOWN_FERC1_SCHEDULE = "204"  # "Electric Plant in Service", accounts 101-106
KNOWN_FERC2_SCHEDULE = "204"  # "Gas Plant in Service"


# ---------------------------------------------------------------------------
# Live access to docs.catalyst.coop
#
# The skill sends agents to docs.catalyst.coop, which sits behind Cloudflare bot
# screening. Every live request in this suite goes through fetch_docs(), so the tests
# present the same client identity and detect a blocked request the same way.
# test_skill_links.py::test_docs_host_serves_agents is the one test that fails when the
# host blocks us; the content tests skip via skip_if_docs_blocked() rather than adding
# a confusing failure each, since the canary already reports the cause.
# ---------------------------------------------------------------------------

DOCS_USER_AGENT = "pudl-skill-link-check"
DOCS_TIMEOUT_SECONDS = 30
_BLOCKED_STATUSES = {403, 429, 503}


class DocsBlockedError(Exception):
    """The docs host answered with a bot-screening response, not the requested page."""


def fetch_docs(url: str) -> requests.Response:
    """GET a docs.catalyst.coop URL as an agent would; raise DocsBlockedError if blocked.

    Returns the response for any other status, so callers still assert on 404s and the like.
    """
    response = requests.get(
        url, headers={"User-Agent": DOCS_USER_AGENT}, timeout=DOCS_TIMEOUT_SECONDS
    )
    challenged = response.headers.get("cf-mitigated") == "challenge"
    challenge_page = (
        "text/html" in response.headers.get("content-type", "")
        and "Just a moment..." in response.text[:2000]
    )
    if (
        challenged
        or challenge_page
        or (
            response.status_code in _BLOCKED_STATUSES
            and "cloudflare" in response.headers.get("server", "").lower()
        )
    ):
        raise DocsBlockedError(
            f"{url} returned a bot-screening response (HTTP {response.status_code}) "
            f"to User-Agent {DOCS_USER_AGENT!r}"
        )
    return response


@contextmanager
def skip_if_docs_blocked() -> Generator[None]:
    """Skip the enclosed test body if the docs host is blocking us.

    The access failure itself is reported once, by test_docs_host_serves_agents.
    """
    try:
        yield
    except DocsBlockedError as err:
        pytest.skip(f"{err}; see test_docs_host_serves_agents")
