"""Settings from environment variables, so the same image runs anywhere."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _origins() -> list[str]:
    raw = os.environ.get("PITCHLENS_CORS_ORIGINS", "http://localhost:5173")
    return [o.strip() for o in raw.split(",") if o.strip()]


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("PITCHLENS_DATA_DIR", "data")).resolve()
    )
    cors_origins: list[str] = field(default_factory=_origins)
