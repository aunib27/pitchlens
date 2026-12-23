"""Turn a pitch-replay Clip into files the API serves without further computation.

Output layout for one match, under ``<data_dir>/<match_id>/``::

    meta.json             teams, tracks, fps, chunk layout
    series.json           per-frame team series, downsampled
    chunks/00000.json.gz  frames [0, chunk_frames), columnar
    chunks/00001.json.gz  ...

Rules carried over from pitch-replay:
- coordinates stay in metres with the origin at the centre spot;
- an unobserved position is sent with observed = 0 and never treated as measured;
- an unknown value is null, never 0.
"""

from __future__ import annotations

import gzip
import json
import math
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from pitch_replay import stats
from pitch_replay.tracking import Clip

from pitchlens import FORMAT_VERSION
from pitchlens.data.sources import MatchSource, Period, coverage, source_from_clip

DEFAULT_CHUNK_SECONDS = 10.0
DEFAULT_SERIES_HZ = 5.0
MATCH_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")


@dataclass(frozen=True)
class PreprocessResult:
    match_id: str
    folder: Path
    n_frames: int
    n_chunks: int
    direction_coverage: float  # share of frames whose attacking direction is known


def _round(values: np.ndarray, digits: int = 2) -> list:
    """Round to centimetres and turn NaN into None so JSON carries null."""
    rounded = np.round(values.astype(float), digits)
    return [None if math.isnan(v) else float(v) for v in rounded]


def _json_value(value: float | None) -> float | None:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return round(float(value), 2)


def _track_table(clip: Clip) -> list[dict]:
    """One entry per track, in a fixed order every chunk reuses."""
    first = clip.frames.drop_duplicates("track_id").sort_values("track_id")
    return [{"id": int(r.track_id), "role": str(r.role)} for r in first.itertuples(index=False)]


def _chunk(clip: Clip, track_ids: list[int], owners: pd.Series, start: int, stop: int) -> dict:
    """Columnar arrays: x[frame_offset][track_index]. Missing rows are null."""
    n, k = stop - start, len(track_ids)
    column = {tid: i for i, tid in enumerate(track_ids)}
    x = np.full((n, k), np.nan)
    y = np.full((n, k), np.nan)
    observed = np.zeros((n, k), dtype=np.int8)

    rows = clip.frames.loc[(clip.frames.frame >= start) & (clip.frames.frame < stop)]
    fi = rows.frame.to_numpy() - start
    ti = rows.track_id.map(column).to_numpy()
    x[fi, ti] = rows.x.to_numpy()
    y[fi, ti] = rows.y.to_numpy()
    observed[fi, ti] = rows.observed.to_numpy().astype(np.int8)

    usable = [clip.usable(f) for f in range(start, stop)]
    owner_ids = owners.iloc[start:stop]
    return {
        "format_version": FORMAT_VERSION,
        "start_frame": start,
        "n_frames": n,
        "x": [_round(row) for row in x],
        "y": [_round(row) for row in y],
        "observed": observed.tolist(),
        "usable": [int(u) for u in usable],
        "owner": [None if pd.isna(v) else int(v) for v in owner_ids],
    }


SERIES_COLUMNS = ("width", "length", "area", "line", "space")


def _directions_by_frame(
    clip: Clip, frames: list[int], periods: tuple[Period, ...] | None
) -> list[dict[str, int] | None]:
    """Attacking direction for each sampled frame.

    periods=None keeps pitch-replay's behaviour: one direction for the whole
    clip. With periods, each frame uses its own half's direction.
    """
    if periods is None:
        whole = stats.attack_directions(clip)
        return [whole] * len(frames)
    result: list[dict[str, int] | None] = []
    for frame in frames:
        period = next((p for p in periods if p.start_frame <= frame < p.end_frame), None)
        result.append(period.directions() if period else None)
    return result


def sampled_positions(
    clip: Clip, frames: list[int], periods: tuple[Period, ...] | None = None
) -> dict[str, np.ndarray]:
    """pitch-replay's position_series, computed only for the frames we keep.

    position_series() evaluates every frame (about 5 minutes for a full match)
    and has no frame filter, while the 5 Hz series needs one frame in five. This
    runs the same loop over the same pitch-replay helpers on the sampled frames.
    tests/test_preprocess.py checks it value for value against position_series,
    so a pitch-replay upgrade that changes those helpers fails the tests.

    The attacking direction decides which goal a team defends: it drives the
    defensive line and which player counts as the goalkeeper in team shape.
    """
    by_frame = _directions_by_frame(clip, frames, periods)
    points = stats._position_points(clip)
    out = {
        f"{r}_{c}": np.full(len(frames), np.nan) for r in ("home", "away") for c in SERIES_COLUMNS
    }
    for k, frame in enumerate(frames):
        if not clip.usable(frame):
            continue
        directions = by_frame[k]
        for role in ("home", "away"):
            team = stats._team_points(clip, frame, role, directions)
            shape = stats._shape(team)
            if shape is not None:
                out[f"{role}_width"][k] = shape["width_m"]
                out[f"{role}_length"][k] = shape["length_m"]
                out[f"{role}_area"][k] = shape["area_m2"]
            line = stats._line(clip, frame, team, directions[role] if directions else None)
            if line is not None:
                out[f"{role}_line"][k] = line["height_m"]
        control = stats._control(
            clip, frame, 1.0, [points.get((frame, r), np.empty((0, 2))) for r in ("home", "away")]
        )
        if control is not None:
            out["home_space"][k] = control[1]["home"]
            out["away_space"][k] = control[1]["away"]
    return out


