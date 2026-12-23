"""Read-only access to preprocessed matches on disk."""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path

from pitchlens import FORMAT_VERSION
from pitchlens.data import teams
from pitchlens.data.events import EVENT_COLUMNS
from pitchlens.data.preprocess import MATCH_ID_PATTERN


class MatchNotFound(KeyError):
    pass


class ChunkNotFound(KeyError):
    pass


class TeamNotFound(KeyError):
    pass


class MatchStore:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)

    def _folder(self, match_id: str) -> Path:
        # The id pattern also stops path traversal such as "../secrets".
        if not MATCH_ID_PATTERN.fullmatch(match_id):
            raise MatchNotFound(match_id)
        folder = self.data_dir / match_id
        if not (folder / "meta.json").is_file():
            raise MatchNotFound(match_id)
        return folder

    def list_ids(self) -> list[str]:
        if not self.data_dir.is_dir():
            return []
        return sorted(
            p.name
            for p in self.data_dir.iterdir()
            if p.is_dir() and not p.name.startswith(".") and (p / "meta.json").is_file()
        )

    def meta(self, match_id: str) -> dict:
        return _read_json(self._folder(match_id) / "meta.json")

    def series(self, match_id: str) -> dict:
        return _read_json(self._folder(match_id) / "series.json")

    def events(self, match_id: str, types: list[str] | None = None) -> dict:
        """Columns of events.json, optionally only some event types."""
        folder = self._folder(match_id)
        path = folder / "events.json"
        meta = self.meta(match_id)
        if not path.is_file():
            empty: dict = {name: [] for name in EVENT_COLUMNS}
            return {
                "format_version": FORMAT_VERSION,
                "available": False,
                "source": None,
                "n": 0,
                **empty,
            }
        data = _read_json(path)
        keep = list(range(data["n"]))
        if types:
            wanted = set(types)
            keep = [i for i in keep if data["type"][i] in wanted]
        columns = {name: [data[name][i] for i in keep] for name in EVENT_COLUMNS}
        source = (meta.get("events") or {}).get("source")
        return {
            "format_version": FORMAT_VERSION,
            "available": True,
            "source": source,
            "n": len(columns["frame"]),
            **columns,
        }

    def players(self, match_id: str) -> dict:
        path = self._folder(match_id) / "players.json"
        if not path.is_file():
            return {
                "format_version": FORMAT_VERSION,
                "available": False,
                "heat_cols": 0,
                "heat_rows": 0,
                "players": [],
            }
        return _read_json(path)

    def teams(self) -> list[dict]:
        """Teams with enough matches here to be analysed."""
        return [
            {"id": key, "name": t["name"], "colour": t["colour"], "matches": len(t["matches"])}
            for key, t in self._teams().items()
        ]

    def team(self, team_id: str) -> dict:
        found = self._teams().get(team_id)
        if found is None:
            raise TeamNotFound(team_id)
        rows = []
        for meta, side in found["matches"]:
            match_id = meta["id"]
            rows.append(
                teams.match_numbers(
                    meta,
                    side,
                    self.series(match_id),
                    self.events(match_id),
                    self.players(match_id),
                )
            )
        rows.sort(key=lambda r: (r["date"] or "", r["match_id"]))
        return {
            "id": team_id,
            "name": found["name"],
            "colour": found["colour"],
            "matches": rows,
            "groups": teams.summarise(rows),
        }

    def _teams(self) -> dict[str, dict]:
        return teams.find_teams([self.meta(match_id) for match_id in self.list_ids()])

    def chunk_bytes(self, match_id: str, chunk: int) -> bytes:
        """Uncompressed JSON bytes, served as-is without re-parsing."""
        path = self._folder(match_id) / "chunks" / f"{chunk:05d}.json.gz"
        if chunk < 0 or not path.is_file():
            raise ChunkNotFound(chunk)
        return gzip.decompress(path.read_bytes())


@lru_cache(maxsize=256)
def _read_cached(path: str, mtime_ns: int) -> dict:
    data = json.loads(Path(path).read_text())
    if data.get("format_version") != FORMAT_VERSION:
        raise ValueError(f"{path}: unsupported format_version {data.get('format_version')}")
    return data


def _read_json(path: Path) -> dict:
    # Keyed on modification time, so re-running preprocessing is picked up.
    return _read_cached(str(path), path.stat().st_mtime_ns)
