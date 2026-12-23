"""Events on the replay's timeline: time, place and player must all line up."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from pitchlens.data import events as ev
from pitchlens.data.check import event_checks
from pitchlens.data.events import EventTable, Pitch, Timeline

FPS = 25.0


def _timeline(**kw) -> Timeline:
    """Two 60 s halves. In the source the second starts at frame 2000 (a 20 s
    break); after the break is removed it starts at frame 1500."""
    base = dict(
        fps=FPS,
        origin=0.0,
        window_start=0,
        n_source=3500,
        period_start={1: 0.0, 2: 80.0},
        old_spans={1: (0, 1500), 2: (2000, 3500)},
        new_spans={1: (0, 1500), 2: (1500, 3000)},
    )
    return Timeline(**{**base, **kw})


# -------------------------------------------------------------------- time


def test_second_half_events_move_back_by_the_removed_break():
    t = _timeline()
    assert t.frame(1, 10.0) == 250
    # 10 s into the second half: source frame 2250 -> clip frame 1750.
    assert t.frame(2, 10.0) == 1750


def test_events_just_outside_a_period_snap_and_far_ones_drop():
    t = _timeline()
    assert t.frame(2, -0.5) == 1500  # kick-off tagged before tracking starts
    assert t.frame(1, 60.5) == 1499  # whistle a moment after the last record
    assert t.frame(1, 70.0) is None  # in the break: a tagging error
    assert t.frame(3, 1.0) is None  # a period tracking does not have


def test_events_beyond_an_import_window_are_not_errors():
    t = _timeline(n_source=1000, old_spans={1: (0, 1000)}, new_spans={1: (0, 1000)}, partial=True)
    assert t.frame(1, 50.0) == "window"
    table = EventTable()
    table.add(t, 1, 50.0, type="pass")
    table.add(t, 1, 10.0, type="pass")
    assert (len(table.rows), table.outside_window, table.dropped) == (1, 1, 0)


# ------------------------------------------------------------------- place


def test_corner_origin_events_land_where_centre_origin_tracking_does():
    # DFL's events: 0-105 x 0-68 from a corner. Read with tracking's centre
    # origin they would sit ~63 m off; converted, the centre spot is (0, 0).
    corner = Pitch(0, 105, 0, 68, flip_y=True, length=105, width=68)
    assert corner.metres(52.5, 34) == (0.0, 0.0)
    assert corner.metres(105, 68) == (52.5, -34.0)
    centre = Pitch(-52.5, 52.5, -34, 34, flip_y=True, length=105, width=68)
    assert corner.metres(10, 20) == centre.metres(10 - 52.5, 20 - 34)
    assert corner.metres(None, 3) == (None, None)
    assert corner.metres(float("nan"), 3) == (None, None)


# ----------------------------------------------------------------- Metrica

CSV = (
    b"Team,Type,Subtype,Period,Start Frame,Start Time [s],End Frame,End Time [s],"
    b"From,To,Start X,Start Y,End X,End Y\n"
    b"""Away,SET PIECE,KICK OFF,1,1,0.04,0,0,Player19,,NaN,NaN,NaN,NaN