def _series(clip: Clip, owner_roles: pd.Series, step: int, periods: tuple[Period, ...]) -> dict:
    frames = list(range(0, clip.meta.n_frames, step))
    values = sampled_positions(clip, frames, periods)
    result: dict = {
        "format_version": FORMAT_VERSION,
        "step_frames": step,
        "frames": frames,
        "possession": [
            None if pd.isna(owner_roles.iloc[f]) else str(owner_roles.iloc[f]) for f in frames
        ],
    }
    for key, column in values.items():
        result[key] = [_json_value(v) for v in column]
    return result


def _meta(
    clip: Clip,
    match_id: str,
    title: str,
    tracks: list[dict],
    chunk_frames: int,
    n_chunks: int,
    periods: tuple[Period, ...],
) -> dict:
    m = clip.meta
    return {
        "format_version": FORMAT_VERSION,
        "id": match_id,
        "title": title,
        "source": m.source,
        "fps": m.fps,
        "n_frames": m.n_frames,
        "duration_s": round(m.n_frames / m.fps, 3) if m.fps else 0.0,
        "pitch": {"length": m.pitch_length, "width": m.pitch_width},
        "home": {"name": m.home.name, "colour": m.home.colour},
        "away": {"name": m.away.name, "colour": m.away.colour},
        "home_attacks": m.home_attacks,
        "periods": [
            {
                "id": p.id,
                "start_frame": p.start_frame,
                "end_frame": p.end_frame,
                "home_attacks": p.home_attacks,
                "direction_source": p.direction_source,
            }
            for p in periods
        ],
        "tracks": tracks,
        "chunk_frames": chunk_frames,
        "n_chunks": n_chunks,
    }


def preprocess_clip(
    clip: Clip,
    data_dir: Path,
    match_id: str,
    title: str | None = None,
    chunk_seconds: float = DEFAULT_CHUNK_SECONDS,
    series_hz: float = DEFAULT_SERIES_HZ,
) -> PreprocessResult:
    """A clip with no period information is treated as one period."""
    return preprocess_source(
        source_from_clip(clip), data_dir, match_id, title, chunk_seconds, series_hz
    )


def preprocess_source(
    source: MatchSource,
    data_dir: Path,
    match_id: str,
    title: str | None = None,
    chunk_seconds: float = DEFAULT_CHUNK_SECONDS,
    series_hz: float = DEFAULT_SERIES_HZ,
) -> PreprocessResult:
    """Write one match's serving files. Replaces any previous output atomically."""
    clip, periods = source.clip, source.periods
    if not MATCH_ID_PATTERN.fullmatch(match_id):
        raise ValueError("match_id must be lowercase letters, digits and hyphens")
    if chunk_seconds <= 0 or series_hz <= 0:
        raise ValueError("chunk_seconds and series_hz must be positive")

    fps = clip.meta.fps
    chunk_frames = max(1, round(chunk_seconds * fps))
    step = max(1, round(fps / series_hz))
    n_frames = clip.meta.n_frames
    n_chunks = math.ceil(n_frames / chunk_frames) if n_frames else 0

    tracks = _track_table(clip)
    track_ids = [t["id"] for t in tracks]
    owners = stats.possession(clip)

    data_dir = Path(data_dir)
    final = data_dir / match_id
    staging = data_dir / f".{match_id}.tmp"
    shutil.rmtree(staging, ignore_errors=True)
    (staging / "chunks").mkdir(parents=True)

    for i in range(n_chunks):
        start = i * chunk_frames
        stop = min(start + chunk_frames, n_frames)
        payload = _chunk(clip, track_ids, owners.owner_track_id, start, stop)
        raw = json.dumps(payload, separators=(",", ":")).encode()
        (staging / "chunks" / f"{i:05d}.json.gz").write_bytes(gzip.compress(raw, 6))

    series = _series(clip, owners.owner_role, step, periods)
    (staging / "series.json").write_text(json.dumps(series, separators=(",", ":")))
    meta = _meta(clip, match_id, title or clip.meta.source, tracks, chunk_frames, n_chunks, periods)
    (staging / "meta.json").write_text(json.dumps(meta, indent=2))

    # Swap in the new folder only once everything was written.
    shutil.rmtree(final, ignore_errors=True)
    staging.rename(final)
    return PreprocessResult(match_id, final, n_frames, n_chunks, coverage(periods, n_frames))
