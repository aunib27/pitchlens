"""Player numbers on a match where the answers are known."""

from __future__ import annotations

import dataclasses

import numpy as np
import pandas as pd
import pytest
from pitch_replay.synthetic import synthetic_clip
from pitch_replay.tracking import Clip

from pitchlens.data import physical
from pitchlens.data.check import physical_checks
from pitchlens.data.events import EVENT_COLUMNS
from pitchlens.data.sources import MatchSource, Period

FPS = 25


def _clip(rows: list[tuple]) -> Clip:
    meta = dataclasses.replace(
        synthetic_clip(seconds=1.0).meta, n_frames=max(r[0] for r in rows) + 1
    )
    frames = pd.DataFrame(
        [(f, f / FPS, tid, role, x, y, obs, float(obs)) for f, tid, role, x, y, obs in rows],
        columns=["frame", "t", "track_id", "role", "x", "y", "observed", "confidence"],
    )
    return Clip(meta, frames)


def _run(seconds: float, speed: float, start_frame: int = 0, x0: float = -40.0):
    n = round(seconds * FPS)
    return [(start_frame + k, x0 + speed * k / FPS) for k in range(n)]


def test_distance_speed_and_sprints_follow_pitch_replay():
    # Player 1 jogs 10 s at 5 m/s, then sprints 3 s at 8 m/s.
    path = _run(10, 5.0) + [(f + 250, x) for f, x in _run(3, 8.0, x0=10.0)]
    rows = [(f, 1, "home", x, 0.0, True) for f, x in path]
    source = MatchSource(_clip(rows), (Period(1, 0, 325, "right", "provider"),))
    (p,) = physical.player_stats(source)
    # 249 steps of 0.2 m, one 0.2 m step from the jog into the sprint, 74 steps of 0.32 m.
    assert p.distance_m == pytest.approx(249 * 0.2 + 0.2 + 74 * 0.32, abs=0.2)
    assert p.top_speed_mps == pytest.approx(8.0, abs=0.01)
    assert p.peak_speed_mps == pytest.approx(8.0, abs=0.01)
    assert p.sprints == 1  # >= 7 m/s for >= 1 s
    assert p.on_s == pytest.approx(13.0) and p.measured_s == pytest.approx(13.0)
    assert p.shots is None and p.passes is None  # no event data


def test_unmeasured_frames_add_no_distance_and_say_so():
    rows = [(f, 1, "home", x, 0.0, not (100 <= f < 150)) for f, x in _run(10, 5.0)]
    (p,) = physical.player_stats(
        MatchSource(_clip(rows), (Period(1, 0, 250, "right", "provider"),))
    )
    # 249 steps, minus the 51 that touch an unmeasured frame (into 100 ... out of 149).
    assert p.distance_measured_s == pytest.approx(198 / FPS)
    assert p.distance_m == pytest.approx(0.2 * 198, abs=0.05)
    assert p.measured_s == pytest.approx(200 / FPS)


def test_heatmap_turns_the_second_half_so_the_team_always_attacks_right():
    # The same spot, (40, 20), in both halves: the home team attacks right,
    # then left. Turned, the second half lands at (-40, -20).
    rows = [(f, 1, "home", 40.0, 20.0, True) for f in range(0, 100)]
    rows += [(f, 1, "home", 40.0, 20.0, True) for f in range(100, 200)]
    periods = (Period(1, 0, 100, "right", "provider"), Period(2, 100, 200, "left", "provider"))
    (p,) = physical.player_stats(MatchSource(_clip(rows), periods))
    heat = np.array(p.heatmap)
    assert heat.shape == (physical.HEAT_ROWS, physical.HEAT_COLS)
    assert heat.sum() == 200
    cells = {tuple(c) for c in np.argwhere(heat)}
    assert len(cells) == 2
    (r1, c1), (r2, c2) = sorted(cells)
    assert (r1 + r2, c1 + c2) == (physical.HEAT_ROWS - 1, physical.HEAT_COLS - 1)  # opposite cells


