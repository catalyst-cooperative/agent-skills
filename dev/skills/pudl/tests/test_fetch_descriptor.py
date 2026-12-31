"""Tests for plugins/catalyst-cooperative/skills/pudl/scripts/fetch_descriptor.py.

Exactly one test in this module makes a real network call — downloading the
smallest of the eleven descriptors (ferc714_xbrl_datapackage.json, ~65 KB) from the
real S3 bucket, via a module-scoped fixture, so the suite verifies the script
actually works against the real service it's built for. Compare
dev/tools/check_datapackage_catalog_urls.py, which similarly makes live requests in
CI rather than mocking them.

Every other test reuses that one download's bytes locally — cache-hit/TTL/--force
behavior is about *whether* fetch_one() calls the network, which is verified by
patching urllib.request.urlopen to fail (or count calls) rather than by making
further live S3 round trips. An earlier version of this suite made one live call per
test (6 total) and took ~80s with occasional stalls from the same S3 latency spikes
the retry logic exists to survive; sharing one real download avoids re-introducing
that flakiness into the test suite itself.

Run:  pixi run pytest dev/skills/pudl/tests/test_fetch_descriptor.py -v
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

# fetch_descriptor.py is a distributed skill script, not a dev-only one, so it lives
# under plugins/catalyst-cooperative/skills/pudl/scripts/ rather than
# dev/skills/pudl/scripts/. Pytest runs these
# tests from the repository context where this path injection is valid, but static
# analyzers may still report unresolved-import warnings.
sys.path.insert(
    0,
    str(
        Path(__file__).parent.parent.parent.parent.parent
        / "plugins"
        / "catalyst-cooperative"
        / "skills"
        / "pudl"
        / "scripts"
    ),
)

from typing import Self

import fetch_descriptor

SMALLEST_DESCRIPTOR = "ferc714_xbrl_datapackage.json"


class _FakeResponse:
    """Minimal stand-in for the object urllib.request.urlopen()'s context manager yields."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self, size: int = -1) -> bytes:
        return self._data if size < 0 else self._data[:size]

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False


def test_ferceqr_uses_its_own_base_url() -> None:
    """Static routing check, no network: FERC EQR is hosted under a separate S3 prefix."""
    assert (
        fetch_descriptor._DESCRIPTOR_URLS["ferceqr_datapackage.json"]
        == f"{fetch_descriptor._FERCEQR}/datapackage.json"
    )


def test_other_descriptors_use_the_nightly_base_url() -> None:
    """Static routing check, no network: every non-EQR descriptor is under /nightly."""
    for name in fetch_descriptor.DESCRIPTORS:
        if name == "ferceqr_datapackage.json":
            continue
        assert fetch_descriptor._DESCRIPTOR_URLS[name].startswith(
            fetch_descriptor._NIGHTLY
        )


def test_raw_ferc_form_descriptors_point_at_their_own_subdirectory() -> None:
    """Static routing check, no network: each raw per-form FERC descriptor (e.g.
    ferc1_xbrl_datapackage.json) is cached under a disambiguated local filename but
    fetched from the shared remote name `datapackage.json` inside that form/era's own
    S3 subdirectory, since every such subdirectory publishes a same-named descriptor."""
    url = fetch_descriptor._DESCRIPTOR_URLS["ferc1_xbrl_datapackage.json"]
    assert url == f"{fetch_descriptor._NIGHTLY}/ferc1_xbrl/datapackage.json"


@pytest.fixture(scope="module")
def real_fetch_result(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[tuple[str, int, str, bool], bytes]:
    """The one live S3 call this whole module makes, shared by every test below."""
    cache_dir = tmp_path_factory.mktemp("real_fetch_once")
    original_cache_dir = fetch_descriptor.CACHE_DIR
    fetch_descriptor.CACHE_DIR = cache_dir
    try:
        result = fetch_descriptor.fetch_one(SMALLEST_DESCRIPTOR)
    finally:
        fetch_descriptor.CACHE_DIR = original_cache_dir
    data = (cache_dir / SMALLEST_DESCRIPTOR).read_bytes()
    return result, data


def test_fetch_one_downloads_the_real_smallest_descriptor(
    real_fetch_result: tuple[tuple[str, int, str, bool], bytes],
) -> None:
    (filename, size, digest, was_cached), data = real_fetch_result

    assert filename == SMALLEST_DESCRIPTOR
    assert was_cached is False  # nothing was cached yet for this fresh tmp dir
    assert len(data) == size
    assert hashlib.sha256(data).hexdigest()[:12] == digest
    # It should be the real descriptor, not an error page or placeholder.
    descriptor = json.loads(data)
    assert "resources" in descriptor


@pytest.fixture
def prepopulated_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    real_fetch_result: tuple[tuple[str, int, str, bool], bytes],
) -> Path:
    """A tmp cache dir seeded with the one real download's bytes — no network needed
    to set up a "cache already has this file" starting state for the tests below."""
    _result, data = real_fetch_result
    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", tmp_path)
    (tmp_path / SMALLEST_DESCRIPTOR).write_bytes(data)
    return tmp_path


