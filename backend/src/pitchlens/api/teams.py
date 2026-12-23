"""HTTP layer for team analysis; the numbers are made in pitchlens.data.teams."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request

from pitchlens.data.store import MatchStore, TeamNotFound
from pitchlens.schemas import TeamAnalysis, TeamListing

router = APIRouter(prefix="/api/teams", tags=["teams"])


@router.get("", response_model=list[TeamListing])
def list_teams(request: Request) -> list[dict]:
    store: MatchStore = request.app.state.store
    return store.teams()


@router.get("/{team_id}", response_model=TeamAnalysis)
def get_team(team_id: str, request: Request) -> dict:
    store: MatchStore = request.app.state.store
    try:
        return store.team(team_id)
    except TeamNotFound:
        raise HTTPException(404, f"team {team_id!r} not found") from None
