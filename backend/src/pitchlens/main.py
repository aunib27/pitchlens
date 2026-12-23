"""FastAPI application. Run with: uvicorn pitchlens.main:app --reload"""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from pitchlens import FORMAT_VERSION, __version__
from pitchlens.api import matches, teams
from pitchlens.config import Settings
from pitchlens.data.store import MatchStore
from pitchlens.schemas import Health


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="pitchlens API", version=__version__)
    app.state.store = MatchStore(settings.data_dir)
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    @app.get("/api/health", response_model=Health, tags=["health"])
    def health() -> Health:
        return Health(version=__version__, format_version=FORMAT_VERSION)

    app.include_router(matches.router)
    app.include_router(teams.router)
    return app


app = create_app()