def test_heatmap_leaves_out_frames_with_an_unknown_direction():
    rows = [(f, 1, "home", 10.0, 0.0, True) for f in range(50)]
    (p,) = physical.player_stats(MatchSource(_clip(rows), (Period(1, 0, 50, None, None),)))
    assert np.array(p.heatmap).sum() == 0


def test_event_counts_and_unknown_pass_outcomes():
    rows = [(f, 7, "away", 0.0, 0.0, True) for f in range(30)]
    events = pd.DataFrame(
        [
            [5, 1, "away", "shot", "goal", 7, None, 40.0, 0.0, None, None],
            [6, 1, "away", "shot", "saved", 7, None, 40.0, 0.0, None, None],
            [7, 1, "away", "pass", None, 7, None, 0.0, 0.0, 5.0, 5.0],
        ],
        columns=EVENT_COLUMNS,
    )
    source = MatchSource(_clip(rows), (Period(1, 0, 30, "left", "provider"),), events=events)
    (p,) = physical.player_stats(source)
    assert (p.shots, p.goals, p.passes) == (2, 1, 1)
    assert p.passes_complete is None  # the provider does not say whether it arrived


def test_team_distance_check_only_judges_whole_matches(tmp_path):
    import json

    players = [
        {
            "side": side,
            "distance_m": 11_000.0,
            "on_s": 5400.0,
            "distance_measured_s": 5400.0,
            "top_speed_mps": 9.0,
        }
        for side in ("home", "away")
        for _ in range(10)
    ]
    (tmp_path / "players.json").write_text(json.dumps({"players": players}))
    meta = {"duration_s": 5400.0, "home": {"name": "H"}, "away": {"name": "A"}}
    rows = {name: ok for name, ok, _ in physical_checks(tmp_path, meta, 4800)}
    assert rows == {"distance (home)": True, "distance (away)": True}
    for p in players:
        p["distance_m"] = 30_000.0  # 300 km per team: a unit bug
    (tmp_path / "players.json").write_text(json.dumps({"players": players}))
    assert not any(ok for _, ok, _ in physical_checks(tmp_path, meta, 4800))
    assert all(
        ok for _, ok, _ in physical_checks(tmp_path, meta, 100)
    )  # 2-minute import: not judged


def test_a_tracking_jump_raises_the_peak_but_not_the_held_top_speed():
    # 10 s at 4 m/s with a 0.3 s jump of 11.5 m/s in the middle: below
    # pitch-replay's 12 m/s cap, so its peak shows it; held for 1 s, it cannot.
    x, path = -40.0, []
    for f in range(250):
        x += (11.5 if 120 <= f < 128 else 4.0) / FPS
        path.append((f, x))
    rows = [(f, 1, "home", x, 0.0, True) for f, x in path]
    (p,) = physical.player_stats(
        MatchSource(_clip(rows), (Period(1, 0, 250, "right", "provider"),))
    )
    assert p.peak_speed_mps > 6.5  # the jump, smoothed over 0.6 s
    assert p.top_speed_mps == pytest.approx(4.0, abs=0.05)


def test_official_distances_are_matched_by_surname_and_never_guessed():
    from pitchlens.data.check import match_official

    official = {
        "Dejan Ljubičić": 10.45,
        "Thomas Müller": 7.98,
        "Jonas Hector": 10.0,
        "Max Meier": 9.0,
    }
    ours = {
        "D. Ljubicic": 10.61,
        "T. Müller": 8.12,
        "Jonas Hector": 10.22,
        "A. Meier": 9.1,
        "B. Meier": 9.2,
    }
    rows = {name: (off, mine) for name, off, mine in match_official(official, ours)}
    assert rows == {
        "Dejan Ljubičić": (10.45, 10.61),
        "Thomas Müller": (7.98, 8.12),
        "Jonas Hector": (10.0, 10.22),
    }


def test_the_official_figures_file_parses_and_names_its_sources():
    import tomllib

    from pitchlens.data.check import OFFICIAL

    data = tomllib.loads(OFFICIAL.read_text())
    assert set(data) == {"dfl-j03wmx", "dfl-j03wn1"}
    for entry in data.values():
        assert entry["source"].startswith("https://") and len(entry["km"]) >= 20
