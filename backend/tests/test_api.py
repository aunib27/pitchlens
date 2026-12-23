import pytest
from fastapi.testclient import TestClient


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.json()["format_version"] == 1


def test_list_and_get_match(client):
    listing = client.get("/api/matches").json()
    assert [m["id"] for m in listing] == ["synthetic-test"]
    meta = client.get("/api/matches/synthetic-test").json()
    assert meta["fps"] == 25
    assert meta["n_chunks"] == 3
    assert {t["role"] for t in meta["tracks"]} == {"home", "away", "referee", "ball"}
    assert meta["periods"] == [
        {
            "id": 1,
            "start_frame": 0,
            "end_frame": 625,
            "home_attacks": "right",
            "direction_source": "provider",
        }
    ]


def test_match_summary_says_what_is_unknown(client):
    summary = client.get("/api/matches").json()[0]
    assert summary["score"] is None and summary["date"] is None and summary["matchday"] is None
    assert "provider" in summary


def test_frames_chunk(client):
    r = client.get("/api/matches/synthetic-test/frames", params={"chunk": 1})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/json"
    body = r.json()
    assert body["start_frame"] == 250
    assert len(body["x"]) == body["n_frames"] == 250
    assert len(body["x"][0]) == 24


def test_series(client):
    body = client.get("/api/matches/synthetic-test/series").json()
    assert body["step_frames"] == 5


def test_not_found_cases(client):
    assert client.get("/api/matches/nope").status_code == 404
    assert client.get("/api/matches/..%2Fetc").status_code == 404
    assert client.get("/api/matches/synthetic-test/frames", params={"chunk": 99}).status_code == 404
    assert client.get("/api/matches/synthetic-test/frames", params={"chunk": -1}).status_code == 422


def test_openapi_documents_frame_chunk(client):
    schema = client.get("/openapi.json").json()
    assert "FrameChunk" in schema["components"]["schemas"]


def test_openapi_command_writes_schema(tmp_path):
    import json

    from pitchlens.openapi import main

    out = tmp_path / "openapi.json"
    assert main([str(out)]) == 0
    schema = json.loads(out.read_text())
    roles = schema["components"]["schemas"]["Track"]["properties"]["role"]["enum"]
    assert set(roles) == {"home", "away", "referee", "ball", "unknown"}
    assert main([]) == 2


# ------------------------------------------------------------------ events


@pytest.fixture()
def events_client(clip, tmp_path):
    import dataclasses

    import pandas as pd

    from pitchlens.config import Settings
    from pitchlens.data.events import EVENT_COLUMNS
    from pitchlens.data.preprocess import preprocess_source
    from pitchlens.data.sources import EventsInfo, PlayerInfo, source_from_clip
    from pitchlens.main import create_app

    rows = [
        [10, 1, "home", "pass", "complete", 1, "A. Name", 1.0, 2.0, 5.0, 6.0],
        [80, 1, "away", "shot", "goal", 12, None, 40.0, -1.5, None, None],
        [90, 1, None, "card", "yellow", None, None, None, None, None, None],
    ]
    source = dataclasses.replace(
        source_from_clip(clip),
        players=(PlayerInfo(1, "A. Name", 7),),
        events=pd.DataFrame(rows, columns=EVENT_COLUMNS),
        events_info=EventsInfo("test", 3, 0, 0),
    )
    preprocess_source(source, tmp_path, "with-events", "With events")
    return TestClient(create_app(Settings(data_dir=tmp_path, cors_origins=[])))


def test_events_endpoint_and_type_filter(events_client):
    body = events_client.get("/api/matches/with-events/events").json()
    assert (body["available"], body["source"], body["n"]) == (True, "test", 3)
    assert body["type"] == ["pass", "shot", "card"]
    assert body["track_id"] == [1, 12, None] and body["x"][2] is None
    shots = events_client.get("/api/matches/with-events/events?type=shot&type=card").json()
    assert shots["frame"] == [80, 90] and shots["result"] == ["goal", "yellow"]
    meta = events_client.get("/api/matches/with-events").json()
    assert meta["events"] == {
        "source": "test",
        "count": 3,
        "dropped": 0,
        "outside_window": 0,
        "relabelled": 0,
    }
    named = next(t for t in meta["tracks"] if t["id"] == 1)
    assert (named["name"], named["jersey"]) == ("A. Name", 7)


def test_a_match_without_event_data_says_so(client):
    body = client.get("/api/matches/synthetic-test/events").json()
    assert (body["available"], body["n"], body["frame"]) == (False, 0, [])
    assert client.get("/api/matches/synthetic-test").json()["events"] is None
    assert client.get("/api/matches/nope/events").status_code == 404
