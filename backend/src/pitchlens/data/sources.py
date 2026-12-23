"""Load a match once and return its Clip together with its periods (halves).

pitch-replay's Clip stores one attacking direction for the whole clip. Teams
change ends at half time, so for a full match that direction is unknown, and
every direction-dependent measurement (defensive line, goalkeeper exclusion
from team shape) disappears. This module keeps the per-period information:

    load_match("metrica", "1")  ->  MatchSource(clip, periods)

Each period gets a direction from, in order of trust:

1. the provider's metadata, unless the players' positions contradict it;
2. pitch-replay's own strict inference, run on that period alone;
3. nothing: the direction is unknown (None), never guessed.

New providers plug in here; the rest of the pipeline only sees MatchSource.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import math
import os
import tempfile
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Literal

import numpy as np
from pitch_replay import __version__ as PITCH_REPLAY_VERSION
from pitch_replay import importers, stats
from pitch_replay.tracking import Clip, frame_range, load_clip, save_clip

log = logging.getLogger(__name__)

Direction = Literal["left", "right"]
DirectionSource = Literal["provider", "inferred"]

# Bump when the cached output of load_match changes shape or meaning.
SOURCES_VERSION = 2
# Teams must be at least this far apart (median, metres) for positions to
# confirm or contradict a direction. pitch-replay uses the same threshold.
MIN_SEPARATION_M = 3.0
# metrica: Metrica Sports sample data. sportec: DFL / Bundesliga (IDSSE dataset).
# skillcorner: currently broken upstream (files moved to Git LFS).
PROVIDERS = ("metrica", "sportec", "skillcorner")
FRAME_RATES = {"metrica": 25, "sportec": 25, "skillcorner": 10}


@dataclass(frozen=True)
class Period:
    id: int
    start_frame: int  # inclusive, in clip frame numbers
    end_frame: int  # exclusive
    home_attacks: Direction | None
    direction_source: DirectionSource | None

    def directions(self) -> dict[str, int] | None:
        """In pitch-replay's form: +1 attacks towards +x (right)."""
        if self.home_attacks is None:
            return None
        sign = 1 if self.home_attacks == "right" else -1
        return {"home": sign, "away": -sign}


@dataclass(frozen=True)
class MatchSource:
    clip: Clip
    periods: tuple[Period, ...]


# ---------------------------------------------------------------- directions


def provider_direction(orientation: str, period_id: int) -> Direction | None:
    """Home team's direction in one period, from kloppy's Orientation name.

    Mirrors the rule in pitch-replay's clip_from_kloppy, so both always agree.
    kloppy: HOME_AWAY = home attacks left-to-right in the first period.
    Penalty shoot-outs (period 5) have no direction.
    """
    if orientation in ("STATIC_HOME_AWAY", "STATIC_AWAY_HOME"):
        if period_id == 5:
            return None
        return "right" if orientation == "STATIC_HOME_AWAY" else "left"
    if orientation in ("HOME_AWAY", "AWAY_HOME") and period_id in (1, 2, 3, 4):
        right = (orientation == "HOME_AWAY") == (period_id % 2 == 1)
        return "right" if right else "left"
    return None


def sub_clip(clip: Clip, start: int, stop: int) -> Clip:
    """Frames [start, stop) as their own Clip, renumbered from 0."""
    frames = clip.frames.loc[(clip.frames.frame >= start) & (clip.frames.frame < stop)].copy()
    frames["frame"] -= start
    frames["t"] = frames["frame"] / clip.meta.fps
    # pitch-replay segments are inclusive at both ends.
    segments = [
        dataclasses.replace(
            s,
            start_frame=max(s.start_frame, start) - start,
            end_frame=min(s.end_frame, stop - 1) - start,
        )
        for s in clip.meta.segments
        if s.start_frame < stop and s.end_frame >= start
    ]
    meta = dataclasses.replace(
        clip.meta, n_frames=stop - start, home_attacks=None, segments=segments
    )
    view = None
    if clip.view is not None:
        # Keep the camera footprint: without it a video clip's coverage is unknown.
        view = clip.view.loc[(clip.view.frame >= start) & (clip.view.frame < stop)].copy()
        view["frame"] -= start
        view = view.reset_index(drop=True)
    return Clip(meta, frames.reset_index(drop=True), view)


