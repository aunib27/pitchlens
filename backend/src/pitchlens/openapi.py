"""Write the API's OpenAPI schema to a file, for the frontend's type generator.

    pitchlens-openapi ../frontend/openapi.json

CI regenerates it and fails if the committed copy differs, so the frontend's
types can never silently drift from the backend.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from pitchlens.config import Settings
from pitchlens.main import create_app


def schema() -> dict:
    # The schema does not depend on data or CORS, so use neutral settings.
    app = create_app(Settings(data_dir=Path("."), cors_origins=[]))
    return app.openapi()


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: pitchlens-openapi OUTPUT.json", file=sys.stderr)
        return 2
    text = json.dumps(schema(), indent=2, sort_keys=True) + "\n"
    Path(args[0]).write_text(text, encoding="utf-8")
    print(f"wrote {args[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
