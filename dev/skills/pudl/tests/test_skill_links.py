"""Link check for the URLs in the distributed PUDL skill files.

Extracts every literal ``docs.catalyst.coop`` URL from ``plugins/catalyst-cooperative/skills/pudl/`` and asserts it
resolves (HTTP 200 after redirects). URLs containing placeholders (``<...>``, ``{...}``,
``$VAR``) are templates, not links, and are skipped. Makes live network requests, like
the other live-call tests in this suite.

Run:  pixi run pytest dev/skills/pudl/tests/test_skill_links.py -v
"""

import re
from pathlib import Path

import pytest

from .conftest import DocsBlockedError, fetch_docs, skip_if_docs_blocked

SKILL_DIR = (
    Path(__file__).parents[4] / "plugins" / "catalyst-cooperative" / "skills" / "pudl"
)
URL_RE = re.compile(r"https://docs\.catalyst\.coop/[^\s)>\]\"'`,]*")
PLACEHOLDER_RE = re.compile(r"[<>{}$*]")


def _skill_urls() -> dict[str, list[Path]]:
    urls: dict[str, list[Path]] = {}
    for path in sorted(SKILL_DIR.rglob("*")):
        if not path.is_file() or "cache" in path.parts:
            continue
        if path.suffix not in {".md", ".py", ".json", ".yaml", ".yml", ".txt", ""}:
            continue
        for match in URL_RE.findall(path.read_text(encoding="utf-8", errors="ignore")):
            url = match.rstrip(".:;")
            if not PLACEHOLDER_RE.search(url):
                urls.setdefault(url, []).append(path.relative_to(SKILL_DIR))
    return urls


URLS = _skill_urls()


def test_skill_files_contain_docs_links() -> None:
    assert URLS, "no docs.catalyst.coop URLs found; is the extraction regex stale?"


def test_docs_host_serves_agents() -> None:
    """Canary: docs.catalyst.coop answers an agent's request with the real page.

    The skill tells agents to read docs pages (including the `.md` variants). This is
    the one test that fails, with a clear message, if the host's bot screening starts
    blocking them; the other live docs tests skip in that case instead of failing.
    """
    try:
        response = fetch_docs(
            "https://docs.catalyst.coop/pudl/en/nightly/data_sources/ferc1.html.md"
        )
    except DocsBlockedError as err:
        pytest.fail(
            f"Agent access to the PUDL docs appears degraded: {err}. "
            "Check the Cloudflare rules for docs.catalyst.coop."
        )
    assert response.status_code == 200
    assert "FERC Form 1" in response.text


@pytest.mark.parametrize("url", sorted(URLS))
def test_docs_link_resolves(url: str) -> None:
    with skip_if_docs_blocked():
        response = fetch_docs(url)
    assert response.status_code == 200, f"{url} -> {response.status_code} ({URLS[url]})"
