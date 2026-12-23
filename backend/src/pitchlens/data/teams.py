"""One team across several matches, from each match's preprocessed files.

Nothing new is measured here: possession and shape come from series.json
(pitch-replay's definitions), events and player numbers from their own files.
A number the match cannot support is None, never 0.
"""

from __future__ import annotations

import tomllib
import unicodedata
from pathlib import Path

# Fewer matches than this say nothing about how a team plays.
MIN_MATCHES = 3
# These providers anonymise teams: "Home" in two matches is not one team.
ANONYMISED = {"metrica", "synthetic"}
PUBLISHED = Path(__file__).with_name("published_possession.toml")


def slug(name: str) -> str:
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return "-".join("".join(c if c.isalnum() else " " for c in plain).split())


def find_teams(metas: list[dict]) -> dict[str, dict]:
    """slug -> {name, colour, matches: [(meta, side)]} for teams with enough matches."""
    teams: dict[str, dict] = {}
    for meta in metas:
        if meta.get("provider") in ANONYMISED or not meta.get("score"):
            continue
        for side in ("home", "away"):
            team = meta[side]
            entry = teams.setdefault(
                slug(team["name"]),
                {"name": team["name"], "colour": team["colour"], "matches": []},
            )
            entry["matches"].append((meta, side))
    return {k: v for k, v in teams.items() if len(v["matches"]) >= MIN_MATCHES}


def published_possession(path: Path = PUBLISHED) -> dict[str, dict]:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _mean(values: list[float]) -> float | None:
    return round(sum(values) / len(values), 2) if values else None


def goal_frames(events: dict) -> list[tuple[int, str]]:
    """(frame, scoring side) of every goal, in order; an own goal counts for the other side."""
    out = []
    columns = zip(events["type"], events["result"], events["team"], events["frame"], strict=True)
    for kind, result, team, frame in columns:
        if kind != "shot" or team not in ("home", "away") or result not in ("goal", "own_goal"):
            continue
        if result == "own_goal":
            team = "away" if team == "home" else "home"
        out.append((frame, team))
    return sorted(out)


def level_samples(frames: list[int], goals: list[tuple[int, str]]) -> list[bool]:
    """For each sampled frame (ascending): was the score level?"""
    out, diff, i = [], 0, 0
    for frame in frames:
        while i < len(goals) and goals[i][0] <= frame:
            diff += 1 if goals[i][1] == "home" else -1
            i += 1
        out.append(diff == 0)
    return out


def match_numbers(
    meta: dict, side: str, series: dict, events: dict, players: dict
) -> dict[str, object]:
    """One match from one team's side."""
    other = "away" if side == "home" else "home"
    scored, conceded = meta["score"][side], meta["score"][other]
    owners = series["possession"]
    held = [o for o in owners if o is not None]

    level_share, level_minutes = None, None
    if events.get("available"):
        level = level_samples(series["frames"], goal_frames(events))
        while_level = [o for o, is_level in zip(owners, level, strict=True) if is_level and o]
        if while_level:
            level_share = round(while_level.count(side) / len(while_level), 3)
        level_minutes = round(sum(level) * series["step_frames"] / meta["fps"] / 60, 1)

    passes = completed = shots = None
    if events.get("available"):
        rows = list(zip(events["type"], events["team"], events["result"], strict=True))
        results = [result for kind, team, result in rows if kind == "pass" and team == side]
        passes = len(results)
        if any(r is not None for r in results):
            completed = results.count("complete")
        shots = sum(1 for kind, team, _ in rows if kind == "shot" and team == side)

    distance = sprints = None
    if players.get("available"):
        own = [p for p in players["players"] if p["side"] == side]
        distance = round(sum(p["distance_m"] for p in own) / 1000, 1)
        sprints = sum(p["sprints"] for p in own)

    shape: dict[str, float | None] = {}
    for metric in ("width", "length", "line"):
        values = series[f"{side}_{metric}"]
        for phase, owner in (("with_ball", side), ("without_ball", other)):
            shape[f"{metric}_{phase}"] = _mean(
                [v for v, o in zip(values, owners, strict=True) if o == owner and v is not None]
            )

    published = published_possession().get(meta["id"])
    return {
        "match_id": meta["id"],
        "date": meta.get("date"),
        "opponent": meta[other]["name"],
        "venue": side,
        "goals_for": scored,
        "goals_against": conceded,
        "result": "win" if scored > conceded else "loss" if scored < conceded else "draw",
        "possession": round(held.count(side) / len(held), 3) if held else None,
        "possession_published": published[side] / 100 if published else None,
        "possession_level": level_share,
        "level_minutes": level_minutes,
        "passes": passes,
        "passes_completed": completed,
        "shots": shots,
        "distance_km": distance,
        "sprints": sprints,
        **shape,
    }


AVERAGED = (
    "possession",
    "possession_published",
    "shots",
    "distance_km",
    "sprints",
    "width_with_ball",
    "width_without_ball",
    "length_with_ball",
    "length_without_ball",
    "line_with_ball",
    "line_without_ball",
)


def group_numbers(matches: list[dict]) -> dict[str, object]:
    """Averages per match over a group, e.g. the wins.

    A value is None unless every match of the group has it: an average over
    some of them would not be comparable. Possession while level is weighted by
    the minutes the score was level, and pass completion by passes.
    """

    def complete(key: str) -> list[float] | None:
        values = [m[key] for m in matches]
        return None if not values or any(v is None for v in values) else values

    out: dict[str, object] = {"matches": len(matches)}
    for key in AVERAGED:
        values = complete(key)
        out[key] = None if values is None else round(sum(values) / len(values), 3)

    made, tried = complete("passes_completed"), complete("passes")
    out["pass_completion"] = (
        round(sum(made) / sum(tried), 3) if made and tried and sum(tried) else None
    )
    level = [m for m in matches if m["possession_level"] is not None]
    minutes = sum(m["level_minutes"] for m in level)
    out["possession_level"] = (
        round(sum(m["possession_level"] * m["level_minutes"] for m in level) / minutes, 3)
        if minutes
        else None
    )
    out["level_minutes"] = round(minutes, 1) if level else None
    return out


def summarise(matches: list[dict]) -> dict[str, dict]:
    """Groups by result; a result that never happened has no group."""
    groups = {}
    for result in ("win", "draw", "loss"):
        chosen = [m for m in matches if m["result"] == result]
        if chosen:
            groups[result] = group_numbers(chosen)
    return groups
