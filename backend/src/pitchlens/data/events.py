"""Match events (passes, shots, cards, ...) on the replay's own timeline.

Event data comes from a different file than tracking, often made by people
tagging video. To be drawn on the replay, every event has to be put into the
tracking clip's terms:

- time: the clip frame it happened in. Tracking and event files count time
  the same way (seconds since the start of each period), but pitchlens has cut
  the half-time break out of the clip, so frames are mapped period by period;
- place: metres from the centre spot. Each file declares its own coordinate
  system (DFL's events start at a corner, its tracking at the centre spot), and
  both are converted with pitch-replay's own rule;
- player: the clip's track id, which pitch-replay gives out in order of
  first appearance in the tracking file.

Nothing is guessed: an event whose time falls outside every period is dropped
and counted, an unknown player or position stays None.

    timeline = Timeline.from_tracking(dataset, n_frames, old_spans, new_spans, ...)
    events = sportec_events(event_dataset, timeline, track_ids, pitch)
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import urllib.request
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
from pitch_replay.tracking import frame_range

# One row per event. x/y and end_x/end_y in metres from the centre spot, in the
# same orientation as the tracking clip. team: "home" / "away" / None.
EVENT_COLUMNS = [
    "frame",
    "period",
    "team",
    "type",
    "result",
    "track_id",
    "player",
    "x",
    "y",
    "end_x",
    "end_y",
]
# An event a little outside its period's tracking (a kick-off tagged at 0.00 s
# while tracking starts at 0.04 s) is snapped to the period's first or last
# frame. Further out than this, it is dropped.
SNAP_S = 1.0

METRICA_EVENTS_URL = {
    "1": "https://raw.githubusercontent.com/metrica-sports/sample-data/master/data/Sample_Game_1/Sample_Game_1_RawEventsData.csv",
    "2": "https://raw.githubusercontent.com/metrica-sports/sample-data/master/data/Sample_Game_2/Sample_Game_2_RawEventsData.csv",
    "3": "https://raw.githubusercontent.com/metrica-sports/sample-data/master/data/Sample_Game_3/Sample_Game_3_events.json",
}


def _seconds(value) -> float:
    return value.total_seconds() if hasattr(value, "total_seconds") else float(value or 0)


@dataclass(frozen=True)
class Timeline:
    """Maps (period, seconds since that period's start) to a clip frame.

    Built from the tracking file, with the spans of each period before and
    after the half-time break was removed (see sources.remove_breaks).
    """

    fps: float
    origin: float  # match clock of the first tracking record
    window_start: int  # first source frame kept (start_s of the import)
    n_source: int  # frames in the clip before breaks were removed
    period_start: dict[int, float]  # tracking period start on the match clock
    old_spans: dict[int, tuple[int, int]]
    new_spans: dict[int, tuple[int, int]]
    # A window cut out of the match (start_s / end_s): events beyond it are
    # expected. For a whole match there is no "beyond": they are dropped.
    partial: bool = False

    @classmethod
    def from_tracking(
        cls,
        dataset,
        n_source: int,
        old_spans: Iterable[tuple[int, int, int]],
        new_spans: Iterable[tuple[int, int, int]],
        start_s: float = 0.0,
        end_s: float | None = None,
    ) -> Timeline:
        fps = float(dataset.metadata.frame_rate or 25.0)
        records = dataset.records
        first = records[0] if records else None
        origin = (
            _seconds(first.timestamp) + _seconds(first.period.start_timestamp) if first else 0.0
        )
        window_start, _ = frame_range(None, fps, start_s, end_s)
        return cls(
            fps=fps,
            origin=origin,
            window_start=window_start,
            n_source=n_source,
            period_start={p.id: _seconds(p.start_timestamp) for p in dataset.metadata.periods},
            old_spans={pid: (lo, hi) for pid, lo, hi in old_spans},
            new_spans={pid: (lo, hi) for pid, lo, hi in new_spans},
            partial=start_s > 0 or end_s is not None,
        )

    def frame(self, period: int, seconds: float) -> int | None | str:
        """Clip frame of a moment, "window" if the import window leaves it
        out, or None if it falls outside its period (a tagging error)."""
        if period not in self.period_start:
            return None
        return self.frame_at_clock(period, seconds + self.period_start[period])

    def frame_at_clock(self, period: int, clock: float) -> int | None | str:
        """As frame(), from a time on the match clock (seconds)."""
        source = round((clock - self.origin) * self.fps) - self.window_start
        if source < 0 or source >= self.n_source:
            if not self.partial:
                # Up to SNAP_S past the last frame is the final whistle.
                return self._snap(period, source)
            return "window"
        if period not in self.old_spans:
            return "window" if not self.old_spans else None
        return self._snap(period, source)

    def _snap(self, period: int, source: int) -> int | None:
        if period not in self.old_spans:
            return None
        lo, hi = self.old_spans[period]
        new_lo, new_hi = self.new_spans[period]
        snap = round(SNAP_S * self.fps)
        if not lo - snap <= source < hi + snap:
            return None
        return min(max(new_lo + source - lo, new_lo), new_hi - 1)


@dataclass(frozen=True)
class Pitch:
    """A coordinate system as kloppy declares it, and the pitch in metres."""

    x_min: float
    x_max: float
    y_min: float
    y_max: float
    flip_y: bool
    length: float
    width: float

    @classmethod
    def from_kloppy(cls, metadata, length: float, width: float) -> Pitch:
        from kloppy.domain import VerticalOrientation

        dims = metadata.pitch_dimensions
        return cls(
            float(dims.x_dim.min),
            float(dims.x_dim.max),
            float(dims.y_dim.min),
            float(dims.y_dim.max),
            metadata.coordinate_system.vertical_orientation == VerticalOrientation.BOTTOM_TO_TOP,
            length,
            width,
        )

    def metres(self, x, y) -> tuple[float | None, float | None]:
        """pitch-replay's rule (importers.clip_from_kloppy), so events and
        tracking end up in the same place."""
        try:
            x, y = float(x), float(y)
        except (TypeError, ValueError):
            return None, None
        if not (math.isfinite(x) and math.isfinite(y)):
            return None, None
        mx = (x - self.x_min) / (self.x_max - self.x_min) * self.length - self.length / 2
        my = (y - self.y_min) / (self.y_max - self.y_min) * self.width - self.width / 2
        return round(mx, 2), round(-my if self.flip_y else my, 2)


@dataclass
class EventTable:
    """Events in clip terms, and how many were left out and why."""

    rows: list[dict] = field(default_factory=list)
    dropped: int = 0  # outside every period: a tagging error in the source
    outside_window: int = 0  # before or after the imported window
    relabelled: int = 0  # labelled with one period, timed in another
    source: str = ""

    examples: list[str] = field(default_factory=list)  # a few dropped events, for logs

    def add(self, timeline: Timeline, period: int, seconds: float, **row) -> bool:
        """True if the event was kept."""
        return self._place(timeline.frame(period, seconds), period, f"{seconds:.2f} s", row)

    def add_at_clock(self, timeline: Timeline, period: int, clock: float, **row) -> bool:
        return self._place(
            timeline.frame_at_clock(period, clock), period, f"clock {clock:.2f} s", row
        )

    def _place(self, frame, period: int, when: str, row: dict) -> bool:
        if frame == "window":
            self.outside_window += 1
            return False
        if frame is None:
            self.dropped += 1
            if len(self.examples) < 8:
                self.examples.append(f"{row.get('type')} in period {period} at {when}")
            return False
        self.rows.append({"frame": frame, "period": period, **row})
        return True

    def frame(self) -> pd.DataFrame:
        df = pd.DataFrame(self.rows, columns=EVENT_COLUMNS)
        return df.sort_values(["frame"], kind="stable").reset_index(drop=True)


def track_ids(dataset, start_s: float = 0.0, end_s: float | None = None) -> dict[str, int]:
    """kloppy player_id -> the clip's track id.

    pitch-replay numbers players 1, 2, ... in order of first appearance in
    the records it reads; this repeats its loop exactly.
    """
    fps = float(dataset.metadata.frame_rate or 25.0)
    records = list(dataset.records)
    if not records:
        return {}

    def clock(record) -> float:
        return _seconds(record.timestamp) + _seconds(record.period.start_timestamp)

    origin = clock(records[0])
    available = round((clock(records[-1]) - origin) * fps) + 1
    _, stop = frame_range(available, fps, start_s, end_s)
    ids: dict[str, int] = {}
    for record in records:
        if round((clock(record) - origin) * fps) >= stop:
            break
        for player in record.players_data:
            if player.player_id not in ids:
                ids[player.player_id] = len(ids) + 1
    return ids


def _ground(team) -> str | None:
    from kloppy.domain import Ground

    if team is None:
        return None
    return {Ground.HOME: "home", Ground.AWAY: "away"}.get(team.ground)


# ------------------------------------------------------------------ DFL


_KLOPPY_RESULTS = {"OWN_GOAL": "own_goal"}


def _kloppy_type_result(event) -> tuple[str, str | None]:
    kind = event.event_type.name.lower()
    if kind == "card":
        card = getattr(event, "card_type", None)
        names = {"FIRST_YELLOW": "yellow", "SECOND_YELLOW": "second_yellow", "RED": "red"}
        return kind, names.get(card.name) if card is not None else None
    result = getattr(event, "result", None)
    if result is None:
        return kind, None
    name = result.name
    return kind, _KLOPPY_RESULTS.get(name, name.lower())


def _clock(value) -> float | None:
    """A period boundary as seconds: kloppy gives DFL's as datetimes."""
    if value is None:
        return None
    if hasattr(value, "timestamp") and not hasattr(value, "total_seconds"):
        return float(value.timestamp())
    return _seconds(value)


def true_period(event, bounds: dict[int, tuple[float, float]]) -> tuple[int, float]:
    """The period an event's own time falls in, and its time in that period.

    DFL labels some events with the wrong half: kloppy then gives a time of
    -3500 s in the second half, which is the first half. The event's clock
    time is kept; only a label that contradicts it is corrected. An event
    timed in the break between two periods (a half-time substitution) goes
    to the start of the next one.
    """
    pid, t = event.period.id, _seconds(event.timestamp)
    if pid not in bounds:
        return pid, t
    start, end = bounds[pid]
    at = start + t
    if start <= at <= end:
        return pid, t
    for other, (lo, hi) in bounds.items():
        if lo <= at <= hi:
            return other, at - lo
    ordered = sorted(bounds.items(), key=lambda kv: kv[1][0])
    for (_, (_, end)), (following, (lo, _)) in zip(ordered, ordered[1:], strict=False):
        if end < at < lo:
            return following, 0.0
    return pid, t


def kloppy_events(dataset, timeline: Timeline, ids: dict[str, int], pitch: Pitch) -> EventTable:
    """Events from a kloppy EventDataset (DFL / Sportec)."""
    table = EventTable(source=f"kloppy ({dataset.metadata.provider.value})")
    bounds = {}
    for p in dataset.metadata.periods:
        lo, hi = _clock(p.start_timestamp), _clock(getattr(p, "end_timestamp", None))
        if lo is not None and hi is not None:
            bounds[p.id] = (lo, hi)
    for event in dataset.events:
        period, seconds = true_period(event, bounds)
        kind, result = _kloppy_type_result(event)
        point = event.coordinates
        x, y = pitch.metres(point.x, point.y) if point is not None else (None, None)
        end = getattr(event, "receiver_coordinates", None) or getattr(
            event, "end_coordinates", None
        )
        end_x, end_y = pitch.metres(end.x, end.y) if end is not None else (None, None)
        player = event.player
        kept = table.add(
            timeline,
            period,
            seconds,
            team=_ground(event.team),
            type=kind,
            result=result,
            track_id=ids.get(player.player_id) if player is not None else None,
            player=(player.name or None) if player is not None else None,
            x=x,
            y=y,
            end_x=end_x,
            end_y=end_y,
        )
        if kept and period != event.period.id:
            table.relabelled += 1
    return table


# -------------------------------------------------------------- Metrica


def download(url: str, cache: Path) -> bytes:
    """A provider file, kept next to kloppy's raw cache so re-runs are offline."""
    path = Path(cache) / Path(url).name
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 (fixed https URLs)
            data = response.read()
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    return path.read_bytes()


def _metrica_type_result(kind: str, subtypes: list[str]) -> tuple[str, str | None]:
    """Metrica's vocabulary ("SHOT" / "ON TARGET-GOAL") in kloppy's terms."""
    kind = kind.strip().upper()
    words = " ".join(subtypes).upper()
    if kind == "SHOT":
        if "GOAL" in words:
            return "shot", "goal"
        if "SAVED" in words:
            return "shot", "saved"
        if "BLOCKED" in words:
            return "shot", "blocked"
        if "WOODWORK" in words:
            return "shot", "post"
        if "OFF TARGET" in words:
            return "shot", "off_target"
        return "shot", None
    if kind == "CARD":
        if "RED" in words:
            return "card", "red"
        if "YELLOW" in words:
            return "card", "yellow"
        return "card", None
    if kind == "PASS":
        return "pass", None
    return re.sub(r"[^a-z0-9]+", "_", kind.lower()).strip("_"), None


def metrica_events(
    raw: bytes,
    fmt: str,
    timeline: Timeline,
    first_frame_id: int,
    ids: dict[str, int],
    pitch: Pitch,
    team_names: dict[str, str],
) -> EventTable:
    """Metrica's event files: CSV for sample games 1 and 2, JSON for game 3.

    Both give the tracking frame number of each event, so time is exact.
    Coordinates are 0-1, as in Metrica's tracking (with y reversed in the CSV).
    team_names maps a JSON team name ("Team A") to "home" / "away".
    """
    table = EventTable(source="Metrica Sports sample data")
    for e in _metrica_rows(raw, fmt, team_names):
        period = e["period"]
        # Frame number -> the match clock tracking uses.
        clock = timeline.origin + (e["frame"] - first_frame_id) / timeline.fps
        kind, result = _metrica_type_result(e["type"], e["subtypes"])
        x, y = pitch.metres(e["x"], _flip(e["y"], fmt))
        end_x, end_y = pitch.metres(e["end_x"], _flip(e["end_y"], fmt))
        player_id = e["player_id"]
        table.add_at_clock(
            timeline,
            period,
            clock,
            team=e["team"],
            type=kind,
            result=result,
            track_id=ids.get(player_id) if player_id else None,
            player=None,  # anonymised data
            x=x,
            y=y,
            end_x=end_x,
            end_y=end_y,
        )
    return table


def _flip(y, fmt: str):
    """Metrica's CSV event files count y from the other touchline than its
    tracking (checked against the ball: 0.3 m apart once flipped, 37 m if not);
    the JSON file (game 3) uses tracking's own system."""
    if fmt != "csv":
        return y
    try:
        return 1.0 - float(y)
    except (TypeError, ValueError):
        return None


def _metrica_rows(raw: bytes, fmt: str, team_names: dict[str, str]) -> Iterable[dict]:
    if fmt == "csv":
        for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
            team = r["Team"].strip().lower() or None
            match = re.fullmatch(r"Player(\d+)", (r.get("From") or "").strip())
            yield {
                "period": int(r["Period"]),
                "frame": int(r["Start Frame"]),
                "team": team if team in ("home", "away") else None,
                "type": r["Type"],
                "subtypes": [r.get("Subtype") or ""],
                # kloppy names Metrica CSV players "<team>_<jersey>".
                "player_id": f"{team}_{match.group(1)}" if match and team else None,
                "x": r.get("Start X"),
                "y": r.get("Start Y"),
                "end_x": r.get("End X"),
                "end_y": r.get("End Y"),
            }
        return
    for e in json.loads(raw)["data"]:
        subtypes = e.get("subtypes") or []
        if isinstance(subtypes, dict):
            subtypes = [subtypes]
        start, end = e.get("start") or {}, e.get("end") or {}
        who = e.get("from") or {}
        yield {
            "period": int(e["period"]),
            "frame": int(start["frame"]),
            "team": team_names.get((e.get("team") or {}).get("name", "")),
            "type": e["type"]["name"],
            "subtypes": [s.get("name") or "" for s in subtypes if isinstance(s, dict)],
            "player_id": who.get("id"),
            "x": start.get("x"),
            "y": start.get("y"),
            "end_x": end.get("x"),
            "end_y": end.get("y"),
        }


# -------------------------------------------------------------- summaries


def goals(events: pd.DataFrame) -> dict[str, int]:
    """Goals per side as the events tell it; an own goal counts for the other side."""
    counts = {"home": 0, "away": 0}
    shots = events.loc[events.type == "shot"]
    for team, result in zip(shots.team, shots.result, strict=False):
        if team not in counts:
            continue
        if result == "goal":
            counts[team] += 1
        elif result == "own_goal":
            counts["away" if team == "home" else "home"] += 1
    return counts
