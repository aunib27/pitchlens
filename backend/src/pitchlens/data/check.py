"""Sanity-check a preprocessed match by reading its served files.

    python -m pitchlens.data.check data/dfl-j03wmx [--min-seconds 100]

Run by .github/workflows/data-check.yml on every catalogue match, so a
provider that changes its files, or a coordinate mix-up in a new provider,
fails loudly instead of putting a broken replay on the site.
Exit code 0 = all checks passed, 1 = a check failed.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
import tomllib
import unicodedata
from pathlib import Path

import numpy as np

# A player's position may sit slightly outside the lines (throw-ins, keepers
# behind the goal line), so allow a margin before calling it wrong.
MARGIN_M = 5.0
MIN_ON_PITCH = 0.98  # share of observed player positions within the margin
MIN_PLAYERS = 18  # observed outfield + keepers in a typical frame, both teams
# Longest stretch with no measured player at all. Longer means dead air in the
# replay, such as a half-time interval left in the timeline.
MAX_EMPTY_S = 120.0
# Events are tagged by hand: a pass or shot is drawn a few metres from the
# player who made it. Far more than this means events and tracking disagree on
# time, coordinates or players (DFL's events, read with tracking's origin,
# land ~63 m off).
MAX_EVENT_DISTANCE_M = 5.0
MIN_EVENTS_TO_COMPARE = 10
MAX_DROPPED_SHARE = 0.02  # events outside every period
# A listed goalkeeper is his team's deepest measured player in most frames.
# Far less means the line-up was matched to the wrong tracks, or a direction
# is wrong.
MIN_KEEPER_DEEPEST = 0.7
# A team runs about 100-120 km in 90 minutes; well outside means a unit,
# frame-rate or noise problem. Only judged on a whole match.
TEAM_KM_PER_90 = (85.0, 140.0)
# Official distances to compare with (validation/official_distances.toml).
OFFICIAL = Path(__file__).resolve().parents[3] / "validation" / "official_distances.toml"
# pitch-replay's distance runs 2-3 % above the official one for outfield
# players (measured on two matches). Well beyond that means a regression.
MAX_OFFICIAL_MEDIAN = 0.05
# Providers whose open data includes events: a match without them is broken.
EVENT_PROVIDERS = ("sportec", "metrica")


def longest_empty_run(counts: np.ndarray) -> int:
    """Length, in frames, of the longest run of frames with zero measured players."""
    best = run = 0
    for c in counts:
        run = run + 1 if c == 0 else 0
        best = max(best, run)
    return best


def check_match(folder: Path, min_seconds: float = 0.0) -> list[tuple[str, bool, str]]:
    """Return (check, passed, detail) rows."""
    meta = json.loads((folder / "meta.json").read_text())
    roles = [t["role"] for t in meta["tracks"]]
    player_cols = [j for j, r in enumerate(roles) if r in ("home", "away")]
    half_l, half_w = meta["pitch"]["length"] / 2 + MARGIN_M, meta["pitch"]["width"] / 2 + MARGIN_M

    xs, ys, obs = [], [], []
    for i in range(meta["n_chunks"]):
        chunk = json.loads(gzip.decompress((folder / "chunks" / f"{i:05d}.json.gz").read_bytes()))
        xs.append(np.array(chunk["x"], dtype=float))
        ys.append(np.array(chunk["y"], dtype=float))
        obs.append(np.array(chunk["observed"], dtype=bool))
    all_x, all_y, all_o = np.vstack(xs), np.vstack(ys), np.vstack(obs)
    x, y, o = all_x[:, player_cols], all_y[:, player_cols], all_o[:, player_cols]
    measured = o & np.isfinite(x) & np.isfinite(y)
    on_pitch = (np.abs(x) <= half_l) & (np.abs(y) <= half_w)
    share = float(on_pitch[measured].mean()) if measured.any() else 0.0
    players = float(np.median(measured.sum(axis=1))) if len(measured) else 0.0
    known = [p for p in meta["periods"] if p["home_attacks"]]
    empty_s = longest_empty_run(measured.sum(axis=1)) / meta["fps"] if len(measured) else 0.0

    return [
        (
            "enough frames",
            meta["duration_s"] >= min_seconds,
            f"{meta['duration_s']:.0f} s at {meta['fps']:g} fps",
        ),
        (
            "players on the pitch",
            share >= MIN_ON_PITCH,
            f"{share:.1%} of measured positions within {MARGIN_M:g} m of the lines",
        ),
        (
            "players tracked",
            players >= MIN_PLAYERS,
            f"median {players:g} measured players per frame",
        ),
        ("ball tracked", "ball" in roles, "ball track present" if "ball" in roles else "none"),
        (
            "direction known",
            bool(known),
            ", ".join(
                f"period {p['id']}: home attacks {p['home_attacks'] or 'unknown'}"
                f" ({p['direction_source'] or 'no source'})"
                for p in meta["periods"]
            ),
        ),
        (
            "no dead air",
            empty_s <= MAX_EMPTY_S,
            f"longest stretch with no measured player: {empty_s:.0f} s",
        ),
        # Shown for review, never a failure: anonymised data has none of these.
        ("match info", True, _info(meta)),
        *event_checks(folder, meta, all_x, all_y, all_o),
        *keeper_checks(meta, all_x, all_o),
        *physical_checks(folder, meta, min_seconds),
        *official_checks(folder, meta, min_seconds),
        (
            "credits",
            bool(meta["licence"] and meta["attribution"]),
            f"{meta['licence']} / {meta['attribution']}",
        ),
    ]


def event_distances(events: dict, meta: dict, x, y, observed) -> np.ndarray:
    """Distance from each pass or shot to its player's measured position at
    the event's frame, in metres."""
    column = {t["id"]: j for j, t in enumerate(meta["tracks"])}
    out = []
    for i in range(events["n"]):
        if events["type"][i] not in ("pass", "shot"):
            continue
        frame, track, ex, ey = (
            events["frame"][i],
            events["track_id"][i],
            events["x"][i],
            events["y"][i],
        )
        j = column.get(track)
        if j is None or ex is None or ey is None or not 0 <= frame < len(x):
            continue
        if observed[frame, j] and np.isfinite(x[frame, j]):
            out.append(float(np.hypot(x[frame, j] - ex, y[frame, j] - ey)))
    return np.array(out)


