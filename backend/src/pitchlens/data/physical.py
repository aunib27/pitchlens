"""Per-player numbers for the player card: how far, how fast, where, and what
the event data says each player did.

Distance, speed and sprints use pitch-replay's own definitions
(track_kinematics, smoothed_speed, sprints), so the card and pitch-replay
agree. Every number says how much of it was measured: distance only counts
steps between two measured frames, so a player tracked 80 % of the time has
covered more than the number shown, and the card says so.

Heatmaps are turned so that the player's team always attacks to the right:
teams change ends at half time, and without this a full match smears both
halves into one blur.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from pitch_replay import stats
from pitch_replay.tracking import Clip

from pitchlens.data.sources import MatchSource, Period

# Heatmap cells: 21 x 14 over a 105 x 68 m pitch, about 5 m square.
HEAT_COLS, HEAT_ROWS = 21, 14
# Top speed has to be held this long. A tracking jump can pass pitch-replay's
# 12 m/s cap for a moment (a 2. Bundesliga goalkeeper "at 11.97 m/s"); no
# player holds a jump's speed for a second.
HELD_S = 1.0


@dataclass(frozen=True)
class PlayerStats:
    track_id: int
    side: str
    on_s: float  # first to last measured frame: time on the pitch
    measured_s: float  # frames measured within that time
    distance_m: float  # pitch-replay: steps between two measured, usable frames
    distance_measured_s: float  # time those steps cover
    top_speed_mps: float | None  # highest speed held for HELD_S (pitch-replay's smoothed speed)
    peak_speed_mps: float | None  # pitch-replay's single highest smoothed speed
    sprints: int  # pitch-replay: >= 7 m/s for >= 1 s
    heatmap: list[list[int]]  # [row][col], team attacking right; frames per cell
    shots: int | None  # None: no event data
    goals: int | None
    passes: int | None
    passes_complete: int | None


def _attack_sign(periods: tuple[Period, ...], n_frames: int, side: str) -> np.ndarray:
    """+1 / -1 / 0 per frame: which way the side attacks (0 = unknown)."""
    sign = np.zeros(n_frames, dtype=np.int8)
    for p in periods:
        if p.home_attacks is None:
            continue
        home = 1 if p.home_attacks == "right" else -1
        sign[p.start_frame : p.end_frame] = home if side == "home" else -home
    return sign


def heatmap(
    x: np.ndarray, y: np.ndarray, sign: np.ndarray, length: float, width: float
) -> np.ndarray:
    """Counts per cell, turned 180 degrees where the team attacks left, so the
    team always attacks to the right. Frames with an unknown direction are
    left out rather than put on the wrong side."""
    known = sign != 0
    tx = x[known] * sign[known]
    ty = y[known] * sign[known]
    xedges = np.linspace(-length / 2, length / 2, HEAT_COLS + 1)
    yedges = np.linspace(-width / 2, width / 2, HEAT_ROWS + 1)
    # Keep positions just over a line (throw-ins, keepers behind the goal) in the edge cells.
    tx = np.clip(tx, -length / 2, length / 2)
    ty = np.clip(ty, -width / 2, width / 2)
    counts, _, _ = np.histogram2d(ty, tx, bins=(yedges, xedges))
    return counts.astype(np.int64)


def held_top_speed(speeds: pd.DataFrame, fps: float, held_s: float = HELD_S) -> pd.Series:
    """Per track: the highest speed kept for held_s without a break, i.e. the
    largest rolling minimum of pitch-replay's smoothed speed over a window of
    consecutive frames that all have a speed."""
    window = max(1, round(held_s * fps))
    out = {}
    for track, group in speeds.sort_values(["track_id", "frame"]).groupby("track_id", sort=False):
        frame = group.frame.to_numpy()
        v = group.speed_mps.to_numpy(dtype=float)
        # A gap in frames breaks the window just like a missing speed.
        series = pd.Series(np.nan, index=np.arange(frame.min(), frame.max() + 1))
        series.loc[frame] = v
        rolled = series.rolling(window, min_periods=window).min()
        best = rolled.max()
        out[int(track)] = float(best) if np.isfinite(best) else None
    return pd.Series(out, dtype=object)


def player_stats(source: MatchSource) -> list[PlayerStats]:
    clip: Clip = source.clip
    fps = clip.meta.fps
    frames = clip.frames
    players = frames.loc[frames.role.isin(["home", "away"])]
    usable = np.fromiter((clip.usable(f) for f in range(clip.meta.n_frames)), bool)

    kin = stats.track_kinematics(clip)
    steps = kin.loc[kin.speed_mps.notna()]
    distance = steps.groupby("track_id").speed_mps.agg(["sum", "count"])  # sum(speed)/fps = metres
    speeds = stats.smoothed_speed(clip)
    top = speeds.groupby("track_id").speed_mps.max()
    held = held_top_speed(speeds, fps)
    sprint_counts = stats.sprints(clip).groupby("track_id").size()

    events = source.events
    signs = {
        side: _attack_sign(source.periods, clip.meta.n_frames, side) for side in ("home", "away")
    }
    out = []
    for track_id, rows in players.groupby("track_id", sort=True):
        side = str(rows.role.iloc[0])
        measured = rows.loc[rows.observed.to_numpy() & usable[rows.frame.to_numpy()]]
        if measured.empty:
            continue
        on = (int(measured.frame.max()) - int(measured.frame.min()) + 1) / fps
        tid = int(track_id)
        heat = heatmap(
            measured.x.to_numpy(),
            measured.y.to_numpy(),
            signs[side][measured.frame.to_numpy()],
            clip.meta.pitch_length,
            clip.meta.pitch_width,
        )
        shots = goals = passes = complete = None
        if events is not None:
            mine = events.loc[events.track_id == tid]
            kind, result = mine["type"], mine["result"]
            shots = int((kind == "shot").sum())
            goals = int(((kind == "shot") & (result == "goal")).sum())
            passes = int((kind == "pass").sum())
            # Only where the provider records a pass's outcome (DFL does,
            # Metrica's files do not): unknown is not the same as failed.
            judged = (kind == "pass") & result.notna()
            complete = (
                int(((kind == "pass") & (result == "complete")).sum()) if judged.any() else None
            )
        top_speed = top.get(tid)
        held_speed = held.get(tid)
        out.append(
            PlayerStats(
                track_id=tid,
                side=side,
                on_s=round(on, 2),
                measured_s=round(len(measured) / fps, 2),
                distance_m=round(float(distance["sum"].get(tid, 0.0)) / fps, 1),
                distance_measured_s=round(float(distance["count"].get(tid, 0)) / fps, 2),
                top_speed_mps=None if held_speed is None else round(float(held_speed), 2),
                peak_speed_mps=None
                if top_speed is None or not math.isfinite(top_speed)
                else round(float(top_speed), 2),
                sprints=int(sprint_counts.get(tid, 0)),
                heatmap=heat.tolist(),
                shots=shots,
                goals=goals,
                passes=passes,
                passes_complete=complete,
            )
        )
    return out


def team_distance_km(players: list[PlayerStats], side: str) -> float:
    return sum(p.distance_m for p in players if p.side == side) / 1000


def as_frame(players: list[PlayerStats]) -> pd.DataFrame:
    return pd.DataFrame([p.__dict__ for p in players])