def position_direction(clip: Clip) -> Direction | None:
    """Direction suggested by where the teams stand, or None if unclear.

    A team defending the left goal stands, on average, left of its opponent.
    This is a cross-check only: it is looser than pitch-replay's inference.
    """
    rows = stats._usable_rows(clip)
    rows = rows.loc[rows.role.isin(["home", "away"])]
    means = rows.groupby(["frame", "role"]).x.agg(["mean", "count"])
    valid = means["mean"].where(means["count"] >= 4).unstack("role")
    if not {"home", "away"} <= set(valid.columns):
        return None
    gap = (valid.home - valid.away).dropna()
    if gap.empty or abs(gap.median()) < MIN_SEPARATION_M:
        return None
    return "right" if gap.median() < 0 else "left"


def strict_direction(clip: Clip) -> Direction | None:
    """pitch-replay's own inference: every 10 s window must agree."""
    directions = stats.attack_directions(clip)
    if not directions:
        return None
    return "right" if directions["home"] > 0 else "left"


# Orientations that state each period's direction. Under them, a period with
# no direction (a penalty shoot-out) has none by definition: do not infer one.
DECLARING_ORIENTATIONS = ("HOME_AWAY", "AWAY_HOME", "STATIC_HOME_AWAY", "STATIC_AWAY_HOME")


def resolve_period(
    clip: Clip,
    period_id: int,
    start: int,
    stop: int,
    declared: Direction | None,
    may_infer: bool = True,
) -> Period:
    """Pick a period's direction. may_infer=False when the provider states
    that this period has no direction, as opposed to not saying anything."""
    part = sub_clip(clip, start, stop)
    if declared is not None:
        seen = position_direction(part)
        if seen is None or seen == declared:
            return Period(period_id, start, stop, declared, "provider")
        log.warning(
            "period %s: provider says home attacks %s, positions say %s; direction left unknown",
            period_id,
            declared,
            seen,
        )
        return Period(period_id, start, stop, None, None)
    if not may_infer:
        return Period(period_id, start, stop, None, None)
    inferred = strict_direction(part)
    return Period(period_id, start, stop, inferred, "inferred" if inferred else None)


# ------------------------------------------------------------------ sources


def source_from_clip(clip: Clip) -> MatchSource:
    """A clip with no period information: one period over the whole clip."""
    period = resolve_period(clip, 1, 0, clip.meta.n_frames, clip.meta.home_attacks)
    return MatchSource(clip, (period,))


def periods_from_kloppy(
    dataset, clip: Clip, start_s: float = 0.0, end_s: float | None = None
) -> tuple[Period, ...]:
    """Map kloppy periods onto the clip's frame numbers, then resolve directions.

    Uses the same match clock as pitch-replay's clip_from_kloppy: a record's
    time is its period-relative timestamp plus its period's start, so a
    record's period and its frame number can never disagree.
    """
    records = dataset.records
    fps = clip.meta.fps
    n = clip.meta.n_frames
    if not records or n == 0:
        return ()

    def seconds(value) -> float:
        return value.total_seconds() if hasattr(value, "total_seconds") else float(value or 0)

    first = records[0]
    origin = seconds(first.timestamp) + seconds(first.period.start_timestamp)
    window_start, _ = frame_range(None, fps, start_s, end_s)
    orientation = dataset.metadata.orientation.name

    # A period begins at its first record, not at its declared start time:
    # Metrica's records begin one frame after the period's start timestamp,
    # which would put the last frame of a half into the next one.
    first_frame: dict[int, int] = {}
    for record in records:
        pid = record.period.id
        if pid not in first_frame:
            t = seconds(record.timestamp) + seconds(record.period.start_timestamp)
            first_frame[pid] = round((t - origin) * fps) - window_start
    starts = [(pid, max(0, frame)) for pid, frame in sorted(first_frame.items())]
    periods = []
    for i, (pid, start) in enumerate(starts):
        stop = starts[i + 1][1] if i + 1 < len(starts) else n
        start, stop = min(start, n), min(stop, n)
        if stop > start:
            declared = provider_direction(orientation, pid)
            may_infer = orientation not in DECLARING_ORIENTATIONS
            periods.append(resolve_period(clip, pid, start, stop, declared, may_infer))
    return tuple(periods)


