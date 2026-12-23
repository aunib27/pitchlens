import dataclasses
import json
from datetime import timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from pitch_replay import stats
from pitch_replay.synthetic import synthetic_clip
from pitch_replay.tracking import Clip, Segment

from pitchlens.data import sources
from pitchlens.data.preprocess import preprocess_source, sampled_positions
from pitchlens.data.sources import (
    MatchSource,
    Period,
    periods_from_kloppy,
    position_direction,
    provider_direction,
    resolve_period,
    source_from_clip,
    sub_clip,
)

FPS = 25
CUT = 500  # second half starts here: 20 s into a 40 s clip


@pytest.fixture(scope="module")
def two_halves() -> Clip:
    """Synthetic match where the teams change ends at frame CUT.

    The second half is the first half rotated 180 degrees about the centre
    spot, which is what changing ends looks like in pitch coordinates.
    """
    clip = synthetic_clip(seconds=40.0)
    frames = clip.frames.copy()
    second = frames.frame >= CUT
    frames.loc[second, ["x", "y"]] *= -1
    meta = dataclasses.replace(clip.meta, home_attacks=None)
    return Clip(meta, frames)


def _fake_kloppy(orientation: str, period_starts_s: list[float], first_offset_s: float = 0.0):
    """The few kloppy attributes periods_from_kloppy reads.

    One record per frame. first_offset_s delays each period's first record
    after the period's declared start, as Metrica's data does (0.04 s).
    """
    periods = [
        SimpleNamespace(id=i + 1, start_timestamp=timedelta(seconds=s))
        for i, s in enumerate(period_starts_s)
    ]
    ends = [*period_starts_s[1:], 40.0]
    records = []
    for period, end in zip(periods, ends, strict=True):
        n = round((end - period.start_timestamp.total_seconds()) * FPS)
        for k in range(n):
            offset = timedelta(seconds=first_offset_s + k / FPS)
            records.append(SimpleNamespace(timestamp=offset, period=period))
    metadata = SimpleNamespace(orientation=SimpleNamespace(name=orientation), periods=periods)
    return SimpleNamespace(records=records, metadata=metadata)


# ------------------------------------------------------------ the bug itself


def test_one_direction_for_a_whole_match_is_unknown(two_halves):
    # This is why the full Metrica match had no defensive line at all.
    assert stats.attack_directions(two_halves) is None


# ---------------------------------------------------------- provider metadata


@pytest.mark.parametrize(
    ("orientation", "expected"),
    [
        ("HOME_AWAY", ["right", "left", "right", "left", None]),
        ("AWAY_HOME", ["left", "right", "left", "right", None]),
        ("STATIC_HOME_AWAY", ["right", "right", "right", "right", None]),
        ("STATIC_AWAY_HOME", ["left", "left", "left", "left", None]),
        ("BALL_OWNING_TEAM", [None] * 5),
        ("NOT_SET", [None] * 5),
    ],
)
def test_provider_direction_follows_kloppy_orientation(orientation, expected):
    assert [provider_direction(orientation, p) for p in range(1, 6)] == expected


def test_periods_are_mapped_to_clip_frames(two_halves):
    periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), two_halves)
    assert [(p.start_frame, p.end_frame) for p in periods] == [(0, CUT), (CUT, 1000)]
    assert [p.home_attacks for p in periods] == ["right", "left"]
    assert {p.direction_source for p in periods} == {"provider"}


def test_periods_follow_a_time_window(two_halves):
    # A clip cut from 10 s onwards: frame 0 of the clip is match time 10 s.
    window = sub_clip(two_halves, 250, 1000)
    periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), window, start_s=10.0)
    assert [(p.start_frame, p.end_frame) for p in periods] == [(0, 250), (250, 750)]


# -------------------------------------------------------- choosing a direction


def test_positions_confirm_the_synthetic_direction():
    clip = synthetic_clip(seconds=20.0)
    assert clip.meta.home_attacks == "right"
    assert position_direction(clip) == "right"


def test_metadata_contradicted_by_positions_becomes_unknown():
    clip = synthetic_clip(seconds=20.0)
    period = resolve_period(clip, 1, 0, clip.meta.n_frames, declared="left")
    assert period.home_attacks is None
    assert period.direction_source is None


def test_without_metadata_pitch_replays_strict_inference_is_used():
    clip = synthetic_clip(seconds=20.0)
    period = resolve_period(clip, 1, 0, clip.meta.n_frames, declared=None)
    assert period.home_attacks == sources.strict_direction(clip)
    assert period.direction_source == ("inferred" if period.home_attacks else None)


def test_penalty_shootout_has_no_direction(two_halves):
    periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 10, 20, 30, 35]), two_halves)
    assert periods[-1].id == 5
    assert periods[-1].home_attacks is None


