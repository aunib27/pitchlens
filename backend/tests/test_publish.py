import io
import json
import tarfile
from pathlib import Path

import pytest
from pitch_replay.synthetic import synthetic_clip

from pitchlens.data import publish
from pitchlens.data.catalog import CatalogEntry
from pitchlens.data.preprocess import SYNTHETIC_CREDITS, preprocess_source
from pitchlens.data.sources import source_from_clip


def entry(id: str, match_id: str = "1", **changes) -> CatalogEntry:
    fields = dict(
        id=id,
        provider="metrica",
        match_id=match_id,
        competition="Test",
        licence="CC BY 4.0",
        attribution="Test data",
        source_url="https://example.org",
    )
    return CatalogEntry(**{**fields, **changes})


@pytest.fixture()
def built(tmp_path):
    """Two preprocessed matches and their archives."""
    data = tmp_path / "data"
    source = source_from_clip(synthetic_clip(seconds=3.0))
    entries = [entry("a"), entry("b", "2")]
    keys = {e.id: publish.match_key(e, "code-1") for e in entries}
    packed = tmp_path / "packed"
    for e in entries:
        preprocess_source(source, data, e.id, credits=SYNTHETIC_CREDITS)
        publish.pack(data, e.id, keys[e.id], packed)
    return entries, keys, packed


# --------------------------------------------------------------------- plan


def test_plan_builds_only_what_changed():
    entries = [entry("a"), entry("b", "2")]
    empty = publish.read_manifest(None)
    first = publish.plan(entries, empty, "code-1", rebuild_all=False)
    assert first["build"] == ["a", "b"] and first["changed"]

    published = {
        "manifest_version": 1,
        "matches": [
            {"id": i, "key": k, "asset": publish.asset_name(i, k)} for i, k in first["keys"].items()
        ],
    }
    assert publish.plan(entries, published, "code-1", False)["changed"] is False

    retitled = [entry("a", title="New title"), entry("b", "2")]
    assert publish.plan(retitled, published, "code-1", False)["build"] == ["a"]
    assert publish.plan(entries, published, "code-2", False)["build"] == ["a", "b"]
    assert publish.plan(entries, published, "code-1", True)["build"] == ["a", "b"]

    removed = publish.plan(entries[:1], published, "code-1", False)
    assert removed["build"] == [] and removed["removed"] == ["b"] and removed["changed"]


def test_code_hash_changes_with_the_lock_file(tmp_path):
    lock = tmp_path / "uv.lock"
    lock.write_text("one")
    first = publish.code_hash(lock)
    lock.write_text("two")
    assert publish.code_hash(lock) != first


# --------------------------------------------------- pack, manifest, fetch


def test_round_trip_through_a_release_folder(built, tmp_path):
    entries, keys, packed = built
    manifest, stale = publish.build_manifest(entries, keys, publish.read_manifest(None), packed)
    assert [m["id"] for m in manifest["matches"]] == ["a", "b"] and stale == []

    served = tmp_path / "served"
    assert publish.fetch(manifest, str(packed), served) == ["a", "b"]
    meta = json.loads((served / "a" / "meta.json").read_text())
    assert meta["id"] == "a" and (served / "a" / "chunks" / "00000.json.gz").is_file()
    assert not any(p.name.startswith(".fetch") for p in served.iterdir())


def test_manifest_keeps_unchanged_matches_and_lists_stale_assets(built, tmp_path):
    entries, keys, packed = built
    current, _ = publish.build_manifest(entries, keys, publish.read_manifest(None), packed)

    # Only "b" changes and is rebuilt; "a" is carried over from the current manifest.
    changed = [entries[0], entry("b", "2", title="Renamed")]
    new_keys = {e.id: publish.match_key(e, "code-1") for e in changed}
    fresh = tmp_path / "fresh"
    preprocess_source(source_from_clip(synthetic_clip(seconds=2.0)), tmp_path / "d2", "b")
    publish.pack(tmp_path / "d2", "b", new_keys["b"], fresh)
    manifest, stale = publish.build_manifest(changed, new_keys, current, fresh)
    assert manifest["matches"][0] == current["matches"][0]
    assert manifest["matches"][1]["key"] == new_keys["b"]
    assert stale == [publish.asset_name("b", keys["b"])]


