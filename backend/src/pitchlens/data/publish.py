"""Build once, publish, download: prebuilt match data for deploys.

The Data workflow (.github/workflows/data.yml) preprocesses matches on GitHub's
runners and publishes one archive per match plus a manifest.json to the
repository's "data" release. The Docker build only downloads them.

    pitchlens-data plan [--manifest current.json] [--rebuild-all]
    pitchlens-data pack --data-dir D --id ID --out DIR
    pitchlens-data manifest --packed DIR [--current current.json] --out manifest.json
    pitchlens-data fetch --manifest manifest.json --base-url URL --data-dir D

Each match has a key: a hash of its catalogue entry, the data code and the
locked dependency versions. A match is rebuilt only when its key changes, and
the manifest records each archive's SHA-256, so a download that does not match
is refused.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import shutil
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

import pitchlens
import pitchlens.data
from pitchlens import FORMAT_VERSION
from pitchlens.data.catalog import CatalogEntry, load_catalog

MANIFEST_VERSION = 1


# --------------------------------------------------------------------- keys


def code_hash(lock_file: Path) -> str:
    """Everything that can change a match's output: the data code, the served
    format version and the locked dependencies (pitch-replay, kloppy, ...)."""
    digest = hashlib.sha256()
    package = Path(pitchlens.data.__file__).parent
    for path in sorted(package.glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    digest.update(Path(pitchlens.__file__).read_bytes())
    digest.update(lock_file.read_bytes())
    return digest.hexdigest()


def match_key(entry: CatalogEntry, code: str) -> str:
    payload = json.dumps(
        {"code": code, "format": FORMAT_VERSION, "entry": dataclasses.asdict(entry)},
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def asset_name(match_id: str, key: str) -> str:
    return f"{match_id}-{key[:16]}.tar.gz"


# ----------------------------------------------------------------- manifest


def read_manifest(path: Path | None) -> dict:
    if path is None or not Path(path).is_file():
        return {"manifest_version": MANIFEST_VERSION, "matches": []}
    data = json.loads(Path(path).read_text())
    if data.get("manifest_version") != MANIFEST_VERSION:
        raise ValueError(f"{path}: unsupported manifest_version {data.get('manifest_version')}")
    return data


def plan(entries: list[CatalogEntry], current: dict, code: str, rebuild_all: bool) -> dict:
    """Which matches to build, and whether the manifest must change at all."""
    keys = {e.id: match_key(e, code) for e in entries}
    published = {m["id"]: m["key"] for m in current["matches"]}
    build = [e.id for e in entries if rebuild_all or published.get(e.id) != keys[e.id]]
    removed = sorted(set(published) - set(keys))
    return {"build": build, "removed": removed, "keys": keys, "changed": bool(build or removed)}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def pack(data_dir: Path, match_id: str, key: str, out: Path) -> dict:
    """Archive one match folder; writes <id>.json describing the archive."""
    folder = Path(data_dir) / match_id
    if not (folder / "meta.json").is_file():
        raise FileNotFoundError(f"{folder} is not a preprocessed match")
    out.mkdir(parents=True, exist_ok=True)
    archive = out / asset_name(match_id, key)
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(folder, arcname=match_id)
    entry = {
        "id": match_id,
        "key": key,
        "asset": archive.name,
        "sha256": sha256_file(archive),
        "bytes": archive.stat().st_size,
    }
    (out / f"{match_id}.json").write_text(json.dumps(entry, indent=2))
    return entry


def build_manifest(
    entries: list[CatalogEntry], keys: dict[str, str], current: dict, packed: Path
) -> tuple[dict, list[str]]:
    """New manifest in catalogue order, plus the old assets it no longer uses.

    A match comes from a fresh archive in `packed`, or from the current
    manifest when its key is unchanged. Anything else is an error: the
    manifest never points at data that was not built for the current code.
    """
    fresh = {}
    for path in Path(packed).glob("*.json"):
        item = json.loads(path.read_text())
        fresh[item["id"]] = item
    old = {m["id"]: m for m in current["matches"]}
    matches = []
    for e in entries:
        if e.id in fresh and fresh[e.id]["key"] == keys[e.id]:
            matches.append(fresh[e.id])
        elif e.id in old and old[e.id]["key"] == keys[e.id]:
            matches.append(old[e.id])
        else:
            raise ValueError(f"{e.id}: no archive built for the current code")
    used = {m["asset"] for m in matches}
    stale = sorted({m["asset"] for m in current["matches"]} - used)
    return {"manifest_version": MANIFEST_VERSION, "matches": matches}, stale


# -------------------------------------------------------------------- fetch


def _download(url: str, target: Path, attempts: int = 3) -> None:
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=120) as response, open(target, "wb") as f:
                shutil.copyfileobj(response, f)
            return
        except OSError:
            if attempt == attempts:
                raise
            time.sleep(2 * attempt)


def _source(base: str, name: str, workdir: Path) -> Path:
    """A local file for `name`: copied from a folder, or downloaded from a URL."""
    if base.startswith(("https://", "http://")):
        target = workdir / name
        _download(f"{base.rstrip('/')}/{name}", target)
        return target
    return Path(base) / name


def fetch(manifest: dict, base: str, data_dir: Path) -> list[str]:
    """Download, verify and unpack every match. All or nothing."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data_dir, prefix=".fetch-") as tmp:
        workdir, staged = Path(tmp), Path(tmp) / "staged"
        staged.mkdir()
        for m in manifest["matches"]:
            archive = _source(base, m["asset"], workdir)
            if archive.stat().st_size != m["bytes"] or sha256_file(archive) != m["sha256"]:
                raise ValueError(f"{m['asset']}: size or SHA-256 does not match the manifest")
            with tarfile.open(archive, "r:gz") as tar:
                for member in tar.getmembers():
                    name = Path(member.name)
                    if name.is_absolute() or ".." in name.parts or name.parts[0] != m["id"]:
                        raise ValueError(f"{m['asset']}: unexpected path {member.name!r}")
                tar.extractall(staged, filter="data")
            if not (staged / m["id"] / "meta.json").is_file():
                raise ValueError(f"{m['asset']}: no {m['id']}/meta.json inside")
        # Everything verified: only now replace what is on disk.
        for m in manifest["matches"]:
            shutil.rmtree(data_dir / m["id"], ignore_errors=True)
            (staged / m["id"]).rename(data_dir / m["id"])
    return [m["id"] for m in manifest["matches"]]


