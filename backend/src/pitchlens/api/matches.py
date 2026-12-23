"""HTTP layer only: no analytics here, just reading the store."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request, Response

from pitchlens.data.store import ChunkNotFound, MatchNotFound, MatchStore
from pitchlens.schemas import FrameChunk, MatchMeta, MatchSummary, Series

router = APIRouter(prefix="/api/matches", tags=["matches"])


def _store(request: Request) -> MatchStore:
    store: MatchStore = request.app.state.store
    return store


@router.get("", response_model=list[MatchSummary])
def list_matches(request: Request) -> list[dict]:
    store = _store(request)
    return [store.meta(match_id) for match_id in store.list_ids()]


@router.get("/{match_id}", response_model=MatchMeta)
def get_match(match_id: str, request: Request) -> dict:
    try:
        return _store(request).meta(match_id)
    except MatchNotFound:
        raise HTTPException(404, f"match {match_id!r} not found") from None


@router.get("/{match_id}/series", response_model=Series)
def get_series(match_id: str, request: Request) -> dict:
    try:
        return _store(request).series(match_id)
    except MatchNotFound:
        raise HTTPException(404, f"match {match_id!r} not found") from None


@router.get(
    "/{match_id}/frames",
    response_class=Response,
    responses={200: {"model": FrameChunk, "content": {"application/json": {}}}},
)
def get_frames(match_id: str, request: Request, chunk: int = Query(ge=0)) -> Response:
    try:
        body = _store(request).chunk_bytes(match_id, chunk)
    except MatchNotFound:
        raise HTTPException(404, f"match {match_id!r} not found") from None
    except ChunkNotFound:
        raise HTTPException(404, f"chunk {chunk} not found") from None
    # Chunks never change for a given preprocessing run; let browsers cache them.
    return Response(
        body, media_type="application/json", headers={"Cache-Control": "public, max-age=3600"}
    )