def event_checks(folder: Path, meta: dict, x, y, observed) -> list[tuple[str, bool, str]]:
    info = meta.get("events")
    path = folder / "events.json"
    if info is None or not path.is_file():
        needed = meta.get("provider") in EVENT_PROVIDERS
        return [("events", not needed, "no event data" + (" (expected)" if needed else ""))]
    events = json.loads(path.read_text())
    types: dict[str, int] = {}
    for kind in events["type"]:
        types[kind] = types.get(kind, 0) + 1
    top = ", ".join(f"{k} {v}" for k, v in sorted(types.items(), key=lambda kv: -kv[1])[:4])
    rows = [("events", events["n"] > 0, f"{events['n']} events ({top}) from {info['source']}")]

    d = event_distances(events, meta, x, y, observed)
    if len(d) < MIN_EVENTS_TO_COMPARE:
        rows.append(("events on players", True, f"only {len(d)} passes or shots to compare"))
    else:
        median = float(np.median(d))
        rows.append(
            (
                "events on players",
                median <= MAX_EVENT_DISTANCE_M,
                f"median {median:.1f} m from the player's tracked position"
                f" ({np.mean(d <= 3):.0%} within 3 m, {len(d)} passes and shots)",
            )
        )

    total = info["count"] + info["dropped"]
    share = info["dropped"] / total if total else 0.0
    rows.append(
        (
            "events in their period",
            share <= MAX_DROPPED_SHARE,
            f"{info['dropped']} of {total} dropped (time outside every period);"
            f" {info.get('relabelled', 0)} moved to the period their time falls in"
            " (from a break: to the start of the next)",
        )
    )

    score = meta.get("score")
    scored = {"home": 0, "away": 0}
    for team, kind, result in zip(events["team"], events["type"], events["result"], strict=False):
        if kind == "shot" and team in scored and result in ("goal", "own_goal"):
            side = team if result == "goal" else ("away" if team == "home" else "home")
            scored[side] += 1
    told = f"events: {scored['home']}-{scored['away']}"
    if score is None:
        rows.append(("goals match the score", True, f"{told}; no published score to compare"))
    elif info.get("outside_window", 0):
        rows.append(("goals match the score", True, f"{told}; part of the match imported"))
    else:
        ok = (scored["home"], scored["away"]) == (score["home"], score["away"])
        rows.append(
            ("goals match the score", ok, f"{told}, published {score['home']}-{score['away']}")
        )
    return rows


def keeper_share(meta: dict, x, observed, side: str, keeper_col: int) -> tuple[float, int]:
    """Share of frames (keeper measured, direction known) where the listed
    keeper is the measured player of his team closest to his own goal."""
    cols = [j for j, t in enumerate(meta["tracks"]) if t["role"] == side]
    hits = total = 0
    for period in meta["periods"]:
        if not period["home_attacks"]:
            continue
        home = 1 if period["home_attacks"] == "right" else -1
        sign = home if side == "home" else -home
        lo, hi = period["start_frame"], min(period["end_frame"], len(x))
        block_x = np.where(observed[lo:hi][:, cols], x[lo:hi][:, cols] * sign, np.inf)
        k = cols.index(keeper_col)
        seen = observed[lo:hi, keeper_col]
        deepest = np.argmin(block_x, axis=1)
        hits += int(np.sum(seen & (deepest == k)))
        total += int(np.sum(seen))
    return (hits / total if total else 0.0), total


