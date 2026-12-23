"""Command line: preprocess matches into the serving folder.

Examples::

    pitchlens-preprocess catalog --data-dir ../data                 # every match
    pitchlens-preprocess catalog --only dfl-j03wmx --data-dir ../data
    pitchlens-preprocess catalog --list                             # ids, as JSON
    pitchlens-preprocess synthetic --data-dir ../data               # offline demo
    pitchlens-preprocess metrica --match-id 1 --end 600 --data-dir ../data
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

from pitchlens.data.catalog import CatalogEntry, CatalogError, load_catalog
from pitchlens.data.preprocess import SYNTHETIC_CREDITS, PreprocessResult, preprocess_source
from pitchlens.data.sources import (
    PROVIDERS,
    MatchInfo,
    MatchSource,
    load_match,
    source_from_clip,
)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="pitchlens-preprocess")
    p.add_argument("source", choices=("catalog", "synthetic", *PROVIDERS))
    p.add_argument("--match-id", help="provider match id (single-provider mode)")
    p.add_argument("--only", action="append", default=[], help="catalog id; repeatable")
    p.add_argument("--list", action="store_true", help="print catalog ids as JSON and exit")
    p.add_argument("--catalog", type=Path, help="catalog file (default: ./catalog.toml)")
    p.add_argument("--start", type=float, default=0.0, help="seconds, inclusive")
    p.add_argument("--end", type=float, default=None, help="seconds, exclusive; omit for all")
    p.add_argument("--seconds", type=float, default=60.0, help="length of the synthetic clip")
    p.add_argument("--id", dest="out_id", help="id to serve the match under")
    p.add_argument("--title", help="display title")
    p.add_argument("--data-dir", type=Path, default=Path("data"))
    return p


def _report(result: PreprocessResult, source: MatchSource) -> None:
    print(
        f"{result.match_id}: {result.n_frames} frames in {result.n_chunks} chunks, "
        f"direction known for {result.direction_coverage:.0%} -> {result.folder}"
    )
    for p in source.periods:
        print(
            f"  period {p.id}: frames {p.start_frame}-{p.end_frame - 1}, "
            f"home attacks {p.home_attacks or 'unknown'} ({p.direction_source or 'no source'})"
        )


def _build(entry: CatalogEntry, args: argparse.Namespace) -> None:
    source = load_match(entry.provider, entry.match_id, args.start, args.end)
    result = preprocess_source(
        source, args.data_dir, entry.id, entry.title, credits=entry.credits()
    )
    _report(result, source)


def _catalog(args: argparse.Namespace) -> int:
    try:
        entries = load_catalog(args.catalog)
    except CatalogError as error:
        print(f"catalog error: {error}", file=sys.stderr)
        return 2
    if args.list:
        print(json.dumps([e.id for e in entries]))
        return 0
    if args.only:
        unknown = set(args.only) - {e.id for e in entries}
        if unknown:
            print(f"not in the catalog: {', '.join(sorted(unknown))}", file=sys.stderr)
            return 2
        entries = [e for e in entries if e.id in args.only]

    failed = []
    for entry in entries:
        try:
            _build(entry, args)
        except Exception as error:  # report every failing match, then fail
            print(f"{entry.id}: FAILED: {type(error).__name__}: {error}", file=sys.stderr)
            failed.append(entry.id)
    if failed:
        print(f"{len(failed)} of {len(entries)} failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.source == "catalog":
        return _catalog(args)

    if args.source == "synthetic":
        from pitch_replay.synthetic import synthetic_clip

        source = dataclasses.replace(
            source_from_clip(synthetic_clip(seconds=args.seconds)),
            info=MatchInfo(provider="synthetic"),
        )
        result = preprocess_source(
            source,
            args.data_dir,
            args.out_id or "synthetic-demo",
            args.title or "Synthetic demo (offline)",
            credits=SYNTHETIC_CREDITS,
        )
        _report(result, source)
        return 0

    if not args.match_id:
        print("--match-id is required for open data", file=sys.stderr)
        return 2
    # Use the catalogue's credits when this match is listed there.
    try:
        listed = [
            e
            for e in load_catalog(args.catalog)
            if (e.provider, e.match_id) == (args.source, args.match_id)
        ]
    except CatalogError:
        listed = []
    source = load_match(args.source, args.match_id, args.start, args.end)
    result = preprocess_source(
        source,
        args.data_dir,
        args.out_id or (listed[0].id if listed else f"{args.source}-{args.match_id}".lower()),
        args.title or (listed[0].title if listed else None),
        credits=listed[0].credits() if listed else None,
    )
    _report(result, source)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
