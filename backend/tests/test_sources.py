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


def _fake_kloppy(
    orientation: str,
    period_starts_s: list[float],
    first_offset_s: float = 0.0,
    period_ends_s: list[float] | None = None,
):
    """The few kloppy attributes periods_from_kloppy reads.

    One record per frame. first_offset_s delays each period's first record
    after the period's declared start, as Metrica's data does (0.04 s).
    """
    periods = [
        SimpleNamespace(id=i + 1, start_timestamp=timedelta(seconds=s))
        for i, s in enumerate(period_starts_s)
    ]
    ends = period_ends_s or [*period_starts_s[1:], 40.0]
    records = []
    for period, end in zip(periods, ends, strict=True):
        n = round((end - period.start_timestamp.total_seconds()) * FPS)
        for k in range(n):
            offset = timedelta(seconds=first_offset_s + k / FPS)
            records.append(
                SimpleNamespace(
                    timestamp=offset, period=period, players_data={}, frame_id=len(records) + 1
                )
            )
    metadata = SimpleNamespace(
        orientation=SimpleNamespace(name=orientation), periods=periods, frame_rate=FPS, teams=[]
    )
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
    _, periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), two_halves)
    assert [(p.start_frame, p.end_frame) for p in periods] == [(0, CUT), (CUT, 1000)]
    assert [p.home_attacks for p in periods] == ["right", "left"]
    assert {p.direction_source for p in periods} == {"provider"}


def test_periods_follow_a_time_window(two_halves):
    # A clip cut from 10 s onwards: frame 0 of the clip is match time 10 s.
    window = sub_clip(two_halves, 250, 1000)
    _, periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), window, start_s=10.0)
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
    _, periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 10, 20, 30, 35]), two_halves)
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
    _, periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), two_halves)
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
    monkeypatch.setattr(sources, "_load_events", lambda *args: None)
    first = sources.load_match("metrica", 1)
    second = sources.load_match("metrica", "1")
    assert calls == ["metrica"]
    assert second.periods == first.periods
    assert second.clip.meta.n_frames == 1000
    with pytest.raises(ValueError):
        sources.load_match("nope", 1)


def test_inference_is_used_when_the_provider_gives_no_orientation(two_halves):
    _, periods = periods_from_kloppy(_fake_kloppy("NOT_SET", [0, 20]), two_halves)
    for p in periods:
        half = sub_clip(two_halves, p.start_frame, p.end_frame)
        assert p.home_attacks == sources.strict_direction(half)
        assert p.direction_source == ("inferred" if p.home_attacks else None)


def test_period_starts_at_its_first_record_not_its_declared_time(two_halves):
    # Metrica's records start 1/fps after each period's start timestamp. The
    # clip's frame 0 is the first record, so every frame shifts by one; the
    # boundary must shift with them, or a half's last frame joins the next half.
    shifted = _fake_kloppy("HOME_AWAY", [0, 20], first_offset_s=1 / FPS)
    _, periods = periods_from_kloppy(shifted, two_halves)
    assert [(p.start_frame, p.end_frame) for p in periods] == [(0, CUT), (CUT, 1000)]


# --------------------------------------------------------------- match info


def test_match_info_from_dfl_style_metadata():
    from datetime import datetime, timedelta, timezone

    from kloppy.domain import Score

    from pitchlens.data.sources import MatchInfo, info_from_kloppy

    kickoff = datetime(2023, 1, 24, 20, 30, tzinfo=timezone(timedelta(hours=1)))
    meta = SimpleNamespace(date=kickoff, game_week="17", score=Score(home=1, away=2))
    info = info_from_kloppy(SimpleNamespace(metadata=meta), "sportec")
    assert info == MatchInfo("sportec", "2023-01-24T20:30:00+01:00", 17, 1, 2)


def test_anonymised_metadata_stays_unknown():
    from pitchlens.data.sources import MatchInfo, info_from_kloppy

    meta = SimpleNamespace(date=None, game_week=None, score=None)
    assert info_from_kloppy(SimpleNamespace(metadata=meta), "metrica") == MatchInfo("metrica")
    odd = SimpleNamespace(date=None, game_week="Final", score=None)
    assert info_from_kloppy(SimpleNamespace(metadata=odd), "x").matchday is None


def test_match_info_survives_the_cache(two_halves, tmp_path, monkeypatch):
    from kloppy.domain import Score

    def fake_load(provider, match_id, start_s, end_s, raw_cache):
        ds = _fake_kloppy("HOME_AWAY", [0, 20])
        ds.metadata.score = Score(home=3, away=0)
        ds.metadata.game_week = "5"
        return ds

    monkeypatch.setenv("PITCHLENS_CACHE", str(tmp_path))
    monkeypatch.setattr(sources, "_load_kloppy", fake_load)
    monkeypatch.setattr(sources.importers, "clip_from_kloppy", lambda ds, a, b: two_halves)
    monkeypatch.setattr(sources.events_mod, "track_ids", lambda ds, a, b: {"DFL-OBJ-1": 1})
    monkeypatch.setattr(
        sources, "players_from_kloppy", lambda ds, ids: (sources.PlayerInfo(1, "J. Musiala", 42),)
    )

    def fake_events(provider, match_id, tracking, clip, timeline, ids, raw_cache):
        from pitchlens.data.events import EventTable

        table = EventTable(source="test", dropped=2)
        table.add(
            timeline,
            2,
            1.0,
            team="away",
            type="shot",
            result="goal",
            track_id=1,
            player="J. Musiala",
            x=40.0,
            y=1.0,
            end_x=52.5,
            end_y=0.0,
        )
        return table

    monkeypatch.setattr(sources, "_load_events", fake_events)
    first = sources.load_match("sportec", "J03WMX")
    again = sources.load_match("sportec", "J03WMX")
    assert first.info == again.info
    assert (again.info.provider, again.info.matchday, again.info.home_score) == ("sportec", 5, 3)
    assert again.players == first.players == (sources.PlayerInfo(1, "J. Musiala", 42),)
    assert again.events_info == sources.EventsInfo("test", 1, 2, 0, 0)
    # 1 s into the second half: the half starts at frame CUT of the clip.
    assert again.events.to_dict("records") == first.events.to_dict("records")
    assert int(again.events.frame[0]) == CUT + FPS


