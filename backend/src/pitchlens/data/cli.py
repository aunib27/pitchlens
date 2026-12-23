"""Command line: preprocess one match into the serving folder.

Examples::

    pitchlens-preprocess synthetic --data-dir ../data
    pitchlens-preprocess metrica --match-id 1 --start 0 --end 600 --data-dir ../data
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pitchlens.data.preprocess import preprocess_clip


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pitchlens-preprocess")
    p.add_argument("source", choices=("synthetic", "metrica", "skillcorner"))
    p.add_argument("--match-id", help="provider match id (metrica, skillcorner)")
    p.add_argument("--start", type=float, default=0.0, help="seconds, inclusive")
    p.add_argument("--end", type=float, default=None, help="seconds, exclusive; omit for all")
    p.add_argument("--seconds", type=float, default=60.0, help="length of the synthetic clip")
    p.add_argument("--id", dest="out_id", help="id to serve the match under")
    p.add_argument("--title", help="display title")
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.source == "synthetic":
        from pitch_replay.synthetic import synthetic_clip

        clip = synthetic_clip(seconds=args.seconds)
        out_id = args.out_id or "synthetic-demo"
        title = args.title or "Synthetic demo (offline)"
    else:
        if not args.match_id:
            print("--match-id is required for open data", file=sys.stderr)
            return 2
        from pitch_replay.importers import import_open_data

        clip = import_open_data(args.source, args.match_id, args.start, args.end)
        out_id = args.out_id or f"{args.source}-{args.match_id}"
        title = args.title or f"{args.source.title()} sample match {args.match_id}"

    result = preprocess_clip(clip, args.data_dir, out_id, title)
    print(
        f"{result.match_id}: {result.n_frames} frames in {result.n_chunks} chunks "
        f"-> {result.folder}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
