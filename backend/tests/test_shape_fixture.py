"""pitch-replay's team shape, defensive line and keeper rule, as a fixture for
the frontend.

The viewer draws team shapes in the browser, from the positions it streams.
frontend/src/overlays/shape.test.ts recomputes every case in this fixture
with the TypeScript port and must get pitch-replay's numbers, so the drawing
and the series numbers can never use two different definitions.

This test fails when the fixture is stale (for example after a pitch-replay
upgrade changed a rule). Regenerate it with:

    PITCHLENS_UPDATE_FIXTURES=1 uv run --no-sync pytest tests/test_shape_fixture.py
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import numpy as np
from pitch_replay import stats
from pitch_replay.synthetic import synthetic_clip

FIXTURE = Path(__file__).resolve().parents[2] / "frontend/src/overlays/shape-fixture.json"
LENGTH, WIDTH = 105.0, 68.0


def _meta():
    return synthetic_clip(seconds=1.0).meta  # only pitch_length / pitch_width are read


def _case(name: str, points, sign: int | None) -> dict:
    """pitch-replay on the points exactly as the browser receives them."""
    served = np.round(np.asarray(points, dtype=float).reshape(-1, 2), 2)
    pts = served.astype(np.float32)  # pitch-replay indexes positions as float32
    meta = _meta()
    team = stats._keeper_excluded(pts, sign, meta)
    shape = stats._shape(team)

    class FullPitch:  # tracking data: the whole pitch is visible
        def visible_polygon(self, frame):
            half_l, half_w = meta.pitch_length / 2, meta.pitch_width / 2
            return np.array(
                [[-half_l, -half_w], [half_l, -half_w], [half_l, half_w], [-half_l, half_w]]
            )

    FullPitch.meta = meta
    line = stats._line(FullPitch(), 0, team, sign)
    hull = stats._hull(team) if len(team) >= 4 else np.empty((0, 2))
    return {
        "name": name,
        "points": served.tolist(),
        "sign": sign,
        "kept": len(team),
        "keeper_excluded": len(team) == len(pts) - 1,
        "width": shape and shape["width_m"],
        "length": shape and shape["length_m"],
        "area": shape and shape["area_m2"],
        "line_x": line and line["x"],
        "line_height": line and line["height_m"],
        "hull": hull.tolist(),
    }


def build_cases() -> list[dict]:
    rng = np.random.default_rng(7)
    cases = []
    # Real-looking frames: the synthetic clip's players at 12 moments, both
    # directions, so keeper exclusion and the line are exercised both ways.
    clip = synthetic_clip(seconds=60.0)
    df = clip.frames.loc[clip.frames.observed & clip.frames.role.isin(["home", "away"])]
    for k, frame in enumerate(np.linspace(0, clip.meta.n_frames - 1, 12).astype(int)):
        for role in ("home", "away"):
            pts = df.loc[(df.frame == frame) & (df.role == role), ["x", "y"]].to_numpy()
            sign = (1 if role == "home" else -1) * (1 if k % 2 == 0 else -1)
            cases.append(_case(f"synthetic frame {frame} {role} sign {sign:+d}", pts, sign))
    # The keeper rule's edges.
    outfield = [[-30 + 3 * i, -20 + 4 * i] for i in range(10)]
    cases += [
        _case("keeper in his box, 3 m behind: excluded", [[-50, 0], *outfield], 1),
        _case("keeper in his box, 2.9 m behind: kept", [[-32.9, 0], *outfield], 1),
        _case("deepest player outside the box (17 m): kept", [[-35.5, 0], *outfield], 1),
        _case("deepest player wide of the box: kept", [[-50, 25], *outfield], 1),
        _case("direction unknown: nobody excluded, no line", [[-50, 0], *outfield], None),
        _case("attacking left: keeper at +x", [[50, 0], *[[-x, y] for x, y in outfield]], -1),
        _case("three players: no shape", [[0, 0], [5, 5], [10, 0]], 1),
        _case("duplicates and collinear points", [[0, 0], [0, 0], [5, 0], [10, 0], [5, 5]], 1),
        _case(
            "line within 5 m of the goal line: none", [[-49, 0], [-48, 5], [-40, 0], [-30, 3]], 1
        ),
    ]
    for i in range(6):
        pts = rng.uniform([-52, -34], [52, 34], size=(int(rng.integers(4, 11)), 2))
        cases.append(_case(f"random {i}", pts, int(rng.choice([1, -1]))))
    return cases


def speed_cases() -> list[dict]:
    """pitch-replay's smoothed_speed for a few tracks, on positions rounded as
    served, with some samples marked unmeasured so the window rule is exercised."""
    from pitch_replay.tracking import Clip

    clip = synthetic_clip(seconds=12.0)
    frames = clip.frames.copy()
    frames[["x", "y"]] = frames[["x", "y"]].round(2)
    players = sorted(frames.loc[frames.role.isin(["home", "away"])].track_id.unique())[:3]
    # Two short dropouts in the first player's track.
    first = frames.track_id == players[0]
    frames.loc[first & frames.frame.between(40, 42), "observed"] = False
    frames.loc[first & (frames.frame == 150), "observed"] = False
    clip = Clip(clip.meta, frames, clip.view)
    speeds = stats.smoothed_speed(clip)
    out = []
    for track in players:
        rows = frames.loc[frames.track_id == track].sort_values("frame")
        sp = speeds.loc[speeds.track_id == track].set_index("frame").speed_mps
        out.append(
            {
                "track_id": int(track),
                "x": rows.x.tolist(),
                "y": rows.y.tolist(),
                "observed": rows.observed.astype(bool).tolist(),
                "speed": [None if np.isnan(v) else float(v) for v in sp.reindex(rows.frame)],
            }
        )
    return out


def test_shape_fixture_is_up_to_date():
    expected = json.dumps(
        {
            "pitch": {"length": LENGTH, "width": WIDTH},
            "fps": 25,
            "cases": build_cases(),
            "speed": speed_cases(),
        },
        indent=1,
    )
    if os.environ.get("PITCHLENS_UPDATE_FIXTURES"):
        FIXTURE.write_text(expected + "\n")
    assert FIXTURE.is_file(), f"missing {FIXTURE}; see this file's docstring"
    assert FIXTURE.read_text() == expected + "\n", (
        "frontend/src/overlays/shape-fixture.json is stale; see this file's docstring"
    )