def keeper_checks(meta: dict, x, observed) -> list[tuple[str, bool, str]]:
    tracks = meta["tracks"]
    if not any(t.get("goalkeeper") is not None for t in tracks):
        return [("goalkeepers", True, "line-up lists no positions: keeper found by position")]
    rows = []
    for side in ("home", "away"):
        keepers = [j for j, t in enumerate(tracks) if t["role"] == side and t.get("goalkeeper")]
        name = meta[side]["name"]
        if not keepers:
            rows.append((f"goalkeeper ({side})", False, f"{name}: none listed"))
            continue
        # A substitute keeper splits the match: judge the one measured longest.
        best = max(
            (keeper_share(meta, x, observed, side, j) + (j,) for j in keepers), key=lambda r: r[1]
        )
        share, frames, j = best
        who = tracks[j].get("name") or f"#{tracks[j].get('jersey')}"
        rows.append(
            (
                f"goalkeeper ({side})",
                frames > 0 and share >= MIN_KEEPER_DEEPEST,
                f"{name}: {who} deepest in {share:.0%} of {frames} frames he was measured",
            )
        )
    return rows


def physical_checks(folder: Path, meta: dict, min_seconds: float) -> list[tuple[str, bool, str]]:
    path = folder / "players.json"
    if not path.is_file():
        return [("player stats", False, "players.json missing")]
    players = json.loads(path.read_text())["players"]
    rows = []
    minutes = meta["duration_s"] / 60
    whole = min_seconds >= 80 * 60  # a 2-minute import says nothing about 90 minutes
    for side in ("home", "away"):
        team = [p for p in players if p["side"] == side]
        km = sum(p["distance_m"] for p in team) / 1000
        on = sum(p["on_s"] for p in team)
        covered = sum(p["distance_measured_s"] for p in team) / on if on else 0.0
        per90 = km / minutes * 90 if minutes else 0.0
        top = max((p["top_speed_mps"] or 0.0 for p in team), default=0.0)
        peak = max((p.get("peak_speed_mps") or 0.0 for p in team), default=0.0)
        lo, hi = TEAM_KM_PER_90
        ok = (lo <= per90 <= hi) if whole else True
        rows.append(
            (
                f"distance ({side})",
                ok,
                f"{meta[side]['name']}: {km:.1f} km ({per90:.0f} km per 90 min,"
                f" {covered:.0%} of player time measured); top speed held 1 s {top:.1f} m/s"
                f" (pitch-replay's peak {peak:.1f})",
            )
        )
    return rows


def _fold(name: str) -> str:
    return (
        unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower().strip(". ")
    )


def match_official(
    official: dict[str, float], named: dict[str, float]
) -> list[tuple[str, float, float]]:
    """(official name, official km, our km) for names matched by surname; a
    surname shared by two of our players is left out rather than guessed."""
    rows = []
    for name, km in official.items():
        surname = _fold(name).split()[-1]
        hits = [ours for n, ours in named.items() if _fold(n).split()[-1] == surname]
        if len(hits) == 1:
            rows.append((name, km, hits[0]))
    return rows


def official_checks(folder: Path, meta: dict, min_seconds: float) -> list[tuple[str, bool, str]]:
    if not OFFICIAL.is_file() or min_seconds < 80 * 60:
        return []
    entry = tomllib.loads(OFFICIAL.read_text()).get(meta["id"])
    if not entry:
        return []
    players = json.loads((folder / "players.json").read_text())["players"]
    tracks = {t["id"]: t for t in meta["tracks"]}
    named = {
        tracks[p["track_id"]]["name"]: p["distance_m"] / 1000
        for p in players
        if tracks.get(p["track_id"], {}).get("name") and not tracks[p["track_id"]].get("goalkeeper")
    }
    rows = match_official(entry["km"], named)
    if len(rows) < 10:
        return [
            ("official distance", False, f"only {len(rows)} players matched to the official list")
        ]
    errors = sorted((ours - km) / km for _, km, ours in rows)
    median = float(np.median(errors))
    return [
        (
            "official distance",
            abs(median) <= MAX_OFFICIAL_MEDIAN,
            f"{len(rows)} outfield players vs the official figures: median {median:+.1%}"
            f" (range {errors[0]:+.1%} to {errors[-1]:+.1%})",
        )
    ]


def _info(meta: dict) -> str:
    score = meta.get("score")
    home, away = meta["home"]["name"], meta["away"]["name"]
    parts = [
        f"{home} {score['home']}-{score['away']} {away}"
        if score
        else f"{home} vs {away}, no score published",
        f"matchday {meta['matchday']}" if meta.get("matchday") else "no matchday",
        meta.get("date") or "no date",
    ]
    return ", ".join(parts)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pitchlens.data.check")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--min-seconds", type=float, default=0.0)
    args = parser.parse_args(argv)
    meta = json.loads((args.folder / "meta.json").read_text())
    print(f"### {meta['title']} ({meta['competition']})\n")
    print("| check | result | detail |\n| --- | --- | --- |")
    rows = check_match(args.folder, args.min_seconds)
    for name, ok, detail in rows:
        print(f"| {name} | {'pass' if ok else 'FAIL'} | {detail} |")
    return 0 if all(ok for _, ok, _ in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
