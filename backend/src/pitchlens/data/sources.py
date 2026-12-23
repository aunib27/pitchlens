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
import re
import tempfile
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from pitch_replay import __version__ as PITCH_REPLAY_VERSION
from pitch_replay import importers, stats
from pitch_replay.tracking import Clip, frame_range, load_clip, save_clip

from pitchlens.data import events as events_mod

log = logging.getLogger(__name__)

Direction = Literal["left", "right"]
DirectionSource = Literal["provider", "inferred"]

# Bump when the cached output of load_match changes shape or meaning.
SOURCES_VERSION = 7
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
class MatchInfo:
    """What the provider says about the match. None = not published.

    Metrica's sample data is anonymised, so everything stays None there;
    nothing is filled in from elsewhere.
    """

    provider: str | None = None
    date: str | None = None  # ISO 8601 kickoff time as published, with offset
    matchday: int | None = None
    home_score: int | None = None
    away_score: int | None = None


@dataclass(frozen=True)
class PlayerInfo:
    """A tracked player as the provider names them. None = not published
    (Metrica's sample data is anonymised: shirt numbers only)."""

    track_id: int
    name: str | None
    jersey: int | None
    # From the provider's line-up: True = listed as goalkeeper, False = the
    # team's positions are listed and this player is not one, None = the
    # provider lists no positions (Metrica's CSV games).
    goalkeeper: bool | None = None


@dataclass(frozen=True)
class EventsInfo:
    source: str
    count: int
    dropped: int  # outside every period: tagging errors in the source
    outside_window: int = 0  # before or after the imported window
    relabelled: int = 0  # labelled with one period, timed in another (corrected)


@dataclass(frozen=True)
class MatchSource:
    clip: Clip
    periods: tuple[Period, ...]
    info: MatchInfo = MatchInfo()
    players: tuple[PlayerInfo, ...] = ()
    events: pd.DataFrame | None = None  # events.EVENT_COLUMNS; None = no event data
    events_info: EventsInfo | None = None


def _as_int(value) -> int | None:
    """A plain int, whatever the parser handed over (kloppy's EPTS reader
    gives lxml IntElement objects, which JSON cannot write), or None."""
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def info_from_kloppy(dataset, provider: str) -> MatchInfo:
    m = dataset.metadata
    date = getattr(m, "date", None)
    score = getattr(m, "score", None)
    home = _as_int(score.home) if score is not None else None
    away = _as_int(score.away) if score is not None else None
    return MatchInfo(
        provider=provider,
        date=date.isoformat() if isinstance(date, datetime) else None,
        matchday=_as_int(getattr(m, "game_week", None)),
        # Both or neither: half a score is not a score.
        home_score=home if away is not None else None,
        away_score=away if home is not None else None,
    )


# ---------------------------------------------------------------- directions


def _is_goalkeeper(player) -> bool | None:
    position = getattr(player, "starting_position", None)
    name = getattr(position, "name", None)
    if name is None or name == "Unknown":
        return None
    return name == "Goalkeeper"


def players_from_kloppy(dataset, ids: dict[str, int]) -> tuple[PlayerInfo, ...]:
    out = []
    for team in dataset.metadata.teams:
        # A team whose line-up lists positions says who is not a keeper too.
        listed = any(_is_goalkeeper(p) is not None for p in team.players)
        for player in team.players:
            if player.player_id in ids:
                keeper = _is_goalkeeper(player)
                if keeper is None and listed:
                    keeper = False
                name = (player.name or "").strip() or None
                if name and re.fullmatch(r"(?i)player\s*\d+", name):
                    name = None  # an anonymised placeholder ("Player 11"), not a name
                out.append(
                    PlayerInfo(ids[player.player_id], name, _as_int(player.jersey_no), keeper)
                )
    return tuple(sorted(out, key=lambda p: p.track_id))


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