Home,SHOT,HEAD-ON TARGET-GOAL,1,290,11.56,300,12,Player9,,0.9,0.25,1.0,0.5
Home,CARD,YELLOW,2,2001,80,2001,80,Player4,,NaN,NaN,NaN,NaN
"""
)


def test_metrica_csv_events():
    metrica = Pitch(0, 1, 0, 1, flip_y=False, length=105, width=68)
    t = _timeline(origin=0.04, period_start={1: 0.04, 2: 80.04})
    table = ev.metrica_events(CSV, "csv", t, 1, {"home_9": 7}, metrica, {})
    df = table.frame()
    assert list(df.type) == ["set_piece", "shot", "card"]
    shot = df.iloc[1]
    assert (shot.frame, shot.team, shot.result, shot.track_id) == (289, "home", "goal", 7)
    # The CSV's y runs from the other touchline: 0.25 there is 0.75 in tracking.
    assert (shot.x, shot.y) == (pytest.approx(42.0), pytest.approx(17.0))
    assert df.iloc[2].result == "yellow" and df.iloc[2].frame == 1500
    assert df.iloc[0].x is None or np.isnan(df.iloc[0].x)


def test_metrica_json_events_map_team_names_and_player_ids():
    raw = json.dumps(
        {
            "data": [
                {
                    "team": {"name": "Team B"},
                    "type": {"name": "SHOT"},
                    "subtypes": [{"name": "ON TARGET"}, {"name": "GOAL"}],
                    "start": {"frame": 26, "x": 0.5, "y": 0.5},
                    "end": {"frame": 30, "x": 0.0, "y": 0.5},
                    "period": 1,
                    "from": {"name": "Player 9", "id": "P3586"},
                }
            ]
        }
    ).encode()
    metrica = Pitch(0, 1, 0, 1, flip_y=False, length=105, width=68)
    t = _timeline(origin=0.04, period_start={1: 0.04, 2: 80.04})
    df = ev.metrica_events(
        raw, "json", t, 1, {"P3586": 12}, metrica, {"Team A": "home", "Team B": "away"}
    ).frame()
    row = df.iloc[0]
    assert (row.frame, row.team, row.result, row.track_id) == (25, "away", "goal", 12)
    assert (row.x, row.y, row.end_x) == (0.0, 0.0, -52.5)


# ------------------------------------------------------------- players, DFL


@dataclass(frozen=True)
class _Player:  # kloppy's Player is hashable; SimpleNamespace is not
    player_id: str


def _record(t: float, period, *players):
    return SimpleNamespace(
        timestamp=timedelta(seconds=t),
        period=period,
        players_data={_Player(p): None for p in players},
    )


def test_track_ids_follow_first_appearance_like_pitch_replay():
    p1 = SimpleNamespace(id=1, start_timestamp=timedelta(0))
    records = [_record(0, p1, "b", "a"), _record(0.04, p1, "a", "c"), _record(0.08, p1, "d")]
    ds = SimpleNamespace(records=records, metadata=SimpleNamespace(frame_rate=25))
    assert ev.track_ids(ds) == {"b": 1, "a": 2, "c": 3, "d": 4}
    # A window ending before "d" appears never numbers it, as pitch-replay.
    assert ev.track_ids(ds, 0.0, 0.08) == {"b": 1, "a": 2, "c": 3}


def test_kloppy_events_read_cards_goals_and_receivers():
    from kloppy.domain import Ground

    period2 = SimpleNamespace(id=2)
    home = SimpleNamespace(ground=Ground.HOME)
    shooter = SimpleNamespace(player_id="DFL-OBJ-9", name="Jamal Musiala")

    def event(kind, **kw):
        base = dict(
            event_type=SimpleNamespace(name=kind),
            period=period2,
            timestamp=timedelta(seconds=2),
            team=home,
            player=shooter,
            coordinates=SimpleNamespace(x=94.0, y=34.0),
            result=None,
        )
        return SimpleNamespace(**{**base, **kw})

    ds = SimpleNamespace(
        metadata=SimpleNamespace(provider=SimpleNamespace(value="sportec"), periods=[]),
        events=[
            event("SHOT", result=SimpleNamespace(name="GOAL")),
            event("CARD", card_type=SimpleNamespace(name="SECOND_YELLOW"), coordinates=None),
            event(
                "PASS",
                result=SimpleNamespace(name="COMPLETE"),
                receiver_coordinates=SimpleNamespace(x=52.5, y=34.0),
            ),
        ],
    )
    pitch = Pitch(0, 105, 0, 68, flip_y=True, length=105, width=68)
    df = ev.kloppy_events(ds, _timeline(), {"DFL-OBJ-9": 9}, pitch).frame()
    assert list(zip(df.type, df.result, strict=True)) == [
        ("shot", "goal"),
        ("card", "second_yellow"),
        ("pass", "complete"),
    ]
    assert set(df.frame) == {1550} and set(df.track_id) == {9}
    assert (df.x[0], df.y[0]) == (41.5, 0.0)
    assert (df.end_x[2], df.end_y[2]) == (0.0, 0.0)
    assert df.player[0] == "Jamal Musiala"


def test_goals_count_own_goals_for_the_other_side():
    df = pd.DataFrame(
        {
            "type": ["shot", "shot", "shot", "pass"],
            "team": ["home", "away", "home", "home"],
            "result": ["goal", "own_goal", "saved", "goal"],
        }
    )
    assert ev.goals(df) == {"home": 2, "away": 0}


# ------------------------------------------------------------------ checks


def _served(tmp_path, offset_m=0.0, score=None, outside_window=0, n=12):
    """A served folder: one player standing still, n passes tagged at his spot."""
    meta = {
        "provider": "sportec",
        "tracks": [{"id": 0, "role": "ball"}, {"id": 5, "role": "home"}],
        "score": score,
        "events": {
            "source": "test",
            "count": n + 1,
            "dropped": 0,
            "outside_window": outside_window,
        },
    }
    events = {
        "n": n + 1,
        "frame": [*range(n), 3],
        "period": [1] * (n + 1),
        "team": ["home"] * (n + 1),
        "type": ["pass"] * n + ["shot"],
        "result": [None] * n + ["goal"],
        "track_id": [5] * (n + 1),
        "player": [None] * (n + 1),
        "x": [10.0 + offset_m] * (n + 1),
        "y": [-3.0] * (n + 1),
        "end_x": [None] * (n + 1),
        "end_y": [None] * (n + 1),
    }
    (tmp_path / "events.json").write_text(json.dumps(events))
    frames = n + 5
    x = np.column_stack([np.zeros(frames), np.full(frames, 10.0)])
    y = np.column_stack([np.zeros(frames), np.full(frames, -3.0)])
    return meta, x, y, np.ones_like(x, dtype=bool)


def _rows(rows):
    return {name: (ok, detail) for name, ok, detail in rows}


def test_event_checks_pass_on_aligned_events(tmp_path):
    rows = _rows(event_checks(tmp_path, *_served(tmp_path, score={"home": 1, "away": 0})))
    assert all(ok for ok, _ in rows.values()), rows
    assert "median 0.0 m" in rows["events on players"][1]


def test_event_checks_catch_a_coordinate_mix_up(tmp_path):
    # The real bug: corner-origin events read as centre-origin.
    rows = _rows(event_checks(tmp_path, *_served(tmp_path, offset_m=62.5)))
    assert rows["events on players"][0] is False


def test_event_checks_compare_goals_only_for_a_whole_match(tmp_path):
    wrong = {"home": 0, "away": 2}
    full = _rows(event_checks(tmp_path, *_served(tmp_path, score=wrong)))
    assert full["goals match the score"] == (False, "events: 1-0, published 0-2")
    part = _rows(event_checks(tmp_path, *_served(tmp_path, score=wrong, outside_window=900)))
    assert part["goals match the score"][0] is True


def test_event_checks_fail_when_a_provider_with_events_has_none(tmp_path):
    rows = _rows(event_checks(tmp_path, {"provider": "sportec", "events": None}, None, None, None))
    assert rows["events"][0] is False
    rows = _rows(
        event_checks(tmp_path, {"provider": "synthetic", "events": None}, None, None, None)
    )
    assert rows["events"][0] is True


def test_an_event_labelled_with_the_wrong_half_moves_to_the_half_its_time_is_in():
    from datetime import datetime

    def wall(h, m, s):
        return datetime(2022, 8, 26, h, m, s, tzinfo=UTC)

    bounds = {
        1: (wall(16, 32, 8).timestamp(), wall(17, 18, 19).timestamp()),
        2: (wall(17, 34, 58).timestamp(), wall(18, 19, 57).timestamp()),
    }
    # Labelled period 2, but 3505.91 s before it began: 10 min into the first half.
    wrong = SimpleNamespace(period=SimpleNamespace(id=2), timestamp=timedelta(seconds=-3505.91))
    period, t = ev.true_period(wrong, bounds)
    assert period == 1 and t == pytest.approx(3770 - 3505.91)
    right = SimpleNamespace(period=SimpleNamespace(id=2), timestamp=timedelta(seconds=60))
    assert ev.true_period(right, bounds) == (2, 60.0)
    # A half-time substitution, timed in the break: the start of the second half.
    sub = SimpleNamespace(period=SimpleNamespace(id=1), timestamp=timedelta(seconds=2850))
    assert ev.true_period(sub, bounds) == (2, 0.0)
    # After the final whistle there is no next period: left alone (and dropped later).
    late = SimpleNamespace(period=SimpleNamespace(id=2), timestamp=timedelta(seconds=9999))
    assert ev.true_period(late, bounds) == (2, 9999.0)


def test_in_a_whole_match_events_after_the_tracking_are_dropped_not_windowed():
    t = _timeline()
    assert t.frame(2, 60.5) == 2999  # the final whistle, just after the last frame
    assert t.frame(2, 90.0) is None  # long after: an error, so the goal check still runs