def test_fetch_one_reuses_a_fresh_cache_without_a_network_call(
    prepopulated_cache: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _fail_if_called(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("fetch_one() hit the network despite a fresh cache entry")

    monkeypatch.setattr(fetch_descriptor.urllib.request, "urlopen", _fail_if_called)

    filename, _size, _digest, was_cached = fetch_descriptor.fetch_one(
        SMALLEST_DESCRIPTOR
    )

    assert filename == SMALLEST_DESCRIPTOR
    assert was_cached is True


def test_force_bypasses_a_fresh_cache(
    prepopulated_cache: Path,
    monkeypatch: pytest.MonkeyPatch,
    real_fetch_result: tuple[tuple[str, int, str, bool], bytes],
) -> None:
    _result, data = real_fetch_result
    calls: list[str] = []

    def _fake_urlopen(url: str, timeout: float | None = None) -> _FakeResponse:
        calls.append(url)
        return _FakeResponse(data)

    monkeypatch.setattr(fetch_descriptor.urllib.request, "urlopen", _fake_urlopen)

    _filename, _size, _digest, was_cached = fetch_descriptor.fetch_one(
        SMALLEST_DESCRIPTOR, force=True
    )

    assert was_cached is False  # --force refetched despite the cache being fresh
    assert len(calls) == 1


def test_stale_cache_is_refetched(
    prepopulated_cache: Path,
    monkeypatch: pytest.MonkeyPatch,
    real_fetch_result: tuple[tuple[str, int, str, bool], bytes],
) -> None:
    _result, data = real_fetch_result
    calls: list[str] = []

    def _fake_urlopen(url: str, timeout: float | None = None) -> _FakeResponse:
        calls.append(url)
        return _FakeResponse(data)

    monkeypatch.setattr(fetch_descriptor.urllib.request, "urlopen", _fake_urlopen)
    # A negative TTL means any cached file, however new, already counts as stale —
    # avoids sleeping in the test to simulate real time passing.
    monkeypatch.setattr(fetch_descriptor, "CACHE_TTL_SECONDS", -1)

    _filename, _size, _digest, was_cached = fetch_descriptor.fetch_one(
        SMALLEST_DESCRIPTOR
    )

    assert was_cached is False
    assert len(calls) == 1


def test_unknown_or_traversing_filenames_are_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only allowlisted descriptor names are accepted; nothing is written or fetched."""
    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", tmp_path / "cache")

    def _no_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network call for a rejected filename")

    monkeypatch.setattr(fetch_descriptor.urllib.request, "urlopen", _no_network)
    for bad in ("../../evil.json", "/etc/passwd", "nope.json"):
        with pytest.raises(ValueError, match="Unknown file"):
            fetch_descriptor.fetch_one(bad)
    assert not (tmp_path / "cache").exists()


def test_cli_rejects_unknown_filenames(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["fetch_descriptor.py", "../../evil.json"])
    with pytest.raises(SystemExit) as exc:
        fetch_descriptor.main()
    assert exc.value.code == 2


def test_cli_without_filenames_fetches_every_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The documented no-argument call. Fails on Python < 3.12 if choices= is used."""
    fetched: list[str] = []

    def _record(name: str, force: bool = False) -> tuple[str, int, str, bool]:
        fetched.append(name)
        return name, 0, "", True

    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(fetch_descriptor, "fetch_one", _record)
    monkeypatch.setattr("sys.argv", ["fetch_descriptor.py"])
    fetch_descriptor.main()
    assert sorted(fetched) == sorted(fetch_descriptor.ALL_FILES)


@pytest.mark.parametrize("payload", [b"<html>not json</html>", b"[1, 2, 3]"])
def test_non_object_json_does_not_replace_the_cache(
    payload: bytes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A download that isn't a JSON object fails and leaves no cache file behind."""
    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(fetch_descriptor, "MAX_ATTEMPTS", 1)
    monkeypatch.setattr(
        fetch_descriptor.urllib.request,
        "urlopen",
        lambda *_a, **_k: _FakeResponse(payload),
    )
    with pytest.raises(RuntimeError):
        fetch_descriptor.fetch_one(SMALLEST_DESCRIPTOR, force=True)
    assert list(tmp_path.iterdir()) == []


def test_default_cache_dir_is_per_user_and_outside_the_skill(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The cache location is per-user, honors overrides, and never sits in the skill."""
    monkeypatch.delenv("PUDL_SKILL_CACHE", raising=False)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert (
        fetch_descriptor.default_cache_dir() == tmp_path / "pudl-skill" / "descriptors"
    )
    monkeypatch.setenv("PUDL_SKILL_CACHE", str(tmp_path / "custom"))
    assert fetch_descriptor.default_cache_dir() == tmp_path / "custom"
    skill_dir = Path(fetch_descriptor.__file__).resolve().parent.parent
    assert skill_dir not in fetch_descriptor.default_cache_dir().resolve().parents


def test_print_dir_prints_the_cache_dir_and_fetches_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["fetch_descriptor.py", "--print-dir"])
    fetch_descriptor.main()
    assert capsys.readouterr().out.strip() == str(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_ferc_metadata_files_live_at_the_root_of_the_nightly_build() -> None:
    """Static routing check: nine FERC indexes, none for Form 714 accounts, and two schemas."""
    schemas = {n for n in fetch_descriptor.METADATA if n.endswith(".schema.json")}
    assert schemas == {"ferc_schedules.schema.json", "ferc_accounts.schema.json"}
    assert len(fetch_descriptor.METADATA) == 9 + len(schemas)
    assert "ferc714_accounts.json" not in fetch_descriptor.METADATA
    for name in fetch_descriptor.METADATA:
        assert fetch_descriptor._URLS[name] == f"{fetch_descriptor._NIGHTLY}/{name}"
    assert set(fetch_descriptor.ALL_FILES) == set(fetch_descriptor.DESCRIPTORS) | set(
        fetch_descriptor.METADATA
    )


def test_local_dir_supplies_metadata_without_network_or_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """$PUDL_SKILL_LOCAL_DIR copies a metadata file into the cache and is only read."""
    local, cache = tmp_path / "local", tmp_path / "cache"
    local.mkdir()
    cache.mkdir()
    source = local / "ferc1_schedules.json"
    source.write_text('{"metadata": {}, "schedules": [{"schedule": "204"}]}')
    monkeypatch.setenv("PUDL_SKILL_LOCAL_DIR", str(local))
    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", cache)

    def _no_network(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network call despite a local copy")

    monkeypatch.setattr(fetch_descriptor.urllib.request, "urlopen", _no_network)
    filename, size, _digest, was_cached = fetch_descriptor.fetch_one(
        "ferc1_schedules.json"
    )

    assert (filename, was_cached) == ("ferc1_schedules.json", False)
    assert size == source.stat().st_size
    assert (cache / filename).read_bytes() == source.read_bytes()
    assert sorted(p.name for p in local.iterdir()) == ["ferc1_schedules.json"]


def test_local_dir_is_never_a_source_of_descriptors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A descriptor with the same name in the local dir is ignored; S3 is used."""
    local, cache = tmp_path / "local", tmp_path / "cache"
    local.mkdir()
    cache.mkdir()
    (local / SMALLEST_DESCRIPTOR).write_text('{"resources": []}')
    monkeypatch.setenv("PUDL_SKILL_LOCAL_DIR", str(local))
    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", cache)
    calls: list[str] = []

    def _fake_urlopen(url: str, timeout: float | None = None) -> _FakeResponse:
        calls.append(url)
        return _FakeResponse(b'{"resources": ["from s3"]}')

    monkeypatch.setattr(fetch_descriptor.urllib.request, "urlopen", _fake_urlopen)
    fetch_descriptor.fetch_one(SMALLEST_DESCRIPTOR)

    assert len(calls) == 1
    assert "from s3" in (cache / SMALLEST_DESCRIPTOR).read_text()


@pytest.mark.parametrize("from_local_dir", [True, False])
@pytest.mark.parametrize(
    ("name", "payload", "error"),
    [
        ("ferc1_schedules.json", b'{"not": "an index"}', "no list of schedules"),
        ("ferc1_schedules.json", b'[{"schedule": "204"}]', "not a JSON object"),
        ("ferc_schedules.schema.json", b'{"schedules": []}', "not define schedules"),
        (
            "ferc_accounts.schema.json",
            b'{"properties": {"schedules": {}}}',
            "not define accounts",
        ),
    ],
)
def test_metadata_must_hold_its_records(
    name: str,
    payload: bytes,
    error: str,
    from_local_dir: bool,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """JSON that is not the named index or schema is rejected from either source."""
    local, cache = tmp_path / "local", tmp_path / "cache"
    local.mkdir()
    cache.mkdir()
    if from_local_dir:
        (local / name).write_bytes(payload)
    monkeypatch.setenv("PUDL_SKILL_LOCAL_DIR", str(local))
    monkeypatch.setattr(fetch_descriptor, "CACHE_DIR", cache)
    monkeypatch.setattr(fetch_descriptor, "RETRY_BACKOFF_SECONDS", 0)
    monkeypatch.setattr(
        fetch_descriptor.urllib.request,
        "urlopen",
        lambda url, timeout=None: _FakeResponse(payload),
    )
    with pytest.raises(RuntimeError, match=error):
        fetch_descriptor.fetch_one(name)
    assert list(cache.iterdir()) == []