def period_spans(
    dataset, clip: Clip, start_s: float = 0.0, end_s: float | None = None
) -> list[tuple[int, int, int]]:
    """(period id, first frame, last frame + 1) of each period in clip frames.

    Uses the same match clock as pitch-replay's clip_from_kloppy: a record's
    time is its period-relative timestamp plus its period's start, so a
    record's period and its frame number can never disagree. A period spans
    its own records only: Metrica's start one frame after the declared start
    timestamp, and DFL's leave the half-time interval out entirely.
    """
    records = dataset.records
    fps = clip.meta.fps
    n = clip.meta.n_frames
    if not records or n == 0:
        return []

    def seconds(value) -> float:
        return value.total_seconds() if hasattr(value, "total_seconds") else float(value or 0)

    first = records[0]
    origin = seconds(first.timestamp) + seconds(first.period.start_timestamp)
    window_start, _ = frame_range(None, fps, start_s, end_s)
    bounds: dict[int, list[int]] = {}
    for record in records:
        t = seconds(record.timestamp) + seconds(record.period.start_timestamp)
        frame = round((t - origin) * fps) - window_start
        span = bounds.setdefault(record.period.id, [frame, frame])
        span[1] = frame
    spans = []
    for pid, (lo, hi) in sorted(bounds.items()):
        lo, hi = max(0, lo), min(n, hi + 1)
        if hi > lo:
            spans.append((pid, lo, hi))
    return spans


def remove_breaks(
    clip: Clip, spans: list[tuple[int, int, int]]
) -> tuple[Clip, list[tuple[int, int, int]]]:
    """Drop frames outside every period (half-time, pre-match) and close the gaps.

    The half-time interval holds no players, so leaving it in puts ~15 empty
    minutes in the middle of the replay. A clip with no gaps comes back as is.
    """
    n = clip.meta.n_frames
    if not spans or (
        spans[0][1] == 0
        and spans[-1][2] == n
        and all(a[2] == b[1] for a, b in zip(spans, spans[1:], strict=False))
    ):
        return clip, spans
    mapping = np.full(n, -1, dtype=np.int64)
    new_spans, offset = [], 0
    for pid, lo, hi in spans:
        mapping[lo:hi] = np.arange(offset, offset + hi - lo)
        new_spans.append((pid, offset, offset + hi - lo))
        offset += hi - lo

    def remap(table):
        new = mapping[table.frame.to_numpy()]
        kept = table.loc[new >= 0].copy()
        kept["frame"] = new[new >= 0]
        return kept.reset_index(drop=True)

    frames = remap(clip.frames)
    frames["t"] = frames["frame"] / clip.meta.fps
    segments = []
    for seg in clip.meta.segments:  # inclusive bounds
        inside = mapping[seg.start_frame : seg.end_frame + 1]
        inside = inside[inside >= 0]
        if len(inside):
            segments.append(
                dataclasses.replace(seg, start_frame=int(inside[0]), end_frame=int(inside[-1]))
            )
    meta = dataclasses.replace(clip.meta, n_frames=offset, segments=segments)
    view = remap(clip.view) if clip.view is not None else None
    return Clip(meta, frames, view), new_spans


def periods_from_kloppy(
    dataset, clip: Clip, start_s: float = 0.0, end_s: float | None = None
) -> tuple[Clip, tuple[Period, ...]]:
    """The clip without breaks between periods, and its periods with directions."""
    spans = period_spans(dataset, clip, start_s, end_s)
    clip, spans = remove_breaks(clip, spans)
    orientation = dataset.metadata.orientation.name
    may_infer = orientation not in DECLARING_ORIENTATIONS
    periods = tuple(
        resolve_period(clip, pid, lo, hi, provider_direction(orientation, pid), may_infer)
        for pid, lo, hi in spans
    )
    return clip, periods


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


