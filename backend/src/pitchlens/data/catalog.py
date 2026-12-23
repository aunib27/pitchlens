"""The match catalogue: which matches the site serves, and their credits.

catalog.toml is the single list of matches. Every entry names its provider,
licence and attribution, so no match can be published without its credit.
"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from pitchlens.data.preprocess import MATCH_ID_PATTERN
from pitchlens.data.sources import PROVIDERS


def default_catalog() -> Path:
    """PITCHLENS_CATALOG, else catalog.toml in the current folder (backend/)."""
    return Path(os.environ.get("PITCHLENS_CATALOG", "catalog.toml"))


REQUIRED = ("id", "provider", "match_id", "competition", "licence", "attribution", "source_url")
OPTIONAL = ("title",)


class CatalogError(ValueError):
    pass


@dataclass(frozen=True)
class CatalogEntry:
    id: str
    provider: str
    match_id: str
    competition: str
    licence: str
    attribution: str
    source_url: str
    title: str | None = None

    def credits(self) -> dict[str, str]:
        """The fields every served match carries in meta.json and the API."""
        return {
            "competition": self.competition,
            "licence": self.licence,
            "attribution": self.attribution,
            "source_url": self.source_url,
        }


def load_catalog(path: Path | None = None) -> list[CatalogEntry]:
    path = default_catalog() if path is None else Path(path)
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise CatalogError(f"{path}: {error}") from error
    raw = data.get("match", [])
    if not isinstance(raw, list) or not raw:
        raise CatalogError(f"{path}: no [[match]] entries")

    entries, seen = [], set()
    for n, item in enumerate(raw, start=1):
        where = f"{path}: match #{n}"
        missing = [k for k in REQUIRED if not str(item.get(k, "")).strip()]
        if missing:
            raise CatalogError(f"{where}: missing {', '.join(missing)}")
        unknown = set(item) - set(REQUIRED) - set(OPTIONAL)
        if unknown:
            raise CatalogError(f"{where}: unknown field {', '.join(sorted(unknown))}")
        entry = CatalogEntry(**{k: str(v).strip() for k, v in item.items()})
        if not MATCH_ID_PATTERN.fullmatch(entry.id):
            raise CatalogError(f"{where}: id {entry.id!r} must be lowercase letters, digits, -")
        if entry.provider not in PROVIDERS:
            raise CatalogError(f"{where}: provider must be one of {', '.join(PROVIDERS)}")
        if not entry.source_url.startswith("https://"):
            raise CatalogError(f"{where}: source_url must be an https:// link")
        if entry.id in seen:
            raise CatalogError(f"{where}: duplicate id {entry.id!r}")
        seen.add(entry.id)
        entries.append(entry)
    return entries


def find(entries: list[CatalogEntry], match_id: str) -> CatalogEntry:
    for entry in entries:
        if entry.id == match_id:
            return entry
    raise CatalogError(f"no catalog entry with id {match_id!r}")