# ---------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pitchlens-data")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("plan", help="print which matches need building, as JSON")
    p.add_argument("--manifest", type=Path, help="currently published manifest, if any")
    p.add_argument("--rebuild-all", action="store_true")

    k = sub.add_parser("pack", help="archive one preprocessed match")
    k.add_argument("--data-dir", type=Path, required=True)
    k.add_argument("--id", required=True)
    k.add_argument("--out", type=Path, required=True)

    m = sub.add_parser("manifest", help="write the new manifest and a list of stale assets")
    m.add_argument("--packed", type=Path, required=True)
    m.add_argument("--current", type=Path)
    m.add_argument("--out", type=Path, required=True)
    m.add_argument("--stale", type=Path, help="file to write stale asset names to")

    f = sub.add_parser("fetch", help="download, verify and unpack published matches")
    f.add_argument("--manifest", type=Path, required=True)
    f.add_argument("--base-url", required=True, help="release download URL or a local folder")
    f.add_argument("--data-dir", type=Path, required=True)

    for each in (p, k, m):
        each.add_argument("--catalog", type=Path)
        each.add_argument("--lock", type=Path, default=Path("uv.lock"))
    args = parser.parse_args(argv)

    if args.command == "fetch":
        ids = fetch(read_manifest(args.manifest), args.base_url, args.data_dir)
        print(f"fetched {len(ids)} matches: {', '.join(ids)}")
        return 0

    entries = load_catalog(args.catalog)
    code = code_hash(args.lock)
    keys = {e.id: match_key(e, code) for e in entries}
    if args.command == "plan":
        print(json.dumps(plan(entries, read_manifest(args.manifest), code, args.rebuild_all)))
    elif args.command == "pack":
        if args.id not in keys:
            print(f"{args.id} is not in the catalog", file=sys.stderr)
            return 2
        print(json.dumps(pack(args.data_dir, args.id, keys[args.id], args.out)))
    else:
        manifest, stale = build_manifest(entries, keys, read_manifest(args.current), args.packed)
        args.out.write_text(json.dumps(manifest, indent=2) + "\n")
        if args.stale:
            args.stale.write_text("".join(f"{name}\n" for name in stale))
        print(f"manifest: {len(manifest['matches'])} matches, {len(stale)} stale assets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