def test_manifest_refuses_a_match_without_a_current_archive(built, tmp_path):
    entries, keys, packed = built
    with pytest.raises(ValueError, match="no archive built"):
        publish.build_manifest(entries, {**keys, "a": "other"}, publish.read_manifest(None), packed)


def test_fetch_refuses_a_tampered_archive_and_keeps_existing_data(built, tmp_path):
    entries, keys, packed = built
    manifest, _ = publish.build_manifest(entries, keys, publish.read_manifest(None), packed)
    served = tmp_path / "served"
    publish.fetch(manifest, str(packed), served)
    before = (served / "a" / "meta.json").read_text()

    archive = packed / manifest["matches"][1]["asset"]
    archive.write_bytes(archive.read_bytes()[:-10] + b"0123456789")
    with pytest.raises(ValueError, match="SHA-256"):
        publish.fetch(manifest, str(packed), served)
    assert (served / "a" / "meta.json").read_text() == before  # all or nothing


def test_fetch_refuses_paths_outside_the_match_folder(tmp_path):
    archive = tmp_path / "evil.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        data = b"x"
        info = tarfile.TarInfo("../outside.txt")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    manifest = {
        "manifest_version": 1,
        "matches": [
            {
                "id": "evil",
                "key": "k",
                "asset": archive.name,
                "sha256": publish.sha256_file(archive),
                "bytes": archive.stat().st_size,
            }
        ],
    }
    with pytest.raises(ValueError, match="unexpected path"):
        publish.fetch(manifest, str(tmp_path), tmp_path / "served")
    assert not (tmp_path / "outside.txt").exists()


def test_unknown_manifest_version_is_rejected(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"manifest_version": 99, "matches": []}))
    with pytest.raises(ValueError, match="manifest_version"):
        publish.read_manifest(path)


# ---------------------------------------------------------------------- CLI


def test_command_line_end_to_end(tmp_path, monkeypatch, capsys):
    catalog = tmp_path / "catalog.toml"
    catalog.write_text(
        '[[match]]\nid = "m-1"\nprovider = "metrica"\nmatch_id = "1"\ncompetition = "T"\n'
        'licence = "CC BY 4.0"\nattribution = "Test"\nsource_url = "https://example.org"\n'
    )
    lock = tmp_path / "uv.lock"
    lock.write_text("locked")
    common = ["--catalog", str(catalog), "--lock", str(lock)]

    assert publish.main(["plan", *common]) == 0
    assert json.loads(capsys.readouterr().out)["build"] == ["m-1"]

    preprocess_source(source_from_clip(synthetic_clip(seconds=2.0)), tmp_path / "data", "m-1")
    packed = tmp_path / "packed"
    assert (
        publish.main(
            [
                "pack",
                *common,
                "--data-dir",
                str(tmp_path / "data"),
                "--id",
                "m-1",
                "--out",
                str(packed),
            ]
        )
        == 0
    )
    assert (
        publish.main(
            [
                "pack",
                *common,
                "--data-dir",
                str(tmp_path / "data"),
                "--id",
                "nope",
                "--out",
                str(packed),
            ]
        )
        == 2
    )
    capsys.readouterr()

    manifest = tmp_path / "manifest.json"
    stale = tmp_path / "stale.txt"
    assert (
        publish.main(
            [
                "manifest",
                *common,
                "--packed",
                str(packed),
                "--out",
                str(manifest),
                "--stale",
                str(stale),
            ]
        )
        == 0
    )
    assert stale.read_text() == ""
    assert publish.main(["plan", *common, "--manifest", str(manifest)]) == 0
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["changed"] is False

    served = tmp_path / "served"
    assert (
        publish.main(
            [
                "fetch",
                "--manifest",
                str(manifest),
                "--base-url",
                str(packed),
                "--data-dir",
                str(served),
            ]
        )
        == 0
    )
    assert (served / "m-1" / "meta.json").is_file()
    assert Path(served / "m-1" / "series.json").is_file()


def test_fetch_over_http(built, tmp_path):
    import functools
    import http.server
    import threading

    entries, keys, packed = built
    manifest, _ = publish.build_manifest(entries, keys, publish.read_manifest(None), packed)
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(packed))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/"
        assert publish.fetch(manifest, base, tmp_path / "served") == ["a", "b"]
        with pytest.raises(OSError):
            publish._download(base + "missing.tar.gz", tmp_path / "x", attempts=1)
    finally:
        server.shutdown()