def _load_events(provider, match_id, tracking, clip, timeline, ids, raw_cache):
    """The match's event data on the clip's timeline, or None if the provider
    publishes none. A failed download raises: a match should not quietly lose
    its events because a server was down."""
    from kloppy.config import config_context

    length, width = clip.meta.pitch_length, clip.meta.pitch_width
    if provider == "sportec":
        from kloppy import sportec

        with config_context("cache", str(raw_cache)):
            dataset = sportec.load_open_event_data(match_id=match_id)
        pitch = events_mod.Pitch.from_kloppy(dataset.metadata, length, width)
        return events_mod.kloppy_events(dataset, timeline, ids, pitch)
    if provider == "metrica" and match_id in events_mod.METRICA_EVENTS_URL:
        url = events_mod.METRICA_EVENTS_URL[match_id]
        raw = events_mod.download(url, raw_cache)
        # Same 0-1 system as Metrica's tracking, so use tracking's declaration.
        pitch = events_mod.Pitch.from_kloppy(tracking.metadata, length, width)
        names = {team.name: events_mod._ground(team) for team in tracking.metadata.teams}
        return events_mod.metrica_events(
            raw,
            "json" if url.endswith(".json") else "csv",
            timeline,
            tracking.records[0].frame_id,
            ids,
            pitch,
            names,
        )
    return None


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
    n_source = clip.meta.n_frames
    old_spans = period_spans(dataset, clip, start_s, end_s)
    clip, periods = periods_from_kloppy(dataset, clip, start_s, end_s)
    info = info_from_kloppy(dataset, provider)
    ids = events_mod.track_ids(dataset, start_s, end_s)
    players = players_from_kloppy(dataset, ids)
    timeline = events_mod.Timeline.from_tracking(
        dataset,
        n_source,
        old_spans,
        [(p.id, p.start_frame, p.end_frame) for p in periods],
        start_s,
        end_s,
    )
    table = _load_events(provider, match_id, dataset, clip, timeline, ids, raw_cache)
    del dataset  # the largest object in memory; free it before preprocessing
    events, events_info = None, None
    if table is not None:
        events = table.frame()
        events_info = EventsInfo(
            table.source, len(events), table.dropped, table.outside_window, table.relabelled
        )
        if table.dropped:
            log.warning(
                "%s %s: %d events outside every period dropped, e.g. %s",
                provider,
                match_id,
                table.dropped,
                "; ".join(table.examples),
            )
    source = MatchSource(clip, periods, info, players, events, events_info)
    _write_cached(source, root, key)
    return source


def _write_cached(source: MatchSource, root: Path, key: str) -> None:
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{key}.", dir=root) as tmp:
        staged = Path(tmp) / "match"
        save_clip(source.clip, staged)
        periods = [dataclasses.asdict(p) for p in source.periods]
        (staged / "periods.json").write_text(json.dumps(periods, indent=2))
        (staged / "info.json").write_text(json.dumps(dataclasses.asdict(source.info), indent=2))
        (staged / "players.json").write_text(
            json.dumps([dataclasses.asdict(p) for p in source.players], indent=2)
        )
        if source.events is not None and source.events_info is not None:
            source.events.to_parquet(staged / "events.parquet", index=False)
            (staged / "events_info.json").write_text(
                json.dumps(dataclasses.asdict(source.events_info), indent=2)
            )
        # Only complete entries become visible. If another run already
        # published the same immutable entry, keep that one.
        with contextlib.suppress(OSError):
            staged.rename(root / key)


def _read_cached(folder: Path) -> MatchSource:
    clip = load_clip(folder)
    periods = tuple(Period(**p) for p in json.loads((folder / "periods.json").read_text()))
    info = MatchInfo(**json.loads((folder / "info.json").read_text()))
    players = tuple(PlayerInfo(**p) for p in json.loads((folder / "players.json").read_text()))
    events, events_info = None, None
    if (folder / "events.parquet").is_file():
        events = pd.read_parquet(folder / "events.parquet")
        events_info = EventsInfo(**json.loads((folder / "events_info.json").read_text()))
    return MatchSource(clip, periods, info, players, events, events_info)


def coverage(periods: tuple[Period, ...], n_frames: int) -> float:
    """Share of frames whose direction is known; for logs and reports."""
    if n_frames == 0:
        return math.nan
    known = sum(p.end_frame - p.start_frame for p in periods if p.home_attacks)
    return float(np.clip(known / n_frames, 0, 1))
