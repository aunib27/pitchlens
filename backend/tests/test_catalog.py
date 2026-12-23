import json
from pathlib import Path

import pytest
from pitch_replay.synthetic import synthetic_clip

from pitchlens.data import cli
from pitchlens.data.catalog import CatalogError, find, load_catalog
from pitchlens.data.sources import source_from_clip

CATALOG = Path(__file__).resolve().parents[1] / "catalog.toml"

ENTRY = """
[[match]]
id = "{id}"
provider = "{provider}"
match_id = "{match_id}"
competition = "Test league"
licence = "CC BY 4.0"
attribution = "Test data"
source_url = "https://example.org/data"
"""


def write(tmp_path, *entries: str) -> Path:
    path = tmp_path / "catalog.toml"
    path.write_text("".join(entries))
    return path


def entry(id="m-1", provider="metrica", match_id="1", **extra) -> str:
    text = ENTRY.format(id=id, provider=provider, match_id=match_id)
    return text + "".join(f'{k} = "{v}"\n' for k, v in extra.items())


# ------------------------------------------------------------ real catalogue


def test_shipped_catalog_is_valid_and_credits_every_match():
    entries = load_catalog(CATALOG)
    assert len(entries) == 10
    assert {e.provider for e in entries} == {"metrica", "sportec"}
    for e in entries:
        assert e.licence and e.attribution and e.source_url.startswith("https://")
    dfl = [e for e in entries if e.provider == "sportec"]
    assert {e.licence for e in dfl} == {"CC BY 4.0"}
    assert sum(e.competition == "Bundesliga 2022/23" for e in dfl) == 2


# ----------------------------------------------------------------- validation


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            ENTRY.format(id="m", provider="metrica", match_id="1").replace(
                'licence = "CC BY 4.0"\n', ""
            ),
            "missing licence",
        ),
        (entry(id="Bad Id"), "must be lowercase"),
        (entry(provider="opta"), "provider must be one of"),
        (entry(colour="red"), "unknown field colour"),
        (entry().replace("https://", "http://"), "https://"),
        (entry() + entry(), "duplicate id"),
        ("", "no [[match]] entries"),
        ("[[match]\n", "Expected"),
    ],
)
def test_bad_catalogs_are_rejected_with_a_clear_message(tmp_path, text, message):
    with pytest.raises(CatalogError, match=message.replace("[", r"\[")):
        load_catalog(write(tmp_path, text))


def test_find(tmp_path):
    entries = load_catalog(write(tmp_path, entry(id="a"), entry(id="b", match_id="2")))
    assert find(entries, "b").match_id == "2"
    with pytest.raises(CatalogError):
        find(entries, "c")


# --------------------------------------------------------------- the command


@pytest.fixture()
def fake_provider(monkeypatch):
    """load_match returns a short synthetic match; match_id 'broken' fails."""
    calls = []

    def fake_load(provider, match_id, start_s, end_s):
        calls.append((provider, match_id, end_s))
        if match_id == "broken":
            raise OSError("download failed")
        return source_from_clip(synthetic_clip(seconds=4.0))

    monkeypatch.setattr(cli, "load_match", fake_load)
    return calls


def test_catalog_command_builds_every_match_with_credits(tmp_path, fake_provider):
    path = write(tmp_path, entry(id="m-1"), entry(id="m-2", match_id="2", title="Cup final"))
    out = tmp_path / "data"
    code = cli.main(["catalog", "--catalog", str(path), "--data-dir", str(out), "--end", "120"])
    assert code == 0
    assert fake_provider == [("metrica", "1", 120.0), ("metrica", "2", 120.0)]
    first = json.loads((out / "m-1" / "meta.json").read_text())
    assert first["title"] == "Home vs Away"  # from the data when the catalog has none
    assert first["licence"] == "CC BY 4.0"
    assert first["attribution"] == "Test data"
    assert json.loads((out / "m-2" / "meta.json").read_text())["title"] == "Cup final"