def cache_root() -> Path:
    override = os.environ.get("PITCHLENS_CACHE")
    return Path(override) if override else Path.home() / ".cache" / "pitchlens"


def _load_kloppy(
    provider: str, match_id: str, start_s: float, end_s: float | None, raw_cache: Path
):
    from kloppy import metrica, skillcorner, sportec
    from kloppy.config import config_context

    # Load one extra frame, as pitch-replay does: timestamps can start at 1/fps.
    _, stop = frame_range(None, FRAME_RATES[provider], start_s, end_s)
    limit = stop + 1 if stop is not None else None
    with config_context("cache", str(raw_cache)):
        if provider == "metrica":
            return metrica.load_open_data(match_id=match_id, limit=limit)
        if provider == "sportec":
            # only_alive=False keeps every frame, ball in play or not: a replay
            # shows the whole match, not only the live-ball moments.
            return sportec.load_open_tracking_data(match_id=match_id, limit=limit, only_alive=False)
        dataset = skillcorner.load_open_data(
            match_id=match_id, limit=limit, include_empty_frames=True
        )
        # kloppy drops SkillCorner's detected/extrapolated flags; pitch-replay
        # restores them from the raw file it just downloaded.
        importers._restore_skillcorner_visibility(dataset, raw_cache)
        return dataset


def load_match(
    provider: str, match_id: str | int, start_s: float = 0.0, end_s: float | None = None
) -> MatchSource:
    """Read an open-data match once; cached, so a re-run is fast."""
    if provider not in PROVIDERS:
        raise ValueError(f"provider must be one of {', '.join(PROVIDERS)}")
    match_id = str(match_id)
    frame_range(None, 1, start_s, end_s)  # validates the window
    key = sha256(
        f"{SOURCES_VERSION}:{PITCH_REPLAY_VERSION}:{provider}:{match_id}:{start_s}:{end_s}".encode()
    ).hexdigest()[:24]
    root = cache_root()
    cached = root / key
    if (cached / "periods.json").is_file():
        return _read_cached(cached)

    raw_cache = root / "raw" / provider / sha256(match_id.encode()).hexdigest()[:24]
    dataset = _load_kloppy(provider, match_id, start_s, end_s, raw_cache)
    clip = importers.clip_from_kloppy(dataset, start_s, end_s)
    periods = periods_from_kloppy(dataset, clip, start_s, end_s)
    del dataset  # the largest object in memory; free it before preprocessing
    source = MatchSource(clip, periods)
    _write_cached(source, root, key)
    return source


def _write_cached(source: MatchSource, root: Path, key: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{key}.", dir=root) as tmp:
        staged = Path(tmp) / "match"
        save_clip(source.clip, staged)
        periods = [dataclasses.asdict(p) for p in source.periods]
        (staged / "periods.json").write_text(json.dumps(periods, indent=2))
        # Only complete entries become visible. If another run already
        # published the same immutable entry, keep that one.
        with contextlib.suppress(OSError):
            staged.rename(root / key)


def _read_cached(folder: Path) -> MatchSource:
    clip = load_clip(folder)
    periods = tuple(Period(**p) for p in json.loads((folder / "periods.json").read_text()))
    return MatchSource(clip, periods)


def coverage(periods: tuple[Period, ...], n_frames: int) -> float:
    """Share of frames whose direction is known; for logs and reports."""
    if n_frames == 0:
        return math.nan
    known = sum(p.end_frame - p.start_frame for p in periods if p.home_attacks)
    return float(np.clip(known / n_frames, 0, 1))
