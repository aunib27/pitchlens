"""Pydantic models: the API contract. The frontend's types mirror these."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Role = Literal["home", "away", "referee", "ball", "unknown"]
Side = Literal["home", "away"]
Flag = Literal[0, 1]


class Health(BaseModel):
    status: str = "ok"
    version: str
    format_version: int


class Team(BaseModel):
    name: str
    colour: str = Field(pattern=r"^#[0-9A-Fa-f]{6}$")


class Pitch(BaseModel):
    length: float
    width: float


class Track(BaseModel):
    id: int
    role: Role
    # As the provider publishes them; null when not (Metrica is anonymised).
    name: str | None = None
    jersey: int | None = None
    goalkeeper: bool | None = Field(
        None, description="From the provider's line-up; null when it lists no positions"
    )


class EventsInfo(BaseModel):
    source: str
    count: int
    dropped: int = Field(description="Events whose time fell outside every period")
    outside_window: int = 0
    relabelled: int = Field(0, description="Labelled with one period but timed in another; moved")


class Period(BaseModel):
    """A half (or extra-time period). Frames are [start_frame, end_frame).

    ``home_attacks`` is null when the direction is unknown. ``direction_source``
    says where a known direction came from: the data provider's metadata, or
    pitch-replay's inference from player positions.
    """

    id: int
    start_frame: int
    end_frame: int
    home_attacks: Literal["left", "right"] | None
    direction_source: Literal["provider", "inferred"] | None


class Score(BaseModel):
    home: int
    away: int


class MatchSummary(BaseModel):
    """``attribution`` must be shown with the match: CC BY data requires credit."""

    id: str
    title: str
    competition: str
    licence: str
    attribution: str
    source_url: str | None
    # Defaults keep the API working on data built before these fields existed
    # (a deploy can run before the Data workflow has rebuilt the matches).
    provider: str | None = None
    date: str | None = Field(None, description="Kickoff time, ISO 8601, as published")
    matchday: int | None = None
    score: Score | None = Field(None, description="Final score; null if not published")
    duration_s: float
    home: Team
    away: Team


class MatchMeta(MatchSummary):
    format_version: int
    source: str
    fps: float
    n_frames: int
    pitch: Pitch
    home_attacks: Literal["left", "right"] | None
    periods: list[Period]
    tracks: list[Track]
    events: EventsInfo | None = Field(None, description="Null when there is no event data")
    chunk_frames: int
    n_chunks: int


class FrameChunk(BaseModel):
    """Documented for OpenAPI; served straight from disk without validation.

    ``x[i][j]`` is track ``meta.tracks[j]`` at frame ``start_frame + i``, in metres
    from the centre spot. ``observed[i][j]`` is 0 when that position is carried,
    not measured. ``owner`` is the track id in possession, or null when unknown.
    """

    format_version: int
    start_frame: int
    n_frames: int
    x: list[list[float | None]]
    y: list[list[float | None]]
    observed: list[list[Flag]]
    usable: list[Flag]
    owner: list[int | None]


class Series(BaseModel):
    format_version: int
    step_frames: int
    frames: list[int]
    possession: list[Side | None]
    home_width: list[float | None]
    home_length: list[float | None]
    home_area: list[float | None]
    home_line: list[float | None]
    home_space: list[float | None]
    away_width: list[float | None]
    away_length: list[float | None]
    away_area: list[float | None]
    away_line: list[float | None]
    away_space: list[float | None]


class MatchEvents(BaseModel):
    """One list per field, all of length ``n`` (index i is one event).

    ``available`` is false when the match has no event data; that is not the
    same as a match with no events. Positions are metres from the centre spot,
    in the tracking clip's orientation; a ``track_id`` refers to
    ``meta.tracks``. Events are tagged by hand, so a position can be a few
    metres from the tracked one.
    """

    format_version: int
    available: bool
    source: str | None
    n: int
    frame: list[int]
    period: list[int]
    team: list[Side | None]
    type: list[str]
    result: list[str | None]
    track_id: list[int | None]
    player: list[str | None]
    x: list[float | None]
    y: list[float | None]
    end_x: list[float | None]
    end_y: list[float | None]


class PlayerStats(BaseModel):
    """One player's match, by pitch-replay's definitions.

    ``distance_m`` counts only steps between two measured frames: it covers
    ``distance_measured_s`` of the ``on_s`` seconds the player was on the
    pitch, so the real distance is higher when that share is below 1.
    ``heatmap[row][col]`` counts measured frames per cell with the team always
    attacking to the right (+x). Event counts are null without event data.
    """

    track_id: int
    side: Side
    on_s: float
    measured_s: float
    distance_m: float
    distance_measured_s: float
    top_speed_mps: float | None = Field(
        description="Highest speed held for 1 s; a tracking jump cannot reach it"
    )
    peak_speed_mps: float | None = Field(
        description="pitch-replay's single highest smoothed speed (can be a tracking jump)"
    )
    sprints: int
    heatmap: list[list[int]]
    shots: int | None
    goals: int | None
    passes: int | None
    passes_complete: int | None


class MatchPlayers(BaseModel):
    """``available`` is false for data built before player stats existed."""

    format_version: int
    available: bool
    heat_cols: int
    heat_rows: int
    players: list[PlayerStats]


class TeamListing(BaseModel):
    id: str
    name: str
    colour: str
    matches: int


class TeamNumbers(BaseModel):
    """Shares are 0-1, distances km, shape metres. Null means the data cannot say."""

    possession: float | None = Field(description="Our estimate, from who is on the ball")
    possession_published: float | None
    possession_level: float | None = Field(description="Estimate while the score was level")
    level_minutes: float | None
    shots: float | None
    distance_km: float | None
    sprints: float | None
    width_with_ball: float | None
    width_without_ball: float | None
    length_with_ball: float | None
    length_without_ball: float | None
    line_with_ball: float | None
    line_without_ball: float | None


class TeamMatch(TeamNumbers):
    match_id: str
    date: str | None
    opponent: str
    venue: Side
    goals_for: int
    goals_against: int
    result: Literal["win", "draw", "loss"]
    passes: int | None
    passes_completed: int | None


class TeamGroup(TeamNumbers):
    matches: int
    pass_completion: float | None


class TeamAnalysis(BaseModel):
    id: str
    name: str
    colour: str
    matches: list[TeamMatch]
    groups: dict[Literal["win", "draw", "loss"], TeamGroup]