# ------------------------------------------------------------ the fix itself


def test_each_half_matches_pitch_replay_on_that_half(two_halves):
    periods = (
        Period(1, 0, CUT, "right", "provider"),
        Period(2, CUT, 1000, "left", "provider"),
    )
    frames = list(range(0, 1000, 5))
    ours = sampled_positions(two_halves, frames, periods)

    for period in periods:
        half = sub_clip(two_halves, period.start_frame, period.end_frame)
        half = Clip(dataclasses.replace(half.meta, home_attacks=period.home_attacks), half.frames)
        expected = stats.position_series(half)
        local = [f for f in frames if period.start_frame <= f < period.end_frame]
        rows = [frames.index(f) for f in local]
        for key in ("home_line", "away_line", "home_width", "away_area", "home_space"):
            want = expected[key].to_numpy()[[f - period.start_frame for f in local]]
            np.testing.assert_allclose(ours[key][rows], want, equal_nan=True, err_msg=key)
        assert not np.isnan(ours["home_line"][rows]).all(), f"no line in period {period.id}"


def test_preprocess_writes_periods_and_known_lines(two_halves, tmp_path):
    periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), two_halves)
    result = preprocess_source(MatchSource(two_halves, periods), tmp_path, "two-halves")
    meta = json.loads((result.folder / "meta.json").read_text())
    assert [p["home_attacks"] for p in meta["periods"]] == ["right", "left"]
    series = json.loads((result.folder / "series.json").read_text())
    half = len(series["frames"]) // 2
    for part in (series["home_line"][:half], series["home_line"][half:]):
        assert any(v is not None for v in part)
    assert result.direction_coverage == 1.0


def test_unknown_direction_still_gives_shape_but_no_line(tmp_path):
    clip = synthetic_clip(seconds=20.0)
    unknown = MatchSource(clip, (Period(1, 0, clip.meta.n_frames, None, None),))
    result = preprocess_source(unknown, tmp_path, "unknown")
    series = json.loads((result.folder / "series.json").read_text())
    assert all(v is None for v in series["home_line"])
    assert any(v is not None for v in series["home_width"])
    assert result.direction_coverage == 0.0


# ----------------------------------------------------------------- helpers


def test_sub_clip_keeps_inclusive_segments():
    clip = synthetic_clip(seconds=10.0)
    meta = dataclasses.replace(clip.meta, segments=[Segment(10, 20, False, "shot")])
    clip = Clip(meta, clip.frames)
    assert sub_clip(clip, 15, 100).meta.segments == [Segment(0, 5, False, "shot")]
    assert sub_clip(clip, 20, 100).meta.segments == [Segment(0, 0, False, "shot")]
    assert sub_clip(clip, 21, 100).meta.segments == []
    assert not sub_clip(clip, 15, 100).usable(3)


def test_single_period_for_a_plain_clip():
    clip = synthetic_clip(seconds=10.0)
    source = source_from_clip(clip)
    assert source.periods == (Period(1, 0, clip.meta.n_frames, "right", "provider"),)


def test_load_match_reads_the_provider_once(two_halves, tmp_path, monkeypatch):
    calls = []

    def fake_load(provider, match_id, start_s, end_s, raw_cache):
        calls.append(provider)
        return _fake_kloppy("HOME_AWAY", [0, 20])

    monkeypatch.setenv("PITCHLENS_CACHE", str(tmp_path))
    monkeypatch.setattr(sources, "_load_kloppy", fake_load)
    monkeypatch.setattr(sources.importers, "clip_from_kloppy", lambda ds, a, b: two_halves)
    first = sources.load_match("metrica", 1)
    second = sources.load_match("metrica", "1")
    assert calls == ["metrica"]
    assert second.periods == first.periods
    assert second.clip.meta.n_frames == 1000
    with pytest.raises(ValueError):
        sources.load_match("nope", 1)


def test_inference_is_used_when_the_provider_gives_no_orientation(two_halves):
    periods = periods_from_kloppy(_fake_kloppy("NOT_SET", [0, 20]), two_halves)
    for p in periods:
        half = sub_clip(two_halves, p.start_frame, p.end_frame)
        assert p.home_attacks == sources.strict_direction(half)
        assert p.direction_source == ("inferred" if p.home_attacks else None)


def test_period_starts_at_its_first_record_not_its_declared_time(two_halves):
    # Metrica's records start 1/fps after each period's start timestamp. The
    # clip's frame 0 is the first record, so every frame shifts by one; the
    # boundary must shift with them, or a half's last frame joins the next half.
    shifted = _fake_kloppy("HOME_AWAY", [0, 20], first_offset_s=1 / FPS)
    periods = periods_from_kloppy(shifted, two_halves)
    assert [(p.start_frame, p.end_frame) for p in periods] == [(0, CUT), (CUT, 1000)]
