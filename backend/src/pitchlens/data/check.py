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
from pathlib import Path

import numpy as np

# A player's position may sit slightly outside the lines (throw-ins, keepers
# behind the goal line), so allow a margin before calling it wrong.
MARGIN_M = 5.0
MIN_ON_PITCH = 0.98  # share of observed player positions within the margin
MIN_PLAYERS = 18  # observed outfield + keepers in a typical frame, both teams


def check_match(folder: Path, min_seconds: float = 0.0) -> list[tuple[str, bool, str]]:
    """Return (check, passed, detail) rows."""
    meta = json.loads((folder / "meta.json").read_text())
    roles = [t["role"] for t in meta["tracks"]]
    player_cols = [j for j, r in enumerate(roles) if r in ("home", "away")]
    half_l, half_w = meta["pitch"]["length"] / 2 + MARGIN_M, meta["pitch"]["width"] / 2 + MARGIN_M

    xs, ys, obs = [], [], []
    for i in range(meta["n_chunks"]):
        chunk = json.loads(gzip.decompress((folder / "chunks" / f"{i:05d}.json.gz").read_bytes()))
        x = np.array(chunk["x"], dtype=float)[:, player_cols]
        y = np.array(chunk["y"], dtype=float)[:, player_cols]
        o = np.array(chunk["observed"], dtype=bool)[:, player_cols]
        xs.append(x)
        ys.append(y)
        obs.append(o)
    x, y, o = np.vstack(xs), np.vstack(ys), np.vstack(obs)
    measured = o & np.isfinite(x) & np.isfinite(y)
    on_pitch = (np.abs(x) <= half_l) & (np.abs(y) <= half_w)
    share = float(on_pitch[measured].mean()) if measured.any() else 0.0
    players = float(np.median(measured.sum(axis=1))) if len(measured) else 0.0
    known = [p for p in meta["periods"] if p["home_attacks"]]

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
            "credits",
            bool(meta["licence"] and meta["attribution"]),
            f"{meta['licence']} / {meta['attribution']}",
        ),
    ]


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