def test_meta_json_carries_score_and_date(two_halves, tmp_path):
    from pitchlens.data.sources import MatchInfo

    _, periods = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), two_halves)
    known = MatchSource(
        two_halves, periods, MatchInfo("sportec", "2023-01-24T20:30:00+01:00", 17, 1, 2)
    )
    meta = json.loads(
        (preprocess_source(known, tmp_path, "known").folder / "meta.json").read_text()
    )
    assert (meta["provider"], meta["date"], meta["matchday"]) == (
        "sportec",
        "2023-01-24T20:30:00+01:00",
        17,
    )
    assert meta["score"] == {"home": 1, "away": 2}

    unknown = MatchSource(two_halves, periods, MatchInfo("metrica", home_score=1))
    meta = json.loads(
        (preprocess_source(unknown, tmp_path, "unknown").folder / "meta.json").read_text()
    )
    assert meta["score"] is None and meta["date"] is None and meta["matchday"] is None


# ------------------------------------------------------- half-time breaks


def _with_break(clip: Clip, lo: int, hi: int) -> Clip:
    """DFL-style: no rows at all for frames [lo, hi) (the half-time interval)."""
    frames = clip.frames.loc[(clip.frames.frame < lo) | (clip.frames.frame >= hi)]
    return Clip(clip.meta, frames.reset_index(drop=True))


def test_half_time_break_is_removed_and_halves_joined(two_halves):
    # Half 1 has records for 0-15 s, half 2 from 20 s: 5 s (125 frames) of break.
    gapped = _with_break(two_halves, 375, CUT)
    kloppy = _fake_kloppy("HOME_AWAY", [0, 20], period_ends_s=[15, 40])
    clip, periods = periods_from_kloppy(kloppy, gapped)

    assert clip.meta.n_frames == 1000 - 125
    assert [(p.start_frame, p.end_frame) for p in periods] == [(0, 375), (375, 875)]
    assert [p.home_attacks for p in periods] == ["right", "left"]
    # The first frame of half 2 keeps its positions, only its number changes.
    before = gapped.at(CUT).reset_index(drop=True)
    after = clip.at(375).reset_index(drop=True)
    np.testing.assert_allclose(after[["x", "y"]], before[["x", "y"]])
    assert (after.t == 375 / FPS).all()


def test_a_clip_without_breaks_is_returned_unchanged(two_halves):
    clip, _ = periods_from_kloppy(_fake_kloppy("HOME_AWAY", [0, 20]), two_halves)
    assert clip is two_halves


def test_segments_move_with_their_frames(two_halves):
    meta = dataclasses.replace(two_halves.meta, segments=[Segment(600, 610, False, "shot")])
    gapped = _with_break(Clip(meta, two_halves.frames), 375, CUT)
    kloppy = _fake_kloppy("HOME_AWAY", [0, 20], period_ends_s=[15, 40])
    clip, _ = periods_from_kloppy(kloppy, gapped)
    assert clip.meta.segments == [Segment(475, 485, False, "shot")]
    assert not clip.usable(480) and clip.usable(474)


def test_match_info_from_parser_objects_is_plain_json():
    # kloppy's Metrica EPTS reader (match 3) returns lxml IntElement scores.
    from kloppy.domain import Score
    from lxml import objectify

    from pitchlens.data.sources import info_from_kloppy

    score = Score(home=objectify.DataElement(0), away=objectify.DataElement(2))
    meta = SimpleNamespace(
        date="not a datetime", game_week=objectify.DataElement("12"), score=score
    )
    info = info_from_kloppy(SimpleNamespace(metadata=meta), "metrica")
    assert (info.home_score, info.away_score, info.matchday, info.date) == (0, 2, 12, None)
    assert type(info.home_score) is int and type(info.matchday) is int
    json.dumps(dataclasses.asdict(info))  # must not raise

    half = Score(home=objectify.DataElement(1), away=None)
    info = info_from_kloppy(SimpleNamespace(metadata=SimpleNamespace(score=half)), "x")
    assert info.home_score is None and info.away_score is None


def test_goalkeepers_come_from_the_line_up_and_unknown_stays_unknown():
    def player(pid, position):
        return SimpleNamespace(
            player_id=pid, name=None, jersey_no=1, starting_position=SimpleNamespace(name=position)
        )

    listed = SimpleNamespace(players=[player("a", "Goalkeeper"), player("b", "Unknown")])
    unlisted = SimpleNamespace(players=[player("c", "Unknown"), player("d", "Unknown")])
    ds = SimpleNamespace(metadata=SimpleNamespace(teams=[listed, unlisted]))
    players = sources.players_from_kloppy(ds, {"a": 1, "b": 2, "c": 3, "d": 4})
    assert [p.goalkeeper for p in players] == [True, False, None, None]
