"""Tests for the shared docs.catalyst.coop fetch helper in conftest.py.

These use fake responses, so they check the blocked-request detection itself without
depending on what Cloudflare does to this host today.

Run:  pixi run pytest dev/skills/pudl/tests/test_docs_access_helper.py -v
"""

import pytest
import requests

from . import conftest
from .conftest import DocsBlockedError, fetch_docs, skip_if_docs_blocked


def _fake_response(
    status: int, body: str, headers: dict[str, str] | None = None
) -> requests.Response:
    response = requests.Response()
    response.status_code = status
    response._content = body.encode()
    response.headers.update({"content-type": "text/html", **(headers or {})})
    return response


def _serve(monkeypatch: pytest.MonkeyPatch, response: requests.Response) -> None:
    monkeypatch.setattr(conftest.requests, "get", lambda *a, **k: response)


def test_challenge_page_is_reported_as_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, _fake_response(200, "<title>Just a moment...</title>"))
    with pytest.raises(DocsBlockedError):
        fetch_docs("https://docs.catalyst.coop/pudl/")


def test_cloudflare_mitigation_header_is_reported_as_blocked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, _fake_response(403, "", {"cf-mitigated": "challenge"}))
    with pytest.raises(DocsBlockedError):
        fetch_docs("https://docs.catalyst.coop/pudl/")


def test_cloudflare_403_is_blocked_but_a_plain_404_is_not(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve(monkeypatch, _fake_response(403, "denied", {"server": "cloudflare"}))
    with pytest.raises(DocsBlockedError):
        fetch_docs("https://docs.catalyst.coop/pudl/")
    _serve(monkeypatch, _fake_response(404, "not found", {"server": "cloudflare"}))
    assert fetch_docs("https://docs.catalyst.coop/missing").status_code == 404


def test_normal_page_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, _fake_response(200, "<h1>FERC Form 1</h1>"))
    assert "FERC Form 1" in fetch_docs("https://docs.catalyst.coop/pudl/").text


def test_content_tests_skip_when_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, _fake_response(200, "<title>Just a moment...</title>"))
    with pytest.raises(pytest.skip.Exception), skip_if_docs_blocked():
        fetch_docs("https://docs.catalyst.coop/pudl/")