def test_one_failing_match_does_not_stop_the_others(tmp_path, fake_provider, capsys):
    path = write(tmp_path, entry(id="bad", match_id="broken"), entry(id="good", match_id="2"))
    code = cli.main(["catalog", "--catalog", str(path), "--data-dir", str(tmp_path / "d")])
    assert code == 1
    assert (tmp_path / "d" / "good" / "meta.json").is_file()
    assert "bad: FAILED: OSError: download failed" in capsys.readouterr().err


def test_only_and_list(tmp_path, fake_provider, capsys):
    path = write(tmp_path, entry(id="a"), entry(id="b", match_id="2"))
    assert cli.main(["catalog", "--catalog", str(path), "--list"]) == 0
    assert json.loads(capsys.readouterr().out) == ["a", "b"]
    args = ["catalog", "--catalog", str(path), "--data-dir", str(tmp_path / "d")]
    assert cli.main([*args, "--only", "b"]) == 0
    assert fake_provider == [("metrica", "2", None)]
    assert cli.main([*args, "--only", "nope"]) == 2
    assert cli.main(["catalog", "--catalog", str(tmp_path / "missing.toml")]) == 2


def test_single_provider_mode_uses_catalog_credits(tmp_path, fake_provider):
    path = write(tmp_path, entry(id="listed", match_id="7"))
    out = tmp_path / "d"
    args = ["--catalog", str(path), "--data-dir", str(out)]
    assert cli.main(["metrica", "--match-id", "7", *args]) == 0
    assert json.loads((out / "listed" / "meta.json").read_text())["licence"] == "CC BY 4.0"
    assert cli.main(["metrica", "--match-id", "8", *args]) == 0
    assert json.loads((out / "metrica-8" / "meta.json").read_text())["licence"] == "unknown"


# --------------------------------------------------------------- data check


def test_check_passes_a_good_match_and_fails_a_shifted_one(tmp_path, capsys):
    import gzip

    from pitchlens.data import check
    from pitchlens.data.preprocess import SYNTHETIC_CREDITS, preprocess_source

    source = source_from_clip(synthetic_clip(seconds=8.0))
    result = preprocess_source(source, tmp_path, "good", credits=SYNTHETIC_CREDITS)
    assert check.main([str(result.folder), "--min-seconds", "8"]) == 0
    assert "| players on the pitch | pass |" in capsys.readouterr().out
    assert check.main([str(result.folder), "--min-seconds", "60"]) == 1  # too short

    # Simulate a coordinate mix-up (e.g. centimetres read as metres).
    for path in (result.folder / "chunks").iterdir():
        chunk = json.loads(gzip.decompress(path.read_bytes()))
        chunk["x"] = [[None if v is None else v * 100 for v in row] for row in chunk["x"]]
        path.write_bytes(gzip.compress(json.dumps(chunk).encode()))
    rows = dict((name, ok) for name, ok, _ in check.check_match(result.folder))
    assert rows["players on the pitch"] is False


def test_longest_empty_run():
    import numpy as np

    from pitchlens.data.check import longest_empty_run

    assert longest_empty_run(np.array([22, 0, 0, 21, 0, 0, 0, 22])) == 3
    assert longest_empty_run(np.array([22, 22])) == 0


def test_check_fails_dead_air_and_reads_old_meta(tmp_path):
    import dataclasses

    from pitchlens.data import check
    from pitchlens.data.preprocess import preprocess_source

    # 200 s of synthetic play with players removed for 150 s in the middle.
    clip = synthetic_clip(seconds=200.0)
    gap = (clip.frames.frame >= 25 * 20) & (clip.frames.frame < 25 * 170)
    hollow = clip.frames.copy()
    hollow.loc[gap & hollow.role.isin(["home", "away"]), "observed"] = False
    source = source_from_clip(dataclasses.replace(clip, frames=hollow))
    folder = preprocess_source(source, tmp_path, "gap").folder
    rows = {name: (ok, detail) for name, ok, detail in check.check_match(folder)}
    assert rows["no dead air"][0] is False and "150 s" in rows["no dead air"][1]

    meta = json.loads((folder / "meta.json").read_text())
    for key in ("date", "matchday", "score", "provider"):
        meta.pop(key)  # data built before these fields existed
    (folder / "meta.json").write_text(json.dumps(meta))
    assert "no date" in dict((n, d) for n, _, d in check.check_match(folder))["match info"]
