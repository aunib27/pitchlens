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
