import gzip
import json

import numpy as np
import pytest

from pitchlens.data.preprocess import preprocess_clip


def _chunk(folder, i):
    return json.loads(gzip.decompress((folder / "chunks" / f"{i:05d}.json.gz").read_bytes()))


def test_layout_and_chunk_count(data_dir):
    folder = data_dir / "synthetic-test"
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["n_frames"] == 625
    assert meta["chunk_frames"] == 250
    assert meta["n_chunks"] == 3
    assert len(list((folder / "chunks").iterdir())) == 3
    assert _chunk(folder, 2)["n_frames"] == 125  # partial last chunk


def test_chunk_matches_pitch_replay_frame_for_frame(clip, data_dir):
    folder = data_dir / "synthetic-test"
    meta = json.loads((folder / "meta.json").read_text())
    column = {t["id"]: j for j, t in enumerate(meta["tracks"])}
    for frame in (0, 249, 250, 400, 624):
        chunk = _chunk(folder, frame // meta["chunk_frames"])
        i = frame - chunk["start_frame"]
        for row in clip.at(frame).itertuples(index=False):
            j = column[row.track_id]
            assert chunk["x"][i][j] == pytest.approx(row.x, abs=0.006)
            assert chunk["y"][i][j] == pytest.approx(row.y, abs=0.006)
            assert chunk["observed"][i][j] == int(row.observed)


def test_unobserved_rows_are_marked_not_dropped(clip, data_dir):
    # The synthetic clip hides tracks 4 and 16 for part of the clip.
    hidden = clip.frames.loc[~clip.frames.observed].iloc[0]
    folder = data_dir / "synthetic-test"
    meta = json.loads((folder / "meta.json").read_text())
    j = [t["id"] for t in meta["tracks"]].index(int(hidden.track_id))
    chunk = _chunk(folder, int(hidden.frame) // meta["chunk_frames"])
    i = int(hidden.frame) - chunk["start_frame"]
    assert chunk["observed"][i][j] == 0
    assert chunk["x"][i][j] is not None  # carried position is still sent


def test_series_uses_null_for_unknown(data_dir):
    series = json.loads((data_dir / "synthetic-test" / "series.json").read_text())
    assert series["step_frames"] == 5
    assert len(series["frames"]) == len(series["possession"]) == 125
    assert set(series["possession"]) <= {"home", "away", None}
    for key in ("home_width", "away_area"):
        assert all(v is None or isinstance(v, float) for v in series[key])


@pytest.mark.parametrize("bad", ["Has Caps", "../escape", "", "a" * 65])
def test_rejects_unsafe_match_ids(clip, tmp_path, bad):
    with pytest.raises(ValueError):
        preprocess_clip(clip, tmp_path, bad)


def test_rerun_replaces_previous_output(clip, tmp_path):
    preprocess_clip(clip, tmp_path, "again")
    (tmp_path / "again" / "stale.txt").write_text("old")
    preprocess_clip(clip, tmp_path, "again")
    assert not (tmp_path / "again" / "stale.txt").exists()
    assert not any(p.name.startswith(".") for p in tmp_path.iterdir())


def test_sampled_positions_match_pitch_replay(clip):
    from pitch_replay import stats

    from pitchlens.data.preprocess import sampled_positions

    full = stats.position_series(clip)
    frames = list(range(0, clip.meta.n_frames, 5))
    sampled = sampled_positions(clip, frames)
    for key, values in sampled.items():
        expected = full[key].to_numpy()[frames]
        np.testing.assert_allclose(values, expected, equal_nan=True, err_msg=key)
        assert not np.isnan(values).all(), f"{key} is all unknown in the test clip"


def test_cli_preprocesses_synthetic_and_reports_periods(tmp_path, capsys):
    from pitchlens.data.cli import main

    assert main(["synthetic", "--seconds", "4", "--data-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "direction known for 100%" in out
    assert "period 1: frames 0-99, home attacks right (provider)" in out
    assert main(["metrica", "--data-dir", str(tmp_path)]) == 2  # match id required
